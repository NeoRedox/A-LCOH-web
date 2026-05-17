"""Unit tests for the orphan-page detector against controlled fixtures.

Validates parsing primitives (regex set, path_to_regex, extends chain
resolution, allowlist filtering) without depending on the real app.

Design doc: docs/superpowers/specs/2026-05-12-orphan-pages-test-design.md
"""
from __future__ import annotations

from pathlib import Path

from tests.orphan_pages_detector import (
    EXTENDS_RE,
    HREF_RE,
    HX_RE,
    JINJA_URL_FOR_RE,
    PY_URL_FOR_RE,
    REDIRECT_RE,
    Link,
    PageRoute,
    _is_routable_url,
    find_orphans,
    find_stale_allowlist_entries,
    is_full_page_template,
    is_reachable,
    path_to_regex,
)


# --- path_to_regex -------------------------------------------------------


def test_path_to_regex_static_path() -> None:
    rx = path_to_regex("/account/api-keys")
    assert rx.match("/account/api-keys")
    assert rx.match("/account/api-keys/")
    assert not rx.match("/account/api-keys/extra")
    assert not rx.match("/account")


def test_path_to_regex_single_param() -> None:
    rx = path_to_regex("/scenarios/{scenario_id}")
    assert rx.match("/scenarios/abc-123")
    assert rx.match("/scenarios/uuid-xyz/")
    assert not rx.match("/scenarios/")
    assert not rx.match("/scenarios/a/b")


def test_path_to_regex_multiple_params() -> None:
    rx = path_to_regex("/scenarios/{scenario_id}/wizard/step{n}")
    assert rx.match("/scenarios/abc-123/wizard/step1")
    assert rx.match("/scenarios/uuid/wizard/stepN/")
    assert not rx.match("/scenarios/abc/wizard/step1/extra")


def test_path_to_regex_trailing_slash_is_optional() -> None:
    # FastAPI path with trailing slash matches links without it (and vice versa)
    rx = path_to_regex("/admin/")
    assert rx.match("/admin")
    assert rx.match("/admin/")
    assert not rx.match("/admin/users")
    rx2 = path_to_regex("/admin")
    assert rx2.match("/admin")
    assert rx2.match("/admin/")


# --- _is_routable_url ----------------------------------------------------


def test_is_routable_url_accepts_internal_paths() -> None:
    assert _is_routable_url("/account")
    assert _is_routable_url("/scenarios/abc-123")


def test_is_routable_url_rejects_external_and_anchors() -> None:
    assert not _is_routable_url("https://example.com")
    assert not _is_routable_url("http://example.com")
    assert not _is_routable_url("mailto:a@b.com")
    assert not _is_routable_url("tel:+12345")
    assert not _is_routable_url("javascript:void(0)")
    assert not _is_routable_url("#anchor")
    assert not _is_routable_url("{{ url_for('x') }}")
    assert not _is_routable_url("")
    assert not _is_routable_url("relative/path")


# --- Regex extraction ----------------------------------------------------


def test_href_regex_double_and_single_quotes() -> None:
    assert HREF_RE.search('<a href="/x">').group(1) == "/x"
    assert HREF_RE.search("<a href='/y'>").group(1) == "/y"


def test_hx_regex_methods() -> None:
    for verb in ("get", "post", "put", "delete"):
        assert HX_RE.search(f'<div hx-{verb}="/api">').group(1) == "/api"


def test_jinja_url_for_regex() -> None:
    m = JINJA_URL_FOR_RE.search("{{ url_for('account_page') }}")
    assert m is not None
    assert m.group(1) == "account_page"


def test_py_url_for_regex() -> None:
    m = PY_URL_FOR_RE.search("return request.url_for('account_page')")
    assert m is not None
    assert m.group(1) == "account_page"


