# REST API + Python SDK — A_LCOH

**Date:** 2026-05-12
**Status:** Approved for implementation

## Overview

Expose the LCOH calculation pipeline as a REST API so users can drive simulations
from Python scripts, Jupyter notebooks, or any HTTP client.  Authentication uses
API keys (Bearer token).  Access is restricted to premium subscribers.  The API
is stateful: a "session" (mapped to the existing `Scenario` model) accumulates
step inputs so the client never has to resend previous steps.

---

## 1. Data Model Changes

### 1.1 New table: `api_keys`

```
id            UUID          PK
user_id       UUID          FK → users.id, NOT NULL
name          VARCHAR(100)  NOT NULL                   -- user-defined label
key_prefix    VARCHAR(8)    NOT NULL                   -- "ak_a3f9" shown in UI
key_hash      VARCHAR(64)   NOT NULL UNIQUE            -- sha256(token), stored only
created_at    TIMESTAMPTZ   NOT NULL DEFAULT now()
last_used_at  TIMESTAMPTZ   NULL
expires_at    TIMESTAMPTZ   NULL                       -- NULL = never expires
revoked_at    TIMESTAMPTZ   NULL                       -- NULL = active
```

Token wire format: `alcoh_<64 random hex chars>` (256 bits of entropy).
The full token is shown exactly once at creation; only `key_hash` is persisted.
`key_prefix` is derived from the first 6 chars after the underscore.

### 1.2 New column on `scenarios`: `source`

```sql
ALTER TABLE scenarios ADD COLUMN source VARCHAR(20) NOT NULL DEFAULT 'web';
```

Values: `'web'` | `'api'`.  Existing rows default to `'web'`.  The dashboard
renders a badge for API scenarios and restricts them to read-only in the wizard.

### 1.3 No new job table

Step execution state lives in `ScenarioStep.status` + `ScenarioStep.current_stage`,
exactly as the web wizard uses them.  The poll endpoint reads this state directly.

---

## 2. Auth Layer

### 2.1 `app/dependencies/api_auth.py` — `get_current_api_user`

Resolution order on each API request:

1. Extract `Authorization: Bearer <token>` header → `401` if absent or malformed.
2. SHA-256 the token; query `api_keys` where `key_hash = ?` AND `revoked_at IS NULL`
   AND (`expires_at IS NULL` OR `expires_at > now()`).  → `401` if not found.
3. Load `User` via `user_id` → `403` if `user.is_active = False`.
4. **Premium check**: call `get_user_active_tier(db, user.id)`.  If tier is `None`
   or `tier.price_usd_month == 0` → `403` with body
   `{"detail": "API access requires a premium subscription"}`.
5. **Run limit**: call `count_user_runs_this_month(db, user.id)`.  If
   `tier.max_runs_month` is set and limit reached → `429` with body
   `{"detail": "Monthly run limit reached", "limit": N}`.
6. Fire-and-forget update of `api_keys.last_used_at` (background task, no await).
7. Return `User`.

Admins bypass steps 4 and 5.

### 2.2 Key management endpoints

Use **session auth** (existing `get_current_user` cookie dependency), not Bearer.
Rationale: the user creates and revokes keys from the web UI; using a key to create
a key creates a bootstrap problem.

```
POST   /api/v1/keys          — create key; returns full token once
GET    /api/v1/keys          — list keys (prefix + metadata, never token)
DELETE /api/v1/keys/{id}     — revoke (sets revoked_at = now())
```

---

## 3. API Endpoints

All endpoints below (except key management) use Bearer auth via
`get_current_api_user`.

Base prefix: `/api/v1`

### 3.1 Sessions

```
POST   /api/v1/sessions
GET    /api/v1/sessions
GET    /api/v1/sessions/{session_id}
DELETE /api/v1/sessions/{session_id}
```

`POST /api/v1/sessions` body:
```json
{ "name": "electrode area exploration" }
```
Name is optional; defaults to `"API session YYYY-MM-DD HH:MM"`.

Creates a `Scenario` with `source='api'` and initialises all 6 `ScenarioStep`
rows (same as `create_scenario()` in the web wizard).  Returns `SessionResponse`.

`GET /api/v1/sessions/{id}` returns the session with a `steps` array showing
each step's `status`, `current_stage`, and whether `output_summary` is available.

### 3.2 Steps

```
POST   /api/v1/sessions/{session_id}/steps/{step_number}/run
GET    /api/v1/sessions/{session_id}/steps/{step_number}/result
POST   /api/v1/sessions/{session_id}/steps/{step_number}/commit
```

