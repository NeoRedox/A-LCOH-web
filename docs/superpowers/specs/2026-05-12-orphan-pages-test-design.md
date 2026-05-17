# Test de páginas huérfanas (orphan pages detector)

**Fecha:** 2026-05-12
**Autor:** Pablo Fuenzalida + Claude
**Estado:** Diseño aprobado, pendiente de plan de implementación

## Contexto y motivación

La app A_LCOH tiene 13 routers, ~78 endpoints y 45 templates HTML. Al revisar la
página `/account/api-keys` se descubrió que está completamente implementada
(router, template, servicio CRUD, formularios HTMX) pero **no existe ningún link
en la UI que lleve a ella**. La única forma de alcanzarla es escribir la URL a
mano en el navegador.

Esto es un anti-patrón claro: implementar una página a la que el usuario no
puede llegar equivale a no haberla implementado. El costo es invisible hasta
que alguien lo nota por azar.

Este test cierra esa brecha de forma automática: **toda página completa
implementada en la app debe tener al menos un punto de entrada navegable desde
otra parte de la UI**.

## Alcance

**Sí cubre:**
- Endpoints FastAPI GET que retornan una página HTML completa (template que
  extiende `layouts/base.html`, directa o transitivamente).
- Detección de links en templates Jinja2 (`href`, `hx-get/post/put/delete`,
  `url_for(...)`).
- Detección de redirects en código Python (`RedirectResponse(url=...)`,
  `request.url_for(...)`).
- Rutas parametrizadas (`/scenarios/{scenario_id}`).
- Allowlist explícita para páginas legítimamente terminales (callbacks
  externos, redirects de proveedores de pago, etc.).

**No cubre (YAGNI):**
- Links generados dinámicamente por JavaScript fuera de los atributos `hx-*`.
- Validar que el link sea visible (no `display:none`, no detrás de un permiso
  que el usuario nunca tendrá).
- Templates de partial HTMX (no son páginas completas, se inyectan en otro
  documento).
- Endpoints JSON (`/api/v1/...`) y endpoints que retornan `Response` o
  `RedirectResponse` puro.

## Decisiones de diseño

| Decisión | Elección | Razón |
|---|---|---|
| Cómo distinguir página vs partial | Inspeccionar el template renderizado: si la cadena de `{% extends %}` termina en `layouts/base.html`, es página | No requiere convención de nombres ni cambios en el código existente |
| Rutas parametrizadas | Convertir el path FastAPI a regex (`/x/{id}` → `^/x/[^/]+/?$`) y matchear contra cualquier link literal | Simple, no requiere metadata extra ni forzar `url_for` everywhere |
| Excepciones legítimas | Allowlist explícita en el test, con razón por entrada | Visible en code review, fácil de auditar, falla si la entrada queda obsoleta |
| Fuentes de link aceptadas | `href`, `hx-get/post/put/delete`, `url_for(...)` en templates; `RedirectResponse(url=...)` y `request.url_for(...)` en Python | Cubre todos los caminos reales de navegación en una app FastAPI + HTMX |

## Arquitectura

Dos archivos:
- `tests/test_no_orphan_pages.py` — el test "real" contra la app: una única
  assertion declarativa sobre las páginas de A_LCOH.
- `tests/test_orphan_pages_detector_unit.py` — unit tests del detector
  contra mini-fixtures controladas (router + templates dummy), para validar
  que la lógica de matching y de allowlist se comporta como se espera.

Sin nuevos helpers de producción, sin dependencias adicionales (el detector
usa solo `re`, `pathlib`, `dataclasses`, y la `app` ya importada).

### Componentes lógicos dentro del test

```
┌─────────────────────────────────┐
│ 1. PageCollector                │
│  - Itera app.routes             │
│  - Filtra GET HTMLResponse      │
│  - Para cada uno, encuentra el  │
│    template renderizado y       │
│    verifica que extienda        │
│    layouts/base.html            │
└──────────────┬──────────────────┘
               │
               ▼ list[PageRoute]
┌─────────────────────────────────┐
│ 2. LinkCollector                │
│  - Glob templates/**/*.html     │
│  - Glob app/**/*.py             │
│  - Regex extrae todos los       │
│    enlaces literales y          │
│    referencias url_for          │
└──────────────┬──────────────────┘
               │
               ▼ list[Link]
┌─────────────────────────────────┐
│ 3. Matcher                      │
│  - Cada PageRoute → regex       │
│  - Match contra Links por URL   │
│    literal o por endpoint name  │
└──────────────┬──────────────────┘
               │
               ▼ list[OrphanPage]
┌─────────────────────────────────┐
│ 4. AllowlistFilter              │
│  - Resta entradas conocidas     │
│  - Falla si allowlist tiene     │
│    entradas que ya no aplican   │
└──────────────┬──────────────────┘
               │
               ▼ Final assertion
```

### Estructuras de datos

```python
@dataclass(frozen=True)
class PageRoute:
    method: str                 # "GET"
    path: str                   # "/scenarios/{scenario_id}"
    endpoint_name: str          # "scenario_detail"
    router_file: str            # "app/routers/scenarios.py"
    line: int                   # 88
    template: str               # "scenarios/detail.html"

@dataclass(frozen=True)
class Link:
    source_file: str            # "app/templates/dashboard/index.html"
    line: int                   # 42
    raw: str                    # the exact matched substring
    target_kind: Literal["url", "endpoint_name"]
    target: str                 # "/scenarios/abc-123" or "scenario_detail"
```

