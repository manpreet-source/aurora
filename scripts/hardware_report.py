#!/usr/bin/env python
"""Print detected hardware and compute profile as JSON. Run: .venv/bin/python scripts/hardware_report.py"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from aurora.compute.hardware import classify_profile, detect_hardware  # noqa: E402


def main() -> None:
    hw = detect_hardware(refresh=True)
    p = classify_profile(hw)
    print(json.dumps({"hardware": json.loads(hw.model_dump_json()),
                      "profile": {"id": p.id, "name": p.name, "description": p.description,
                                  "max_model_params_b_heuristic": p.max_model_params_b}}, indent=2))


if __name__ == "__main__":
    main()
