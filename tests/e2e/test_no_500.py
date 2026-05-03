"""E2E smoke server-wide — toda ruta GET sin path-params debe retornar < 500.

Patrón obligatorio del kit. Recorre todas las rutas GET registradas en
la FastAPI app y verifica que ninguna devuelve 5xx (anónimo y autenticado).

Para A_LCOH: los rutas autenticadas redirigen a /login (302/303), eso es OK
(no es 5xx). Las que sí 200 son las públicas (/login, /signup, etc.).

# Cyclomatic complexity: 4
# Algorithmic complexity: O(rutas)
"""
from __future__ import annotations

import os

import pytest
import pytest_asyncio
from fastapi.routing import APIRoute
from httpx import ASGITransport, AsyncClient


@pytest_asyncio.fixture
async def http_client():
    """# Cyclomatic complexity: 1"""
    os.environ.setdefault("ENVIRONMENT", "dev")
    from app.main import app
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest.mark.asyncio
async def test_no_route_returns_5xx(http_client):
    """Recorre todas las rutas GET y exige status < 500.

    Las rutas con `{` (path params) se cubren en smokes específicos por dominio.
    Solo verifica anónimo — para flujos autenticados ver tests específicos
    en tests/e2e/browser/.

    # Cyclomatic complexity: 4
    """
    app = http_client._transport.app  # type: ignore[attr-defined]
    skipped = []
    checked = 0
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        if "GET" not in route.methods:
            continue
        if "{" in route.path:
            skipped.append(route.path)
            continue
        if route.path.startswith("/static"):
            continue

        anon = await http_client.get(route.path, follow_redirects=False)
        assert anon.status_code < 500, (
            f"GET {route.path} (anon) → {anon.status_code}\n"
            f"Body: {anon.text[:300]}"
        )
        checked += 1

    assert checked > 0, "Ninguna ruta GET sin path-params chequeada — revisar app.routes"
