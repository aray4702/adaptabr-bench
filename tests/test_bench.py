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
from abrbench.sim import transport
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
        at = lambda b, i: (setattr(rule, "appended", i), obs(buffer_s=b, history=hist))[1]
        # Ignores the first 2 segments appended (segmentIgnoreCount).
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
        d = DashDynamic()
        d.insufficient.appended = 2  # as after three earlier decisions
        self.assertEqual(d.decide(o).quality, 2)
        self.assertEqual(DashDynamic(insufficient_buffer_rule=False).decide(o).quality, 3)
        self.assertEqual(DashDynamic().label, "dashjs-dynamic@3")
        self.assertEqual(DashDynamic(abandon_requests_rule=False).label, "dashjs-dynamic@2")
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
        # Exact timings of the player's bookkeeping, on simulator 0.2.0's transport.
        self.enterContext(transport.use_model("legacy"))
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
            def respond(self, segment_index, quality, now_s, age_s=None, video=0):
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



from abrbench.algorithms import ExoPlayer, HlsJs, Shaka  # noqa: E402
from abrbench.scenarios import BEHAVIOURS, NETWORKS, matrix_cases  # noqa: E402
from abrbench.sim.cdn import ParametricCdn  # noqa: E402
from abrbench.sim.player import Content, default_config, live_content, run_session  # noqa: E402
from abrbench.sim.protocol import PROTOCOLS  # noqa: E402
from abrbench.types import UserEvent, UserEventType  # noqa: E402


class EngineEventTests(unittest.TestCase):
    video = synthetic_vod(seed=0)

    def test_pause_stops_playback_but_not_downloads(self):
        net = NetworkModel(traces.constant(8.0))
        plain = run_vod_session(Fixed(0), self.video, net)
        paused = run_vod_session(Fixed(0), self.video, net, events=[UserEvent(10.0, UserEventType.PAUSE, 30.0)])
        self.assertAlmostEqual(paused.end_time_s - plain.end_time_s, 30.0, places=6)
        self.assertEqual(paused.stalls, [])

    def test_seek_flushes_and_measures_latency(self):
        net = NetworkModel(traces.constant(8.0))
        log = run_vod_session(Fixed(0), self.video, net, events=[UserEvent(10.0, UserEventType.SEEK, 100.0)])
        self.assertEqual(len(log.seeks), 1)
        # One 300 kbps x 4 s segment at 8 Mbps (0.15 s) + one RTT; the connection is reused.
        self.assertAlmostEqual(log.seeks[0], 0.15 + 0.08, delta=0.02)  # segment sizes vary slightly
        done = [s.index for s in log.segments if not s.aborted]
        self.assertIn(25, done)  # 100 s / 4 s per segment
        self.assertNotIn(20, done)  # skipped over

    def test_swipe_starts_next_video(self):
        vids = tuple(synthetic_vod(num_segments=5, seed=k) for k in range(3))
        content = Content(PlaybackMode.VOD, vids)
        ev = [UserEvent(5.0, UserEventType.SWIPE_AWAY), UserEvent(12.0, UserEventType.SWIPE_AWAY)]
        log = run_session(Fixed(0), content, NetworkModel(traces.constant(8.0)), events=ev,
                          config=default_config(PlaybackMode.VOD, 4.0, session_s=20.0))
        self.assertEqual(len(log.joins), 3)
        self.assertEqual(sorted({s.video for s in log.segments}), [0, 1, 2])


class LiveTests(unittest.TestCase):
    def test_live_latency_near_target_on_fast_network(self):
        content = live_content(PlaybackMode.LIVE, seed=0)
        log = run_session(Fixed(0), content, NetworkModel(traces.constant(20.0)))
        m = compute_metrics(log)
        self.assertEqual(log.stalls, [])
        self.assertTrue(12.0 <= m.latency_mean_s <= 17.0, m.latency_mean_s)
        self.assertIsNone(m.seek_latency_s)

    def test_live_waits_for_segments(self):
        content = live_content(PlaybackMode.LIVE, seed=0)
        log = run_session(Fixed(0), content, NetworkModel(traces.constant(20.0)))
        self.assertTrue(any(s.wait_before_s > 1.0 for s in log.segments))  # caught up with the edge

    def test_ll_chunked_measurement_underestimates(self):
        content = live_content(PlaybackMode.LL_LIVE, seed=0)
        log = run_session(Fixed(2), content, NetworkModel(traces.constant(10.0)))
        m = compute_metrics(log)
        self.assertLess(m.latency_mean_s, 4.5)
        rec = log.segments[10]
        whole = rec.size_bytes * 8 / rec.transfer_time_s
        self.assertLess(whole, 0.5 * 10e6)  # idle time between chunks hides the 10 Mbps link

    def test_ll_dashjs_uses_chunk_timing(self):
        content = live_content(PlaybackMode.LL_LIVE, seed=0)
        net = NetworkModel(traces.constant(10.0))
        dash = compute_metrics(run_session(DashDynamic(), content, net))
        tput = compute_metrics(run_session(ThroughputRule(), content, net))
        self.assertGreater(dash.avg_bitrate_kbps, 2 * tput.avg_bitrate_kbps)

    def test_ll_cdn_without_chunking_adds_latency(self):
        content = live_content(PlaybackMode.LL_LIVE, seed=0)
        net = NetworkModel(traces.constant(10.0))
        a = run_session(Fixed(2), content, net)
        b = run_session(Fixed(2), content, net, cdn=ParametricCdn(name="x", chunked=False))
        mean = lambda xs: sum(xs) / len(xs)
        # Without chunking the first byte waits for the whole segment to be produced...
        self.assertGreater(mean([x.ttfb_s for x in b.segments[5:]]), mean([x.ttfb_s for x in a.segments[5:]]) + 1.0)
        # ...but the whole-segment throughput sample is then close to the real 10 Mbps link.
        rec = b.segments[10]
        self.assertGreater(rec.size_bytes * 8 / rec.transfer_time_s, 0.8 * 10e6)


