# CaliCat Python SDK

Single-file client for the A_LCOH REST API.

## Install

Copy `calicat_client.py` next to your code. Only `requests` is required:

```bash
pip install requests
```

## Quick start

```python
from calicat_client import CaliCatClient

c = CaliCatClient(token="alcoh_...", base_url="https://a_lcoh.jpf.zt")
s = c.sessions.create(name="my run")
s.run_and_commit(1, profile_type="Flat", plant_design_capacity_kw=5000)
result = s.run_and_commit(
    3,
    electrode_area_cm2=1000, n_cells_per_stack=50,
    n_stacks_per_train=4, n_trains=1, plant_pressure_target_bar=30,
)
print(result["daily_h2_production_kg"])
```

See `examples/electrode_area_sweep.ipynb` for a longer walkthrough.

## Error model

| Exception | HTTP | Meaning |
|---|---|---|
| `CaliCatAuthError` | 401, 403 | bad key or not premium |
| `CaliCatRateLimitError` | 429 | monthly run limit reached |
| `CaliCatStepError` | — | engine returned status=error (carries `engine_error`) |
| `CaliCatTimeoutError` | — | `.wait()` exceeded `timeout` |
| `CaliCatError` | other 4xx/5xx | generic |

## Authentication

Create API keys at `/account/api-keys` in the web UI. The full token is shown
exactly once at creation — copy it then. The server stores only a SHA-256 hash.
API access requires a premium subscription.

## Step lifecycle

Each scenario has 6 steps. Each step must be run AND committed before the next
can run:

```python
s.run_and_commit(1, ...)  # run + wait + commit step 1
s.run_and_commit(2, ...)
# ...
```

Use `session.steps.run(N, ...)` + `Job.wait()` + `session.steps.commit(N)` if
you want finer control.

Step 1 with `profile_type="Customized"` requires a CSV upload first:

```python
session.steps.upload_csv(1, "/path/to/profile.csv")
session.run_and_commit(1, profile_type="Customized", plant_design_capacity_kw=5000)
```
