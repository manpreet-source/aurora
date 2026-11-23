"""Registers every domain as a `sim_domain` plugin."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import PLUGIN_SIM_DOMAIN
from ..registry import register_plugin
from .registry_defs import all_domains


def install(app: FastAPI) -> None:
    for d in all_domains():
        register_plugin(PLUGIN_SIM_DOMAIN, d.name, d)
