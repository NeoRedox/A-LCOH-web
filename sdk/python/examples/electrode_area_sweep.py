"""Electrode-area sweep example for the CaliCat REST API.

Iterates electrode_area_cm2 across a small range while keeping steps 1-2 fixed,
collects daily_h2_production_kg and lcoh_usd_per_kg into a list.

Run:
    CALICAT_TOKEN=alcoh_... CALICAT_BASE_URL=https://... python electrode_area_sweep.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, "..")
from calicat_client import CaliCatClient  # noqa: E402

TOKEN = os.environ["CALICAT_TOKEN"]
BASE = os.environ.get("CALICAT_BASE_URL", "https://a_lcoh.jpf.zt")

c = CaliCatClient(token=TOKEN, base_url=BASE)
s = c.sessions.create(name="electrode area sweep")

s.run_and_commit(1, profile_type="Flat", plant_design_capacity_kw=5000)
s.run_and_commit(2, membrane_name="Nafion 117", catalyst_name="IrO2")

results = []
for area in (500, 750, 1000, 1500, 2000):
    out3 = s.run_and_commit(
        3, electrode_area_cm2=area,
        n_cells_per_stack=50, n_stacks_per_train=4, n_trains=1,
        plant_pressure_target_bar=30,
    )
    out4 = s.run_and_commit(4)  # default CAPEX inputs
    out5 = s.run_and_commit(5)  # default lifetime inputs
    results.append({
        "area_cm2": area,
        "h2_kg_day": out3.get("daily_h2_production_kg"),
        "lcoh_usd_kg": out5.get("lcoh_usd_per_kg"),
    })

for r in results:
    print(r)
