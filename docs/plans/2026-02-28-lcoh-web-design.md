# Diseño — Plataforma LCOH Web (MVP)

> Documento de diseño aprobado el 2026-02-28.
> Contexto previo: conversación ChatGPT en `docs/2026-02-27_14_02plan.md`.
> Código base de referencia: `base_refcode_doNotModify/`.

---

## 1. Objetivo

Convertir el motor científico LCOH (6 stages en Python) en una aplicación web donde usuarios puedan:

1. Configurar parámetros de simulación paso a paso (wizard de 6 pasos).
2. Ejecutar la simulación completa y ver resultados (KPIs, gráficos).
3. Descargar un PDF generado desde plantilla LaTeX.
4. (Post-MVP) Comparar escenarios y encontrar el óptimo (Paso 7 premium).

---

## 2. Decisiones de arquitectura

| Decisión | Elección | Justificación |
|----------|----------|---------------|
| Equipo | 1 persona + Claude | Roadmap secuencial, scope reducido |
| Frontend | HTMX + Jinja2 + Bootstrap 5 | Una sola codebase Python, sin SPA |
| DB | PostgreSQL (existente en neoredox) | DB nueva `lcoh_db` en mismo servidor |
| ORM | SQLAlchemy async + Alembic | Consistente con WebReports |
| Job queue | Celery + Redis | Para ejecución asíncrona de simulaciones |
| Artifacts | Volumen Docker local | PDFs se generan on-demand, no se almacenan |
| PDF | Jinja2 → LaTeX → pdflatex | Plantilla versionada, PDF generado al vuelo |
| Auth | Session middleware (itsdangerous) | Simple, sin JWT |
| Persistencia entre pasos | Re-ejecución desde cero | Sin serialización de objetos Python |
| Wizard | 6 pasos independientes con run/commit | Invalidación en cascada al editar paso anterior |

---

## 3. Infraestructura (tenant neoredox)

### 3.1 Servicios nuevos

Ubicación: `/srv/docker/tenants/neoredox/02-apps/lcoh/`

```yaml
# docker-compose.yml (conceptual)
services:
  lcoh-web:
    # FastAPI app + Celery worker
    # Monta volumen de artifacts y código motor
    networks: [neoredox_net]
    depends_on: [lcoh-redis]

  lcoh-redis:
    image: redis:7-alpine
    networks: [neoredox_net]
    # Sin ports expuestos, solo accesible por red interna

  lcoh-worker:
    # Celery worker (mismo imagen que lcoh-web)
    # Contiene: motor científico + LaTeX
    networks: [neoredox_net]
```

### 3.2 Servicios existentes reutilizados

- **Postgres** (`neoredox_postgres`): se crea `lcoh_db` con usuario dedicado.
- **Red** (`neoredox_net`): todos los servicios LCOH se conectan aquí.
- **Ingress** (`ingress_neoredox`): ruta `lcoh.neoredox.zt` → `lcoh-web:8000`.

### 3.3 Volúmenes

- `neoredox_apps_lcoh_artifacts`: archivos parquet, BOP JSON, datos intermedios.
- Montado en el worker como `/data/artifacts/`.
- Estructura: `/data/artifacts/{scenario_id}/step_{N}/`.

### 3.4 Puerto temporal (pre-ZeroTier)

Según `PORTS_MAP.json`, neoredox tiene rango 6000-6999.
Dev: puerto 6010 (configurable vía env).

---

## 4. Wizard UX — 6 pasos

### 4.1 Flujo de usuario

```
[Dashboard] → [Crear sesión] → [Crear escenario]
    ↓
[Step 1: Power Profile]  → form + upload CSV → Run → ver gráfico → Commit & Next
[Step 2: Cell Design]    → form params celda  → Run → ver curvas  → Commit & Next
[Step 3: Plant Design]   → form params planta → Run → ver KPIs    → Commit & Next
[Step 4: CAPEX]          → (defaults)         → Run → ver tabla   → Commit & Next
[Step 5: LCOH Scenario]  → form financieros   → Run → ver LCOH    → Commit & Next
[Step 6: Consolidation]  → (automático)       → Run → resumen     → Descargar PDF
```

### 4.2 Sidebar (stepper)

- Paso actual: `selected` (resaltado)
- Pasos futuros: `disabled` (no clickeables)
- Pasos pasados: `active` (clickeables para revisar)

### 4.3 Estados por paso

```
disabled → available → dirty → running → ready_to_commit → locked
                         ↑                                    │
                         └────── needs_rerun ←────────────────┘
                                    (si paso anterior cambia)
```

### 4.4 Invalidación en cascada

Si el usuario retrocede al step `i` y modifica inputs:
1. Step `i` pasa a `dirty`.
2. Steps `j > i` pasan a `needs_rerun`.
3. Modal de advertencia antes de commitear.
4. Artifacts de steps invalidados se marcan `is_current=false`.