### Detección de "página completa"

```python
def is_full_page_template(template_path: Path, templates_root: Path) -> bool:
    """Returns True iff the chain of {% extends %} eventually reaches
    layouts/base.html. Follows transitive extends up to N=10 levels to
    avoid infinite loops on malformed templates.
    """
```

Regex utilizado:
```python
EXTENDS_RE = re.compile(r'{%\s*extends\s+["\']([^"\']+)["\']\s*%}')
```

### Path → regex

```python
def path_to_regex(fastapi_path: str) -> re.Pattern[str]:
    # /scenarios/{id}/wizard/step{n} → ^/scenarios/[^/]+/wizard/step[^/]+/?$
    pattern = re.sub(r"\{[^}]+\}", r"[^/]+", fastapi_path)
    return re.compile(f"^{pattern}/?$")
```

### Extracción de links

Regex que se aplica al texto de cada archivo (HTML o Python):

| Fuente | Regex | Kind |
|---|---|---|
| HTML href | `href=["\']([^"\']+)["\']` | `url` |
| HTMX | `hx-(?:get\|post\|put\|delete)=["\']([^"\']+)["\']` | `url` |
| Jinja url_for | `url_for\(\s*["\']([^"\']+)["\']` | `endpoint_name` |
| Python RedirectResponse | `RedirectResponse\(\s*url\s*=\s*["\']([^"\']+)["\']` | `url` |
| Python request.url_for | `\.url_for\(\s*["\']([^"\']+)["\']` | `endpoint_name` |

URLs que empiezan con `http://`, `https://`, `mailto:`, `tel:`, `#`, `javascript:`, o `{{` (Jinja expression a evaluar) se descartan en este paso.

### Matcher

```python
def is_reachable(page: PageRoute, links: list[Link]) -> bool:
    page_re = path_to_regex(page.path)
    for link in links:
        if link.target_kind == "endpoint_name":
            if link.target == page.endpoint_name:
                return True
        else:  # url
            if page_re.match(link.target):
                return True
    return False
```

### Allowlist

```python
ALLOWED_ORPHANS: dict[str, str] = {
    # key: "{METHOD} {path}"
    # value: razón por la que esta página no tiene link interno
}
```

El test falla con:
- Páginas no en allowlist y sin link → "orphan pages detected"
- Entradas de allowlist que ya no corresponden a ninguna página → "stale
  allowlist entry"

## Mensaje de error pensado para diagnóstico

```
3 orphan page(s) detected — implemented but unreachable from UI:

  GET /account/api-keys
    → router: app/routers/account.py:130 (api_keys_page)
    → template: templates/account/api_keys.html
    → suggestion: add link in templates/account/index.html or in
                  templates/layouts/base.html navbar

  GET /admin/users/{user_id}
    → router: app/routers/admin.py:88 (admin_user_detail)
    → template: templates/admin/user_detail.html
    → suggestion: link from admin/users_list.html via
                  {{ url_for('admin_user_detail', user_id=u.id) }}

If a page is intentionally terminal (callback, external redirect target),
add it to ALLOWED_ORPHANS at the top of this test with a justification.
```

## Test plan

Casos a cubrir dentro del propio archivo de test:

| Caso | Comportamiento esperado |
|---|---|
| Página con link directo `href="/x"` | Pass |
| Página parametrizada con `href="/scenarios/abc-123"` | Pass (matchea regex) |
| Página accesible solo vía `{{ url_for('endpoint_name', ...) }}` | Pass (matchea por nombre) |
| Página alcanzada solo por `RedirectResponse(url="/x")` desde otro endpoint | Pass |
| Página huérfana real (sin ningún match) | **Fail** con mensaje claro |
| Página en allowlist sin link | Pass |
| Entrada en allowlist que ya no corresponde a un endpoint | **Fail** ("stale allowlist") |
| Partial HTMX sin link | Ignorado (no es página completa) |
| Endpoint JSON sin link | Ignorado |

Estos casos se materializan creando un mini-router y mini-templates en
`tests/fixtures/orphan_pages/` y ejecutando el detector contra ellos en
**unit tests separados** (`tests/test_orphan_pages_detector_unit.py`), así
el test principal contra la app real puede ser una única assertion
declarativa.

## Performance esperada

- Sin TestClient ni base de datos.
- Solo I/O local: parsing de ~13 routers + ~45 templates + extracción regex.
- Estimado: < 1 segundo.

## Riesgos y mitigaciones

| Riesgo | Mitigación |
|---|---|
| Endpoint construye TemplateResponse vía helper, no `templates.TemplateResponse(...)` directo | Imprimir lista de endpoints "GET HTMLResponse" que no pudieron asociar template, para revisar manualmente |
| Link generado por JS dinámico (fuera de hx-*) | Allowlist con razón explícita |
| Falsos positivos por hrefs en comentarios HTML | Se aceptan: agregar a allowlist o limpiar el comentario |
| Allowlist crece sin control | El test falla en entradas obsoletas, así que el ruido es autolimpiante |

## Out of scope (futuro, no en este test)

- Verificar que el link sea **visible** para el usuario que tiene permiso de
  acceder a la página (cruce con sistema de tiers/roles).
- Validar profundidad de navegación (cuántos clicks desde home).
- Detectar páginas con link pero sin contenido renderizado correctamente.
