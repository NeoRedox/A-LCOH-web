A-LCOH-software/
└── Core/run_scenario.py
    │   (Orquestador principal)
    ├── [sys, os, json, datetime.date, pandas]
    ├── modules/stage_0_session_generation.py
    │   └── [os, pandas, datetime.date, uuid]
    ├── modules/stage_1_power_profile.py
    │   └── [pandas, numpy, statistics.mean, scipy.optimize.brentq]
    ├── modules/stage_2_cell_design.py
    │   ├── [pandas, numpy, os]
    │   ├── modules/objects/Membrane.py
    │   │   ├── [numpy]
    │   │   └── modules/echem.py
    │   │       └── [math, numpy]
    │   ├── modules/objects/Catalyst.py
    │   │   └── modules/echem.py
    │   │       └── [math, numpy]
    │   └── modules/objects/Electrolysis_cell.py
    │       └── modules/echem.py
    │           └── [math, numpy]
    ├── modules/stage_3_plant_design.py
    │   ├── modules/BOP_modeling.py
    │   │   └── [math]
    │   └── modules/objects/Train_stacks.py
    │       └── modules/BOP_modeling.py
    │           └── [math]
    ├── modules/stage_4_capex.py
    │   └── [os, pandas, numpy]
    ├── modules/stage_5_LCOH_scenario.py
    │   ├── modules/yearly_operation.py
    │   │   └── [numpy, pandas]
    │   └── modules/economics.py
    ├── modules/stage_6_results_storage.py
    │   └── [os]
    └── LCOH-v1.5-40.ipynb (Notebook prototipo)
        └── [matplotlib.pyplot, pandas, numpy]