class NetworkProtocolCdnTests(unittest.TestCase):
    def test_mathis_cap_for_cubic_not_bbr(self):
        from abrbench.sim.transport import LEGACY, TransferCaps
        net = NetworkModel(BandwidthTrace("flat", (0.0,), (5e6,), 600.0), loss_pieces=((0.0, 0.01),))
        cubic = TransferCaps(LEGACY["tcp-cubic"], net, 0.0, 0.08, False)
        bbr = TransferCaps(LEGACY["tcp-bbr"], net, 0.0, 0.08, False)
        self.assertAlmostEqual(cubic(0.0)[0], 1460 * 8 / 0.08 * 1.22 / 0.1, places=3)
        self.assertAlmostEqual(bbr(0.0)[0], 5e6 * 0.99)
        self.assertIsNone(LEGACY["tcp-cubic"].loss_cap_bps(0.08, 0.0))
        self.assertEqual(PROTOCOLS["http/1.1-bbr"]().transport, "tcp-bbr")
        self.assertEqual(PROTOCOLS["http/3"]().transport, "quic-cubic")
        self.assertEqual(PROTOCOLS["http/3-udp-blocked"]().transport, "tcp-cubic")

    def test_handshake_rtts(self):
        h1, h3 = PROTOCOLS["http/1.1"](), PROTOCOLS["http/3"]()
        self.assertAlmostEqual(h1.setup_delay_s(0, 0.1), 0.2)
        self.assertAlmostEqual(h1.setup_delay_s(1, 0.1), 0.0)
        self.assertAlmostEqual(h3.setup_delay_s(0, 0.1), 0.1)
        h3.connected = False
        self.assertAlmostEqual(h3.setup_delay_s(1, 0.1), 0.0)  # 0-RTT resumption

    def test_handover_breaks_tcp_not_quic(self):
        net = NETWORKS["lte_to_wifi"].build(0)
        video = synthetic_vod(seed=0)
        h1 = run_vod_session(Fixed(0), video, net, protocol=PROTOCOLS["http/1.1"]())
        h3 = run_vod_session(Fixed(0), video, net, protocol=PROTOCOLS["http/3"]())
        self.assertGreaterEqual(h1.handover_breaks, 1)
        self.assertEqual(h3.handover_breaks, 0)

    def test_cdn_draws_are_shared_across_algorithms(self):
        a, b = ParametricCdn(name="t", hit_prob=0.5), ParametricCdn(name="t", hit_prob=0.5)
        a.reset(3); b.reset(3)
        ra = [a.respond(i, 2, 0.0).hit for i in range(50)]
        rb = [b.respond(i, 2, 99.0).hit for i in reversed(range(50))]
        self.assertEqual(ra, list(reversed(rb)))
        self.assertTrue(0 < sum(ra) < 50)

    def test_cached_after_first_fetch(self):
        c = ParametricCdn(name="t", hit_prob=0.0)
        self.assertFalse(c.respond(1, 1, 0.0).hit)
        self.assertTrue(c.respond(1, 1, 5.0).hit)


class PlayerLogicTests(unittest.TestCase):
    def test_hlsjs_up_switch_needs_margin(self):
        hist = [record(2_000_000, idx=i) for i in range(5)]
        # 2 Mbps: down/same factor 0.95 -> 1.9 Mbps allows 1850; up factor 0.7 -> 1.4 Mbps allows 1200.
        self.assertEqual(HlsJs().decide(obs(buffer_s=20, history=hist, last_quality=3)).quality, 3)
        self.assertEqual(HlsJs().decide(obs(buffer_s=20, history=hist, last_quality=1)).quality, 2)

    def test_shaka_switch_interval(self):
        s = Shaka(progress_samples=False)
        hist = [record(5_000_000, size=500_000, idx=i) for i in range(3)]
        first = s.decide(dataclasses.replace(obs(history=hist), now_s=0.0)).quality
        self.assertEqual(first, 5)  # first good estimate: immediate choice
        slow = [record(500_000, size=500_000, idx=i) for i in range(8)]
        self.assertEqual(s.decide(dataclasses.replace(obs(history=slow), now_s=4.0)).quality, 5)  # within 8 s
        self.assertEqual(s.decide(dataclasses.replace(obs(history=slow), now_s=9.0)).quality, 0)

    def test_exoplayer_buffer_gates(self):
        e = ExoPlayer()
        hist = [record(5_000_000, size=1_000_000, idx=i) for i in range(5)]  # 0.7 x 5 = 3.5 Mbps -> 2850
        self.assertEqual(e.decide(obs(buffer_s=5, history=hist, last_quality=1)).quality, 1)  # < 10 s: no increase
        self.assertEqual(e.decide(obs(buffer_s=12, history=hist, last_quality=1)).quality, 4)
        slow = [record(500_000, size=1_000_000, idx=i) for i in range(5)]
        self.assertEqual(e.decide(obs(buffer_s=30, history=slow, last_quality=4)).quality, 4)  # >= 25 s: keep
        self.assertEqual(e.decide(obs(buffer_s=10, history=slow, last_quality=4)).quality, 0)


class Cancel(ABRAlgorithm):
    """Asks for the top quality, cancels to 0 after 0.5 s of the first segment."""
    name, version = "cancel", "1"
    progress_interval_s = 0.1

    def __init__(self):
        self.decisions = 0

    def decide(self, observation):
        self.decisions += 1
        return Decision(5)

    def on_progress(self, progress):
        if progress.segment_index == 0 and progress.quality == 5 and progress.elapsed_s >= 0.5:
            return 0
        return None


class AbandonmentTests(unittest.TestCase):
    def setUp(self):
        self.video = synthetic_vod(num_segments=10, vbr_sigma=0.0)

    def test_hook_cancels_and_refetches(self):
        algo = Cancel()
        log = run_vod_session(algo, self.video, NetworkModel(traces.constant(2.0)))
        self.assertEqual(log.abandonments, 1)
        first = [s for s in log.segments if s.index == 0]
        self.assertEqual([(s.quality, s.aborted, s.abandoned) for s in first], [(5, True, True), (0, False, False)])
        self.assertLess(first[0].size_bytes, self.video.segment_sizes[0][5])  # only part arrived
        self.assertEqual(algo.decisions, 10)  # the re-request is not a new decision
        self.assertEqual(sum(1 for s in log.segments if not s.aborted), 10)

    def test_no_hook_no_progress_calls(self):
        log = run_vod_session(Fixed(5), self.video, NetworkModel(traces.constant(2.0)))
        self.assertEqual(log.abandonments, 0)
        self.assertFalse(any(s.abandoned for s in log.segments))

    def test_players_abandon_on_sudden_drop(self):
        # 12 Mbps for 8 s, then 1 Mbps: a high-quality request in flight at the drop, little buffer.
        # (hls.js never abandons to the lowest level, so the drop leaves a level above it that fits.)
        # The timing is set up on simulator 0.2.0's transport (no slow start).
        self.enterContext(transport.use_model("legacy"))
        trace = BandwidthTrace("drop", (0.0, 8.0), (12e6, 1e6), 400.0)
        video = synthetic_vod(num_segments=40, vbr_sigma=0.0)
        for new, old in ((HlsJs(), HlsJs(abandonment=False)), (Shaka(), Shaka(progress_samples=False)),
                         (DashDynamic(), DashDynamic(abandon_requests_rule=False))):
            with self.subTest(new.label):
                a = run_vod_session(new, video, NetworkModel(trace))
                b = run_vod_session(old, video, NetworkModel(trace))
                self.assertGreater(a.abandonments, 0)
                self.assertEqual(b.abandonments, 0)
                self.assertLessEqual(compute_metrics(a).rebuffer_time_s, compute_metrics(b).rebuffer_time_s)

    def test_versions(self):
        self.assertEqual((HlsJs().label, HlsJs(abandonment=False).label), ("hlsjs@2", "hlsjs@1"))
        self.assertEqual((Shaka().label, Shaka(progress_samples=False).label), ("shaka@2", "shaka@1"))


