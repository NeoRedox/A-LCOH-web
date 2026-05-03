# Drill de Recovery — A_LCOH

Spec §6.1 #14. Cadencia: trimestral en HML.

## Pre-condiciones

- HML levantado y funcionando en `tenants/staging/02-apps/a_lcoh/`.
- Backup reciente de la DB HML disponible en `tenants/staging/data/backups/a_lcoh/`.
- Operador con acceso `staging_deployer`.

## Escenario 1: Crash del worker Celery

1. Identificar PID del worker:
   ```bash
   docker compose -f /srv/docker/tenants/staging/02-apps/a_lcoh/docker-compose.yml ps lcoh-worker
   ```
2. Matar el container:
   ```bash
   docker kill <container_id>
   ```
3. Verificar que `restart: unless-stopped` lo levanta de nuevo.
4. Verificar que las tareas en cola se procesan tras el restart (no se pierden — Celery + Redis persiste cola).
5. **Esperado:** worker arriba en <30s, sin pérdida de tareas.

## Escenario 2: Crash del Postgres HML

1. Matar el container `db`:
   ```bash
   docker kill a_lcoh-db-1
   ```
2. Verificar que `restart` lo levanta.
3. Verificar que la app web reconecta automáticamente (puede tomar varios segundos por el pool de SQLAlchemy).
4. **Esperado:** DB arriba en <60s, app reconecta sin manual restart.

## Escenario 3: Restore desde backup

1. Bajar el stack HML:
   ```bash
   docker compose -f docker-compose.yml down
   ```
2. Eliminar volumen DB (¡destructivo, solo en HML!):
   ```bash
   docker volume rm a_lcoh_hml_db
   ```
3. Levantar de nuevo (DB vacía):
   ```bash
   docker compose -f docker-compose.yml up -d db
   ```
4. Restore:
   ```bash
   gunzip -c <backup>.sql.gz | docker exec -i a_lcoh-db-1 psql -U lcoh_hml lcoh_hml
   ```
5. Levantar la app y verificar dashboard funcional con datos restaurados.
6. **Esperado:** tiempo total <15min, sin pérdida de integridad.

## Escenario 4: Failover ZeroTier

1. Bajar la interfaz ZeroTier del servidor (cuando ZeroTier esté activo en staging):
   ```bash
   sudo zerotier-cli leave <network_id>
   ```
2. Confirmar que el ingress en HML deja de responder desde la IP ZeroTier.
3. Restaurar:
   ```bash
   sudo zerotier-cli join <network_id>
   ```
4. Verificar que el ingress vuelve a responder.
5. **Esperado:** <2min de downtime de la conectividad VPN.

## Reporte del drill

Tras cada drill, agregar entrada a `tests/recovery/drill_log.md` con:

- Fecha
- Operador
- Escenarios ejecutados
- Tiempos reales medidos
- Hallazgos / mejoras propuestas
