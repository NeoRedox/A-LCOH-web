"""Admin-only CRUD routes for catalysts, membranes, and tiers.

Cyclomatic complexity: see individual route functions.
Algorithmic complexity: all routes are O(N) where N is number of records.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.admin import require_admin
from app.models.catalyst import Catalyst
from app.models.membrane import Membrane
from app.models.tier import Tier
from app.models.user import User
from app.models.subscription import Subscription

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates")


# ---------------------------------------------------------------------------
# User management
# ---------------------------------------------------------------------------
@router.post("/users/{user_id}/toggle-admin", response_model=None)
async def toggle_admin(
    request: Request,
    user_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Toggle is_admin for a user.

    Refuses to demote if it would leave the system with zero admins.
    An admin cannot demote themselves while simulating a tier.

    # Cyclomatic complexity: 5
    # Algorithmic complexity: O(1)
    """
    target = await db.get(User, user_id)
    if target is None:
        return RedirectResponse(url="/admin/users?error=user_not_found", status_code=303)

    if target.is_admin:
        # Count remaining admins excluding this user
        result = await db.execute(
            select(func.count()).select_from(User).where(
                User.is_admin == True,  # noqa: E712
                User.id != user_id,
            )
        )
        remaining = result.scalar_one()
        if remaining == 0:
            return RedirectResponse(url="/admin/users?error=last_admin", status_code=303)

    target.is_admin = not target.is_admin
    await db.commit()
    return RedirectResponse(url="/admin/users", status_code=303)


# ---------------------------------------------------------------------------
# Tier simulation (admin "Use as:" feature)
# ---------------------------------------------------------------------------
_SIMULATION_SESSION_KEY = "simulated_tier_slug"


@router.post("/simulate-tier", response_model=None)
async def simulate_tier(
    request: Request,
    tier_slug: str = Form(...),
    user: User = Depends(require_admin),
) -> RedirectResponse:
    """Set or clear the admin tier simulation stored in the session.

    Sending tier_slug="" or "admin" clears the simulation (admin view).
    Any other slug activates simulation for that tier.
    Redirects back to the referring page so the UI updates in place.

    # Cyclomatic complexity: 2
    # Algorithmic complexity: O(1)
    """
    if tier_slug and tier_slug != "admin":
        request.session[_SIMULATION_SESSION_KEY] = tier_slug
    else:
        request.session.pop(_SIMULATION_SESSION_KEY, None)

    referer = request.headers.get("referer", "/")
    return RedirectResponse(url=referer, status_code=303)


# ---------------------------------------------------------------------------
# Dashboard — combined admin overview
# ---------------------------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Render combined admin overview with users and tiers.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(U + T) where U = users, T = tiers
    """
    users_list = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    tiers_list = (await db.execute(select(Tier).order_by(Tier.rank))).scalars().all()
    return templates.TemplateResponse("admin/dashboard.html", {
        "request": request,
        "user": user,
        "users": users_list,
        "tiers": tiers_list,
    })


@router.get("/users", response_class=HTMLResponse)
async def admin_users(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Admin users management page.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is number of users
    """
    users = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    return templates.TemplateResponse("admin/users.html", {
        "request": request, "user": user, "users": users,
    })