class FuguTests(unittest.TestCase):
    def brute(self, probs, ban, util, cur, b0, chunk, bmax, rc):
        from abrbench.sota.fugu import UNIT
        H, Q, S = probs.shape

        def W(i, b, prev):
            if i == H:
                return 0.0, None
            best, arg = -math.inf, None
            for q in range(Q):
                if ban[i][q]:
                    continue
                v = 0.0 if prev is None else -abs(prev - util[i][q])
                for st in range(S):
                    if probs[i][q][st] == 0:
                        continue
                    stall = max(st - b, 0) * UNIT
                    nb = min(max(b - st, 0) + chunk, bmax)
                    v += probs[i][q][st] * (util[i][q] - rc * stall + W(i + 1, nb, util[i][q])[0])
                if v > best:
                    best, arg = v, q
            return best, arg
        return W(0, b0, cur)[1]

    def test_planner_matches_exhaustive_search(self):
        import numpy as np
        from abrbench.sota.fugu import discretize, plan
        rng = np.random.default_rng(1)
        for trial in range(40):
            H, Q, S = 3, 4, 21
            raw = rng.dirichlet(np.full(S, 0.3), size=(H, Q))
            raw[raw < 1e-3] = 0
            probs = raw / raw.sum(-1, keepdims=True)
            ban = rng.random((H, Q)) < 0.2
            ban[:, 0] = False
            util = np.sort(rng.random((H, Q)) * 4, axis=1)
            cur = None if trial % 3 == 0 else float(rng.random() * 4)
            buf = float(rng.random() * 12)
            got = plan(probs, ban, util, cur, buf, 2.0, 15.0, rebuffer_coeff=4.0)
            want = self.brute(probs, ban, util, cur, discretize(buf), discretize(2.0), discretize(15.0), 4.0)
            self.assertEqual(got, want, trial)

    def test_ban_and_all_ban(self):
        import numpy as np
        from abrbench.sota.fugu import N_BINS, sending_time_probs
        raw = np.zeros((3, N_BINS))
        raw[0, 2] = 1.0                    # fast: allowed
        raw[1, -1] = 0.7; raw[1, 3] = 0.3  # likely >= 10 s: banned
        raw[2, 4] = 0.6; raw[2, -1] = 0.4
        probs, ban = sending_time_probs(raw, [1, 2, 3])
        self.assertEqual(ban.tolist(), [False, True, False])
        np.testing.assert_allclose(probs.sum(1), 1.0)
        slow = np.zeros((3, N_BINS)); slow[:, -1] = 1.0
        probs, ban = sending_time_probs(slow, [300, 100, 200])
        self.assertEqual(ban.tolist(), [True, False, True])  # all banned: the smallest chunk is kept

    def test_inputs_and_tcp_trailer(self):
        from abrbench.packet.client import _json_or_none
        from abrbench.sota.fugu import DIM_IN, tcp_features, ttp_inputs
        info = {"delivery_rate": 1_500_000, "cwnd": 10, "in_flight": 4, "min_rtt_us": 20000, "rtt_us": 30000}
        self.assertEqual(tcp_features(info), [1000.0, 10.0, 4.0, 0.02, 0.03])
        x = ttp_inputs([(tcp_features(info), 100.0, 0.5)], tcp_features(info), [1500, 3000])
        self.assertEqual(x.shape, (2, DIM_IN))
        self.assertEqual(x[:, -1].tolist(), [1.0, 2.0])
        import json
        self.assertEqual(_json_or_none(json.dumps(info).ljust(96)), info)
        self.assertIsNone(_json_or_none("\0" * 10))

    def test_insitu_rows(self):
        from abrbench.sota.fugu import DIM_IN, HORIZON
        from abrbench.sota.fugu_insitu import build_rows, chunks_of
        info = {"delivery_rate": 1_500_000, "cwnd": 10, "in_flight": 4, "min_rtt_us": 20000, "rtt_us": 30000}
        session = {"segments": [[0, i * 4.0, 0.05, 0.5 + 0.1 * i, 150_000 + i, 4.0, 0.0] for i in range(10)],
                   "tcp": [[info, info] for _ in range(10)]}
        self.assertEqual(len(chunks_of(session)), 10)
        self.assertIsNone(chunks_of({"segments": session["segments"], "tcp": session["tcp"][:9]}))
        rows, used = build_rows([session])
        self.assertEqual(used, 1)
        self.assertEqual([len(y) for _, y in rows], [10 - k for k in range(HORIZON)])
        self.assertEqual(rows[0][0].shape[1], DIM_IN)
        self.assertAlmostEqual(rows[0][1][3], 0.05 + 0.5 + 0.3)  # transmission time = TTFB + transfer


class MatrixTests(unittest.TestCase):
    def test_every_scenario_builds(self):
        for name, sc in NETWORKS.items():
            if name == "real_4g":
                continue
            self.assertGreater(sc.build(0).trace.duration_s, 0)
        for (mode, name), b in BEHAVIOURS.items():
            content, events, overrides = b.build(0)
            self.assertEqual(content.mode, mode)

    def test_matrix_shape(self):
        cases = matrix_cases()
        parts = {c.part for c in cases}
        self.assertEqual(parts, {"core", "cdn", "protocol"})
        self.assertEqual(len({(c.mode, c.behaviour) for c in cases if c.part == "core"}), 12)


class DiagnoseTests(unittest.TestCase):
    def test_outage_found_and_buffer_zero_during_stall(self):
        from abrbench.diagnose import buffer_points, outages
        net = NETWORKS["outage_long"].build(0)
        gaps = outages(net)
        self.assertTrue(gaps)
        log = run_vod_session(Fixed(5), synthetic_vod(seed=0), net)
        self.assertTrue(log.stalls)
        xs, ys = buffer_points(log)
        self.assertEqual(xs, sorted(xs))
        st, d = max(log.stalls, key=lambda s: s[1])
        inside = [y for x, y in zip(xs, ys) if st <= x <= st + d]
        self.assertEqual(inside[0], 0.0)
        self.assertTrue(all(y == 0.0 for x, y in zip(xs, ys) if st < x < st + d))


