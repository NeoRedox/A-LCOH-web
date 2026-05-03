# UAT Checklist — A_LCOH — release `<sha>`

> Plantilla. Copiar a `checklist_<sha>.md` (con el sha real) por cada release a PROD.
> Spec §6.1 #8 — gate bloqueante para `jpfpipectl approve` y `--to=prod`.

**Release sha:** `<sha>`
**Operador firmante:** `<nombre>`
**Fecha:** `YYYY-MM-DD`

## Flujos críticos a verificar en HML

- [ ] **Login** — credenciales válidas redirigen a /dashboard.
- [ ] **Login** — credenciales inválidas muestran error sin loop.
- [ ] **Logout** — limpia sesión, redirige a /login.
- [ ] **Dashboard** — Chart.js carga sin errores en consola.
- [ ] **Wizard step 1** — power profile carga datos.
- [ ] **Wizard step 2-3** — plant design y baseline se calculan.
- [ ] **Wizard step 4** — CAPEX se computa.
- [ ] **Wizard step 5-6** — opt y resultados se muestran.
- [ ] **Cálculo LCOH** — botón "Calcular" inicia tarea Celery, barra de progreso avanza, resultado aparece.
- [ ] **Descargar PDF** — botón produce PDF válido (>1KB, abre correctamente).
- [ ] **Multi-usuario** — login de 2 usuarios distintos en navegadores separados, no se ven datos cruzados.
- [ ] **Performance** — dashboard responde en <2s con datos reales del cliente.

## Issues encontrados

(Listar acá. Si hay alguno crítico, NO firmar y volver a HML.)

## Firma

Por la presente certifico que los flujos críticos arriba listados funcionan correctamente
en HML para el sha `<sha>`, y autorizo la promoción a PROD.

**Firma:** `<nombre>` — `YYYY-MM-DD HH:MM` — **firmado**
