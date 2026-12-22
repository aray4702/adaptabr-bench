import dataclasses
import math
import unittest
from pathlib import Path

from abrbench import traces
from abrbench.algorithms import BBA, BBA0, BOLA, DashDynamic, GuardedAlgorithm, RobustMPC, ThroughputRule
from abrbench.algorithms.base import ABRAlgorithm
from abrbench.algorithms.bola import bola_parameters
from abrbench.algorithms.dashjs import InsufficientBufferRule
from abrbench.algorithms.estimators import dashjs_ewma
from abrbench.report import kendall_tau
from abrbench.sim.metrics import qoe_score
from abrbench.sim.cdn import CdnModel, CdnResponse
from abrbench.sim.metrics import compute_metrics
from abrbench.sim.network import BandwidthTrace, NetworkModel
from abrbench.sim.player import run_vod_session
from abrbench.sim.video import synthetic_vod
from abrbench.types import Decision, Observation, PlaybackMode, RequestRecord

LADDER = (300_000, 750_000, 1_200_000, 1_850_000, 2_850_000, 4_300_000)


def obs(buffer_s=0.0, history=(), last_quality=None, remaining=10):
    return Observation(
        now_s=0.0,
        mode=PlaybackMode.VOD,
        buffer_s=buffer_s,
        last_quality=last_quality,
        segment_index=0,
        segments_remaining=remaining,
        segment_duration_s=4.0,
        bitrates_bps=LADDER,
        upcoming_sizes=(),
        history=tuple(history),
    )


def record(throughput_bps, size=500_000, idx=0):
    return RequestRecord(idx, 0, size, 0.0, 0.0, size * 8 / throughput_bps)


class Fixed(ABRAlgorithm):
    name = "fixed"

    def __init__(self, q):
        self.q = q

    def decide(self, o):
        return Decision(self.q)


class NetworkTests(unittest.TestCase):
    def test_constant_bandwidth(self):
        net = NetworkModel(traces.constant(8.0))
        self.assertAlmostEqual(net.transfer_end(0.0, 1_000_000), 1.0)

    def test_crosses_step(self):
        trace = BandwidthTrace("t", (0.0, 1.0), (8e6, 4e6), 10.0)
        # 1 MB at 8 Mbps for 1 s, then 0.5 MB left at 4 Mbps = 1 s more.
        self.assertAlmostEqual(NetworkModel(trace).transfer_end(0.0, 1_500_000), 2.0)

    def test_outage_waits(self):
        trace = BandwidthTrace("t", (0.0, 1.0, 3.0), (8e6, 0.0, 8e6), 10.0)
        self.assertAlmostEqual(NetworkModel(trace).transfer_end(0.0, 2_000_000), 4.0)

    def test_trace_loops(self):
        trace = BandwidthTrace("t", (0.0,), (8e6,), 1.0)
        self.assertAlmostEqual(NetworkModel(trace).transfer_end(0.5, 3_000_000), 3.5)

    def test_rate_cap(self):
        net = NetworkModel(traces.constant(8.0))
        self.assertAlmostEqual(net.transfer_end(0.0, 1_000_000, rate_cap_bps=4e6), 2.0)