class LearnedTests(unittest.TestCase):
    def test_splits_are_disjoint(self):
        from abrbench.splits import (IN_DISTRIBUTION, OUT_OF_DISTRIBUTION, ood_networks, real_log_split,
                                     seed_for, train_networks)
        self.assertFalse(set(IN_DISTRIBUTION) & set(OUT_OF_DISTRIBUTION))
        self.assertFalse(set(train_networks()) & set(ood_networks()))
        split = real_log_split(40)
        self.assertEqual(len(split["train"] | split["val"] | split["test"]), 40)
        self.assertFalse(split["train"] & split["test"])
        for s in range(3):  # the matrix's seeds use test logs only
            self.assertIn((s * 7 + 3) % 40, split["test"])
        for k in range(20):
            self.assertIn((seed_for("real_4g", "train", k) * 7 + 3) % 40, split["train"])
            self.assertGreaterEqual(seed_for("markov", "train", k), 1000)

    def test_planner_with_certain_times(self):
        import numpy as np
        from abrbench.learned.fugu import N_BINS, plan, time_bin
        mbps = np.array([0.3, 0.75, 1.2, 1.85, 2.85, 4.3])
        def certain(bw):
            p = np.zeros((5, 6, N_BINS))
            for a in range(6):
                p[:, a, time_bin(mbps[a] * 4 / bw)] = 1
            return p
        self.assertEqual(plan(certain(20), mbps, 20, 5, 4, 4.3, 1), 5)
        self.assertEqual(plan(certain(0.5), mbps, 1, 0, 4, 4.3, 1), 0)

    def test_learned_algorithms_run(self):
        from abrbench.learned.fugu import FuguLite
        from abrbench.learned.pensieve import Pensieve
        net = NetworkModel(traces.constant(3.0))
        for algo in (FuguLite(), Pensieve()):
            log = run_vod_session(algo, synthetic_vod(seed=0), net)
            self.assertEqual(len(log.segments), 48)
            self.assertTrue(all(0 <= s.quality < 6 for s in log.segments))

    def test_rewards_match_qoe_without_waiting(self):
        from abrbench.learned.pensieve import segment_rewards
        log = run_vod_session(Fixed(3), synthetic_vod(seed=0), NetworkModel(traces.constant(8.0)))
        r = segment_rewards(log)
        self.assertEqual(len(r), len(log.segments))
        self.assertAlmostEqual(sum(r[1:]), 47 * 1.85, places=6)  # no stalls, no switches


class LearnedVariantTests(unittest.TestCase):
    def _random_mlp(self, path, sizes, rng):
        params = {}
        for i in range(len(sizes) - 1):
            params[f"W{i}"] = rng.normal(0, 0.1, (sizes[i], sizes[i + 1])).astype("float32")
            params[f"b{i}"] = rng.normal(0, 0.1, sizes[i + 1]).astype("float32")
        import numpy as np
        np.savez(path, **params)

    def test_conv_policy_matches_a_direct_convolution(self):
        import numpy as np
        from abrbench.learned.nn import ConvPolicy, load_policy
        from abrbench.learned.pensieve import CONV_SLICES, N_Q, STATE_DIM
        rng = np.random.default_rng(0)
        f, h = 4, 8
        params = {"arch": np.array("conv"), "slices": np.array(CONV_SLICES)}
        flat = 0
        for j, (a, b) in enumerate(CONV_SLICES):
            params[f"cW{j}"] = rng.normal(size=(4, f))
            params[f"cb{j}"] = rng.normal(size=f)
            flat += f * (b - a - 3)
        n_scalar = STATE_DIM - sum(b - a for a, b in CONV_SLICES)
        params.update(sW=rng.normal(size=(n_scalar, f)), sb=rng.normal(size=f),
                      W0=rng.normal(size=(flat + f, h)), b0=rng.normal(size=h),
                      W1=rng.normal(size=(h, N_Q)), b1=rng.normal(size=N_Q))
        x = rng.normal(size=(3, STATE_DIM))
        out = ConvPolicy(params)(x)
        self.assertEqual(out.shape, (3, N_Q))
        # direct computation for the first sample, torch's (filters, positions) flatten order
        parts = []
        for j, (a, b) in enumerate(CONV_SLICES):
            seg = x[0, a:b]
            conv = np.array([[max(0.0, seg[i:i + 4] @ params[f"cW{j}"][:, k] + params[f"cb{j}"][k])
                              for i in range(len(seg) - 3)] for k in range(f)])
            parts.append(conv.ravel())
        idx = [i for i in range(STATE_DIM) if not any(a <= i < b for a, b in CONV_SLICES)]
        parts.append(np.maximum(x[0, idx] @ params["sW"] + params["sb"], 0))
        hid = np.maximum(np.concatenate(parts) @ params["W0"] + params["b0"], 0)
        np.testing.assert_allclose(out[0], hid @ params["W1"] + params["b1"], rtol=1e-9)
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            np.savez(Path(d) / "c.npz", **params)
            self.assertIsInstance(load_policy(Path(d) / "c.npz"), ConvPolicy)

    def test_replayed_sessions_use_the_models_that_ran(self):
        # The testbed sessions and the Pensieve/Sabre benchmark rows were played
        # by the models trained on simulator 0.1.0; re-simulating them must not
        # pick up retrained published models.
        from abrbench.packet.client import packet_algorithms
        from abrbench.sota.pensieve_bench import ours
        from abrbench.sota.sabre_bench import _ours
        kept = {"fugu_lite", "pensieve"}
        paths = [a.primary.model_path for a in packet_algorithms() if a.label.split("@")[0] in kept]
        paths += [str(f().model_path) for k, f in ours().items() if k in kept]
        paths += [str(f().model_path) for k, f in _ours().items() if k in kept]
        self.assertEqual(len(paths), 6)
        for p in paths:
            self.assertIn("sim010", str(p))
            self.assertTrue(Path(p).exists())
        fugu = [a for a in packet_algorithms() if a.label.split("@")[0] == "fugu_lite"]
        self.assertEqual(fugu[0].label, "fugu_lite@1")
        self.assertEqual(ours()["fugu_lite"]().label, "fugu_lite@1")

    def test_fugu_floor_moves_mass_up_to_half_the_naive_time(self):
        import numpy as np

        from abrbench.learned.fugu import CENTRES, N_BINS, FuguLite, floor_distribution, time_bin
        p = np.full((2, N_BINS), 1.0 / N_BINS)
        out = floor_distribution(p, np.array([60.0, 0.01]), 0.5)
        np.testing.assert_allclose(out.sum(axis=1), 1.0)
        # row 0: nothing may stay below 30 s; the moved mass sits in 30 s's bin
        self.assertEqual(out[0, CENTRES < 30.0].sum(), 0.0)
        self.assertGreater(out[0, time_bin(30.0)], 0.5)
        # row 1: the floor (5 ms) is below every centre, so nothing moves
        np.testing.assert_allclose(out[1], p[1])
        self.assertEqual(FuguLite().label, "fugu_lite@4")
        self.assertEqual(FuguLite(min_fraction=0.5).label, "fugu_lite@3")
        self.assertEqual(FuguLite(min_fraction=0.5, chunk_aware_floor=False).label, "fugu_lite@2")
        self.assertEqual(FuguLite(min_fraction=None).label, "fugu_lite@1")

    def test_fugu_chunk_aware_floor_leaves_out_idle_gaps(self):
        from abrbench.learned.fugu import _busy_throughput_bps
        from abrbench.types import RequestRecord
        whole = RequestRecord(0, 2, 1_000_000, 0.0, 0.1, 1.9)
        self.assertEqual(_busy_throughput_bps(whole), whole.total_throughput_bps)
        chunked = RequestRecord(0, 2, 1_000_000, 0.0, 0.1, 1.9, active_transfer_time_s=0.4)
        self.assertAlmostEqual(_busy_throughput_bps(chunked), 8e6 / 0.5)
        self.assertLess(chunked.total_throughput_bps, _busy_throughput_bps(chunked))

    def test_hedged_and_per_step_fugu_run(self):
        import tempfile
        import numpy as np
        from abrbench.learned.fugu import FuguLite, HORIZON, N_BINS
        from abrbench.sim.network import NetworkModel
        from abrbench.sim.player import run_vod_session
        from abrbench.sim.video import synthetic_vod
        from abrbench.traces import markov
        net = NetworkModel(markov(seed=0))
        hedged = FuguLite(hedge=True)
        log = run_vod_session(hedged, synthetic_vod(seed=0), net)
        self.assertEqual(len(log.segments), 48)
        self.assertGreaterEqual(hedged.hedged_decisions, 0)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "ps.npz"
            self._random_mlp(path, [39 + HORIZON, 16, N_BINS], np.random.default_rng(1))
            log = run_vod_session(FuguLite(path, per_step=True), synthetic_vod(seed=0), net)
            self.assertEqual(len(log.segments), 48)

