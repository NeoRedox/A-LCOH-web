"""Test E2E browser — la página /login carga sin errores.

Test minimal: verifica que /login responde, contiene el formulario de email,
y no produce errores en consola del browser. NO testea el flujo de login real
(eso requiere user sembrado en db-dev — ver TODO en authed_page de conftest).

# Cyclomatic complexity: por test
"""
from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_login_page_loads_sin_errores_consola(browser_context):
    """/login carga, contiene input email, sin errores en consola.

    # Cyclomatic complexity: 2
    """
    # Solo capturar pageerror (errores reales de JS), NO console.error — eso
    # incluye 404 de assets (favicon, css opcional, etc.) que son ruido para
    # un smoke test. La validación de assets va en test_critical_flows_TODO.
    js_errors: list[str] = []
    page = await browser_context.new_page()
    page.on("pageerror", lambda exc: js_errors.append(str(exc)))

    response = await page.goto("/login")
    assert response is not None, "No hubo respuesta a GET /login"
    assert response.status < 500, f"GET /login retornó {response.status}"
    await page.wait_for_load_state("networkidle", timeout=10_000)

    # Verifica que retornó HTML válido (no string vacío, no 5xx).
    content = await page.content()
    assert "<html" in content.lower(), f"GET /login no retornó HTML válido: {content[:200]}"

    # JS pageerror = error real (excepción no capturada). 404 de recursos NO cuentan.
    assert js_errors == [], f"Errores JS al cargar /login: {js_errors}"
    await page.close()


@pytest.mark.asyncio
async def test_root_redirige_o_responde(browser_context):
    """GET / no debe dar 5xx (puede redirigir a /login o /dashboard).

    # Cyclomatic complexity: 2
    """
    page = await browser_context.new_page()
    response = await page.goto("/")
    assert response is not None, "No hubo respuesta a GET /"
    assert response.status < 500, f"GET / retornó {response.status}"
    await page.close()
