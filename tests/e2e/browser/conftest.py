"""Fixtures Playwright para tests E2E browser de A_LCOH.

La app debe estar levantada en LCOH_E2E_BASE_URL (default http://lcoh-web:8000).
Cuando estos tests corren via gates._run_pytest dentro del test-runner del compose,
test-runner está en a_lcoh_dev_net y puede alcanzar lcoh-web por DNS interno.

# Cyclomatic complexity: por fixture
"""
from __future__ import annotations

import os

import pytest_asyncio
from playwright.async_api import async_playwright

APP_BASE_URL = os.environ.get("LCOH_E2E_BASE_URL", "http://lcoh-web:8000")


@pytest_asyncio.fixture
async def playwright_instance():
    """function-scoped (no session) para evitar ScopeMismatch con event_loop.

    # Cyclomatic complexity: 1
    """
    async with async_playwright() as p:
        yield p


@pytest_asyncio.fixture
async def browser(playwright_instance):
    """Chromium headless por test (function-scoped). Más lento que session pero
    evita el ScopeMismatch de pytest-asyncio cuando event_loop es function-scoped.

    # Cyclomatic complexity: 1
    """
    browser = await playwright_instance.chromium.launch(headless=True)
    yield browser
    await browser.close()


@pytest_asyncio.fixture
async def browser_context(browser):
    """Contexto fresco por test (cookies aisladas).

    # Cyclomatic complexity: 1
    """
    context = await browser.new_context(base_url=APP_BASE_URL)
    yield context
    await context.close()


@pytest_asyncio.fixture
async def authed_page(browser_context):
    """TODO: implementar login real cuando haya un user de tests sembrado en db-dev.

    Por ahora retorna una page sin auth. Los tests que requieren auth se skipean
    o manejan el caso unauthenticated.

    Para implementar:
      1. Sembrar un user 'smoke@test.local' / 'smoke1234' en db-dev (alembic data
         migration o script seed_dev.py).
      2. Hacer POST /auth/login con credentials, esperar redirect a /dashboard.
      3. Devolver la page con cookies de sesión.

    Cyclomatic complexity: 1
    """
    page = await browser_context.new_page()
    yield page
    await page.close()
