# Comparison Report: Original Pipeline vs Webapp Pipeline

**Date:** 2026-03-16
**Inputs:** Santa_Barbara_PV_3500kW_June.csv (8760h yearly), Iridium 2 mg/cm², Gore 80, 80°C, 30 bar cathode, 10 stacks × 80 cells × 1000 cm², 25 yr, 8% discount, H2 $15/kg

---

## 1. Numerical Parity

Both pipelines produce **identical results**:

| Metric | Original | Webapp |
|--------|----------|--------|
| LCOH | $20.49/kg | $20.49/kg |
| Electricity contribution | $1.69/kg | $1.69/kg |
| CAPEX contribution | $15.47/kg | $15.47/kg |
| Stack Replacement | $2.83/kg | $2.83/kg |
| O&M | $0.50/kg | $0.50/kg |
| Loading final | 1.96 mg/cm² | 1.96 mg/cm² |
| Membrane final | ~62 µm | ~62 µm |
| Net Cash Flow (Y24) | ~-$10.5M | ~-$10.5M |

**Conclusion: El motor de cálculo produce resultados idénticos en ambos flujos.**

---

## 2. Chart-by-Chart Comparison

### Chart 01 — Polarization Curve
| | Original | Webapp |
|-|----------|--------|
| File | `original/01_polarization.png` | `webapp/01_polarization.png` |
| Series | 3 lines: OCV (green), Ohmic loss (red), Cell V (blue) | 4 lines: Cell V (red), Ohmic Loss (orange), HFR-free (teal dashed), OCV (gray dashed) |
| Y range | 1.0–2.5 V | 0–1.9 V |
| X range | 0–4 A/cm² | 0–4 A/cm² |

**Diferencia:** La webapp separa la curva Ohmic Loss como serie independiente (comienza en 0 V, no en OCV). El original muestra la HFR-free voltage como "Ohmic loss Voltage" partiendo desde OCV. **Los datos subyacentes son iguales**, la presentación visual difiere.

**Acción sugerida:** Ninguna — la webapp muestra más información de forma explícita.

---

### Chart 02 — Hydrogen Crossover
| | Original | Webapp |
|-|----------|--------|
| File | `original/02_crossover.png` | `webapp/02_crossover.png` |
| Issue | Y-axis starts at -0.5%, % values appear near 0 | Y-axis 0–0.16%, values clearly visible |
| Flux range | 1.25–1.6 mmol/m²s | 1.25–1.7 mmol/m²s |

**Diferencia:** En el original, el eje Y del porcentaje de H2 en O2 comienza en -0.5, comprimiendo los valores reales (~0–0.15%) hacia el borde superior. La webapp muestra el rango correcto.

**Acción sugerida:** Ninguna — la webapp es más legible.

---

### Chart 03 — Power Profile
| | Original | Webapp |
|-|----------|--------|
| File | `original/03_power_profile_stacked.png` | `webapp/03b_power_profile_stacked.png` |
| Style | Coral fill, raw 8760h power curve | Stacked bars (Stack/Pump/Cooler/Compression) + H2 cumulative line |
| X-axis | 0–8760 h (full year) | 0–23 h (representative day) |

**Diferencia importante:** El original muestra las 8760 horas del año como curva continua. La webapp muestra un **día representativo** con desglose de potencia por componente (stack energy, pump, cooler, compression) más la producción acumulada de H2. Son visualizaciones complementarias.

**Acción sugerida:** Considerar agregar en la webapp un chart adicional que muestre la curva de potencia anual completa (como el original), además del día representativo con desglose.

---

### Chart 04 — Voltage Over Time
| | Original | Webapp |
|-|----------|--------|
| File | `original/04_voltage_over_time.png` | `webapp/04_voltage_over_time.png` |
| Style | Thick band (all ~10k operating points) | Dense vertical lines (300 downsampled points) |
| Y range | 1.2–2.5 V | — (auto) |
| Pattern | Cell V band ~1.4–1.8 V, HFR-free ~1.45–1.65 V | Same oscillation pattern |

