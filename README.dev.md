# Calicat LCOH Platform — Developer Guide

Guía técnica para colaboradores. Cubre el stack completo, estructura del proyecto, convenciones y cómo levantar el entorno de desarrollo.

---

## Stack tecnológico

### Backend
| Librería | Versión | Rol |
|----------|---------|-----|
| Python | 3.12 | Runtime |
| FastAPI | 0.115.x | Framework web + routing |
| Uvicorn | 0.34.x | ASGI server (hot-reload en dev) |
| SQLAlchemy | 2.0.x | ORM async (Core + ORM layer) |
| asyncpg | 0.30.x | Driver PostgreSQL async |
| psycopg2-binary | 2.9.x | Driver sync (solo Alembic migrations) |
| Alembic | 1.14.x | Migraciones de base de datos |
| Jinja2 | 3.1.x | Templating HTML y LaTeX |
| python-multipart | 0.0.x | Parsing de form data y file uploads |
| itsdangerous | 2.2.x | Firma de sesiones (session cookie) |
| bcrypt | 4.2.x | Hash de contraseñas |
| Celery | 5.4.x | Task queue (worker disponible, stub activo) |
| Redis | 5.2.x | Broker para Celery + cache |
| httpx | 0.28.x | Cliente HTTP (gateway de pagos) |
| pandas | 2.2.x | Validación y procesamiento de CSVs |
| numpy | 2.1.x | Cálculos numéricos del engine |
| scipy | 1.14.x | Algoritmos numéricos del engine |
| matplotlib | 3.9.x | Generación de gráficos para PDF |
| pyarrow | 18.x | Soporte Parquet (datos del engine) |
| aiosmtplib | 3.0.x | SMTP async (emails transaccionales) |
| pytest | 8.3.x | Test runner |
| pytest-asyncio | 0.24.x | Tests async |

### Frontend
| Librería | Versión | Cómo se carga |
|----------|---------|---------------|
| Bootstrap | 5.3.3 | CDN jsDelivr (CSS + JS bundle) |
| Bootstrap Icons | 1.11.3 | CDN jsDelivr (icon font) |
| Chart.js | 4.4.1 | CDN jsDelivr |
| HTMX | 1.9.12 | CDN unpkg |

No hay build step de frontend. Todo es vanilla JS + HTMX + Jinja2 templates.

> **Chart.js vs matplotlib:** Chart.js renderiza los gráficos interactivos en el browser (wizard steps, resultados). Matplotlib solo se usa server-side para generar gráficos estáticos embebidos en los reportes PDF. Son dos sistemas independientes.

### Infraestructura
| Servicio | Imagen | Puerto dev |
|----------|--------|------------|
| lcoh-web | Python 3.12-slim (Dockerfile) | 6010 → 8000 |
| lcoh-worker | mismo Dockerfile | — |
| lcoh-redis | redis:7-alpine | interno |
| PostgreSQL | neoredox-postgres-1 (externo) | 5432 (red Docker) |
| Mailpit (SMTP dev) | axllent/mailpit (shared) | 8012 (UI) |

La app se conecta a un PostgreSQL **externo** en la red `neoredox_net`. No hay contenedor de postgres propio en este compose.

---

## Estructura del proyecto