class LossCapTests(unittest.TestCase):
    def test_loss_burst_slows_only_its_own_interval(self):
        """A download that starts inside a short loss burst is capped only
        while the burst lasts (packet-level validation found the opposite)."""
        from abrbench.sim.network import BandwidthTrace, NetworkModel
        from abrbench.sim.transport import LEGACY, TransferCaps
        trace = BandwidthTrace("flat", (0.0,), (4e6,), 600.0)
        net = NetworkModel(trace, rtt_s=0.08, loss_pieces=((0.0, 0.15), (2.0, 0.001)))
        cap = TransferCaps(LEGACY["tcp-cubic"], net, 0.0, 0.08, False)
        end = net.transfer_end(0.0, 2_000_000, cap)  # 16 Mbit
        frozen = net.transfer_end(0.0, 2_000_000, cap(0.0)[0])
        self.assertLess(end, 10.0)   # ~2 s at the burst rate, then ~4 s at 4 Mbps
        self.assertGreater(frozen, 30.0)  # the old behaviour: burst rate for the whole download (~35 s)
        self.assertAlmostEqual(net.bytes_between(0.0, end, cap), 2_000_000, delta=1.0)

class TransportCalibrationTests(unittest.TestCase):
    """The calibrated transport model (simulator 0.3.0, abrbench/sim/transport.py)."""

    def flat(self, mbps=4.0, rtt=0.08, **kw):
        return NetworkModel(BandwidthTrace("flat", (0.0,), (mbps * 1e6,), 600.0), rtt_s=rtt, **kw)

    def test_calibrated_set_matches_the_fit(self):
        import json
        from abrbench.sim.transport import CALIBRATED
        fitted = json.loads((Path(__file__).resolve().parents[1] / "results/calibration.json").read_text())["fits"]
        for tp, params in fitted.items():
            self.assertEqual(dataclasses.asdict(CALIBRATED[tp]), params, tp)
        self.assertEqual(transport.active(), "calibrated")

    def test_slow_start_on_a_new_connection(self):
        from abrbench.sim.transport import CALIBRATED, TransferCaps
        net, fit = self.flat(rtt=0.6), CALIBRATED["tcp-cubic"]
        size = 108 * 1448  # 10 + 20 + 40 packets in three round trips, then 38 more
        fresh = net.transfer_end(0.0, size, TransferCaps(fit, net, 0.0, 0.6, True))
        warm = net.transfer_end(0.0, size, TransferCaps(fit, net, 0.0, 0.6, False))
        self.assertAlmostEqual(fresh, 3 * 0.6 + 38 / 80 * 0.6, places=6)
        # A warm connection on this path is held by Cubic's window ceiling, not by the link.
        self.assertAlmostEqual(warm, size * 8 / (fit.ceiling_pkts * fit.mss * 8 / 0.6), places=6)

    def test_outage_waits_for_the_next_timeout(self):
        from abrbench.sim.transport import CALIBRATED, LEGACY, TransferCaps
        trace = BandwidthTrace("gap", (0.0, 2.0, 4.0), (4e6, 0.0, 4e6), 600.0)
        net = NetworkModel(trace, rtt_s=0.08)
        fit = CALIBRATED["tcp-cubic"]
        cap = TransferCaps(fit, net, 0.0, 0.08, False)
        end = net.transfer_end(0.0, 2_000_000, cap)
        old = net.transfer_end(0.0, 2_000_000, TransferCaps(LEGACY["tcp-cubic"], net, 0.0, 0.08, False))
        rto0 = 0.08 + fit.rto_extra_s
        fire = next(2.0 + rto0 * (2 ** (k + 1) - 1) for k in range(10) if 2.0 + rto0 * (2 ** (k + 1) - 1) >= 4.0)
        self.assertEqual(cap.dead, [(4.0, fire)])
        self.assertGreater(end - old, fire - 4.0)
        self.assertAlmostEqual(net.bytes_between(0.0, end, cap), 2_000_000, delta=1.0)
        self.assertEqual(net.bytes_between(4.0, fire, cap), 0.0)

    def test_handover_outage_is_left_to_the_player(self):
        from abrbench.sim.transport import CALIBRATED, TransferCaps
        trace = BandwidthTrace("ho", (0.0, 2.0, 3.0), (4e6, 0.0, 4e6), 600.0)
        net = NetworkModel(trace, rtt_s=0.08, handovers=((2.0, 1.0),))
        cap = TransferCaps(CALIBRATED["tcp-cubic"], net, 0.0, 0.08, False)
        net.transfer_end(0.0, 2_000_000, cap)
        self.assertEqual(cap.dead, [])

    def test_competing_share_flips_with_queue_depth(self):
        from abrbench.sim.transport import CALIBRATED, TransferCaps
        times = {}
        for deep in (False, True):
            net = self.flat(competing_pieces=((0.0, 1.0),), competing_deep=deep)
            for tp in ("tcp-cubic", "tcp-bbr"):
                caps = TransferCaps(CALIBRATED[tp], net, 0.0, 0.08, False)
                times[(deep, tp)] = net.transfer_end(0.0, 1_000_000, caps)
        self.assertLess(times[(False, "tcp-bbr")], times[(False, "tcp-cubic")])  # shallow queue: BBR takes more
        self.assertGreater(times[(True, "tcp-bbr")], times[(True, "tcp-cubic")])  # deep queue: Cubic takes more

    def test_legacy_competing_is_an_even_split(self):
        from abrbench.scenarios import NETWORKS
        net = NETWORKS["competing_flow"].build(0)
        t = next(a for a, v in net.competing_pieces if v > 0) + 0.1
        self.assertAlmostEqual(net.fair_share_at(t), net.bandwidth_at(t) / 2)