**Diferencia:** El original grafica ~10,000 puntos sin downsample, generando una banda gruesa. La webapp downsamplea a ~300 puntos, mostrando líneas verticales densas. Ambos muestran la misma tendencia creciente con oscilación diaria.

**Acción sugerida:** El downsampling de la webapp es correcto para evitar PDFs pesados. La banda del original es más densa pero transmite la misma información. Sin cambios necesarios.

---

### Chart 05 — H2 Production Rate
| | Original | Webapp |
|-|----------|--------|
| File | `original/05_h2_production_rate.png` | `webapp/05_h2_production_rate.png` |
| Units | mol/h | mol/h |
| Style | Blue filled area | Blue bars + red dashed cumulative H2 line (kg) |
| Range | 0–35,000 mol/h | 0–35,000 mol/h |

**Diferencia:** La webapp agrega una línea acumulativa de producción de H2 en kg (eje derecho), que no existe en el original.

**Acción sugerida:** Ninguna — la línea acumulativa es información adicional valiosa.

---

### Chart 06 — Current Density Drop
| | Original | Webapp |
|-|----------|--------|
| File | `original/06_current_density_drop.png` | `webapp/06_current_density_drop.png` |
| Style | Blue filled area | Red line chart |
| Range | 0–2.3 A/cm² | 0–2.3 A/cm² |
| Pattern | Monthly variation visible, PV seasonal cycle | Same pattern |

**Diferencia:** Solo estética (color y estilo de fill vs line). Datos idénticos.

---

### Chart 07 — Membrane and Catalyst Degradation
| | Original | Webapp |
|-|----------|--------|
| File | `original/07_membrane_catalyst_deg.png` | `webapp/07_membrane_catalyst_deg.png` |
| Loading | 2.00 → 1.96 mg/cm² | 2.00 → 1.96 mg/cm² |
| Membrane | 80 → ~62 µm | 80 → ~62 µm |
| Style | Dual-axis, blue/red solid | Dual-axis, blue solid/red dashed |

**Diferencia:** Prácticamente idénticos. Solo diferencia estilística menor (dashed vs solid para membrana).

---

### Chart 08 — Membrane Crossover Over Time (WEBAPP ONLY)
| | Webapp |
|-|--------|
| File | `webapp/08_membrane_crossover.png` |
| Content | Membrane thickness (µm) declining + H2 in O2 after GRC (%) |
| Notes | H2 crossover % flat near 0% — GRC effective |

**No existe equivalente en el original.** Este chart muestra cómo la degradación de la membrana afecta al crossover de hidrógeno a lo largo del tiempo.

---

### Chart 09 — LCOH Yearly Stacked
| | Original | Webapp |
|-|----------|--------|
| File | `original/09_lcoh_yearly_stacked.png` | `webapp/09_lcoh_yearly_stacked.png` |
| Style | Grouped bars (CAPEX/Stack/Electricity per kg) | Stacked bars (Electricity/CAPEX/Stack/O&M) in absolute $USD |
| Y-axis | $USD/kg H2 | $USD (absolute levelized cost) |
| Y0 spike | CAPEX ~$180/kg (dominates) | CAPEX ~$31M (dominates) |

**Diferencia importante:** El original muestra costos **por kg de H2** (ratios), la webapp muestra costos **absolutos levelizados en USD**. Son perspectivas complementarias.

**Acción sugerida:** Considerar agregar la vista per-kg como chart alternativo en la webapp, o cambiar el chart actual para mostrar $/kg como en el original (más intuitivo para comparar categorías entre años).

---

### Chart 10 — LCOH Contributions Bar
| | Original | Webapp |
|-|----------|--------|
| File | `original/10_lcoh_breakdown.png` | `webapp/10_lcoh_breakdown.png` |
| Values | Elec $1.69, CAPEX $15.47, Stack $2.83, O&M $0.50 | Same values |
| Labels | Category names only | Category names + $ value annotations |

