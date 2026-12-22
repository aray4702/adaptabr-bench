from abrbench.algorithms.base import ABRAlgorithm, GuardedAlgorithm, GuardStats
from abrbench.algorithms.bba import BBA, BBA0
from abrbench.algorithms.bola import BOLA
from abrbench.algorithms.dashjs import DashDynamic, DashThroughputRule
from abrbench.algorithms.mpc import RobustMPC
from abrbench.algorithms.throughput import ThroughputRule

REGISTRY = {
    ThroughputRule.name: ThroughputRule,
    BBA.name: BBA,
    BBA0.name: BBA0,
    RobustMPC.name: RobustMPC,
    BOLA.name: BOLA,
    DashThroughputRule.name: DashThroughputRule,
    DashDynamic.name: DashDynamic,
}

__all__ = ["ABRAlgorithm", "GuardedAlgorithm", "GuardStats", "BBA", "BBA0", "BOLA", "DashDynamic", "DashThroughputRule", "RobustMPC", "ThroughputRule", "REGISTRY"]