class AlgorithmTests(unittest.TestCase):
    def test_bba_mapping(self):
        bba = BBA()
        self.assertEqual(bba.decide(obs(buffer_s=2)).quality, 0)
        self.assertEqual(bba.decide(obs(buffer_s=10)).quality, 2)  # 5 * (5/10) = 2.5 -> 2
        self.assertEqual(bba.decide(obs(buffer_s=20)).quality, 5)

    def test_bba0_limits(self):
        bba = BBA0()
        self.assertEqual(bba.decide(obs(buffer_s=5, last_quality=5)).quality, 0)
        self.assertEqual(bba.decide(obs(buffer_s=15, last_quality=0)).quality, 5)

    def test_bba0_rate_map_is_linear_in_bitrate(self):
        # Halfway through the cushion: 300 + 0.5 * (4300 - 300) = 2300 kbps.
        self.assertAlmostEqual(BBA0().rate_map(10, LADDER), 2_300_000)

    def test_bba0_switches_up_only_when_next_rate_reached(self):
        bba = BBA0()
        # f = 2300 kbps >= next rate up from 1200 (1850): pick highest rate below f.
        self.assertEqual(bba.decide(obs(buffer_s=10, last_quality=2)).quality, 3)
        # f = 2300 kbps <= next rate down from 4300 (2850): pick lowest rate above f.
        self.assertEqual(bba.decide(obs(buffer_s=10, last_quality=5)).quality, 4)

    def test_bba0_holds_between_rates(self):
        bba = BBA0()
        # Buffer wobbling around 10 s keeps quality 3 (1850 kbps) ...
        for b in (9.5, 10.0, 10.5):
            self.assertEqual(bba.decide(obs(buffer_s=b, last_quality=3)).quality, 3)
        # ... and quality 4, where the Pensieve variant would drop to 2.
        self.assertEqual(bba.decide(obs(buffer_s=10, last_quality=4)).quality, 4)
        self.assertEqual(BBA().decide(obs(buffer_s=10, last_quality=4)).quality, 2)

    def test_bba0_reduces_switching(self):
        totals = {}
        for algo in (BBA(), BBA0()):
            totals[algo.name] = 0
            for seed in range(5):
                log = run_vod_session(algo, synthetic_vod(seed=seed),
                                      NetworkModel(traces.oscillation(seed=seed)), seed=seed)
                q = [s.quality for s in log.segments]
                totals[algo.name] += sum(a != b for a, b in zip(q, q[1:]))
        self.assertLess(totals["bba0"], totals["bba-pensieve"])

    def test_throughput_picks_below_estimate(self):
        rule = ThroughputRule(safety=1.0)
        self.assertEqual(rule.decide(obs(history=[record(2_000_000)])).quality, 3)  # 1850 kbps
        self.assertEqual(rule.decide(obs()).quality, 0)

    def test_mpc_prefers_top_on_fast_network(self):
        mpc = RobustMPC()
        o = obs(buffer_s=20, history=[record(50_000_000, idx=i) for i in range(5)], last_quality=5)
        self.assertEqual(mpc.decide(o).quality, 5)

    def test_mpc_drops_on_slow_network(self):
        mpc = RobustMPC()
        o = obs(buffer_s=2, history=[record(400_000, idx=i) for i in range(5)], last_quality=5)
        self.assertEqual(mpc.decide(o).quality, 0)


class BolaTests(unittest.TestCase):
    def test_parameters_match_dashjs_formula(self):
        utilities, gp, vp = bola_parameters(LADDER)
        self.assertAlmostEqual(utilities[0], 1.0)
        self.assertAlmostEqual(utilities[-1], math.log(4300 / 300) + 1)
        # 6 levels: target = max(18, 10 + 2 * 6) = 22 s.
        self.assertAlmostEqual(gp, math.log(4300 / 300) / (22 / 10 - 1))
        self.assertAlmostEqual(vp, 10 / gp)

    def test_lowest_when_empty_top_when_full(self):
        bola = BOLA()
        self.assertEqual(bola.decide(obs(buffer_s=0)).quality, 0)
        self.assertEqual(bola.decide(obs(buffer_s=30)).quality, 5)

    def test_quality_never_falls_as_buffer_grows(self):
        bola = BOLA()
        qs = [bola.decide(obs(buffer_s=b / 2)).quality for b in range(61)]
        self.assertEqual(qs, sorted(qs))
        self.assertGreaterEqual(len(set(qs)), 4)  # uses the middle of the ladder too

    def test_bola_o_blocks_unsustainable_up_switch(self):
        bola = BOLA(bola_o=True)
        slow = [record(1_300_000, idx=i) for i in range(5)]  # safe estimate 1.17 Mbps -> level 1
        self.assertEqual(bola.decide(obs(buffer_s=30, history=slow, last_quality=2)).quality, 2)
        self.assertEqual(bola.decide(obs(buffer_s=30, history=slow, last_quality=0)).quality, 1)
        # It only blocks up-switches: already at the top, it stays.
        self.assertEqual(bola.decide(obs(buffer_s=30, history=slow, last_quality=5)).quality, 5)
        self.assertEqual(BOLA().decide(obs(buffer_s=30, history=slow, last_quality=2)).quality, 5)

    def test_startup_uses_throughput(self):
        bola = BOLA(startup_throughput=True)
        fast = [record(5_000_000, idx=0)]
        self.assertEqual(bola.decide(obs(buffer_s=0, history=fast)).quality, 5)
        self.assertEqual(BOLA().decide(obs(buffer_s=0, history=fast)).quality, 0)


