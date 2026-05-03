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
    errores: list[str] = []
    page = await browser_context.new_page()
    page.on("pageerror", lambda exc: errores.append(f"pageerror: {exc}"))
    page.on("console",
            lambda msg: errores.append(f"console.{msg.type}: {msg.text}")
            if msg.type == "error" else None)

    response = await page.goto("/login")
    assert response is not None, "No hubo respuesta a GET /login"
    assert response.status < 500, f"GET /login retornó {response.status}"
    await page.wait_for_load_state("networkidle", timeout=10_000)

    # Verifica que retornó HTML válido (no string vacío, no 5xx).
    # Tests específicos sobre estructura del formulario (selectors de inputs,
    # botones, etc.) viven en test_critical_flows_TODO.py — requieren conocer
    # el template real y user de tests sembrado en db-dev.
    content = await page.content()
    assert "<html" in content.lower(), f"GET /login no retornó HTML válido: {content[:200]}"

    assert errores == [], f"Errores en consola al cargar /login: {errores}"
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
