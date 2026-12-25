"""Phase 10 constants, first part (Install 9A, 2026-12-24): players shaped like their positions. Used by engine/positions.py.
The size of development is config.phase8 DEV_SD_POINTS.
"""
from __future__ import annotations

import json
from pathlib import Path

FEATURES = {"positions": True}


def on(feature: str) -> bool:
    return bool(FEATURES.get(feature))


DATA = Path(__file__).resolve().parents[1] / "data" / "phase10"
# How each position's hitters and runners differ from their own teammates, in SDs of individual talent: 2025 play-by-play,
# data/phase10/position_profiles.json (scripts/build_position_profiles.py, B).
TRAITS = ("K", "BB", "HBP", "HR", "BABIP", "XBH", "speed")
# Only 27 players in the sample are a DH and nothing else, too few to trust: a DH is halfway between them and the first basemen.
DH_BLEND = 0.5               # GUESS
# Glove across positions: the data has errors at each position only, which cannot say who would play shortstop best. The Glove
# rating is absolute (a shortstop's 60 beats a first baseman's 60 to nothing); errors read it against his position's own average.
GLOVE = {"ss": 0.70, "cf": 0.50, "2b": 0.35, "3b": 0.15, "c": 0.15, "rf": -0.15, "lf": -0.35, "1b": -0.60, "dh": -0.75}      # GUESS, SDs
_P = None


def profiles() -> dict:
    """position -> {trait: SDs}, with Glove, and the solved "weight" and "glove_mean" (scripts/solve_positions.py)."""
    global _P
    if _P is None:
        z = json.loads((DATA / "position_profiles.json").read_text())["sd"]
        want = {p: {k: float(z[p][k]) for k in TRAITS} for p in z}
        want["dh"] = {k: DH_BLEND * want["dh"][k] + (1 - DH_BLEND) * want["1b"][k] for k in TRAITS}
        for p in want:
            want[p]["glove"] = GLOVE[p]
        path = DATA / "position_fit.json"
        f = json.loads(path.read_text())
        _P = {"want": want, **f}
    return _P
