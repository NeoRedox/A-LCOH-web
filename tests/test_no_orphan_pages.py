"""Architecture test: every implemented HTML page must be reachable from the UI.

A page is "reachable" if at least one href, hx-{get,post,put,delete}, url_for,
or RedirectResponse anywhere in the codebase points to it.

If a page is intentionally terminal (OAuth callback, external redirect
landing, etc.), add it to ALLOWED_ORPHANS below with a one-line justification.

Design doc: docs/superpowers/specs/2026-05-12-orphan-pages-test-design.md
"""
from __future__ import annotations

from app.main import app

from tests.orphan_pages_detector import (
    collect_links,
    collect_pages,
    find_orphans,
    find_stale_allowlist_entries,
)


# Map "{METHOD} {path}" -> reason. Each entry must include a *real* reason —
# the test fails on stale entries, so don't add anything you aren't sure is
# legitimately terminal.
#
# Two categories of entries:
#   - "external-redirect": page is reached only by an external service
#     redirecting the browser back to us (OAuth callback, payment provider
#     return URL, etc.). Permanently terminal by design.
#   - "TODO surface in UI": page is implemented but not yet linked from the
#     application. Should be removed from this allowlist once a link is
#     added; the test will then fail as a stale-entry reminder.
ALLOWED_ORPHANS: dict[str, str] = {
    "GET /billing/success": (
        "external-redirect: Stripe success_url, browser is redirected back "
        "here after checkout completion."
    ),
    "GET /billing/cancel": (
        "external-redirect: Stripe cancel_url, browser is redirected back "
        "here after the user cancels checkout."
    ),
}


# Cyclomatic complexity: 5
# Algorithmic complexity: O(P * L) where P=pages, L=links
def test_no_orphan_pages() -> None:
    pages = collect_pages(app)
    links = collect_links()
    orphans = find_orphans(pages, links, ALLOWED_ORPHANS)
    stale = find_stale_allowlist_entries(pages, ALLOWED_ORPHANS)

    errors: list[str] = []

    if orphans:
        lines = [
            "Orphan page(s) detected — implemented but unreachable from UI:",
            "",
        ]
        for p in orphans:
            lines.append(f"  {p.method} {p.path}")
            lines.append(f"    -> router: {p.router_file}:{p.line} ({p.endpoint_name})")
            lines.append(f"    -> template: app/templates/{p.template}")
            lines.append("")
        lines.append(
            "If a page is intentionally terminal (callback, external redirect "
            "target),"
        )
        lines.append(
            "add it to ALLOWED_ORPHANS at the top of this test with a "
            "justification."
        )
        errors.append("\n".join(lines))

    if stale:
        errors.append(
            "Stale ALLOWED_ORPHANS entries (no longer match any page): "
            + ", ".join(stale)
        )

    assert not errors, "\n\n".join(errors)
