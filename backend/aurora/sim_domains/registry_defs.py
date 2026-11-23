"""All domain plugin instances."""

from __future__ import annotations

from .base import Domain
from .economics import CompoundGrowth, MarketEquilibrium
from .energy import SolarBattery
from .environment import Population
from .external import Isaac, MuJoCo
from .logistics import MMCQueue
from .mathematics import Integration, MonteCarloPi
from .physics import Pendulum, Projectile


def all_domains() -> list[Domain]:
    return [Projectile(), Pendulum(), Integration(), MonteCarloPi(), CompoundGrowth(), MarketEquilibrium(),
            MMCQueue(), SolarBattery(), Population(), MuJoCo(), Isaac()]
