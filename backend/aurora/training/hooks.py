"""Registers trainer plugins and the `training` overview contributor."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import PLUGIN_TRAINER
from ..registry import register_overview_contributor, register_plugin
from . import service
from .trainers import BUILTIN_TRAINERS


def install(app: FastAPI) -> None:
    for name, trainer in BUILTIN_TRAINERS.items():
        register_plugin(PLUGIN_TRAINER, name, trainer)
    register_overview_contributor("training", service.overview)