### 4.5 Ejecución interna (re-run desde cero)

Al presionar "Run Step N":
1. Backend lee `input_snapshot` commiteados de steps 0 a N-1.
2. Re-ejecuta stages 0 a N-1 internamente (~2s para steps 1-4).
3. Ejecuta stage N con los objetos recién creados.
4. Guarda `output_summary` (KPIs) en DB.
5. Guarda artifacts (parquets) en volumen.
6. Retorna resultado al frontend vía HTMX.

Para step 5 (simulación 25yr, ~60s): se despacha como Celery task.
Frontend muestra progreso vía polling/SSE.

---

## 5. Inputs y outputs por paso

### Step 1: Power Profile

**Inputs:**
- `used_power_profile`: "Generated" | "Customized"
- Si Generated: `power_profile_type` ("PV"|"Constant"), `plant_design_capacity_kw`, `generated_capacity_factor`, `electricity_price_usd_kwh`
- Si Customized: archivo CSV subido (columns: `hours`, `Power input (kW)`, `Price of electricity ($USD/kWh)`)

**Outputs (output_summary):**
- `max_power_kw`, `representative_length_h`, `profile_time_interval_h`
- Stats: avg power, capacity factor, energy anual

**Artifacts:**
- `operation_data.parquet` (8760 rows si anual, 24 si diario)

**Visualización:** gráfico de potencia vs tiempo.

### Step 2: Cell Design

**Inputs:**
- `operating_temperature_C`, `membrane_name`, `catalyst_name`
- `initial_loading_mg_per_cm2`, `cathode_pressure_bar`, `add_recombination_catalyst`

**Outputs (output_summary):**
- Propiedades membrana, catalizador, celda (dicts serializables vía `to_dict()`)

**Artifacts:**
- `polarization_curve.parquet` (1500 puntos)
- `crossover_curve.parquet` (~15 puntos)

**Visualización:** gráficos de curva de polarización y crossover.

### Step 3: Plant Design

**Inputs:**
- `electrode_area_cm2`, `n_cells_per_stack`, `n_stacks_per_train`
- `n_trains`, `plant_pressure_target_bar`

**Outputs (output_summary):**
- Potencia nominal, H2 diario BOL, eficiencia, demandas agua
- `accumulated_data` (KPIs acumulados del día representativo)

**Artifacts:**
- `modeling_data.parquet` (24 rows, SIN columna BOP embebida)
- `bop_streams.json` (11 streams × 24 horas, archivo separado)

**Visualización:** KPIs tabla, gráfico operación diaria.

### Step 4: CAPEX

**Inputs:**
- `None` (usa defaults del Model Database). Post-MVP: overrides de costos.

**Outputs (output_summary):**
- `capex_dict_result` completo (MEA, stack, BOP, instalado, O&M)

**Artifacts:** ninguno (datos pequeños, caben en JSONB).

**Visualización:** tabla de breakdown CAPEX.

### Step 5: LCOH Scenario

**Inputs:**
- `electrolyzer_lifetime_years`, `stack_replacement_downtime_h`
- `selling_price_hydrogen_USD_per_kg`, `discount_rate`
- `efficiency_degradation_percentage_of_EOL`

**Outputs (output_summary):**
- LCOH final (USD/kg), contribuciones (electricidad, CAPEX, stack, O&M)
- KPIs: producción H2 anual, costo electricidad total, años hasta reemplazo

**Artifacts:**
- `operation_log.parquet` (hasta 219k rows — simulación completa)
- `lcoh_yearly.parquet` (25 rows)

**Visualización:** LCOH por año, breakdown contribuciones, gráfico acumulado.

### Step 6: Consolidation

**Inputs:** ninguno (automático).

**Outputs:**
- `scenario_results.json` (resumen ligero: meta + inputs + KPIs + punteros artifacts)

**Visualización:** resumen ejecutivo + botón descargar PDF.

---

## 6. Modelo de datos (DB)

### 6.1 Tablas MVP

