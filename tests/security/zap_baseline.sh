#!/usr/bin/env bash
# OWASP ZAP baseline scan — A_LCOH HML.
# Spec: docs/superpowers/specs/2026-05-02-pipeline-dev-hml-prod-design.md §6.1 #13
# Cadencia: previo a primer promote --to=prod (gate bloqueante) + semanal recurrente.

set -euo pipefail

TARGET_URL="${ZAP_TARGET_URL:-http://lcoh-web:8000}"

echo "[zap_baseline] target: $TARGET_URL"

docker run --rm --network=staging_net \
  -v "$(pwd)":/zap/wrk:rw \
  ghcr.io/zaproxy/zaproxy:stable \
  zap-baseline.py -t "$TARGET_URL" -r zap_report.html -I

echo "[zap_baseline] reporte en zap_report.html"