```
A_LCOH/
├── Dockerfile                        # Python 3.12-slim + LaTeX (pdflatex)
├── docker-compose.dev.yml            # Stack completo de desarrollo
├── requirements.txt                  # Dependencias Python
├── .env.example                      # Variables de entorno de referencia
│
├── app/
│   ├── main.py                       # FastAPI app, middleware, routers, exception handlers
│   ├── config.py                     # Settings dataclass (env vars, inmutable)
│   ├── db.py                         # SQLAlchemy async engine + session factory
│   ├── worker.py                     # Celery app (broker Redis)
│   │
│   ├── routers/                      # Un archivo por módulo de rutas
│   │   ├── auth.py                   # /auth/* — login, signup, forgot/reset password
│   │   ├── account.py                # /account — perfil, change password, suscripción
│   │   ├── dashboard.py              # / y /scenarios/new — dashboard y creación de scenarios
│   │   ├── wizard.py                 # /scenarios/{id}/steps/{n} — wizard 6 pasos
│   │   ├── billing.py                # /billing/* — upgrade, webhook, success, cancel
│   │   ├── admin.py                  # /admin/* — CRUD tiers, users, catalysts, membranes
│   │   ├── catalysts.py              # /catalysts — catálogo read-only filtrado por tier
│   │   └── membranes.py              # /membranes — catálogo read-only filtrado por tier
│   │
│   ├── models/                       # SQLAlchemy ORM models
│   │   ├── base.py                   # UUIDPrimaryKeyMixin + TimestampMixin
│   │   ├── user.py                   # Usuario (email, bcrypt hash, is_admin)
│   │   ├── session.py                # Sesión de trabajo (agrupa escenarios)
│   │   ├── scenario.py               # Escenario de cálculo (session_id nullable = free user)
│   │   ├── scenario_step.py          # Paso individual 1-6 (input/output JSONB, status)
│   │   ├── artifact.py               # Archivo generado (CSV, chart, PDF) — metadata en DB
│   │   ├── job.py                    # Task Celery (stub para migración futura a async)
│   │   ├── tier.py                   # Plan de suscripción (slug, rank, price, limits)
│   │   ├── subscription.py           # Relación user ↔ tier (status: pending/active/cancelled)
│   │   ├── catalyst.py               # Catalizador PEM (propiedades electroquímicas, min_tier_slug)
│   │   ├── membrane.py               # Membrana PEM (propiedades físicas, FRR JSONB, min_tier_slug)
│   │   └── password_reset_token.py   # Token one-time para reset de contraseña
│   │
│   ├── services/                     # Lógica de negocio (sin I/O directo, sin dependencias HTTP)
│   │   ├── auth_service.py           # register_user, authenticate_user
│   │   ├── scenario_service.py       # create_scenario, list_scenarios, create_session
│   │   ├── step_service.py           # save_draft, commit_step, invalidate_downstream
│   │   ├── artifact_service.py       # save_artifact (volumen Docker), get_artifact
│   │   ├── billing_service.py        # get_user_active_tier, create_checkout, cancel_subscription
│   │   ├── pdf_service.py            # LaTeX template → pdflatex → bytes
│   │   ├── chart_service.py          # Matplotlib: genera 12 gráficos embebidos en PDF
│   │   ├── email_service.py          # send_email (aiosmtplib), send_password_reset_email
│   │   ├── job_service.py            # Stub Celery (no activo — ver tasks/run_step.py)
│   │   ├── gateway_client.py         # Protocol: MockGatewayClient (dev) / Stripe-ready (prod)
│   │   └── csv_validator.py          # Valida CSV de perfil de potencia (pandas)
│   │
│   ├── engine/                       # Puente entre la webapp y el motor de cálculo
│   │   ├── executor.py               # Orquesta la ejecución de un paso
│   │   ├── input_builder.py          # Construye el dict de input para el engine desde form data
│   │   ├── output_extractor.py       # Extrae resultados del output del engine
│   │   └── stages/
│   │       ├── _engine_imports.py    # Imports dinámicos desde base_refcode_doNotModify
│   │       ├── stage1_power_profile.py
│   │       ├── stage2_cell_design.py
│   │       ├── stage3_plant_design.py
│   │       ├── stage4_capex.py
│   │       └── stage5_lcoh_scenario.py
│   │
│   ├── dependencies/                 # FastAPI Depends()
│   │   ├── auth.py                   # get_current_user → User | AuthRedirectError
│   │   ├── admin.py                  # require_admin → User | 403
│   │   └── billing.py                # require_paid, require_tier(slug) → User | InsufficientTierError
│   │
│   ├── templates/                    # Jinja2 templates
│   │   ├── layouts/base.html         # Layout base: sidebar, admin sim bar, scripts
│   │   ├── auth/                     # login, signup, forgot_password, reset_password
│   │   ├── wizard/                   # layout + step1..6
│   │   ├── admin/                    # dashboard, users, tiers, catalyst_form, membrane_form
│   │   ├── catalysts/index.html
│   │   ├── membranes/index.html
│   │   ├── billing/                  # upgrade, success, cancel
│   │   ├── account/index.html
│   │   └── components/               # stepper, charts, edit_controls, run_controls
│   │
│   ├── static/css/app.css            # Estilos custom (mínimos, Bootstrap hace el trabajo pesado)
│   └── tasks/run_step.py             # Celery task stub (actualmente sincrónico en el web process)
│
├── alembic/                          # Migraciones de BD
│   ├── env.py
│   └── versions/
│       ├── aa7446cb14ed_initial_schema.py
│       ├── 42daa7bf1785_add_catalysts_membranes_tables_and_user_.py
│       ├── 606f5d7c1d7c_billing_tiers_subscriptions.py
│       └── a1b2c3d4e5f6_add_min_tier_slug_and_seed_system_records.py
│
├── base_refcode_doNotModify/         # ⛔ Motor de cálculo — NO modificar
│   └── modules/                      # Física y economía del electrolizador PEM
│
├── base_refcode/                     # Copia de trabajo del motor (para experimentos)
│
├── tests/                            # Pytest: unit + integration + engine regression
│   └── engine/                       # Tests de regresión del motor de cálculo
│
├── "Model Database Input"/           # CSVs fuente de catalizadores, membranas y CAPEX
│   ├── Catalyst Library/Catalysts_Properties.csv
│   ├── Membrane Library/Membranes data.csv
│   └── CAPEX library/                # Stack, BOP y catalizador cost libraries
└── engine_data/                      # Mount target en el host (gitignored)
                                      # En el contenedor: LCOH_ENGINE_DATA_PATH=/app/engine_data
                                      # docker-compose monta "Model Database Input/" dentro de aquí
```