**`POST .../run`**

Body: the inputs for step `step_number` only (flat JSON, same keys as the wizard
form).  Inputs for prior steps are read from DB (`ScenarioStep.input_snapshot`
of committed steps).

Preconditions checked server-side:
- `step_number` ∈ {1…5}.
- Step N-1 has status `locked` (committed) — returns `409 Conflict` otherwise
  with `{"detail": "Step N-1 must be committed before running step N"}`.
- Step is not currently `running` — returns `409`.

Execution: saves inputs to `input_draft`, marks step `running`, launches
`_run_engine_background` (unchanged), returns `202 Accepted` immediately:
```json
{ "session_id": "...", "step_number": 3, "status": "running" }
```

**`GET .../result`** (poll)

```json
// still running
{ "status": "running", "current_stage": 2, "stage_total": 3 }

// finished
{ "status": "done", "result": { ...output_summary... } }

// failed
{ "status": "error", "error": "description of failure" }

// not yet run
{ "status": "pending", "result": null }
```

`stage_total` is the step number (engine runs N stages to produce step N output).

**`POST .../commit`**

Commits the step (copies `input_draft` → `input_snapshot`, sets status `locked`).
Required before running the next step.  Returns `200` with the updated step status.
Body: empty `{}`.

### 3.3 CSV upload for step 1 custom profile

```
POST /api/v1/sessions/{session_id}/steps/1/profile-csv
Content-Type: multipart/form-data
field: "file" (CSV)
```

Stores the CSV as a `ScenarioArtifact` on the step.  Must be called before
`POST .../steps/1/run` when `profile_type = "Customized"`.  Returns:
```json
{ "status": "uploaded", "filename": "power_profile.csv" }
```

If `profile_type` in the subsequent run is not `"Customized"`, the uploaded CSV
is ignored.

---

## 4. Pydantic Schemas

Location: `app/schemas/api_v1/`

### 4.1 Input schemas (`inputs.py`)

```python
class ProfileType(str, Enum):
    flat        = "Flat"
    sinusoidal  = "Sinusoidal"
    day_night   = "Day/Night"
    customized  = "Customized"

class Step1Input(BaseModel):
    profile_type: ProfileType
    plant_design_capacity_kw: float = Field(..., gt=0)
    generated_capacity_factor: Optional[float] = Field(None, ge=0, le=1)
    electricity_price_usd_kwh: Optional[float] = Field(None, ge=0)

class Step2Input(BaseModel):
    membrane_name: str
    catalyst_name: str
    operating_temperature_C: Optional[float] = None
    initial_loading_mg_per_cm2: Optional[float] = Field(None, gt=0)
    cathode_pressure_bar: Optional[float] = Field(None, gt=0)

class Step3Input(BaseModel):
    electrode_area_cm2: float = Field(..., gt=0)
    n_cells_per_stack: int = Field(..., ge=1)
    n_stacks_per_train: int = Field(..., ge=1)
    n_trains: int = Field(..., ge=1)
    plant_pressure_target_bar: float = Field(..., ge=1)

class Step4Input(BaseModel):
    mea_upfront_per_cm2: Optional[float] = Field(None, ge=0)
    mea_replacement_per_cm2: Optional[float] = Field(None, ge=0)
    installed_capex_per_kw_usd: Optional[float] = Field(None, ge=0)
    extra_cost_usd: Optional[float] = Field(None, ge=0)

class Step5Input(BaseModel):
    electrolyzer_lifetime_years: Optional[int] = Field(None, ge=1)
    stack_replacement_downtime_h: Optional[int] = Field(None, ge=0)
    selling_price_hydrogen_USD_per_kg: Optional[float] = Field(None, ge=0)
    discount_rate: Optional[float] = Field(None, ge=0, le=1)
    efficiency_degradation_percentage_of_EOL: Optional[float] = Field(None, ge=0, le=100)

# Dispatcher used in the run endpoint
STEP_INPUT_SCHEMAS: dict[int, type[BaseModel]] = {
    1: Step1Input, 2: Step2Input, 3: Step3Input,
    4: Step4Input, 5: Step5Input,
}
```

### 4.2 Response schemas (`responses.py`)

