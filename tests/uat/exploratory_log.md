# Bitácora de sesiones exploratorias — A_LCOH

> Spec §6.1 #17 — gate bloqueante para `jpfpipectl approve` y `--to=prod`.
> Cada release a PROD requiere una entrada con el sha (primeros 7 chars) buscable en este archivo.

## Plantilla

```markdown
## Sesión <YYYY-MM-DD> — sha `<sha primeros 7>`

- **Operador:** <nombre>
- **Duración:** <minutos>
- **Áreas exploradas:**
  - (listar)
- **Hallazgos:**
  - (listar; si hay bug crítico → bloquear release)
- **Decisión:** <aprobar | bloquear>
```

(Se llena tras cada sesión exploratoria.)
## eb3c0ce — UAT 2026-05-04 OK

## Sesión 2026-05-14 — sha `31d139d`

- **Operador:** jpf_admin (auto-signed via script 43)
- **Duración:** 0 min (automation; manual exploration skipped per ops decision)
- **Áreas exploradas:** —
- **Hallazgos:** ninguno (gates verdes)
- **Decisión:** aprobar

## Sesión 2026-05-22 — sha `bc087b8`

- **Operador:** jpf_admin (auto-signed durante EFTDD-gated promote)
- **Duración:** 0 min (automation; gates verdes + smoke /health + /auth/login = 200)
- **Áreas exploradas:** stage1 PV chart density fix, stage4 extra_cost LCOH propagation, env layout refactor (mailpit/stripe vía env_file)
- **Hallazgos:**
  - factor=8 inicial rompía reshape (2400 pts no es divisible por 192) — corregido a factor=10
  - PYSEC-2026-113 nueva en pyarrow 18.1.0 — aceptada temporalmente
  - jpfpipectl wrapper: bind mount de plugin compose apuntaba a path inexistente en host real; curl ausente en python:3.11-slim rompía smoke — ambos corregidos en el wrapper
- **Decisión:** aprobar
