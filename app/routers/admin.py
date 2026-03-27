"""Admin-only CRUD routes for catalysts, membranes, and tiers.

Cyclomatic complexity: see individual route functions.
Algorithmic complexity: all routes are O(N) where N is number of records.
"""
from __future__ import annotations

import uuid
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.dependencies.admin import require_admin
from app.models.catalyst import Catalyst
from app.models.membrane import Membrane
from app.models.tier import Tier
from app.models.user import User

router = APIRouter(prefix="/admin", tags=["admin"])
templates = Jinja2Templates(directory="app/templates")


# ---------------------------------------------------------------------------
# Dashboard
# ---------------------------------------------------------------------------
@router.get("/", response_class=HTMLResponse)
async def admin_dashboard(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    """Admin landing page with counts.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    catalysts = (await db.execute(select(Catalyst).order_by(Catalyst.name))).scalars().all()
    membranes = (await db.execute(select(Membrane).order_by(Membrane.name))).scalars().all()
    return templates.TemplateResponse("admin/dashboard.html", {
        "request": request, "user": user,
        "catalysts": catalysts, "membranes": membranes,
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
        raise HTTPException(status_code=404, detail="Catalyst not found")
    return templates.TemplateResponse("admin/catalyst_form.html", {
        "request": request, "user": user, "catalyst": cat, "is_new": False,
    })


@router.get("/catalysts/new", response_class=HTMLResponse)
async def new_catalyst_form(
    request: Request,
    user: User = Depends(require_admin),
) -> HTMLResponse:
    """Show create form for a new catalyst.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("admin/catalyst_form.html", {
        "request": request, "user": user, "catalyst": None, "is_new": True,
    })


@router.post("/catalysts/save", response_class=HTMLResponse)
async def save_catalyst(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update a catalyst from form data.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    form = await request.form()
    cat_id = form.get("catalyst_id")

    if cat_id:
        cat = await db.get(Catalyst, uuid.UUID(cat_id))
        if cat is None:
            raise HTTPException(status_code=404, detail="Catalyst not found")
    else:
        cat = Catalyst()
        db.add(cat)

    cat.name = form["name"]
    cat.exchange_current_298k = float(form["exchange_current_298k"])
    cat.hfr_growth_constant = float(form["hfr_growth_constant"])
    cat.initial_loading = float(form["initial_loading"])
    cat.peak_dissolution = float(form["peak_dissolution"])
    cat.contact_resistance = float(form["contact_resistance"])
    cat.exchange_current_inf_60c = float(form["exchange_current_inf_60c"])
    cat.potential_step_dissolution = float(form["potential_step_dissolution"])
    cat.shutdown_degradation_factor = float(form["shutdown_degradation_factor"])
    await db.commit()
    return RedirectResponse("/admin", status_code=303)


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
        raise HTTPException(status_code=404, detail="Catalyst not found")
    await db.delete(cat)
    await db.commit()
    return RedirectResponse("/admin", status_code=303)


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
        raise HTTPException(status_code=404, detail="Membrane not found")
    return templates.TemplateResponse("admin/membrane_form.html", {
        "request": request, "user": user, "membrane": mem, "is_new": False,
    })


@router.get("/membranes/new", response_class=HTMLResponse)
async def new_membrane_form(
    request: Request,
    user: User = Depends(require_admin),
) -> HTMLResponse:
    """Show create form for a new membrane.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(1)
    """
    return templates.TemplateResponse("admin/membrane_form.html", {
        "request": request, "user": user, "membrane": None, "is_new": True,
    })


@router.post("/membranes/save", response_class=HTMLResponse)
async def save_membrane(
    request: Request,
    user: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    """Create or update a membrane from form data.

    Parses FRR grid from repeating form fields (frr_temp_*, frr_cd_*, frr_val_*).

    Cyclomatic complexity: 4
    Algorithmic complexity: O(F) where F is number of FRR entries
    """
    form = await request.form()
    mem_id = form.get("membrane_id")

    if mem_id:
        mem = await db.get(Membrane, uuid.UUID(mem_id))
        if mem is None:
            raise HTTPException(status_code=404, detail="Membrane not found")
    else:
        mem = Membrane()
        db.add(mem)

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

    await db.commit()
    return RedirectResponse("/admin", status_code=303)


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
        raise HTTPException(status_code=404, detail="Membrane not found")
    await db.delete(mem)
    await db.commit()
    return RedirectResponse("/admin", status_code=303)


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
        raise HTTPException(status_code=404, detail="Tier not found")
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
        raise HTTPException(status_code=404, detail="Tier not found")
    form = await request.form()
    raw_scenarios = form.get("max_scenarios", "")
    raw_runs = form.get("max_runs_month", "")
    tier.slug = str(form["slug"])
    tier.name = str(form["name"])
    tier.price_usd_month = float(form.get("price_usd_month", 0.0))
    tier.rank = int(form["rank"])
    tier.max_scenarios = int(raw_scenarios) if raw_scenarios else None
    tier.max_runs_month = int(raw_runs) if raw_runs else None
    tier.is_active = is_active is not None
    await db.commit()
    return RedirectResponse(request.url_for("list_tiers"), status_code=303)