class DashjsTests(unittest.TestCase):
    def test_ewma_constant_input_is_unbiased(self):
        self.assertAlmostEqual(dashjs_ewma([(2e6, 2.0)] * 3), 2e6, delta=1)

    def test_ewma_takes_faster_reaction_on_drop(self):
        samples = [(4e6, 2.0)] * 5 + [(1e6, 4.0)]
        est = dashjs_ewma(samples)
        self.assertTrue(1e6 < est < 4e6)
        self.assertLess(est, dashjs_ewma(samples, fast_half_life_s=8, slow_half_life_s=8))
        self.assertEqual(dashjs_ewma([]), 0.0)

    def test_dynamic_switches_with_hysteresis(self):
        d = DashDynamic()
        states = []
        for b in (0, 11.9, 12, 7, 6, 5.9, 11):
            d.decide(obs(buffer_s=b, last_quality=0))
            states.append(d.using_bola)
        self.assertEqual(states, [False, False, True, True, True, False, False])
        d.reset()
        self.assertFalse(d.using_bola)

    def test_insufficient_buffer_rule(self):
        rule = InsufficientBufferRule()
        hist = [record(2_000_000, idx=i) for i in range(3)]
        at = lambda b, i: dataclasses.replace(obs(buffer_s=b, history=hist), segment_index=i)
        # Ignores the first 2 segments (segmentIgnoreCount).
        self.assertIsNone(rule.cap(at(4, 0)))
        self.assertIsNone(rule.cap(at(4, 1)))
        # 2 Mbps x 0.7 x (4 s / 4 s) = 1.4 Mbps -> 1200 kbps (level 2).
        self.assertEqual(rule.cap(at(4, 2)), 2)
        # More buffer, higher cap: 2 x 0.7 x 3 = 4.2 Mbps -> 2850 kbps (level 4).
        self.assertEqual(rule.cap(at(12, 2)), 4)
        self.assertEqual(rule.cap(at(0, 2)), 0)  # empty buffer -> lowest

    def test_dynamic_applies_cap(self):
        # Throughput rule: 2.5 x 0.9 = 2.25 Mbps -> level 3; cap: 2.5 x 0.7 x 1 = 1.75 -> level 2.
        hist = [record(2_500_000, idx=i) for i in range(3)]
        o = dataclasses.replace(obs(buffer_s=4, history=hist, last_quality=4), segment_index=3)
        self.assertEqual(DashDynamic().decide(o).quality, 2)
        self.assertEqual(DashDynamic(insufficient_buffer_rule=False).decide(o).quality, 3)
        self.assertEqual(DashDynamic().label, "dashjs-dynamic@2")
        self.assertEqual(DashDynamic(insufficient_buffer_rule=False).label, "dashjs-dynamic@1")

    def test_sessions_run_without_fallbacks(self):
        for algo in (BOLA(), DashDynamic()):
            g = GuardedAlgorithm(algo, BBA())
            log = run_vod_session(g, synthetic_vod(seed=0), NetworkModel(traces.oscillation(seed=0)), seed=0)
            self.assertEqual(len(log.segments), 48)
            self.assertEqual(g.stats.fallbacks, 0)
        self.assertGreater(algo.bola_decisions, 0)  # the hybrid did hand over to BOLA