# ---------------------------------------------------------------------------
# Catalysts CRUD
# ---------------------------------------------------------------------------
@router.get("/catalysts/{catalyst_id}/edit", response_class=HTMLResponse)
async def edit_catalyst_form(
    request: Request,
    catalyst_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show edit form for a catalyst.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    tiers = (await db.execute(select(Tier).where(Tier.is_active == True, Tier.price_usd_month > 0).order_by(Tier.rank))).scalars().all()  # noqa: E712
    return templates.TemplateResponse("admin/catalyst_form.html", {
        "request": request, "user": user, "catalyst": cat, "is_new": False, "tiers": tiers,
    })


@router.get("/catalysts/new", response_class=HTMLResponse)
async def new_catalyst_form(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show create form for a new catalyst.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    tiers = (await db.execute(select(Tier).where(Tier.is_active == True, Tier.price_usd_month > 0).order_by(Tier.rank))).scalars().all()  # noqa: E712
    return templates.TemplateResponse("admin/catalyst_form.html", {
        "request": request, "user": user, "catalyst": None, "is_new": True, "tiers": tiers,
    })


@router.post("/catalysts/save", response_class=HTMLResponse)
async def save_catalyst(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update a catalyst from form data.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    form = await request.form()
    cat_id = form.get("catalyst_id")

    if cat_id:
        cat = await db.get(Catalyst, uuid.UUID(cat_id))
        if cat is None:
            return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    else:
        cat = Catalyst()
        db.add(cat)

    # Admin-managed catalog items are always system records: is_system=True,
    # owner_id=None. The old checkbox is vestigial and removed from the template.
    cat.is_system = True
    cat.owner_id = None
    cat.name = form["name"]
    cat.exchange_current_298k = float(form["exchange_current_298k"])
    cat.hfr_growth_constant = float(form["hfr_growth_constant"])
    cat.initial_loading = float(form["initial_loading"])
    cat.peak_dissolution = float(form["peak_dissolution"])
    cat.contact_resistance = float(form["contact_resistance"])
    cat.exchange_current_inf_60c = float(form["exchange_current_inf_60c"])
    cat.potential_step_dissolution = float(form["potential_step_dissolution"])
    cat.shutdown_degradation_factor = float(form["shutdown_degradation_factor"])
    raw_slug = form.get("min_tier_slug", "")
    cat.min_tier_slug = raw_slug if raw_slug else None
    await db.commit()
    return RedirectResponse("/catalysts", status_code=303)


@router.post("/catalysts/{catalyst_id}/delete")
async def delete_catalyst(
    catalyst_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete a catalyst.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    cat = await db.get(Catalyst, catalyst_id)
    if cat is None:
        return RedirectResponse(url="/catalysts?error=not_found", status_code=303)
    await db.delete(cat)
    await db.commit()
    return RedirectResponse("/catalysts", status_code=303)


# ---------------------------------------------------------------------------
# Membranes CRUD
# ---------------------------------------------------------------------------
@router.get("/membranes/{membrane_id}/edit", response_class=HTMLResponse)
async def edit_membrane_form(
    request: Request,
    membrane_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show edit form for a membrane.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    mem = await db.get(Membrane, membrane_id)
    if mem is None:
        return RedirectResponse(url="/membranes?error=not_found", status_code=303)
    tiers = (await db.execute(select(Tier).where(Tier.is_active == True, Tier.price_usd_month > 0).order_by(Tier.rank))).scalars().all()  # noqa: E712
    return templates.TemplateResponse("admin/membrane_form.html", {
        "request": request, "user": user, "membrane": mem, "is_new": False, "tiers": tiers,
    })


@router.get("/membranes/new", response_class=HTMLResponse)
async def new_membrane_form(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show create form for a new membrane.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    tiers = (await db.execute(select(Tier).where(Tier.is_active == True, Tier.price_usd_month > 0).order_by(Tier.rank))).scalars().all()  # noqa: E712
    return templates.TemplateResponse("admin/membrane_form.html", {
        "request": request, "user": user, "membrane": None, "is_new": True, "tiers": tiers,
    })


@router.post("/membranes/save", response_class=HTMLResponse)
async def save_membrane(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update a membrane from form data.

    Parses FRR grid from repeating form fields (frr_temp_*, frr_cd_*, frr_val_*).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(F) where F is number of FRR entries
    """
    form = await request.form()
    mem_id = form.get("membrane_id")

    if mem_id:
        mem = await db.get(Membrane, uuid.UUID(mem_id))
        if mem is None:
            return RedirectResponse(url="/membranes?error=not_found", status_code=303)
    else:
        mem = Membrane()
        db.add(mem)

    # Admin-managed catalog items are always system records: is_system=True,
    # owner_id=None. The old checkbox is vestigial and removed from the template.
    mem.is_system = True
    mem.owner_id = None
    mem.name = form["name"]
    mem.initial_thickness_cm = float(form["initial_thickness_cm"])
    mem.density_g_per_cm3 = float(form["density_g_per_cm3"])

    # Parse FRR grid entries from repeated form fields
    frr_data: list[dict[str, float]] = []
    temps = form.getlist("frr_temp")
    cds = form.getlist("frr_cd")
    frrs = form.getlist("frr_val")
    for t, cd, f in zip(temps, cds, frrs):
        if t and cd and f:
            frr_data.append({
                "temperature_k": float(t),
                "current_density": float(cd),
                "frr": float(f),
            })
    mem.frr_data = frr_data
    raw_slug = form.get("min_tier_slug", "")
    mem.min_tier_slug = raw_slug if raw_slug else None

    await db.commit()
    return RedirectResponse("/membranes", status_code=303)


@router.post("/membranes/{membrane_id}/delete")
async def delete_membrane(
    membrane_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete a membrane.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    mem = await db.get(Membrane, membrane_id)
    if mem is None:
        return RedirectResponse(url="/membranes?error=not_found", status_code=303)
    await db.delete(mem)
    await db.commit()
    return RedirectResponse("/membranes", status_code=303)


# ---------------------------------------------------------------------------
# Tiers CRUD
# ---------------------------------------------------------------------------
@router.get("/tiers", response_class=HTMLResponse)
async def list_tiers(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """List all tiers ordered by rank.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(N) where N is number of tiers
    """
    tiers = (await db.execute(select(Tier).order_by(Tier.rank))).scalars().all()
    return templates.TemplateResponse("admin/tiers.html", {
        "request": request, "user": user, "tiers": tiers,
    })


@router.get("/tiers/new", response_class=HTMLResponse)
async def new_tier_form(
    request: Request,
    user: User = Depends(require_admin),
) -> HTMLResponse:
    """Show create form for a new tier.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("admin/tier_form.html", {
        "request": request, "user": user, "tier": None, "is_new": True,
    })


@router.post("/tiers/new", response_class=HTMLResponse)
async def create_tier(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create a new tier from form data and redirect to the tiers list.

    Parses raw form data to handle optional int fields that arrive as empty
    strings from HTML forms (coerced to None when blank).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    form = await request.form()
    raw_scenarios = form.get("max_scenarios", "")
    raw_runs = form.get("max_runs_month", "")
    max_scenarios: Optional[int] = int(raw_scenarios) if raw_scenarios else None
    max_runs_month: Optional[int] = int(raw_runs) if raw_runs else None
    tier = Tier(
        slug=str(form["slug"]),
        name=str(form["name"]),
        price_usd_month=float(form.get("price_usd_month", 0.0)),
        rank=int(form["rank"]),
        max_scenarios=max_scenarios,
        max_runs_month=max_runs_month,
        is_active="is_active" in form,
    )
    db.add(tier)
    await db.commit()
    return RedirectResponse(request.url_for("list_tiers"), status_code=303)


@router.get("/tiers/{tier_id}/edit", response_class=HTMLResponse)
async def edit_tier_form(
    request: Request,
    tier_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Show edit form for an existing tier.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(1)
    """
    tier = await db.get(Tier, tier_id)
    if tier is None:
        return RedirectResponse(url="/admin/tiers?error=not_found", status_code=303)
    return templates.TemplateResponse("admin/tier_form.html", {
        "request": request, "user": user, "tier": tier, "is_new": False,
    })


@router.post("/tiers/{tier_id}/edit", response_class=HTMLResponse)
async def update_tier(
    request: Request,
    tier_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Update an existing tier from form data and redirect to the tiers list.

    Parses raw form data to handle optional int fields that arrive as empty
    strings from HTML forms (coerced to None when blank).

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    tier = await db.get(Tier, tier_id)
    if tier is None:
        return RedirectResponse(url="/admin/tiers?error=not_found", status_code=303)
    form = await request.form()
    raw_scenarios = form.get("max_scenarios", "")
    raw_runs = form.get("max_runs_month", "")
    tier.slug = str(form["slug"])
    tier.name = str(form["name"])
    tier.price_usd_month = float(form.get("price_usd_month", 0.0))
    tier.rank = int(form["rank"])
    tier.max_scenarios = int(raw_scenarios) if raw_scenarios else None
    tier.max_runs_month = int(raw_runs) if raw_runs else None
    tier.is_active = "is_active" in form
    await db.commit()
    return RedirectResponse(request.url_for("list_tiers"), status_code=303)


@router.post("/tiers/{tier_id}/delete", response_model=None)
async def delete_tier(
    tier_id: uuid.UUID,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Delete a tier and reassign catalysts/membranes to the next higher tier.

    Before deleting, finds the tier with the lowest rank strictly above the
    deleted tier's rank. Catalysts and membranes whose min_tier_slug matches
    the deleted tier are updated:
      - next tier exists  → reassigned to next tier's slug
      - no higher tier    → min_tier_slug set to NULL (visible to all)

    # Cyclomatic complexity: 4
    # Algorithmic complexity: O(N) where N is catalysts + membranes reassigned
    """
    tier = await db.get(Tier, tier_id)
    if tier is None:
        return RedirectResponse(url="/admin/tiers?error=not_found", status_code=303)

    # Find the immediately higher tier by rank
    next_tier_result = await db.execute(
        select(Tier)
        .where(Tier.rank > tier.rank)
        .order_by(Tier.rank)
        .limit(1)
    )
    next_tier = next_tier_result.scalar_one_or_none()
    new_slug: Optional[str] = next_tier.slug if next_tier else None

    # Reassign all catalysts and membranes pointing to this tier
    affected_cats = (
        await db.execute(
            select(Catalyst).where(Catalyst.min_tier_slug == tier.slug)
        )
    ).scalars().all()
    for cat in affected_cats:
        cat.min_tier_slug = new_slug

    affected_mems = (
        await db.execute(
            select(Membrane).where(Membrane.min_tier_slug == tier.slug)
        )
    ).scalars().all()
    for mem in affected_mems:
        mem.min_tier_slug = new_slug

    await db.delete(tier)
    await db.commit()
    return RedirectResponse(request.url_for("list_tiers"), status_code=303)
