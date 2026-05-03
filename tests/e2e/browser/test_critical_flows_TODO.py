"""Tests E2E browser — flujos críticos de A_LCOH (PENDIENTES de implementación).

Estos tests son placeholders marcados como skip hasta que:
  1. Haya un user de tests sembrado en db-dev (smoke@test.local / smoke1234).
  2. El fixture `authed_page` del conftest implemente login real.
  3. Los selectores del HTML real estén verificados (data-testid recomendado).

Cuando se implementen, deben cubrir:
  - test_dashboard_renderiza_chartjs: /dashboard carga con canvas Chart.js > 100x100 px,
    sin errores en consola.
  - test_wizard_steps_completos: navegación completa step1→step6 con datos válidos.
  - test_calculo_lcoh_genera_pdf: completar wizard, click en "Calcular", esperar
    completion, click en "Descargar PDF", validar que el download produce un PDF
    válido (>1KB, magic bytes %PDF-).
  - test_logout_limpia_sesion: click en logout, redirige a /login, intentar /dashboard
    redirige nuevamente a /login.

# Cyclomatic complexity: por test
"""
from __future__ import annotations

import pytest


@pytest.mark.skip(reason="TODO: implementar tras seed user + authed_page funcional")
@pytest.mark.asyncio
async def test_dashboard_renderiza_chartjs(authed_page):
    """# Cyclomatic complexity: 1"""
    pass


@pytest.mark.skip(reason="TODO: implementar tras authed_page + datos de wizard")
@pytest.mark.asyncio
async def test_wizard_steps_completos(authed_page):
    """# Cyclomatic complexity: 1"""
    pass


@pytest.mark.skip(reason="TODO: implementar tras flujo wizard completo en authed_page")
@pytest.mark.asyncio
async def test_calculo_lcoh_genera_pdf(authed_page, tmp_path):
    """# Cyclomatic complexity: 1"""
    pass


@pytest.mark.skip(reason="TODO: implementar tras authed_page funcional")
@pytest.mark.asyncio
async def test_logout_limpia_sesion(authed_page):
    """# Cyclomatic complexity: 1"""
    pass
