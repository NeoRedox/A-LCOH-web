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
FROM python:3.12-slim AS builder

WORKDIR /app

# Build deps + LaTeX (necesario para tests de PDF generation) + libs Playwright.
# Las libs Playwright (libnss3, libnspr4, etc.) se instalan a mano porque el OS
# (debian:slim) NO está en la lista oficial de Playwright; `playwright install
# --with-deps` no las instala automáticamente en este caso.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       gcc \
       texlive-latex-base \
       texlive-latex-recommended \
       texlive-latex-extra \
       texlive-fonts-recommended \
       libnss3 libnspr4 libdbus-1-3 \
       libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 \
       libxcomposite1 libxdamage1 libxfixes3 libxrandr2 \
       libgbm1 libdrm2 libxkbcommon0 libasound2 libcups2 libpango-1.0-0 \
    && rm -rf /var/lib/apt/lists/*

# Sin --user: deja binarios (pytest, playwright, bandit) en /usr/local/bin (en PATH).
COPY requirements.txt requirements-dev.txt ./
RUN pip install --no-cache-dir -r requirements.txt \
    && pip install --no-cache-dir -r requirements-dev.txt

# Playwright browsers (chromium para tests E2E browser).
# Solo en este stage — runtime no necesita browsers.
# Sin '|| true': si playwright install falla, el build debe fallar (NO enmascarar).
# Las system deps (--with-deps) ya se instalaron arriba (gcc + texlive); chromium
# trae sus propias deps via playwright install.
RUN python -m playwright install chromium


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
