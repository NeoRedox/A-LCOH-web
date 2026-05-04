# A_LCOH — Multistage Dockerfile.
#
# Stage 'builder' tiene prod + dev deps (pytest, playwright, bandit, etc.) y se usa
# como `target` para el servicio test-runner del compose dev.
# Stage 'runtime' tiene SOLO prod deps. La imagen runtime es físicamente incapaz
# de ejecutar pytest — verificable con `pip list | grep pytest` que retorna vacío.
#
# Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §4.4

###############################
# Stage 1: builder (prod + dev deps)
###############################
# jpfserver-py-base — imagen base custom del servidor. Trae:
#   - python:3.12-slim
#   - gcc (para wheels Python con extensiones C)
#   - libs apt de Playwright (libnss3, libnspr4, libatk*, libxcomposite1, ...)
#   - playwright==1.49.1 (pip)
#   - chromium en /opt/ms-playwright/ (PLAYWRIGHT_BROWSERS_PATH se hereda)
#
# Construida y pusheada por:
#   /srv/docker/admin/sysadmin-tools/jpfserver-py-base/build.sh
# Ver README de la base para criterios de versionado y regeneración.
FROM localhost:5000/jpfserver-py-base:py3.12-pw1.49.1 AS builder

WORKDIR /app

# A_LCOH agrega solo lo específico que NO viene en la base:
#   - texlive-*: para tests de PDF generation (test_pdf_service.py invoca pdflatex)
#     gcc, libs Playwright y chromium ya vienen en la base.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       texlive-latex-base \
       texlive-latex-recommended \
       texlive-latex-extra \
       texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

# Sin --user: binarios (pytest, bandit, pip-audit) en /usr/local/bin (en PATH).
# playwright pip ya viene en la base; pip lo verifica como "Already satisfied"
# cuando lo encuentra en requirements-dev.txt.
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -r requirements-dev.txt


###############################
# Stage 2: runtime (solo prod deps)
###############################
FROM python:3.12-slim AS runtime

WORKDIR /app

# LaTeX en runtime — A_LCOH genera reportes PDF vía pdflatex.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       texlive-latex-base \
       texlive-latex-recommended \
       texlive-latex-extra \
       texlive-fonts-recommended \
    && rm -rf /var/lib/apt/lists/*

# Solo prod deps. NO requirements-dev.txt aquí.
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# Código de la app. NO copiar tests/, docs/, base_refcode/, engine_data/, etc.
# Esos se mountean por compose en dev cuando hace falta (engine_data ro).
COPY ./app /app/app
COPY ./alembic /app/alembic
COPY ./alembic.ini /app/alembic.ini

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
