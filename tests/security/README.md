# Tests de seguridad — A_LCOH

## Bandit (SAST estático)

Corre dentro del test-runner via gates del pipeline:
```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner \
  bandit -r app/ -c tests/security/bandit.cfg --severity-level=high
```

## pip-audit (CVEs en deps)

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner \
  pip-audit -r requirements.txt
```

CVEs aceptadas temporalmente: `pip_audit_ignore.txt` (revisar al actualizar deps).

## Semgrep (reglas custom)

```bash
docker run --rm -v /srv/docker/admin/A_LCOH:/src returntocorp/semgrep semgrep \
  --config /src/tests/security/semgrep.yml /src/app
```

## OWASP ZAP (DAST contra HML)

Ejecutado desde `tenants/staging/02-apps/a_lcoh/` con la app levantada en HML:
```bash
ZAP_TARGET_URL=http://lcoh-web:8000 ./zap_baseline.sh
```

Spec §6.1 #12 (SAST), #13 (DAST).