**Diferencia:** La webapp agrega etiquetas con valores en USD sobre cada barra. Más informativo.

---

### Chart 11 — Accumulated Net Cash Flow
| | Original | Webapp |
|-|----------|--------|
| File | `original/11_net_cash_flow.png` | `webapp/11_net_cash_flow.png` |
| Style | Blue bars | Green line + fill area + zero reference line |
| Values | Y0: -$29M → Y24: -$10.5M | Same trajectory |

**Diferencia:** Solo estética. La webapp usa line+fill con referencia en $0, más elegante. Datos idénticos.

---

### Chart 12 — H2 Production Yearly (WEBAPP ONLY)
| | Webapp |
|-|--------|
| File | `webapp/12_h2_production_yearly.png` |
| Content | Blue bars = H2 produced (kg/year), Gold bars = Levelized H2 (kg/year) |
| Pattern | Production ~170k kg/yr (stable), Levelized drops from ~170k to ~25k due to discount rate |

**No existe equivalente en el original.** Muestra cómo la producción real se mantiene estable (~170k kg/yr con fluctuaciones por reemplazos de stack) mientras el valor levelizado decrece por descuento temporal.

---

### CAPEX Breakdown (WEBAPP ONLY)
| | Webapp |
|-|--------|
| File | `webapp/capex_breakdown.png` |
| Content | Horizontal bars: Total Installed $30.8M, BOP $20.2M, MEA Replacement $498k, MEA Upfront $860k |

**No existe equivalente en el original.** Desglose visual del CAPEX.

---

## 3. Resumen de Diferencias

### Datos
- **Paridad total** en todos los valores numéricos (LCOH, degradación, flujo de caja, producción H2).

### Presentación Visual
| Aspecto | Original | Webapp | Veredicto |
|---------|----------|--------|-----------|
| Cantidad de charts | 10 | 14 | Webapp +4 charts extras |
| Value labels | No | Si ($X.XX en barras) | Webapp mejor |
| Crossover legibility | Eje Y comprimido | Eje Y correcto | Webapp mejor |
| Power profile | Curva anual completa | Día representativo con desglose | Complementarios |
| LCOH yearly | $/kg por categoría | $USD absolutos | Diferentes perspectivas |
| Styling general | Notebook matplotlib básico | Colores y layout para PDF/web | Webapp más pulido |

### Acciones Sugeridas
1. **Power profile anual:** Agregar chart con las 8760h completas (como el original) además del día representativo
2. **LCOH yearly per-kg:** Considerar cambiar el chart 09 para mostrar $/kg en lugar de USD absolutos, o agregar ambas vistas
3. **Polarization chart:** La presentación actual de la webapp es correcta y más informativa — no requiere cambios

---

## 4. Archivos Generados

```
comparison_output/
  original/          (10 PNGs — from doNotModify pipeline)
    01_polarization.png
    02_crossover.png
    03_power_profile_stacked.png
    04_voltage_over_time.png
    05_h2_production_rate.png
    06_current_density_drop.png
    07_membrane_catalyst_deg.png
    09_lcoh_yearly_stacked.png
    10_lcoh_breakdown.png
    11_net_cash_flow.png
  webapp/             (14 PNGs — from webapp chart_service)
    01_polarization.png
    02_crossover.png
    03_power_profile.png
    03b_power_profile_stacked.png
    04_voltage_over_time.png
    05_h2_production_rate.png
    06_current_density_drop.png
    07_membrane_catalyst_deg.png
    08_membrane_crossover.png
    09_lcoh_yearly_stacked.png
    10_lcoh_breakdown.png
    11_net_cash_flow.png
    12_h2_production_yearly.png
    capex_breakdown.png
  COMPARISON_REPORT.md  (this file)
```