def test_redirect_response_multiline() -> None:
    src = """
    return RedirectResponse(
        url="/billing/upgrade",
        status_code=303,
    )
    """
    m = REDIRECT_RE.search(src)
    assert m is not None
    assert m.group(1) == "/billing/upgrade"


def test_extends_regex() -> None:
    m = EXTENDS_RE.search('{% extends "layouts/base.html" %}')
    assert m is not None
    assert m.group(1) == "layouts/base.html"


# --- is_full_page_template ----------------------------------------------


def test_is_full_page_template_direct_extends(tmp_path: Path) -> None:
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "base.html").write_text("<html></html>")
    (tmp_path / "page.html").write_text('{% extends "layouts/base.html" %}')
    assert is_full_page_template("page.html", tmp_path)


def test_is_full_page_template_transitive_extends(tmp_path: Path) -> None:
    (tmp_path / "layouts").mkdir()
    (tmp_path / "layouts" / "base.html").write_text("<html></html>")
    (tmp_path / "layouts" / "wide.html").write_text(
        '{% extends "layouts/base.html" %}'
    )
    (tmp_path / "page.html").write_text('{% extends "layouts/wide.html" %}')
    assert is_full_page_template("page.html", tmp_path)


def test_is_full_page_template_partial_is_not_full(tmp_path: Path) -> None:
    (tmp_path / "partial.html").write_text("<div>fragment</div>")
    assert not is_full_page_template("partial.html", tmp_path)


def test_is_full_page_template_missing_file(tmp_path: Path) -> None:
    assert not is_full_page_template("nonexistent.html", tmp_path)


def test_is_full_page_template_cycle_is_handled(tmp_path: Path) -> None:
    # a.html extends b.html, b.html extends a.html → infinite loop guard
    (tmp_path / "a.html").write_text('{% extends "b.html" %}')
    (tmp_path / "b.html").write_text('{% extends "a.html" %}')
    assert not is_full_page_template("a.html", tmp_path)


# --- is_reachable + find_orphans ----------------------------------------


def _page(path: str, endpoint: str = "x") -> PageRoute:
    return PageRoute(
        method="GET",
        path=path,
        endpoint_name=endpoint,
        router_file="app/routers/fake.py",
        line=1,
        template="fake.html",
    )


def _url_link(target: str) -> Link:
    return Link("t.html", 1, f'href="{target}"', "url", target)


def _name_link(target: str) -> Link:
    return Link("t.html", 1, f"url_for('{target}')", "endpoint_name", target)


def test_is_reachable_via_literal_url() -> None:
    p = _page("/account/api-keys")
    assert is_reachable(p, [_url_link("/account/api-keys")])


def test_is_reachable_via_parametrized_url() -> None:
    p = _page("/scenarios/{scenario_id}")
    assert is_reachable(p, [_url_link("/scenarios/abc-123")])


def test_is_reachable_via_url_for_endpoint_name() -> None:
    p = _page("/scenarios/{scenario_id}", endpoint="scenario_detail")
    assert is_reachable(p, [_name_link("scenario_detail")])


def test_is_reachable_returns_false_without_match() -> None:
    p = _page("/account/api-keys")
    assert not is_reachable(p, [_url_link("/other")])


def test_find_orphans_excludes_allowlisted() -> None:
    pages = [_page("/orphan"), _page("/linked")]
    links = [_url_link("/linked")]
    orphans = find_orphans(pages, links, allowlist={"GET /orphan": "ok"})
    assert orphans == []


def test_find_orphans_returns_real_orphan() -> None:
    pages = [_page("/orphan", endpoint="orphan_page")]
    links: list[Link] = []
    orphans = find_orphans(pages, links, allowlist={})
    assert [o.path for o in orphans] == ["/orphan"]


def test_find_stale_allowlist_entries() -> None:
    pages = [_page("/exists")]
    stale = find_stale_allowlist_entries(
        pages,
        allowlist={"GET /exists": "ok", "GET /gone": "no longer present"},
    )
    assert stale == ["GET /gone"]