---

## Levantar el entorno de desarrollo

### Requisitos
- Docker + Docker Compose
- Acceso a la red `neoredox_net` (PostgreSQL externo)
- Acceso a la red `shared_tools_net` (Mailpit SMTP)

```bash
# Crear las redes externas si no existen
docker network create neoredox_net 2>/dev/null || true
docker network create shared_tools_net 2>/dev/null || true

# Copiar variables de entorno
cp .env.example .env
# Editar .env con los valores reales

# Levantar la app
docker compose -f docker-compose.dev.yml up --build

# En otra terminal: correr migraciones
docker exec a_lcoh-lcoh-web-1 alembic upgrade head
```

La app queda disponible en `http://<SERVER_IP>:6010`.

### Variables de entorno clave (`.env`)

| Variable | Descripción | Ejemplo dev |
|----------|-------------|-------------|
| `LCOH_DATABASE_URL` | PostgreSQL async DSN | `postgresql+asyncpg://lcoh_user:pass@db_postgres:5432/lcoh_db` |
| `LCOH_REDIS_URL` | Redis DSN | `redis://lcoh-redis:6379/0` |
| `LCOH_SECRET_KEY` | Firma de sesiones (itsdangerous) | `change-me-in-production` |
| `LCOH_ENGINE_BASE_PATH` | Path al motor de cálculo (módulos Python) | `/app/base_refcode` |
| `LCOH_ENGINE_DATA_PATH` | Path a los CSVs de catalizadores/membranas/CAPEX | `/app/engine_data` |
| `LCOH_ARTIFACTS_PATH` | Path al volumen de artefactos | `/data/artifacts` |
| `LCOH_DEBUG` | Debug mode (stacktraces en browser) | `true` |
| `LCOH_APP_BASE_URL` | URL browser-reachable (OAuth callbacks) | `http://10.27.43.53:6010` |
| `LCOH_SMTP_HOST` | SMTP host | `mailpit` (dev) / proveedor (prod) |
| `LCOH_SMTP_PORT` | SMTP port | `1025` (dev) / `587` (prod) |

---

## Base de datos

PostgreSQL 15. Todas las migraciones en `alembic/versions/`.

```bash
# Aplicar migraciones pendientes
docker exec a_lcoh-lcoh-web-1 alembic upgrade head

# Ver estado actual
docker exec a_lcoh-lcoh-web-1 alembic current

# Crear nueva migración (autogenerate)
docker exec a_lcoh-lcoh-web-1 alembic revision --autogenerate -m "descripcion"
```

> ⚠️ **NUNCA correr `alembic downgrade` sin verificar primero los datos que se perderán y obtener autorización explícita del responsable del proyecto.** Ver sección de restricciones en `/srv/docker/CLAUDE.md`.

### Tablas principales

