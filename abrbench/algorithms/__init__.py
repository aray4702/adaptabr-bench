from abrbench.algorithms.base import ABRAlgorithm, GuardedAlgorithm, GuardStats
from abrbench.algorithms.bba import BBA, BBA0
from abrbench.algorithms.bola import BOLA
from abrbench.algorithms.control import PIA
from abrbench.algorithms.dashjs import DashDynamic, DashThroughputRule
from abrbench.algorithms.lowlatency import L2A, LoLP
from abrbench.algorithms.mpc import RobustMPC
from abrbench.algorithms.players import ExoPlayer, HlsJs, Shaka
from abrbench.algorithms.throughput import ThroughputRule

REGISTRY = {
    ThroughputRule.name: ThroughputRule,
    BBA.name: BBA,
    BBA0.name: BBA0,
    RobustMPC.name: RobustMPC,
    BOLA.name: BOLA,
    DashThroughputRule.name: DashThroughputRule,
    DashDynamic.name: DashDynamic,
    HlsJs.name: HlsJs,
    Shaka.name: Shaka,
    ExoPlayer.name: ExoPlayer,
    PIA.name: PIA,
    L2A.name: L2A,
    LoLP.name: LoLP,
}

__all__ = ["ABRAlgorithm", "GuardedAlgorithm", "GuardStats", "BBA", "BBA0", "BOLA", "DashDynamic", "DashThroughputRule", "ExoPlayer", "HlsJs", "L2A", "LoLP", "PIA", "RobustMPC", "Shaka", "ThroughputRule", "REGISTRY"]