class QoEVariantTests(unittest.TestCase):
    def session(self):
        trace = traces.oscillation(seed=1)
        return compute_metrics(run_vod_session(BBA(), synthetic_vod(seed=1), NetworkModel(trace), seed=1)), \
            run_vod_session(BBA(), synthetic_vod(seed=1), NetworkModel(trace), seed=1)

    def test_lin_matches_main_qoe(self):
        m, log = self.session()
        kbps = [s.bitrate_bps / 1000 for s in log.segments]
        self.assertAlmostEqual(qoe_score(kbps, m.rebuffer_time_s, m.startup_delay_s, lambda r: r / 1000, 4.3), m.qoe)

    def test_log_and_hd_variants(self):
        m, log = self.session()
        self.assertIsNotNone(m.qoe_hd)
        # Lowest quality only, no stalls: log utility is 0, hd utility is 1.
        self.assertAlmostEqual(qoe_score([300] * 4, 0, 0, lambda r: math.log(r / 300), 2.66), 0.0)
        self.assertAlmostEqual(qoe_score([300, 1850], 0, 0, lambda r: {300: 1, 1850: 12}[r], 8), (13 - 11) / 2)

    def test_kendall_tau(self):
        self.assertEqual(kendall_tau(["a", "b", "c"], ["a", "b", "c"]), 1.0)
        self.assertEqual(kendall_tau(["a", "b", "c"], ["c", "b", "a"]), -1.0)
        self.assertAlmostEqual(kendall_tau(["a", "b", "c"], ["b", "a", "c"]), 1 / 3)


class GuardTests(unittest.TestCase):
    def test_invalid_output_falls_back(self):
        guard = GuardedAlgorithm(Fixed(99), Fixed(1))
        self.assertEqual(guard.decide(obs()).quality, 1)
        self.assertEqual((guard.stats.invalid, guard.stats.fallbacks), (1, 1))

    def test_exception_falls_back(self):
        class Boom(ABRAlgorithm):
            def decide(self, o):
                raise RuntimeError

        guard = GuardedAlgorithm(Boom(), Fixed(2))
        self.assertEqual(guard.decide(obs()).quality, 2)
        self.assertEqual(guard.stats.errors, 1)

    def test_over_budget_falls_back(self):
        ticks = iter([0.0, 1.0])
        guard = GuardedAlgorithm(Fixed(5), Fixed(0), budget_s=0.1, clock=lambda: next(ticks))
        self.assertEqual(guard.decide(obs()).quality, 0)
        self.assertEqual(guard.stats.over_budget, 1)

    def test_valid_passes_through(self):
        guard = GuardedAlgorithm(Fixed(3), Fixed(0))
        self.assertEqual(guard.decide(obs()).quality, 3)
        self.assertEqual(guard.stats.fallbacks, 0)


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.video = synthetic_vod(num_segments=20, vbr_sigma=0.0)

    def test_fast_network_no_stalls_top_quality(self):
        log = run_vod_session(ThroughputRule(), self.video, NetworkModel(traces.constant(50.0)))
        m = compute_metrics(log)
        self.assertEqual(m.rebuffer_count, 0)
        self.assertEqual(log.segments[-1].quality, 5)
        # The first sample includes the TCP+TLS handshake, so size / total time
        # underestimates bandwidth: 0 -> 4 (2850 kbps) -> 5.
        self.assertEqual([s.quality for s in log.segments[:3]], [0, 4, 5])
        self.assertEqual(m.switch_count, 2)

    def test_top_quality_on_slow_network_stalls(self):
        log = run_vod_session(Fixed(5), self.video, NetworkModel(traces.constant(1.0)))
        m = compute_metrics(log)
        self.assertGreater(m.rebuffer_count, 0)
        self.assertGreater(m.rebuffer_time_s, 0)
        # Each 4 s segment at 4.3 Mbps takes 17.2 s at 1 Mbps (+ RTT): ~13.3 s stall each.
        self.assertAlmostEqual(log.stalls[0][1], 17.2 + 0.08 - 4.0, places=6)

    def test_startup_includes_handshake(self):
        log = run_vod_session(Fixed(0), self.video, NetworkModel(traces.constant(8.0), rtt_s=0.1))
        # 2 handshake RTTs + 1 request RTT + 150 kB at 8 Mbps.
        self.assertAlmostEqual(log.startup_delay_s, 0.3 + 0.15)

    def test_buffer_never_exceeds_max(self):
        log = run_vod_session(Fixed(0), synthetic_vod(), NetworkModel(traces.constant(50.0)))
        self.assertTrue(all(s.buffer_after_s <= 60.0 + 1e-9 for s in log.segments))
        self.assertGreater(sum(s.wait_before_s for s in log.segments), 0)

    def test_cdn_delay_shows_in_ttfb(self):
        class SlowCdn(CdnModel):
            def respond(self, segment_index, quality, now_s):
                return CdnResponse(server_delay_s=0.5, rate_cap_bps=None, hit=False)

        log = run_vod_session(Fixed(0), self.video, NetworkModel(traces.constant(8.0)), cdn=SlowCdn())
        self.assertAlmostEqual(log.segments[1].ttfb_s, 0.08 + 0.5)
        self.assertFalse(log.segments[1].cdn_hit)

    def test_deterministic(self):
        net = NetworkModel(traces.markov(seed=3))
        a = compute_metrics(run_vod_session(RobustMPC(), synthetic_vod(seed=3), net, seed=3))
        b = compute_metrics(run_vod_session(RobustMPC(), synthetic_vod(seed=3), net, seed=3))
        self.assertEqual(a, b)


