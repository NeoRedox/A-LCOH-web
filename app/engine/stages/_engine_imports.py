"""Path helper for Model Database Input CSVs.

setup_engine_path() was removed after all stages migrated to app.engine.*.
get_engine_data_path() remains for the CSV fallback in stage2_cell_design.py
and stage4_capex.py.

Cyclomatic complexity: get_engine_data_path = 2
Algorithmic complexity: O(1)
"""
from __future__ import annotations

from app.config import get_settings


def get_engine_data_path() -> str:
    """Return the path where Model Database Input CSVs live.

    Falls back to engine_base_path when LCOH_ENGINE_DATA_PATH is not set.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    settings = get_settings()
    data_path = settings.engine_data_path
    if data_path:
        return data_path
    return settings.engine_base_path