class SiteTests(unittest.TestCase):
    def test_table_keeps_escaped_pipe_and_drops_empty_header(self):
        from abrbench.site import Renderer
        r = Renderer("README.md", Path("."), set())
        html = r.table(["| | |", "|---|---|", r"| QoE | sum of \|Δbitrate\| |"])
        self.assertNotIn("<thead>", html)
        self.assertIn("sum of |Δbitrate|", html)
        self.assertEqual(html.count("<td>"), 2)

    def test_site_builds_without_broken_links(self):
        import tempfile
        from abrbench.site import build, check_links
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "site"
            pages = build(out)
            self.assertEqual(len(pages), 4)
            self.assertEqual(check_links(out), [])
            self.assertTrue((out / ".nojekyll").exists())


class ReproductionTests(unittest.TestCase):
    def test_bola_sabre_params(self):
        # Sabre: Vp = (buffer size - segment) / (u_top - 1 + gp); at an empty
        # buffer the top quality maximises (Vp (u - 1 + gp) - 0) / b only if its
        # utility per bit is highest, which never holds for log utilities, and at
        # a buffer of Vp * gp the score of the lowest quality is 0.
        algo = BOLA(sabre_params=(25.0, 5.0))
        utilities, _, _ = bola_parameters(LADDER, 18.0)
        vp = (25.0 - 4.0) / (utilities[-1] - 1 + 5.0)
        for buf in (0.0, 5.0, 10.0, 15.0, 20.0):
            scores = [(vp * (u - 1 + 5.0) - buf) / b for u, b in zip(utilities, LADDER)]
            expect = max(range(len(LADDER)), key=lambda q: (scores[q], q))
            self.assertEqual(algo.buffer_quality(obs(buffer_s=buf)), expect)
        self.assertEqual(algo.buffer_quality(obs(buffer_s=24.0)), len(LADDER) - 1)

    def test_bitrate_dependent_buffer_cap(self):
        from abrbench.sim.player import PlayerConfig
        trace = BandwidthTrace("fast", (0.0,), (50e6,), 1000.0)
        highs = []
        for cap in (12.0, 40.0):
            cfg = PlayerConfig(max_buffer_fn=lambda bps, cap=cap: cap)
            log = run_vod_session(Fixed(0), synthetic_vod(seed=0), NetworkModel(trace), config=cfg, seed=0)
            highs.append(max(seg.buffer_before_s for seg in log.segments))
        self.assertLessEqual(highs[0], 12.0 + 1e-6)
        self.assertGreater(highs[1], 30.0)

    def test_pensieve_env_constant_link(self):
        from abrbench.sota.pensieve_bench import PAYLOAD, RTT_MS, PensieveEnv
        sizes = [[100_000] * 48 for _ in range(6)]
        env = PensieveEnv([float(i) for i in range(400)], [1.0] * 400, sizes)
        delay, sleep, buffer_s, rebuf, size = env.get_chunk(0)
        self.assertAlmostEqual(delay, 100_000 * 8 / (1e6 * PAYLOAD) * 1000 + RTT_MS, places=6)
        self.assertAlmostEqual(rebuf, delay / 1000, places=9)
        self.assertAlmostEqual(buffer_s, 4.0, places=9)

    @unittest.skipUnless((Path(__file__).resolve().parents[1] / "data/sota/pensieve-ppo/src/test").exists(),
                         "Pensieve-PPO not fetched into data/sota")
    def test_pensieve_env_replays_published_logs(self):
        from abrbench.sota import pensieve_bench as pb
        repo = Path(__file__).resolve().parents[1] / "data/sota/pensieve-ppo"
        sizes = pb.load_sizes(repo)
        for name, t, bw in pb.load_traces(repo / "src/test")[:5]:
            log = pb.read_log(repo / "src/baselines" / f"log_sim_bb_{name}")
            qs = [pb.BITRATES_KBPS.index(int(r[1])) for r in log]

            class Replay(ABRAlgorithm):
                name = "replay"

                def __init__(self):
                    self.i = 0

                def decide(self, o):
                    self.i += 1
                    return Decision(qs[self.i])

            rows = pb.run_trace(Replay(), t, bw, sizes)
            for got, ref in zip(rows, log):
                self.assertAlmostEqual(got[5], ref[5], delta=1e-3)
                self.assertAlmostEqual(got[6], ref[6], delta=1e-6)

class BbrSuiteTests(unittest.TestCase):
    def test_bbr_suite_pairs_cubic_and_bbr(self):
        from abrbench.packet.run import BBR_ALGOS, SAMPLE, jobs
        from abrbench.scenarios import protocol_for
        j = jobs([0], "bbr")
        self.assertEqual(len(j), 2 * len(SAMPLE["http/1.1"]) * len(BBR_ALGOS))
        self.assertTrue({"bba-pensieve", "bba0", "bola"} <= {x["algorithm"] for x in j})
        ccs = {x["protocol"]: protocol_for(x["protocol"]).congestion_control for x in j}
        self.assertEqual(ccs, {"http/1.1": "cubic", "http/1.1-bbr": "bbr"})
        key = lambda x: (x["network"], x["algorithm"], x["seed"])
        self.assertEqual({key(x) for x in j if x["protocol"] == "http/1.1"},
                         {key(x) for x in j if x["protocol"] == "http/1.1-bbr"})

    def test_bbr_report_pairs_by_case(self):
        from abrbench.packet.bbr import _pairs
        rows = [{"network": "n", "algorithm": "a", "seed": 0, "protocol": p, "qoe": q}
                for p, q in (("http/1.1", 1.0), ("http/1.1-bbr", 2.0))]
        rows.append({"network": "m", "algorithm": "a", "seed": 0, "protocol": "http/1.1", "qoe": 0.0})
        pairs = _pairs(rows)
        self.assertEqual(len(pairs), 1)
        self.assertEqual((pairs[0][0]["qoe"], pairs[0][1]["qoe"]), (1.0, 2.0))


