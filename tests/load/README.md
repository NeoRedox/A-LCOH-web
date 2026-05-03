# Tests de carga — A_LCOH

## Cómo correr

Desde una shell con acceso a `a_lcoh_dev_net` (típicamente el host con docker):

```bash
docker run --rm --network=a_lcoh_dev_net \
  -v /srv/docker/admin/A_LCOH/tests/load:/scripts -w /scripts \
  grafana/k6 run baseline.js
```

Para HML (network distinta):
```bash
docker run --rm --network=a_lcoh_hml_net \
  -v /srv/docker/admin/A_LCOH/tests/load:/scripts -w /scripts \
  grafana/k6 run -e LCOH_BASE_URL=http://lcoh-web:8000 baseline.js
```

## Baseline (registrar tras primera corrida real)

| Métrica | Valor objetivo | Última medición |
|---|---|---|
| p95 http_req_duration | < 2s | TBD |
| Error rate | < 1% | TBD |

Actualizar este README después de cada cambio significativo a hot-path
(login, dashboard, /api/calc, generación de PDF).

## Cuándo se corre

- **Programado:** semanal en HML vía cron.
- **Ad-hoc:** en `jpfpipectl promote --to=hml` cuando el cambio toca hot-path
  (gate condicional: bloquea si baseline degrada >20%).

Spec §6.1 #9.