```sql
-- users
CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    display_name TEXT,
    plan_type TEXT DEFAULT 'free',  -- 'free' | 'premium' (hardcoded MVP)
    is_active BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT now(),
    last_login_at TIMESTAMPTZ
);

-- sessions
CREATE TABLE sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) NOT NULL,
    name TEXT NOT NULL,
    description TEXT,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- scenarios
CREATE TABLE scenarios (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID REFERENCES users(id) NOT NULL,
    session_id UUID REFERENCES sessions(id) NOT NULL,
    name TEXT,
    description TEXT,
    status TEXT DEFAULT 'draft',  -- draft|running|failed|succeeded
    current_step INT DEFAULT 0,
    method_version TEXT DEFAULT '1.0.0',
    engine_version_hash TEXT,
    parent_scenario_id UUID REFERENCES scenarios(id),
    -- KPIs indexables (se llenan al completar step 5)
    final_lcoh_usd_per_kg NUMERIC,
    final_capex_usd NUMERIC,
    final_h2_kg_per_year NUMERIC,
    final_efficiency_kwh_per_kg NUMERIC,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now(),
    finished_at TIMESTAMPTZ
);

-- scenario_steps (6 rows por scenario)
CREATE TABLE scenario_steps (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id UUID REFERENCES scenarios(id) NOT NULL,
    step_number INT NOT NULL CHECK (step_number BETWEEN 1 AND 6),
    status TEXT DEFAULT 'disabled',
    -- disabled|available|running|ready_to_commit|locked|dirty|needs_rerun|error
    input_draft JSONB,
    input_snapshot JSONB,
    output_summary JSONB,
    commit_hash TEXT,
    engine_version_hash TEXT,
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    committed_at TIMESTAMPTZ,
    error_message TEXT,
    UNIQUE(scenario_id, step_number)
);

-- jobs
CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id UUID REFERENCES scenarios(id) NOT NULL,
    step_id UUID REFERENCES scenario_steps(id),
    job_type TEXT NOT NULL,  -- run_step|build_pdf
    status TEXT DEFAULT 'queued',  -- queued|running|succeeded|failed|canceled
    celery_task_id TEXT,
    attempts INT DEFAULT 0,
    runtime_seconds INT,
    started_at TIMESTAMPTZ,
    ended_at TIMESTAMPTZ,
    error_message TEXT
);

-- artifacts
CREATE TABLE artifacts (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    scenario_id UUID REFERENCES scenarios(id) NOT NULL,
    step_id UUID REFERENCES scenario_steps(id),
    artifact_type TEXT NOT NULL,
    -- operation_data_parquet|polarization_parquet|crossover_parquet|
    -- modeling_parquet|bop_streams_json|operation_log_parquet|
    -- lcoh_yearly_parquet|scenario_results_json
    file_path TEXT NOT NULL,  -- path relativo dentro del volumen
    content_type TEXT,
    size_bytes BIGINT,
    sha256 TEXT,
    is_current BOOLEAN DEFAULT true,
    created_at TIMESTAMPTZ DEFAULT now()
);
```

### 6.2 Lo que NO está en MVP (se agrega después)

- `plans`, `subscriptions`, `usage_periods` → plan hardcoded en `users.plan_type`
- `tags`, `scenario_tags` → futuro
- `optimization_runs`, `optimization_run_candidates` → Paso 7 post-MVP
- `audit_events` → logging básico vía application logs
- `uploaded_files` → el CSV subido se guarda directo como artifact de step 1

---

## 7. PDF (LaTeX)

- Plantilla `.tex` con placeholders Jinja2 en el repo.
- Datos inyectados desde `scenario_results.json` + KPIs en DB.
- Generado on-demand (no almacenado): el usuario presiona "Descargar PDF" → Celery task genera el PDF → se sirve y se descarta (o se cachea 1 hora).
- Contenido del PDF: pendiente definir con José Pablo (post-MVP básico funcional).
- El contenedor `lcoh-worker` incluye `texlive-base` para compilación.

---

## 8. BOP: separación del JSON embebido

El CSV original `Modeling_data` tiene una columna `BOP energy and mass balances` con 11 dicts de streams embebidos por fila. En la versión web:

- **`modeling_data.parquet`**: todas las columnas EXCEPTO BOP embebido.
- **`bop_streams.json`**: archivo separado con estructura `{hour: [stream_dicts]}`.
- En DB (`output_summary` del step 3): solo resumen energético BOP (potencia bomba, cooler, compresión, total).

---

## 9. Auth

- Session middleware con `itsdangerous` (secret-based cookies).
- Login/signup por email + password (bcrypt).
- Sin OAuth, sin JWT.
- `plan_type` en la tabla `users`: `free` | `premium`.
- Middleware verifica sesión en cada request protegido.
- Cuotas hardcoded por plan (configurable vía env vars, no tabla DB).

---

## 10. Dependencias del motor científico

Librerías Python requeridas (del análisis del código):

```
numpy
pandas
scipy
matplotlib  # solo para notebook, probablemente no en web
```

Archivos de datos requeridos (pendientes de subir):

```
Model Database Input/
  Membrane Library/Membranes data.csv
  Catalyst Library/Catalysts_Properties.csv
  CAPEX library/
    Catalyst cost library/{catalyst_name} Cost Library.csv
    Stack cost library/Stack Active Materials Costs.csv
    Stack cost library/Balance of Stack.csv
    BOP library/Balance of Plant details kW.csv
```

---

## 11. Desarrollo

- Se desarrolla en `/srv/docker/admin/A_LCOH/`.
- Migración final a `/srv/docker/tenants/neoredox/02-apps/lcoh/`.
- Código base de referencia en `base_refcode_doNotModify/` (no se modifica).
- Código refactoreado para web en directorio separado (ej. `src/` o `app/`).
