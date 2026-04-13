# Calicat LCOH Platform

**Levelized Cost of Hydrogen — Web Platform**

Calicat LCOH es una plataforma web para el análisis técnico-económico de sistemas de electrólisis PEM para producción de hidrógeno verde. Permite a ingenieros y analistas ejecutar escenarios completos de cálculo de LCOH (Levelized Cost of Hydrogen) desde el navegador, sin necesidad de instalar software ni manejar hojas de cálculo.

---

## ¿Qué hace la plataforma?

Dado un perfil de generación eléctrica (solar, eólica, red), la plataforma calcula el costo nivelado de producir hidrógeno mediante electrólisis PEM, considerando:

- **Perfil de potencia**: carga horaria del sistema electrolizador
- **Diseño de celda**: catalizador de ánodo, membrana, densidad de corriente objetivo
- **Diseño de planta**: configuración de stacks, trenes, balance de planta
- **CAPEX**: costos de stack, catalizador, membrana, balance de planta, contingencias
- **Escenario LCOH**: horizonte de proyecto, WACC, precio de electricidad, degradación

El resultado es un **reporte PDF descargable** con el LCOH en USD/kg H₂, junto con gráficos de sensibilidad y desglose de costos.

---

## Flujo de trabajo

1. **Nueva sesión** — agrupa escenarios relacionados (ej. "Proyecto Solar Norte 2026")
2. **Nuevo escenario** — ejecuta el wizard de 6 pasos
3. **Paso 1 — Perfil de potencia**: define la carga horaria del sistema. Dos modos: *Generated* (capacidad, factor de carga y precio de electricidad como parámetros) o *Customized* (carga un CSV hora por hora)
4. **Paso 2 — Diseño de celda**: selecciona catalizador y membrana del catálogo, define parámetros electroquímicos
5. **Paso 3 — Diseño de planta**: configuración física del electrolizador (stacks, trenes, balance de planta)
6. **Paso 4 — CAPEX**: costos de capital detallados (stack, catalizador, membrana, BOP, contingencias)
7. **Paso 5 — Escenario LCOH**: parámetros financieros y operacionales (horizonte, WACC, degradación)
8. **Paso 6 — Resultados**: LCOH calculado, 12 gráficos de análisis, descarga del reporte PDF

Los pasos se guardan automáticamente. Es posible volver a cualquier paso anterior y recalcular mientras el escenario esté en progreso. Una vez completado el paso 6 el escenario queda bloqueado — solo está disponible la descarga del reporte PDF.

---

## Planes de acceso

| Plan | Escenarios | Runs/mes |
|------|-----------|----------|
| Free | 3 | 10 |
| PRO — $25/mo | 5 | 30 |
| PLUS — $50/mo | 15 | 90 |
| ULTRA — $70/mo | 45 | 270 |

---

## Acceso

La plataforma está disponible en la red privada de Calicat. Para solicitar acceso contacta al equipo en **[contacto@calicat.io](mailto:contacto@calicat.io)**.