```python
class StepStatus(str, Enum):
    pending = "pending"
    running = "running"
    done    = "done"
    error   = "error"

class StepResultResponse(BaseModel):
    status: StepStatus
    step_number: int
    current_stage: Optional[int] = None
    stage_total: Optional[int] = None
    result: Optional[dict[str, Any]] = None
    error: Optional[str] = None

class SessionStepSummary(BaseModel):
    step_number: int
    status: str
    has_result: bool

class SessionResponse(BaseModel):
    id: uuid.UUID
    name: Optional[str]
    status: str
    source: str
    created_at: datetime
    steps: list[SessionStepSummary]

class ApiKeyResponse(BaseModel):
    id: uuid.UUID
    name: str
    key_prefix: str
    created_at: datetime
    last_used_at: Optional[datetime]
    expires_at: Optional[datetime]

class ApiKeyCreatedResponse(ApiKeyResponse):
    token: str   # full token — only returned on creation
```

---

## 5. Python SDK

Single file: `sdk/python/calicat_client.py`.  Requires only `requests` (no other
dependencies).  Users copy the file into their project or download it from the
documentation page.

### 5.1 Public interface

```python
client = CaliCatClient(token="alcoh_...", base_url="https://...")

# Sessions
session  = client.sessions.create(name="my run")
session  = client.sessions.get("uuid")
sessions = client.sessions.list()
session.delete()

# Steps
job = session.steps.run(1, profile_type="Flat", plant_design_capacity_kw=5000)
result = job.wait()                  # blocks until done/error
session.steps.commit(1)

session.steps.upload_csv(1, "/path/to/profile.csv")  # before run when Customized
result = session.steps.result(3)     # manual poll, returns dict or None

# Convenience
result = session.run_and_commit(3, electrode_area_cm2=1000, ...)
# equivalent to: .run(3, ...).wait() + .commit(3)
```

### 5.2 Error handling

- `CaliCatAuthError` — `401` / `403` (bad key, not premium)
- `CaliCatRateLimitError` — `429` (monthly run limit)
- `CaliCatError` — other `4xx` / `5xx`
- `CaliCatTimeoutError` — `.wait()` exceeded `timeout` seconds
- `CaliCatStepError` — step finished with `status = "error"` (wraps engine error message)

### 5.3 Example notebook

`sdk/python/examples/electrode_area_sweep.ipynb` — demonstrates iterating
`electrode_area_cm2` across a range while keeping steps 1-2 fixed, collecting
`daily_h2_production_kg` and `lcoh_usd_per_kg` into a DataFrame.

---

## 6. Dashboard Changes

### 6.1 Scenario list

Scenarios with `source = 'api'` display a small `API` badge next to the name.
No layout changes.

### 6.2 API Keys page

New page at `/account/api-keys`:
- Table: name, prefix, created, last used, actions (revoke).
- "Create key" button → form (name, optional expiry) → POST → modal shows full
  token once with a copy button and warning "This is the only time you will see
  this key."

### 6.3 Wizard read-only for API scenarios

When a user navigates to a scenario with `source = 'api'` from the dashboard,
the wizard renders all steps in read-only mode (same as `locked` state, no Run
or Commit buttons).  A banner explains: "This scenario was created via API and
can only be modified programmatically."

---

## 7. File Structure

```
app/
  models/
    api_key.py                          NEW
  services/
    api_key_service.py                  NEW — generate, hash, verify, revoke
  dependencies/
    api_auth.py                         NEW — get_current_api_user (Bearer)
  routers/
    api/
      __init__.py                       NEW
      keys.py                           NEW — /api/v1/keys (session auth)
      sessions.py                       NEW — /api/v1/sessions
      steps.py                          NEW — /api/v1/sessions/{id}/steps/{n}/...
  schemas/
    api_v1/
      __init__.py                       NEW
      inputs.py                         NEW — Step1Input … Step5Input
      responses.py                      NEW — StepResultResponse, SessionResponse …

alembic/versions/XXXX_add_api_keys_and_scenario_source.py   NEW

sdk/
  python/
    calicat_client.py                   NEW
    examples/
      electrode_area_sweep.ipynb        NEW
```

`app/main.py` — include `app/routers/api/__init__.py` router.
`app/templates/account/` — add API keys page.
`app/templates/dashboard.html` — add API badge.
`app/templates/wizard/layout.html` — add read-only banner for API scenarios.

---

## 8. Out of Scope (MVP)

- Real webhooks (server calling back a client URL)
- Per-step output Pydantic contracts (output is raw `output_summary` dict)
- PyPI package publication
- API versioning beyond `/api/v1/`
- Rate limiting by IP (tier run limit is sufficient for now)
- Step 6 (consolidation) exposure — auto-runs after step 5 commit, not exposed