class StatsTests(unittest.TestCase):
    def test_ci_contains_mean_and_narrows(self):
        from abrbench.stats import bootstrap_mean

        wide = bootstrap_mean([0, 10] * 5)
        narrow = bootstrap_mean([0, 10] * 50)
        self.assertLessEqual(wide.lo, wide.mean)
        self.assertLessEqual(wide.mean, wide.hi)
        self.assertLess(narrow.hi - narrow.lo, wide.hi - wide.lo)

    def test_paired_difference_cancels_shared_variation(self):
        from abrbench.stats import bootstrap_mean, paired_difference

        base = [1, 50, 3, 80, 5, 20, 7, 60]  # large trace-to-trace variation
        a = [x + 1.0 for x in base]  # A is always exactly 1 better
        diff = paired_difference(a, base)
        self.assertAlmostEqual(diff.mean, 1.0)
        self.assertAlmostEqual(diff.lo, 1.0)
        self.assertTrue(diff.excludes_zero)
        unpaired = bootstrap_mean(a)
        self.assertGreater(unpaired.hi - unpaired.lo, 10)

    def test_ghent_loader(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "report_bus_0001.log"
            f.write_text("1 725 51.0 3.7 1000000 1000\n2 1725 51.0 3.7 0 1000\n3 2725 51.0 3.7 500000 0500\n")
            t = traces.load_ghent_4g(f, scale=0.5)
        self.assertEqual(t.name, "bus_0001")
        self.assertEqual(t.times_s, (0.0, 1.0, 2.0))
        self.assertEqual(t.bandwidth_bps, (4e6, 0.0, 4e6))  # 8 Mbps * 0.5; outage kept
        self.assertAlmostEqual(t.duration_s, 2.5)

    def test_seeded_traces_differ_and_repeat(self):
        self.assertNotEqual(traces.step_drop(seed=1), traces.step_drop(seed=2))
        self.assertEqual(traces.oscillation(seed=4), traces.oscillation(seed=4))


if __name__ == "__main__":
    unittest.main()
