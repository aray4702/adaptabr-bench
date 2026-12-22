"""Run one of the bench's algorithms inside Sabre (github.com/UMass-LIDS/sabre).

Sabre loads this file with ``-a path/to/sabre_ours.py`` and instantiates the
class of the same name. The algorithm is chosen with the environment variable
ABRBENCH_ALGO (a key of ``abrbench.sota.sabre_bench.OURS``). Sabre keeps its
player state in module globals of the script it runs as __main__; the adapter
reads the buffer level and clock from there, and builds the bench's
Observation from Sabre's manifest and the downloads Sabre reports.

Sabre's units: ms, kbps, bits. The bench's: s, bps, bytes.
"""

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import __main__ as sabre  # noqa: E402  (Sabre's running script)

from abrbench.types import Observation, PlaybackMode, RequestRecord  # noqa: E402


class sabre_ours:  # noqa: N801  (Sabre requires the class name to equal the file name)
    session = None

    def __init__(self, config):
        from abrbench.sota.sabre_bench import OURS
        self.algo = OURS[os.environ["ABRBENCH_ALGO"]]()
        if hasattr(self.algo, "reset"):
            self.algo.reset()
        self.history = []
        self.last_quality = None
        self.request_start_ms = 0.0

    def _observation(self, index):
        m = self.session.manifest
        segs = m.segments
        return Observation(
            now_s=sabre.total_play_time / 1000, mode=PlaybackMode.VOD,
            buffer_s=sabre.get_buffer_level() / 1000, last_quality=self.last_quality,
            segment_index=index, segments_remaining=len(segs) - index,
            segment_duration_s=m.segment_time / 1000,
            bitrates_bps=tuple(int(b * 1000) for b in m.bitrates),
            upcoming_sizes=tuple(tuple(int(b // 8) for b in segs[i]) for i in range(index, len(segs))),
            history=tuple(self.history))

    def get_first_quality(self):
        return 0

    def get_quality_delay(self, segment_index):
        q = int(self.algo.decide(self._observation(segment_index)).quality)
        self.request_start_ms = sabre.total_play_time
        return q, 0

    def report_delay(self, delay):
        pass

    def report_download(self, metrics, is_replacement):
        if is_replacement:
            return
        ttfb = metrics.time_to_first_bit / 1000
        transfer = max(metrics.time / 1000 - ttfb, 1e-3)
        self.history.append(RequestRecord(segment_index=metrics.index, quality=metrics.quality,
                                          size_bytes=int(metrics.downloaded // 8),
                                          request_time_s=self.request_start_ms / 1000,
                                          ttfb_s=ttfb, transfer_time_s=transfer))
        self.last_quality = metrics.quality

    def report_seek(self, where):
        pass

    def check_abandon(self, progress, buffer_level):
        return None