| Tabla | Descripción |
|-------|-------------|
| `users` | Cuentas de usuario |
| `sessions` | Sesiones de trabajo (agrupan escenarios) |
| `scenarios` | Escenarios de cálculo (`session_id` nullable = free user) |
| `scenario_steps` | Pasos 1-6 de cada escenario (JSONB input/output) |
| `artifacts` | Metadata de archivos generados (PDFs, charts, CSVs) |
| `tiers` | Planes de suscripción (free, pro, plus, ultra) |
| `subscriptions` | Relación user ↔ tier |
| `catalysts` | Catalizadores PEM (`is_system`, `min_tier_slug`) |
| `membranes` | Membranas PEM (FRR como JSONB, `min_tier_slug`) |
| `password_reset_tokens` | Tokens one-time para reset de contraseña |

---

## Convenciones de código

- **Tipado estricto**: todas las funciones deben tipar argumentos y return value.
- **Complejidad**: cada función debe tener en su docstring `# Cyclomatic complexity: N` y `# Algorithmic complexity: O(...)`.
- **Sin hardcoding**: IPs, puertos, rutas y credenciales siempre desde variables de entorno.
- **Sin error swallowing**: bloques `except` vacíos están prohibidos. Todo error capturado debe loggearse.
- **Sin I/O en servicios de dominio**: los servicios reciben `db: AsyncSession` como parámetro — no crean sesiones internamente.
- **DRY**: si un patrón se repite 3+ veces, extraer a función o servicio.
- **YAGNI**: no agregar features, flags ni abstracciones para casos hipotéticos futuros.

---

## Arquitectura de acceso por tier

El acceso a features está controlado por el `rank` del tier del usuario:

```
Free (rank 0) → PRO (rank 5) → PLUS (rank 10) → ULTRA (rank 15)
```

- `require_paid` dependency: bloquea usuarios free (rank 0)
- `require_tier("pro")` dependency: requiere rank ≥ 5
- Catalizadores/membranas con `min_tier_slug` se filtran por rank en el router
- Admin sin simular bypasea todos los checks
- Admin simulando un tier ve exactamente lo que ve ese tier

---

## Motor de cálculo

El motor está en `base_refcode_doNotModify/`. **No modificar ese directorio.**

El motor es un conjunto de módulos Python independientes que calculan el LCOH en 6 etapas:

| Etapa | Módulo | Descripción |
|-------|--------|-------------|
| 0 | `stage_0_session_generation` | Setup inicial |
| 1 | `stage_1_power_profile` | Perfil de potencia horario |
| 2 | `stage_2_cell_design` | Diseño electroquímico de celda |
| 3 | `stage_3_plant_design` | Diseño físico de planta |
| 4 | `stage_4_capex` | Costo de capital |
| 5 | `stage_5_LCOH_scenario` | Cálculo LCOH final |
| 6 | `stage_6_results_storage` | Almacenamiento de resultados |

El bridge entre la webapp y el motor está en `app/engine/`. El `executor.py` orquesta la ejecución y el `input_builder.py` traduce form data a los objetos que espera el motor.

---

## Tests

```bash
# Correr todos los tests
docker exec a_lcoh-lcoh-web-1 pytest

# Solo tests del engine
docker exec a_lcoh-lcoh-web-1 pytest tests/engine/

# Con output detallado
docker exec a_lcoh-lcoh-web-1 pytest -v --tb=short
```

Los tests de integración usan una BD de test en memoria (SQLite async) configurada en `tests/conftest.py`.

---

## Email en desarrollo

La app envía emails transaccionales (reset de contraseña) via SMTP. En dev apunta a **Mailpit**, un servidor SMTP catch-all compartido:

- SMTP: `mailpit:1025` (interno, red `shared_tools_net`)
- UI: `http://<SERVER_IP>:8012`

Para cambiar a producción, solo modificar las variables de entorno `LCOH_SMTP_*`. Sin cambios de código.

---

## Generación de PDFs

Los reportes PDF se generan con **LaTeX + pdflatex**. El Dockerfile instala `texlive-latex-base`, `texlive-latex-recommended`, `texlive-latex-extra` y `texlive-fonts-recommended`.

El flujo es:
1. `pdf_service.py` renderiza un template Jinja2 `.tex`
2. `chart_service.py` genera los gráficos matplotlib como PNG en memoria
3. `pdflatex` compila el `.tex` + imágenes → PDF bytes
4. El PDF se guarda como `artifact` y se sirve para descarga
