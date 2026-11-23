"""Registers the human-review resolver so accepted/rejected knowledge_candidate reviews act on the candidate."""

from __future__ import annotations

from fastapi import FastAPI

from .. import registry
from ..collab.service import REVIEW_RESOLVER_PLUGIN
from . import service


def install(app: FastAPI) -> None:
    registry.register_plugin(REVIEW_RESOLVER_PLUGIN, "learning_validation", service.on_review_resolved)
