# Mutation testing — A_LCOH

## Correr (lento — varios minutos)

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner \
  mutmut run --paths-to-mutate=app/
```

## Ver resultados

```bash
docker compose -f docker-compose.dev.yml --profile test run --rm test-runner \
  mutmut results
```

## Cadencia

- **Mensual programado** en cron de `jpf_admin`.
- **Alerta si mutation score < 80%** (revisar tests débiles).
- **No bloquea promote** (gate periódico, no por commit).

Spec §6.1 #15.
