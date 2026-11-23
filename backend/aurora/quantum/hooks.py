"""Registers the numpy statevector backend as a `quantum_backend` plugin."""

from __future__ import annotations

from fastapi import FastAPI

from ..contracts.protocols import PLUGIN_QUANTUM_BACKEND
from ..registry import register_plugin
from .simulator import NumpyStatevectorBackend


def install(app: FastAPI) -> None:
    b = NumpyStatevectorBackend()
    register_plugin(PLUGIN_QUANTUM_BACKEND, b.name, b)