class NewAlgorithmTests(unittest.TestCase):
    """PIA, dash.js L2A and LoL+, and LL-HLS partial segments."""

    def _session(self, algo, mode, protocol="http/1.1", net="markov"):
        from abrbench.scenarios import BEHAVIOURS, NETWORKS, protocol_for
        from abrbench.sim.player import default_config, run_session
        content, events, ov = BEHAVIOURS[(mode, "continuous")].build(0)
        cfg = default_config(mode, content.videos[0].segment_duration_s, **ov)
        return run_session(algo, content, NETWORKS[net].build(0), protocol=protocol_for(protocol), config=cfg,
                           events=events, seed=0)

    def test_new_algorithms_run_every_mode_without_fallbacks(self):
        from abrbench.algorithms import BBA, L2A, PIA, GuardedAlgorithm, LoLP
        from abrbench.types import PlaybackMode
        for cls in (PIA, L2A, LoLP):
            for mode in PlaybackMode:
                g = GuardedAlgorithm(cls(), BBA(), budget_s=1.0)
                log = self._session(g, mode)
                self.assertGreater(len(log.segments), 5)
                self.assertEqual(g.stats.fallbacks, 0, (cls.__name__, mode))

    def test_lolp_is_deterministic_and_sets_the_rate(self):
        from abrbench.algorithms import LoLP
        from abrbench.types import PlaybackMode
        a = [s.quality for s in self._session(LoLP(), PlaybackMode.LL_LIVE).segments]
        b = [s.quality for s in self._session(LoLP(), PlaybackMode.LL_LIVE).segments]
        self.assertEqual(a, b)
        self.assertTrue(LoLP.controls_rate)

    def test_l2a_projection_is_a_distribution(self):
        from abrbench.algorithms.lowlatency import euclidean_projection
        for v in ([0.5, 0.9, -0.2], [3.0, 0.0, 0.0, 0.0], [0.1, 0.1, 0.1]):
            w = euclidean_projection(v)
            self.assertAlmostEqual(sum(w), 1.0)
            self.assertTrue(all(x >= 0 for x in w))

    def test_pia_anti_windup_takes_the_top_rate(self):
        from abrbench.algorithms import PIA
        from abrbench.types import Observation, PlaybackMode, RequestRecord
        rec = RequestRecord(0, 0, 500_000, 0.0, 0.05, 0.95)
        obs = Observation(now_s=1.0, mode=PlaybackMode.VOD, buffer_s=59.0, last_quality=0, segment_index=1,
                          segments_remaining=10, segment_duration_s=4.0, bitrates_bps=(300_000, 1_000_000, 3_000_000),
                          upcoming_sizes=(), history=(rec,))
        a = PIA(beta=0.0)  # u = Kp(0 - 59) + 1 < 0: saturated
        self.assertEqual(a.decide(obs).quality, 2)
        self.assertEqual(a.integral, 0.0)

    def test_parts_cost_a_round_trip_over_http11_not_http2(self):
        from abrbench.algorithms import ThroughputRule
        from abrbench.scenarios import protocols_for_mode
        from abrbench.types import PlaybackMode
        ll = PlaybackMode.LL_LIVE
        self.assertIn("ll-hls-parts-http/2", protocols_for_mode(ll))
        self.assertNotIn("ll-hls-parts-http/2", protocols_for_mode(PlaybackMode.VOD))
        from abrbench.algorithms.base import ABRAlgorithm
        from abrbench.types import Decision

        class Lowest(ABRAlgorithm):
            name = "lowest"

            def decide(self, obs):
                return Decision(0)

        took = {}
        for proto in ("http/1.1", "ll-hls-parts-http/1.1", "ll-hls-parts-http/2"):
            segs = self._session(Lowest(), ll, proto, "rtt_200ms").segments[:3]  # behind the edge at startup
            took[proto] = sum(x.ttfb_s + x.transfer_time_s for x in segs)
        self.assertGreater(took["ll-hls-parts-http/1.1"], took["ll-hls-parts-http/2"])
        self.assertGreaterEqual(took["ll-hls-parts-http/2"], took["http/1.1"] - 1e-6)


class Sim031Tests(unittest.TestCase):
    """Simulator 0.3.1: loss on long paths, retried downloads after a handover, and the testbed's
    low-latency live mode."""

    def test_loss_cap_scales_with_rtt_exponent(self):
        from abrbench.sim.transport import CALIBRATED, LEGACY, LOSS_RTT_REF_S
        cubic = CALIBRATED["tcp-cubic"]
        mathis = dataclasses.replace(cubic, loss_rtt_exp=1.0)
        # Same as before at the reference RTT; less pessimistic on a 600 ms path.
        self.assertAlmostEqual(cubic.loss_cap_bps(LOSS_RTT_REF_S, 0.01), mathis.loss_cap_bps(LOSS_RTT_REF_S, 0.01))
        ratio = cubic.loss_cap_bps(0.6, 0.01) / mathis.loss_cap_bps(0.6, 0.01)
        self.assertAlmostEqual(ratio, (0.6 / LOSS_RTT_REF_S) ** (1 - cubic.loss_rtt_exp), places=9)
        self.assertGreater(ratio, 2.0)
        # The legacy set is untouched (Mathis, 1 / RTT).
        self.assertEqual(LEGACY["tcp-cubic"].loss_rtt_exp, 1.0)
        self.assertAlmostEqual(LEGACY["tcp-cubic"].loss_cap_bps(0.6, 0.01), 1.22 * 1460 * 8 / 0.6 / 0.1)

    def test_retried_download_is_recorded_as_the_retry(self):
        net = NETWORKS["wifi_to_lte"].build(0)
        h, outage = net.handovers[0]
        log = run_vod_session(Fixed(5), synthetic_vod(seed=0), net, protocol=PROTOCOLS["http/1.1"]())
        hit = [s for s in log.segments if s.request_time_s < h < s.request_time_s + s.ttfb_s + s.transfer_time_s]
        self.assertEqual(len(hit), 1)
        s = hit[0]
        # The player sees the retry: its first byte comes after the outage.
        self.assertGreater(s.request_time_s + s.ttfb_s, h + outage)
        h3 = run_vod_session(Fixed(5), synthetic_vod(seed=0), net, protocol=PROTOCOLS["http/3"]())
        s3 = next(x for x in h3.segments if x.request_time_s < h < x.request_time_s + x.ttfb_s + x.transfer_time_s)
        self.assertLess(s3.request_time_s + s3.ttfb_s, h)  # QUIC migrates: the same response goes on

    def test_testbed_chunk_bounds_match_the_server(self):
        from abrbench.packet.client import _path
        self.assertEqual(_path(1000, 0.0, None, (4, 12.5, 0.5)), "/seg/1000?k=4&a=12.5000&s=0.5000")
        self.assertEqual(_path(1000, 0.25, 2e6), "/seg/1000?d=0.250&r=2000000")

    def test_control_suite_and_session_inputs(self):
        from abrbench.packet.client import session_inputs
        from abrbench.packet.run import CONTROL_VOD_ALGOS, LL_ALGOS, LL_NETWORKS, SAMPLE, jobs
        from abrbench.types import PlaybackMode
        j = jobs([0], "control")
        ll = [x for x in j if x.get("mode") == "ll_live"]
        self.assertEqual(len(ll), 2 * len(LL_NETWORKS) * len(LL_ALGOS))
        self.assertEqual(len(j) - len(ll), 2 * len(SAMPLE["http/1.1"]) * len(CONTROL_VOD_ALGOS))
        content, config, events = session_inputs(ll[0])
        self.assertEqual(content.mode, PlaybackMode.LL_LIVE)
        self.assertEqual(content.chunks_per_segment, 4)
        self.assertTrue(config.catchup)
        self.assertEqual(events, ())
        vod, _, _ = session_inputs({"seed": 0, "network": "markov"})
        self.assertEqual(vod.mode, PlaybackMode.VOD)

    def test_realworld_ll_model_runs(self):
        from abrbench.realworld_ll import bench_trace, simulate
        sizes = {"V300": 306e3, "V600": 607e3, "V1200": 1203e3, "A48": 50e3}
        m = simulate("lolp", bench_trace("oscillation"), sizes, 60.0)
        self.assertGreater(len(m["qualities"]), 5)
        self.assertLess(m["latency_s"], 15.0)

    def test_chunk_delay_switches(self):
        # Off by default; turning them on changes the timing of the same download.
        from abrbench.packet.client import session_inputs
        from abrbench.algorithms import ThroughputRule
        from abrbench.scenarios import NETWORKS
        from abrbench.sim import player
        self.assertEqual(player.CHUNK_DELAY_RTT, 0.0)
        self.assertFalse(player.CHUNK_TIMING_FROM_PRODUCTION)
        job = {"mode": "ll_live", "network": "rtt_200ms", "seed": 0, "protocol": "http/1.1"}

        def first_active():
            content, cfg, events = session_inputs(job)
            log = player.run_session(ThroughputRule(), content, NETWORKS["rtt_200ms"].build(0), config=cfg,
                                     events=events, seed=0)
            s = log.segments[3]
            return s.transfer_time_s, log
        base, _ = first_active()
        try:
            player.CHUNK_DELAY_RTT, player.CHUNK_TIMING_FROM_PRODUCTION = 0.5, True
            delayed, _ = first_active()
        finally:
            player.CHUNK_DELAY_RTT, player.CHUNK_TIMING_FROM_PRODUCTION = 0.0, False
        self.assertNotEqual(base, delayed)

    def test_measurement_switches_inflate_chunk_throughput(self):
        # Off by default. A TLS record hides when a chunk's first bytes arrived, and a
        # tbf burst lets them through at once: both make chunk-timed throughput look higher.
        from abrbench.packet.client import packet_algorithms, session_inputs
        from abrbench.scenarios import NETWORKS
        from abrbench.sim import player
        self.assertEqual(player.TLS_RECORD_BYTES, 0)
        self.assertEqual(player.TBF_BURST_BYTES, 0)
        job = {"mode": "ll_live", "network": "step_drop", "seed": 0, "protocol": "http/1.1"}

        def run(record=0, burst=0):
            content, cfg, events = session_inputs(job)
            saved = (player.TLS_RECORD_BYTES, player.TBF_BURST_BYTES)
            player.TLS_RECORD_BYTES, player.TBF_BURST_BYTES = record, burst
            try:
                algo = next(a for a in packet_algorithms() if a.name == "dashjs-dynamic")
                log = player.run_session(algo, content, NETWORKS["step_drop"].build(0), config=cfg,
                                         events=events, seed=0)
            finally:
                player.TLS_RECORD_BYTES, player.TBF_BURST_BYTES = saved
            return log
        base, tls, burst = run(), run(record=16384), run(burst=20000)
        # The dash.js hybrid times chunks: the inflated samples let it pick higher.
        mean_q = lambda log: sum(s.quality for s in log.segments) / len(log.segments)
        self.assertGreater(mean_q(tls), mean_q(base))
        self.assertGreater(mean_q(burst), mean_q(base))

    def test_live_edge_jump_does_not_loop_with_long_segments(self):
        # 8 s segments with max latency 7 s: a segment-aligned join can't get under
        # the limit, so the jump must happen once, not forever.
        from abrbench.algorithms import ThroughputRule
        from abrbench.sim.network import BandwidthTrace, NetworkModel
        from abrbench.sim.player import Content, default_config, run_session
        from abrbench.sim.video import VideoManifest
        from abrbench.types import PlaybackMode
        ladder = (300_000, 1_200_000)
        video = VideoManifest("long", ladder, 8.0, tuple(tuple(b for b in ladder) for _ in range(60)))
        content = Content(PlaybackMode.LL_LIVE, (video,), chunks_per_segment=8, encoder_delay_s=0.0, name="long")
        trace = BandwidthTrace(name="slow", times_s=(0.0, 20.0), bandwidth_bps=(2e6, 2e5), duration_s=60.0)
        cfg = default_config(PlaybackMode.LL_LIVE, 8.0, target_latency_s=3.5, max_latency_s=7.0, session_s=60.0)
        log = run_session(ThroughputRule(), content, NetworkModel(trace, rtt_s=0.08), config=cfg, seed=0)
        self.assertGreater(log.live_edge_jumps, 0)
        self.assertLess(log.live_edge_jumps, 20)



