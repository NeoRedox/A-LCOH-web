"""Detect FastAPI pages (full HTML pages) that are not linked from anywhere in
the UI. Pure-Python static analysis: no TestClient, no DB, no Jinja render.

Used by:
- tests/test_no_orphan_pages.py  (assertion against the real app)
- tests/test_orphan_pages_detector_unit.py  (unit tests on this module)

Design doc: docs/superpowers/specs/2026-05-12-orphan-pages-test-design.md
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

REPO_ROOT = Path(__file__).resolve().parents[1]
APP_DIR = REPO_ROOT / "app"
ROUTERS_DIR = APP_DIR / "routers"
TEMPLATES_DIR = APP_DIR / "templates"
BASE_LAYOUT = "layouts/base.html"


@dataclass(frozen=True)
class PageRoute:
    method: str
    path: str
    endpoint_name: str
    router_file: str
    line: int
    template: str


@dataclass(frozen=True)
class Link:
    source_file: str
    line: int
    raw: str
    target_kind: str  # "url" | "endpoint_name"
    target: str


# ---------------------------------------------------------------------------
# Regex set — kept as module constants so unit tests can import & assert them.
# ---------------------------------------------------------------------------
EXTENDS_RE = re.compile(r'{%\s*extends\s+["\']([^"\']+)["\']\s*%}')
HREF_RE = re.compile(r'href\s*=\s*["\']([^"\']+)["\']')
HX_RE = re.compile(r'hx-(?:get|post|put|delete)\s*=\s*["\']([^"\']+)["\']')
JINJA_URL_FOR_RE = re.compile(r'url_for\s*\(\s*["\']([^"\']+)["\']')
REDIRECT_RE = re.compile(
    r'RedirectResponse\s*\([^)]*?url\s*=\s*["\']([^"\']+)["\']',
    re.DOTALL,
)
PY_URL_FOR_RE = re.compile(r'\.url_for\s*\(\s*["\']([^"\']+)["\']')

_SKIP_URL_PREFIXES = (
    "http://",
    "https://",
    "mailto:",
    "tel:",
    "javascript:",
    "#",
    "{{",
)


# Cyclomatic complexity: 4
# Algorithmic complexity: O(1)
def _is_routable_url(target: str) -> bool:
    """True iff `target` looks like an internal URL that a route can match."""
    if not target:
        return False
    if not target.startswith("/"):
        return False
    return not any(target.startswith(p) for p in _SKIP_URL_PREFIXES)


# Cyclomatic complexity: 5
# Algorithmic complexity: O(depth) — chain of {% extends %} resolution
def is_full_page_template(
    template_rel: str,
    templates_root: Path,
    _depth: int = 0,
) -> bool:
    """Return True iff `template_rel` (relative to templates_root) eventually
    extends `layouts/base.html` through a chain of {% extends %} clauses.
    """
    if _depth > 10:
        return False
    if template_rel == BASE_LAYOUT:
        return True
    t = templates_root / template_rel
    if not t.exists():
        return False
    text = t.read_text(encoding="utf-8")
    m = EXTENDS_RE.search(text)
    if not m:
        return False
    return is_full_page_template(m.group(1), templates_root, _depth + 1)


# Cyclomatic complexity: 7
# Algorithmic complexity: O(N) where N = AST nodes in the function body
def _template_strings_in_function(
    func: ast.AsyncFunctionDef | ast.FunctionDef,
) -> list[str]:
    """Walk a function body and return every literal template name passed to
    TemplateResponse(...). Supports both positional and `name=` keyword form.
    """
    found: list[str] = []
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        is_template_response = (
            isinstance(node.func, ast.Attribute) and node.func.attr == "TemplateResponse"
        ) or (
            isinstance(node.func, ast.Name) and node.func.id == "TemplateResponse"
        )
        if not is_template_response:
            continue
        for a in node.args:
            if (
                isinstance(a, ast.Constant)
                and isinstance(a.value, str)
                and a.value.endswith(".html")
            ):
                found.append(a.value)
                break
        for kw in node.keywords:
            if (
                kw.arg == "name"
                and isinstance(kw.value, ast.Constant)
                and isinstance(kw.value.value, str)
            ):
                found.append(kw.value.value)
    return found


# Cyclomatic complexity: 4
# Algorithmic complexity: O(R) where R = routers + functions parsed
def _build_endpoint_template_map(
    routers_dir: Path,
) -> dict[str, tuple[str, str, int]]:
    """Parse every Python file under `routers_dir` and return a mapping of
    function name → (first_template_string, source_file_rel, line_number).
    """
    out: dict[str, tuple[str, str, int]] = {}
    for py in sorted(routers_dir.rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        try:
            tree = ast.parse(py.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            tpls = _template_strings_in_function(node)
            if tpls:
                out[node.name] = (
                    tpls[0],
                    str(py.relative_to(REPO_ROOT)),
                    node.lineno,
                )
    return out


# Cyclomatic complexity: 6
# Algorithmic complexity: O(R) where R = registered FastAPI routes
def collect_pages(
    app,  # FastAPI instance — typed as object to avoid hard import at module load
    routers_dir: Path = ROUTERS_DIR,
    templates_dir: Path = TEMPLATES_DIR,
) -> list[PageRoute]:
    """Return every GET route whose endpoint renders a full-page template
    (transitively extends layouts/base.html).
    """
    from starlette.routing import Route

    endpoint_templates = _build_endpoint_template_map(routers_dir)
    pages: list[PageRoute] = []
    for route in app.routes:
        if not isinstance(route, Route):
            continue
        if not route.methods or "GET" not in route.methods:
            continue
        name = getattr(route.endpoint, "__name__", None)
        if not name or name not in endpoint_templates:
            continue
        tpl, src, line = endpoint_templates[name]
        if not is_full_page_template(tpl, templates_dir):
            continue
        pages.append(
            PageRoute(
                method="GET",
                path=route.path,
                endpoint_name=name,
                router_file=src,
                line=line,
                template=tpl,
            )
        )
    return pages


# Cyclomatic complexity: 4
# Algorithmic complexity: O(1) on input length (regex-bounded)
def path_to_regex(fastapi_path: str) -> re.Pattern[str]:
    """Convert `/scenarios/{scenario_id}/wizard/step{n}` into a regex that
    matches any concrete URL with the path parameters filled in. Treats
    trailing slashes as optional in both directions: `/admin/` matches
    `href="/admin"` and vice versa.
    """
    p = fastapi_path
    if len(p) > 1 and p.endswith("/"):
        p = p[:-1]
    pattern = re.sub(r"\{[^}]+\}", r"[^/]+", p)
    return re.compile(f"^{pattern}/?$")


# Cyclomatic complexity: 9
# Algorithmic complexity: O(F + L) where F = files scanned, L = lines per file
def collect_links(
    templates_dir: Path = TEMPLATES_DIR,
    app_dir: Path = APP_DIR,
) -> list[Link]:
    """Walk templates and python source, extract every link reference."""
    links: list[Link] = []

    for html in sorted(templates_dir.rglob("*.html")):
        rel = str(html.relative_to(REPO_ROOT))
        for i, line in enumerate(
            html.read_text(encoding="utf-8").splitlines(), 1
        ):
            for m in HREF_RE.finditer(line):
                t = m.group(1)
                if _is_routable_url(t):
                    links.append(Link(rel, i, m.group(0), "url", t))
            for m in HX_RE.finditer(line):
                t = m.group(1)
                if _is_routable_url(t):
                    links.append(Link(rel, i, m.group(0), "url", t))
            for m in JINJA_URL_FOR_RE.finditer(line):
                links.append(
                    Link(rel, i, m.group(0), "endpoint_name", m.group(1))
                )

    for py in sorted(app_dir.rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        text = py.read_text(encoding="utf-8")
        rel = str(py.relative_to(REPO_ROOT))
        for m in REDIRECT_RE.finditer(text):
            t = m.group(1)
            if not _is_routable_url(t):
                continue
            line_no = text[: m.start()].count("\n") + 1
            links.append(Link(rel, line_no, m.group(0)[:120], "url", t))
        for i, line in enumerate(text.splitlines(), 1):
            for m in PY_URL_FOR_RE.finditer(line):
                links.append(
                    Link(rel, i, m.group(0), "endpoint_name", m.group(1))
                )

    return links


# Cyclomatic complexity: 5
# Algorithmic complexity: O(L) where L = total links
def is_reachable(page: PageRoute, links: Iterable[Link]) -> bool:
    """A page is reachable iff some link either:
    - has target_kind == 'endpoint_name' and target == page.endpoint_name, OR
    - has target_kind == 'url' and the URL matches the page path regex.
    """
    page_re = path_to_regex(page.path)
    for link in links:
        if link.target_kind == "endpoint_name" and link.target == page.endpoint_name:
            return True
        if link.target_kind == "url" and page_re.match(link.target):
            return True
    return False


# Cyclomatic complexity: 3
# Algorithmic complexity: O(P * L)
def find_orphans(
    pages: Iterable[PageRoute],
    links: Iterable[Link],
    allowlist: dict[str, str] | None = None,
) -> list[PageRoute]:
    """Return pages that have no inbound link and are NOT in the allowlist."""
    allowed = set(allowlist or {})
    links_list = list(links)
    return [
        p
        for p in pages
        if f"{p.method} {p.path}" not in allowed and not is_reachable(p, links_list)
    ]


# Cyclomatic complexity: 2
# Algorithmic complexity: O(A)
def find_stale_allowlist_entries(
    pages: Iterable[PageRoute],
    allowlist: dict[str, str],
) -> list[str]:
    """Return allowlist keys that no longer correspond to any page in the app."""
    page_keys = {f"{p.method} {p.path}" for p in pages}
    return sorted(set(allowlist) - page_keys)
