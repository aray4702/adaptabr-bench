"""Video description: bitrate ladder, segment duration and per-segment sizes."""

from __future__ import annotations

import random
from dataclasses import dataclass

# Pensieve's ladder (kbps), 4 s segments, 48 segments (~3 min).
DEFAULT_LADDER_KBPS = (300, 750, 1200, 1850, 2850, 4300)


@dataclass(frozen=True)
class VideoManifest:
    name: str
    bitrates_bps: tuple[int, ...]  # ascending
    segment_duration_s: float
    segment_sizes: tuple[tuple[int, ...], ...]  # [segment][quality], bytes

    @property
    def num_segments(self) -> int:
        return len(self.segment_sizes)


def synthetic_vod(
    ladder_kbps: tuple[int, ...] = DEFAULT_LADDER_KBPS,
    segment_duration_s: float = 4.0,
    num_segments: int = 48,
    vbr_sigma: float = 0.15,
    seed: int = 0,
) -> VideoManifest:
    """Variable-bitrate sizes: each segment gets one scene-complexity factor
    shared by all qualities, so a "hard" segment is larger at every quality."""
    rng = random.Random(seed)
    bitrates = tuple(k * 1000 for k in ladder_kbps)
    sizes = []
    for _ in range(num_segments):
        complexity = rng.lognormvariate(0.0, vbr_sigma)
        sizes.append(tuple(int(b * segment_duration_s / 8 * complexity) for b in bitrates))
    return VideoManifest(
        name=f"synthetic_vod_s{seed}",
        bitrates_bps=bitrates,
        segment_duration_s=segment_duration_s,
        segment_sizes=tuple(sizes),
    )