class EvidenceTests(unittest.TestCase):
    """abrbench.packet.confirmed pairs real runs on identical conditions."""

    def _row(self, algo, qoe, sim, net="markov", proto="http/1.1", cdn="all_hit", seed=0, suite="a"):
        return {"algorithm": algo, "qoe": qoe, "sim": {"qoe": sim}, "network": net, "protocol": proto,
                "cdn": cdn, "seed": seed, "mode": "vod", "suite": suite}

    def test_pairs_across_suites_and_averages_repeats(self):
        from abrbench.packet.confirmed import pairs
        rows = [self._row("robust_mpc", 1.0, 1.0, suite="a"), self._row("robust_mpc", 2.0, 1.0, suite="b"),
                self._row("pia", 1.0, 0.5, suite="c"), self._row("pia", 0.0, 0.5, seed=1)]
        out = pairs(rows)
        self.assertEqual(out[("VOD", "pia")], [(1.0 - 1.5, 0.5 - 1.0)])  # seed 1 has no RobustMPC run

    def test_published_models_and_testbeds_are_kept_apart(self):
        from abrbench.packet.confirmed import name, pairs, variant
        old = self._row("fugu_lite", 0.0, 0.0)
        new = {**self._row("fugu_lite", 1.0, 1.0), "published": True}
        self.assertNotEqual(name(old), name(new))
        ll_old = {**self._row("throughput", 0.0, 0.0), "mode": "ll_live"}
        ll_clean = {**ll_old, "clean": True}
        self.assertNotEqual(variant(ll_old), variant(ll_clean))
        rows = [self._row("robust_mpc", 0.5, 0.5), old, new]
        out = pairs(rows)
        self.assertEqual(out[("VOD", "fugu_lite (published)")], [(0.5, 0.5)])

    def test_conditions_change_one_factor_at_a_time(self):
        from abrbench.packet.confirmed import conditions
        rows = [self._row("bola", 1.0, 1.0), self._row("bola", 0.4, 0.5, cdn="slow_origin"),
                self._row("bola", 1.5, 1.2, proto="http/1.1-bbr"),
                self._row("bola", 0.0, 0.0, cdn="slow_origin", proto="http/3")]
        out = conditions(rows)
        self.assertEqual(out[("CDN", "slow_origin")], [("markov", 0.4 - 1.0, 0.5 - 1.0)])
        self.assertAlmostEqual(out[("Protocol", "http/1.1-bbr")][0][1], 0.5)
        self.assertNotIn(("Protocol", "http/3"), out)  # two factors changed at once

    def test_verdict_needs_the_interval_to_exclude_zero(self):
        from abrbench.packet.confirmed import ci, verdict
        self.assertEqual(verdict(*ci([0.5, 0.6, 0.55, 0.52])), "better")
        self.assertEqual(verdict(*ci([0.5, -0.6, 0.4, -0.3])), "no clear difference")


if __name__ == "__main__":
    unittest.main()
