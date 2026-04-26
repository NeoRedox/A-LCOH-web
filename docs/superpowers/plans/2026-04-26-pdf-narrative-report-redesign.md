# PDF Narrative Report Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Rewrite `app/templates/pdf/report.tex` to embed Roberto Diaz's narrative paragraphs around the existing KPI codeblocks, paginate cleanly with `longtable` for the 264-row BOP streams table, and add a Pillow-composed Plant Flow Diagram annotated with live scenario values — without touching the scientific engine or output extractor.

**Architecture:** Three layers: (1) a new `plant_diagram_service.py` that composes the PFD using PIL over a static base PNG; (2) two helpers in `pdf_service.py` that load the `bop_streams.json` artifact and compute PFD inputs; (3) a section-by-section rewrite of `report.tex` with sans-serif codeblocks, `longtable` for the BOP streams, `\needspace` for small tables, and an "Additional Diagnostic Charts" appendix for the 5 charts our engine generates beyond Roberto's reference.

**Tech Stack:** Python 3.12, FastAPI, Jinja2 (custom LaTeX-safe environment), Pillow 11.x, pdflatex, pytest 8.3.

**Reference spec:** `docs/superpowers/specs/2026-04-26-pdf-narrative-report-redesign.md`
**Reference notebook (Roberto):** `docs/reference_code/A-LCOH-software-2/LCOH-v1.5-40-local.ipynb`

---

## File Structure

| Path | Action | Responsibility |
|---|---|---|
| `requirements.txt` | Modify | Add `Pillow==11.*` (currently transitive via matplotlib; per CLAUDE.md must be declared if used directly) |
| `app/templates/pdf/PEMPFD1.png` | Create | Base PFD diagram (1700×1170) — copy from reference |
| `app/templates/pdf/Calicat-PFD.png` | Create | Calicat brand overlay — copy from reference |
| `app/templates/pdf/report.tex` | Major rewrite | LaTeX template with narrative + sans-serif codeblocks + longtable BOP + appendix |
| `app/services/plant_diagram_service.py` | Create | PIL-based PFD composition: text overlays + streams table + logo overlay + border |
| `app/services/pdf_service.py` | Modify | Extract `_render_template()`; add `_load_bop_streams()`, `_compute_pfd_inputs()`, hook PFD into `generate_pdf()` |
| `tests/test_plant_diagram_service.py` | Create | Unit tests for PFD composition |
| `tests/test_pdf_service.py` | Modify | Add tests for new helpers + template-render smoke test |

---

## Task 1: Setup — Pillow dependency, PFD assets, baseline

**Files:**
- Modify: `requirements.txt`
- Create: `app/templates/pdf/PEMPFD1.png` (copied)
- Create: `app/templates/pdf/Calicat-PFD.png` (copied)

- [ ] **Step 1.1: Run baseline tests to confirm current state is green**

```bash
cd /srv/docker/admin/A_LCOH
docker compose exec app pytest tests/test_pdf_service.py -v 2>&1 | tail -20
```

Expected: 3 tests pass (`test_generate_pdf_is_async`, `test_latex_template_exists`, `test_latex_escape_function`).

If the project is not running in Docker for tests, fall back to `pytest tests/test_pdf_service.py -v` from the repo root.

- [ ] **Step 1.2: Add Pillow to requirements.txt**

Open `requirements.txt` and add the following line in alphabetical order (after `pandas==2.2.*`, before `pyarrow==18.*`):

```
Pillow==11.*
```

- [ ] **Step 1.3: Install Pillow**

```bash
docker compose exec app pip install -r requirements.txt 2>&1 | tail -3
```

Expected: `Pillow-11.X.X` appears in the install output OR "Requirement already satisfied" if matplotlib already pulled it.

Verify import works:

```bash
docker compose exec app python -c "from PIL import Image, ImageDraw, ImageFont; print(Image.__version__)"
```

Expected: prints `11.X.X` with no traceback.

- [ ] **Step 1.4: Copy PFD assets**

```bash
cp "/srv/docker/admin/A_LCOH/docs/reference_code/A-LCOH-software-2/Rendering Templates/PEMPFD1.png" \
   /srv/docker/admin/A_LCOH/app/templates/pdf/PEMPFD1.png

cp "/srv/docker/admin/A_LCOH/docs/reference_code/A-LCOH-software-2/Rendering Templates/Calicat-PFD.png" \
   /srv/docker/admin/A_LCOH/app/templates/pdf/Calicat-PFD.png

ls -la /srv/docker/admin/A_LCOH/app/templates/pdf/
```

Expected: 4 files present — `calicat_logo.png`, `PEMPFD1.png`, `Calicat-PFD.png`, `report.tex`.

- [ ] **Step 1.5: Re-run tests to confirm no regression**

```bash
docker compose exec app pytest tests/test_pdf_service.py -v 2>&1 | tail -10
```

Expected: same 3 tests pass.

- [ ] **Step 1.6: Commit**

```bash
git add requirements.txt app/templates/pdf/PEMPFD1.png app/templates/pdf/Calicat-PFD.png
git commit -m "$(cat <<'EOF'
chore: add Pillow dep and PFD asset PNGs for plant diagram

Pillow is transitively present via matplotlib but per CLAUDE.md must
be declared explicitly when used directly. PEMPFD1.png and
Calicat-PFD.png are the static base + brand overlay copied verbatim
from the reference notebook's Rendering Templates directory.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 2: Refactor — extract `_render_template()` helper

**Files:**
- Modify: `app/services/pdf_service.py` (extract render logic from `generate_pdf`)
- Test: `tests/test_pdf_service.py` (add unit test)

**Why:** The current `generate_pdf` does template render + pdflatex compile + cleanup in one function. To TDD template changes (Tasks 9–16), we need to render WITHOUT compiling so we can assert on the rendered string.

- [ ] **Step 2.1: Write failing test**

Add to `tests/test_pdf_service.py`:

```python
def test_render_template_returns_string_with_substituted_vars() -> None:
    """_render_template should substitute Jinja vars and return raw LaTeX string."""
    from app.services.pdf_service import _render_template

    template_vars = {
        "scenario_name": "Test Scenario",
        "session_name": "Test Session",
        "method_version": "1.0.0",
        "report_date": "2026-04-26",
        "final_lcoh": "5.00",
        "final_capex": "3,133,800",
        "final_h2_production": "156,016",
        "final_efficiency": "46.71",
        "charts": {},
        "humanize": lambda k: k.replace("_", " ").title(),
        "format_number": lambda v: str(v),
        "discount_rate": 0.08,
        "hydrogen_price_usd_per_kg": 15.0,
        "total_electrode_area_cm2": 1000.0,
        "step1_summary": None,
        "step2_summary": None,
        "step3_summary": None,
        "step4_summary": None,
        "step5_summary": None,
        "step6_summary": None,
    }

    rendered = _render_template(template_vars)

    assert isinstance(rendered, str)
    assert "Test Scenario" in rendered
    assert "2026-04-26" in rendered
    assert r"\documentclass" in rendered
```

- [ ] **Step 2.2: Run test, confirm it fails**

```bash
docker compose exec app pytest tests/test_pdf_service.py::test_render_template_returns_string_with_substituted_vars -v 2>&1 | tail -10
```

Expected: `ImportError` or `AttributeError: module 'app.services.pdf_service' has no attribute '_render_template'`.

- [ ] **Step 2.3: Extract `_render_template` from `generate_pdf`**

Open `app/services/pdf_service.py`. Add this function above `generate_pdf` (between `_format_number` and `generate_pdf`):

```python
def _render_template(template_vars: dict[str, Any]) -> str:
    """Render the report.tex Jinja2 template with the given variables.

    Pure function: no I/O, no side effects. Used by generate_pdf and by tests.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(L) where L is the length of the rendered output
    """
    template = _latex_env.get_template("report.tex")
    return template.render(**template_vars)
```

Then in `generate_pdf` (around line 316), replace:

```python
        # --- Render LaTeX ---
        template = _latex_env.get_template("report.tex")
        rendered_tex = template.render(**template_vars)
```

with:

```python
        # --- Render LaTeX ---
        rendered_tex = _render_template(template_vars)
```

- [ ] **Step 2.4: Run test, verify it passes**

```bash
docker compose exec app pytest tests/test_pdf_service.py::test_render_template_returns_string_with_substituted_vars -v 2>&1 | tail -10
```

Expected: PASS.

- [ ] **Step 2.5: Run full pdf_service test file to confirm no regression**

```bash
docker compose exec app pytest tests/test_pdf_service.py -v 2>&1 | tail -10
```

Expected: 4 tests pass.

- [ ] **Step 2.6: Commit**

```bash
git add app/services/pdf_service.py tests/test_pdf_service.py
git commit -m "$(cat <<'EOF'
refactor: extract _render_template from generate_pdf

Pure-function helper that takes template_vars and returns rendered
LaTeX string, no I/O. Enables substring assertions in tests for the
upcoming narrative template rewrite without invoking pdflatex.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 3: Create `plant_diagram_service.py` skeleton

**Files:**
- Create: `app/services/plant_diagram_service.py`
- Create: `tests/test_plant_diagram_service.py`

- [ ] **Step 3.1: Write failing test**

Create `tests/test_plant_diagram_service.py`:

```python
"""Tests for plant_diagram_service.py — Pillow-composed PFD."""
from __future__ import annotations

from pathlib import Path

import pytest


@pytest.fixture
def base_image_path() -> Path:
    """Path to the static PFD base PNG."""
    return Path("app/templates/pdf/PEMPFD1.png")


@pytest.fixture
def overlay_image_path() -> Path:
    """Path to the Calicat brand overlay PNG."""
    return Path("app/templates/pdf/Calicat-PFD.png")


@pytest.fixture
def sample_streams() -> list[dict]:
    """Minimal streams table (4 rows) for testing."""
    return [
        {"Stream": "S-101", "Components": "H2O", "Phase": "L",
         "Flow": "0.00", "Pressure": "1.0", "Temperature": "20"},
        {"Stream": "S-102", "Components": "H2O", "Phase": "L",
         "Flow": "5372.86", "Pressure": "1.5", "Temperature": "80"},
        {"Stream": "S-110", "Components": "H2", "Phase": "G",
         "Flow": "17.81", "Pressure": "30.0", "Temperature": "80"},
        {"Stream": "S-111", "Components": "O2", "Phase": "G",
         "Flow": "141.45", "Pressure": "1.5", "Temperature": "80"},
    ]


def test_generate_plant_diagram_creates_png_file(
    tmp_path: Path,
    base_image_path: Path,
    overlay_image_path: Path,
    sample_streams: list[dict],
) -> None:
    """generate_plant_diagram returns a Path to a non-empty PNG."""
    from app.services.plant_diagram_service import generate_plant_diagram

    out = generate_plant_diagram(
        base_image_path=base_image_path,
        overlay_image_path=overlay_image_path,
        n_stacks=10,
        n_cells_per_stack=80,
        max_power_kw=3482.0,
        capacity_factor=0.27,
        yearly_h2_ton=156.0,
        yearly_water_ton=1430.7,
        streams_at_peak=sample_streams,
        output_dir=tmp_path,
    )

    assert out.exists()
    assert out.suffix == ".png"
    assert out.stat().st_size > 1000   # non-empty PNG header at minimum
```

- [ ] **Step 3.2: Run test, confirm it fails**

```bash
docker compose exec app pytest tests/test_plant_diagram_service.py -v 2>&1 | tail -10
```

Expected: `ModuleNotFoundError: No module named 'app.services.plant_diagram_service'`.

- [ ] **Step 3.3: Create skeleton with minimal implementation**

Create `app/services/plant_diagram_service.py`:

```python
"""Plant Flow Diagram (PFD) composition service.

Composes an annotated PFD raster image using Pillow over a static base
PNG. Live scenario values (n_stacks, n_cells, peak power, capacity
factor, H2 generation, water consumption) are drawn as text overlays
at fixed pixel coordinates that match the reference notebook
(LCOH-v1.5-40-local.ipynb, cells around line 4554-4700).

Cyclomatic complexity: generate_plant_diagram = 2
Algorithmic complexity: O(P) where P is the pixel count of the base image
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image


def generate_plant_diagram(
    base_image_path: Path,
    overlay_image_path: Path,
    n_stacks: int,
    n_cells_per_stack: int,
    max_power_kw: float,
    capacity_factor: float,
    yearly_h2_ton: float,
    yearly_water_ton: float,
    streams_at_peak: list[dict],
    output_dir: Path,
) -> Path:
    """Compose annotated PFD PNG and return its filesystem path.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(P) where P is the pixel count of the base image
    """
    img = Image.open(base_image_path).convert("RGB")
    out_path = output_dir / "plant_diagram.png"
    img.save(out_path, format="PNG")
    return out_path
```

- [ ] **Step 3.4: Run test, verify it passes**

```bash
docker compose exec app pytest tests/test_plant_diagram_service.py -v 2>&1 | tail -10
```

Expected: PASS.

- [ ] **Step 3.5: Commit**

```bash
git add app/services/plant_diagram_service.py tests/test_plant_diagram_service.py
git commit -m "$(cat <<'EOF'
feat: plant_diagram_service skeleton with passing smoke test

Stub implementation copies the base image to output_dir. Subsequent
tasks add the text overlays, streams table draw helper, and Calicat
logo overlay to fully replicate the reference notebook's PFD output.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 4: PFD text annotations + logo + border

**Files:**
- Modify: `app/services/plant_diagram_service.py`
- Test: `tests/test_plant_diagram_service.py`

- [ ] **Step 4.1: Write failing test for annotated image differing from base**

Append to `tests/test_plant_diagram_service.py`:

```python
def test_pfd_image_differs_from_base_after_annotation(
    tmp_path: Path,
    base_image_path: Path,
    overlay_image_path: Path,
    sample_streams: list[dict],
) -> None:
    """Annotated PFD must differ from the raw base image (text was drawn)."""
    from app.services.plant_diagram_service import generate_plant_diagram

    out = generate_plant_diagram(
        base_image_path=base_image_path,
        overlay_image_path=overlay_image_path,
        n_stacks=10,
        n_cells_per_stack=80,
        max_power_kw=3482.0,
        capacity_factor=0.27,
        yearly_h2_ton=156.0,
        yearly_water_ton=1430.7,
        streams_at_peak=sample_streams,
        output_dir=tmp_path,
    )

    base_bytes = base_image_path.read_bytes()
    out_bytes = out.read_bytes()
    assert out_bytes != base_bytes, (
        "PFD output should differ from base image after annotation"
    )
```

- [ ] **Step 4.2: Run test, confirm it fails**

```bash
docker compose exec app pytest tests/test_plant_diagram_service.py::test_pfd_image_differs_from_base_after_annotation -v 2>&1 | tail -10
```

Expected: `AssertionError: PFD output should differ from base image after annotation` (current stub just copies the base).

- [ ] **Step 4.3: Implement full annotation logic**

Replace the contents of `app/services/plant_diagram_service.py` with:

```python
"""Plant Flow Diagram (PFD) composition service.

Composes an annotated PFD raster image using Pillow over a static base
PNG. Live scenario values (n_stacks, n_cells, peak power, capacity
factor, H2 generation, water consumption) are drawn as text overlays
at fixed pixel coordinates that match the reference notebook
(LCOH-v1.5-40-local.ipynb, cells around line 4554-4700).

Cyclomatic complexity:
    generate_plant_diagram = 4
    _resolve_font = 2
    _draw_table = 3
    _draw_text_with_bg = 1
Algorithmic complexity:
    generate_plant_diagram = O(P) where P is the pixel count of the base image
    _draw_table = O(R*C) where R, C are rows and columns
"""
from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

# Font sizes mirror the reference notebook (LCOH-v1.5-40-local.ipynb).
_TITLE_FONT_SIZE = 50
_LABEL_FONT_SIZE = 18
_TABLE_FONT_SIZE = 13
_DOTS_FONT_SIZE = 25
_COPYRIGHT_FONT_SIZE = 20

# Pixel coordinates (x, y) on PEMPFD1.png. Hard-coded to match the
# reference notebook so the overlays land on the correct visual elements.
_TITLE_XY = (75, 70)
_WATER_XY = (73, 565)
_POWER_XY = (73, 955)
_H2_XY = (1404, 410)
_DOTS_XY = (835, 900)
_COPYRIGHT_XY = (505, 1115)
_NSTACKS_XY = (809, 1007)
_NCELLS_XY = (975, 905)
_TABLE_XY = (1155, 625)
_LOGO_XY = (1420, 60)

_TABLE_COL_WIDTHS = [68, 80, 60, 75, 70, 70]
_TABLE_ROW_HEIGHT = 35

_BORDER_MARGIN = 18
_BORDER_WIDTH = 2

# Linux-friendly font path. matplotlib bundles DejaVuSans; fall back to
# PIL default if not found (overlays will still render, just plain font).
_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "DejaVuSans.ttf",
]


def _resolve_font(size: int) -> ImageFont.ImageFont:
    """Return a TrueType font of the given size, or PIL default on failure.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(F) where F is the number of font candidates
    """
    for candidate in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size=size)
        except (OSError, IOError):
            continue
    return ImageFont.load_default()


def _draw_text_with_bg(
    draw: ImageDraw.ImageDraw,
    xy: tuple[int, int],
    text: str,
    font: ImageFont.ImageFont,
    padding: int = 5,
) -> None:
    """Draw text with a white background rectangle behind it.

    Cyclomatic complexity: 1
    Algorithmic complexity: O(L) where L is the text length
    """
    x, y = xy
    left, top, right, bottom = draw.multiline_textbbox(xy, text, font=font)
    draw.rectangle(
        [left - padding, top - padding, right + padding, bottom + padding],
        fill="white",
    )
    draw.multiline_text(xy, text, fill="black", font=font)


def _draw_table(
    draw: ImageDraw.ImageDraw,
    top_left: tuple[int, int],
    table_data: list[dict],
    col_widths: list[int],
    row_height: int,
    font: ImageFont.ImageFont,
) -> None:
    """Draw a simple bordered table at top_left with the given data.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(R*C) where R, C are rows and columns
    """
    if not table_data:
        return
    columns = list(table_data[0].keys())

    x0, y0 = top_left
    # Header row
    x = x0
    for col, w in zip(columns, col_widths):
        draw.rectangle([x, y0, x + w, y0 + row_height], outline="black", fill="lightgrey")
        draw.text((x + 4, y0 + 8), col, fill="black", font=font)
        x += w

    # Data rows
    for r, row in enumerate(table_data, start=1):
        y = y0 + r * row_height
        x = x0
        for col, w in zip(columns, col_widths):
            draw.rectangle([x, y, x + w, y + row_height], outline="black", fill="white")
            draw.text((x + 4, y + 8), str(row.get(col, "")), fill="black", font=font)
            x += w


def generate_plant_diagram(
    base_image_path: Path,
    overlay_image_path: Path,
    n_stacks: int,
    n_cells_per_stack: int,
    max_power_kw: float,
    capacity_factor: float,
    yearly_h2_ton: float,
    yearly_water_ton: float,
    streams_at_peak: list[dict],
    output_dir: Path,
) -> Path:
    """Compose annotated PFD PNG and return its filesystem path.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(P) where P is the pixel count of the base image
    """
    img = Image.open(base_image_path).convert("RGB")
    draw = ImageDraw.Draw(img)

    title_font = _resolve_font(_TITLE_FONT_SIZE)
    label_font = _resolve_font(_LABEL_FONT_SIZE)
    table_font = _resolve_font(_TABLE_FONT_SIZE)
    dots_font = _resolve_font(_DOTS_FONT_SIZE)
    copyright_font = _resolve_font(_COPYRIGHT_FONT_SIZE)

    # Title (top-left, large)
    draw.text(_TITLE_XY, "Train 1- PFD: \nHydrogen Plant", fill="black", font=title_font)

    # Water consumption (left side)
    draw.text(
        _WATER_XY,
        f"■ Average water \n consumption: \n {yearly_water_ton:,.1f} Ton/year",
        fill="black",
        font=label_font,
    )

    # Peak power + capacity factor (bottom-left)
    max_power_mw = max_power_kw / 1000.0
    draw.text(
        _POWER_XY,
        f"■ Peak Power input \n generation: \n {max_power_mw:,.1f} MW \n Capacity factor : {capacity_factor}",
        fill="black",
        font=label_font,
    )

    # H2 generation (top-right)
    draw.text(
        _H2_XY,
        f"■ Average Hydrogen \n generation: \n {yearly_h2_ton:,.1f} Ton/year",
        fill="black",
        font=label_font,
    )

    # Stack/cell count labels with white background
    _draw_text_with_bg(draw, _NSTACKS_XY, f"{n_stacks} stacks", label_font)
    _draw_text_with_bg(draw, _NCELLS_XY, f"{n_cells_per_stack} cells", label_font)

    # Ellipsis between stack icons
    draw.text(_DOTS_XY, ". . . ", fill="black", font=dots_font)

    # Copyright
    draw.text(
        _COPYRIGHT_XY,
        "All outputs from the A-LCOH model are intellectual property of Calicat",
        fill="lightgrey",
        font=copyright_font,
    )

    # Streams table at top-right
    _draw_table(
        draw=draw,
        top_left=_TABLE_XY,
        table_data=streams_at_peak,
        col_widths=_TABLE_COL_WIDTHS,
        row_height=_TABLE_ROW_HEIGHT,
        font=table_font,
    )

    # Calicat logo overlay
    if overlay_image_path.exists():
        overlay = Image.open(overlay_image_path).convert("RGB")
        img.paste(overlay, _LOGO_XY)

    # Border
    img_w, img_h = img.size
    for i in range(_BORDER_WIDTH):
        draw.rectangle(
            [
                _BORDER_MARGIN - i,
                _BORDER_MARGIN - i,
                img_w - _BORDER_MARGIN + i,
                img_h - _BORDER_MARGIN + i,
            ],
            outline="black",
        )

    out_path = output_dir / "plant_diagram.png"
    img.save(out_path, format="PNG")
    return out_path
```

- [ ] **Step 4.4: Run all plant_diagram tests**

```bash
docker compose exec app pytest tests/test_plant_diagram_service.py -v 2>&1 | tail -15
```

Expected: 2 tests pass.

- [ ] **Step 4.5: Commit**

```bash
git add app/services/plant_diagram_service.py tests/test_plant_diagram_service.py
git commit -m "$(cat <<'EOF'
feat: PFD annotations — text overlays, streams table, logo, border

Ports the full PFD composition logic from the reference notebook
(LCOH-v1.5-40-local.ipynb, cells ~4554-4700) using Pillow. Pixel
coordinates and font sizes match the notebook 1:1. Font resolution
uses Linux-friendly DejaVuSans candidates with PIL default fallback
since arial.ttf is Windows-only.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 5: BOP streams artifact loader in `pdf_service.py`

**Files:**
- Modify: `app/services/pdf_service.py` (add `_load_bop_streams` async helper)
- Test: `tests/test_pdf_service.py`

- [ ] **Step 5.1: Write failing test using AsyncMock**

Append to `tests/test_pdf_service.py`:

```python
import json
import uuid
from unittest.mock import AsyncMock, patch

import pytest


@pytest.mark.asyncio
async def test_load_bop_streams_returns_dict_when_artifact_present() -> None:
    """_load_bop_streams parses bop_streams.json artifact bytes into a dict."""
    from app.services.pdf_service import _load_bop_streams

    fake_streams = {"0": [{"Stream": "S-101", "Flow": 0.0}]}
    fake_artifact = object()
    fake_bytes = json.dumps(fake_streams).encode("utf-8")

    with patch(
        "app.services.pdf_service.load_artifact_by_type",
        new=AsyncMock(return_value=(fake_artifact, fake_bytes)),
    ):
        result = await _load_bop_streams(db=AsyncMock(), scenario_id=uuid.uuid4())

    assert result == fake_streams


@pytest.mark.asyncio
async def test_load_bop_streams_returns_none_when_missing() -> None:
    """_load_bop_streams returns None when artifact is absent."""
    from app.services.pdf_service import _load_bop_streams

    with patch(
        "app.services.pdf_service.load_artifact_by_type",
        new=AsyncMock(return_value=None),
    ):
        result = await _load_bop_streams(db=AsyncMock(), scenario_id=uuid.uuid4())

    assert result is None
```

- [ ] **Step 5.2: Run tests, confirm they fail**

```bash
docker compose exec app pytest tests/test_pdf_service.py::test_load_bop_streams_returns_dict_when_artifact_present tests/test_pdf_service.py::test_load_bop_streams_returns_none_when_missing -v 2>&1 | tail -10
```

Expected: `ImportError` for `_load_bop_streams`.

- [ ] **Step 5.3: Implement `_load_bop_streams` and import `load_artifact_by_type`**

Open `app/services/pdf_service.py`. Near the top imports, add:

```python
import json
from app.services.artifact_service import load_artifact_by_type
```

Then add the helper above `generate_pdf` (after `_render_template` from Task 2):

```python
async def _load_bop_streams(
    db: AsyncSession,
    scenario_id: uuid.UUID,
) -> dict[str, list[dict]] | None:
    """Load and parse bop_streams.json from the step 3 artifact.

    Returns None when the artifact is missing (older scenarios) so the
    caller can render a graceful "not available" notice instead.

    Cyclomatic complexity: 2
    Algorithmic complexity: O(B) where B is the byte length of the artifact
    """
    result = await load_artifact_by_type(db, scenario_id, 3, "json")
    if result is None:
        return None
    _artifact, data = result
    return json.loads(data.decode("utf-8"))
```

- [ ] **Step 5.4: Run tests, verify they pass**

```bash
docker compose exec app pytest tests/test_pdf_service.py -v 2>&1 | tail -15
```

Expected: all 6 tests pass (3 original + 1 from Task 2 + 2 new).

- [ ] **Step 5.5: Commit**

```bash
git add app/services/pdf_service.py tests/test_pdf_service.py
git commit -m "$(cat <<'EOF'
feat: _load_bop_streams helper for PFD streams table input

Loads bop_streams.json from step 3 artifact volume and parses to dict
keyed by hour index. Returns None for older scenarios where the
artifact is absent, so the template can render a graceful notice.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 6: Compute PFD inputs helper

**Files:**
- Modify: `app/services/pdf_service.py` (add `_compute_pfd_inputs`)
- Test: `tests/test_pdf_service.py`

- [ ] **Step 6.1: Write failing test**

Append to `tests/test_pdf_service.py`:

```python
def test_compute_pfd_inputs_derives_capacity_factor_and_yearly_h2() -> None:
    """_compute_pfd_inputs derives capacity factor, water and H2 per year."""
    from app.services.pdf_service import _compute_pfd_inputs

    step1_summary = {
        "max_power_kw": 3482.0,
        "avg_power_kw": 940.0,
    }
    step3_summary = {
        "daily_h2_production_kg": 427.44,
    }
    step3_input = {
        "n_cells_per_stack": 80,
        "n_stacks_per_train": 10,
    }
    # Hour 11 is peak power in the reference scenario; flow on S-101 = 5372.86 kg/h
    bop_streams = {
        str(h): [
            {"Stream": "S-101", "Flow (kg/h)": 5000.0 if h >= 8 and h <= 17 else 0.0},
        ]
        for h in range(24)
    }

    out = _compute_pfd_inputs(
        step1_summary, step3_summary, step3_input, bop_streams
    )

    # Capacity factor = avg / max
    assert out["capacity_factor"] == pytest.approx(940.0 / 3482.0, rel=1e-3)
    # Yearly H2 = daily_kg * 365 / 1000 (ton)
    assert out["yearly_h2_ton"] == pytest.approx(427.44 * 365 / 1000, rel=1e-3)
    # n_stacks, n_cells passed through
    assert out["n_stacks"] == 10
    assert out["n_cells_per_stack"] == 80
    # Max power passed through
    assert out["max_power_kw"] == 3482.0
    # Water consumption: average S-101 flow * 8760 / 1000 (ton/year)
    avg_flow = sum(
        s["Flow (kg/h)"] for hour_streams in bop_streams.values()
        for s in hour_streams if s["Stream"] == "S-101"
    ) / 24
    expected_water_ton = avg_flow * 8760 / 1000
    assert out["yearly_water_ton"] == pytest.approx(expected_water_ton, rel=1e-3)
    # streams_at_peak is from peak hour (any hour with max flow)
    assert isinstance(out["streams_at_peak"], list)
    assert len(out["streams_at_peak"]) > 0
```

- [ ] **Step 6.2: Run test, confirm it fails**

```bash
docker compose exec app pytest tests/test_pdf_service.py::test_compute_pfd_inputs_derives_capacity_factor_and_yearly_h2 -v 2>&1 | tail -10
```

Expected: `ImportError` for `_compute_pfd_inputs`.

- [ ] **Step 6.3: Implement `_compute_pfd_inputs`**

Open `app/services/pdf_service.py`. Add the helper after `_load_bop_streams`:

```python
def _compute_pfd_inputs(
    step1_summary: dict[str, Any],
    step3_summary: dict[str, Any],
    step3_input: dict[str, Any],
    bop_streams: dict[str, list[dict]] | None,
) -> dict[str, Any]:
    """Derive Plant Flow Diagram inputs from step summaries and BOP streams.

    Returns the keyword args expected by generate_plant_diagram.

    Cyclomatic complexity: 4
    Algorithmic complexity: O(H*S) where H is hours and S is streams per hour
    """
    max_power_kw = float(step1_summary.get("max_power_kw", 0.0))
    avg_power_kw = float(step1_summary.get("avg_power_kw", 0.0))
    capacity_factor = round(avg_power_kw / max_power_kw, 2) if max_power_kw else 0.0

    daily_h2_kg = float(step3_summary.get("daily_h2_production_kg", 0.0))
    yearly_h2_ton = daily_h2_kg * 365.0 / 1000.0

    n_stacks = int(step3_input.get("n_stacks_per_train", 1))
    n_cells = int(step3_input.get("n_cells_per_stack", 1))

    # Water consumption: average S-101 (DI Water inlet) flow over 24h * 8760 / 1000.
    yearly_water_ton = 0.0
    streams_at_peak: list[dict] = []
    if bop_streams:
        s101_flows: list[float] = []
        peak_hour: str | None = None
        peak_flow = -1.0
        for hour, streams in bop_streams.items():
            for s in streams:
                if s.get("Stream") == "S-101":
                    flow = float(s.get("Flow (kg/h)", s.get("Flow", 0.0)))
                    s101_flows.append(flow)
                    if flow > peak_flow:
                        peak_flow = flow
                        peak_hour = hour
        if s101_flows:
            yearly_water_ton = (sum(s101_flows) / len(s101_flows)) * 8760.0 / 1000.0
        if peak_hour is not None:
            streams_at_peak = bop_streams[peak_hour]

    return {
        "n_stacks": n_stacks,
        "n_cells_per_stack": n_cells,
        "max_power_kw": max_power_kw,
        "capacity_factor": capacity_factor,
        "yearly_h2_ton": yearly_h2_ton,
        "yearly_water_ton": yearly_water_ton,
        "streams_at_peak": streams_at_peak,
    }
```

- [ ] **Step 6.4: Run test, verify it passes**

```bash
docker compose exec app pytest tests/test_pdf_service.py::test_compute_pfd_inputs_derives_capacity_factor_and_yearly_h2 -v 2>&1 | tail -10
```

Expected: PASS.

- [ ] **Step 6.5: Run full pdf_service tests**

```bash
docker compose exec app pytest tests/test_pdf_service.py -v 2>&1 | tail -15
```

Expected: 7 tests pass.

- [ ] **Step 6.6: Commit**

```bash
git add app/services/pdf_service.py tests/test_pdf_service.py
git commit -m "$(cat <<'EOF'
feat: _compute_pfd_inputs derives PFD parameters from step summaries

Capacity factor = avg/max power, yearly H2 = daily kg*365/1000,
yearly water consumption = avg S-101 flow * 8760/1000, streams table
sourced from the peak-flow hour of bop_streams. n_stacks and
n_cells pass through from step3 input draft.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 7: Wire PFD into `generate_pdf`

**Files:**
- Modify: `app/services/pdf_service.py` (call PFD generation in `generate_pdf`)

- [ ] **Step 7.1: Add PFD wiring**

Open `app/services/pdf_service.py`. At the top imports, add:

```python
from app.services.plant_diagram_service import generate_plant_diagram
```

Inside `generate_pdf`, after the existing chart generation block (around line 248, after `chart_paths["h2_production_yearly"] = str(p)` block) and before the `# --- Build template vars ---` comment, add:

```python
        # Plant Flow Diagram (PFD)
        if (step1_summary and step1_summary.output_summary
                and step3_summary and step3_summary.output_summary
                and step3_step_obj and step3_step_obj.input_draft):
            try:
                bop_streams = await _load_bop_streams(db, scenario_id)
                pfd_inputs = _compute_pfd_inputs(
                    step1_summary.output_summary,
                    step3_summary.output_summary,
                    step3_step_obj.input_draft,
                    bop_streams,
                )
                pfd_path = generate_plant_diagram(
                    base_image_path=_TEMPLATE_DIR / "PEMPFD1.png",
                    overlay_image_path=_TEMPLATE_DIR / "Calicat-PFD.png",
                    output_dir=tmppath,
                    **pfd_inputs,
                )
                chart_paths["plant_diagram"] = str(pfd_path)
            except Exception as exc:
                logger.warning("Failed to generate PFD: %s", exc)
```

Note: `step3_step_obj` is defined later in the function (search for `step3_step_obj = steps_by_number.get(3)` near line 283). Move that line up so it's available at the PFD wiring point. The simplest move is to place all `steps_by_number.get(N)` calls together near the top of the temp directory block.

Also, the PFD assets must be copied into the temp directory like `calicat_logo.png`. Find the existing block (around line 144):

```python
        logo_src = _TEMPLATE_DIR / "calicat_logo.png"
        if logo_src.exists():
            import shutil
            shutil.copy2(logo_src, tmppath / "calicat_logo.png")
```

Add immediately after:

```python
        for asset_name in ("PEMPFD1.png", "Calicat-PFD.png"):
            asset_src = _TEMPLATE_DIR / asset_name
            if asset_src.exists():
                shutil.copy2(asset_src, tmppath / asset_name)
```

(Move the `import shutil` to the top of the file's module imports if it isn't there already.)

- [ ] **Step 7.2: Run all pdf_service tests to confirm no regression**

```bash
docker compose exec app pytest tests/test_pdf_service.py tests/test_plant_diagram_service.py -v 2>&1 | tail -20
```

Expected: all 9 tests pass.

- [ ] **Step 7.3: Commit**

```bash
git add app/services/pdf_service.py
git commit -m "$(cat <<'EOF'
feat: wire PFD generation into generate_pdf

Calls _load_bop_streams, _compute_pfd_inputs, and
generate_plant_diagram, registering the result as
chart_paths['plant_diagram']. Failures are swallowed and logged so
a missing artifact or font issue does not abort the report. PFD
asset PNGs are copied into the temp directory next to calicat_logo.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 8: Template — switch codeblock font to sans-serif

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 8.1: Edit the codeblock definition**

Open `app/templates/pdf/report.tex`. Find the `\newtcolorbox{codeblock}` block (around line 86) and change:

```latex
    fontupper=\small\ttfamily,
```

to:

```latex
    fontupper=\small\sffamily,
```

- [ ] **Step 8.2: Smoke-test the template renders without Jinja errors**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0', 'charts': {},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': None, 'step2_summary': None, 'step3_summary': None,
    'step4_summary': None, 'step5_summary': None, 'step6_summary': None,
})
assert r'\sffamily' in out, 'codeblock should use sans-serif'
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 8.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
style(pdf): codeblock uses sans-serif (sffamily) instead of monospace

Brings KPI listing boxes in line with the rest of the document body
font for a more polished client-facing feel, while keeping the gray
container + Tangelo left border that frames "results" sections.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 9: Template — Section 3, Electrolysis Cell narrative

**Files:**
- Modify: `app/templates/pdf/report.tex`

The current section is bare table+chart. We add 3 narrative paragraphs that surround them, with values pulled from `step2_summary`.

- [ ] **Step 9.1: Replace the existing `\section*{Electrolysis Cell}` block**

Open `app/templates/pdf/report.tex`. Find the line `\section*{Electrolysis Cell}` (around line 329). Delete the entire block from `\section*{Electrolysis Cell}` through the closing `\BLOCK{endif}` of the cell-design step (this is approximately lines 329 through 395, ending with the line `\textit{\color{textgrey}Cell design step not completed.}` and its `\BLOCK{endif}`).

Replace with:

```latex
\newpage
\section*{Electrolysis Cell Specifications}

\BLOCK{if step2_summary}
The modeled scenario has a cell technology composed of
\textbf{\VAR{step2_summary.get('catalyst_name', 'N/A')}} as oxygen evolution
reaction catalyst, with an initial loading of catalyst active material of
\textbf{\VAR{format_number(step2_summary.get('catalyst_loading_mg_per_cm2', 'N/A'))}~(mg/cm\textsuperscript{2})}.
The selected membrane is \textbf{\VAR{step2_summary.get('membrane_name', 'N/A')}},
\BLOCK{if step2_summary.get('operating_temperature_K')}
with an operation temperature of
\textbf{\VAR{format_number(step2_summary.get('operating_temperature_K', 273) - 273.15)}~(\textdegree C)}.
\BLOCK{endif}
The cell settings that characterise the performance and efficiency of the
cell can be observed in the table below. The model assumes that the
resistance of the cell is very similar to the high frequency resistance
(HFR), and that it can be estimated as the sum of the membrane and contact
resistance.

\BLOCK{if step2_summary.get('catalyst')}
\needspace{40mm}
\begin{table}[H]
\centering
\footnotesize
\setlength{\tabcolsep}{6pt}
\renewcommand{\arraystretch}{1.35}
\arrayrulecolor{midgrey}
\begin{tabular}{lccccc}
\toprule
\rowcolor{night}
\theadtext{Catalyst} &
\theadtext{Exchange current at 298\,K (A/cm\textsuperscript{2})} &
\theadtext{HFR growth ($\Omega\cdot$cm\textsuperscript{4}/Ah)} &
\theadtext{Initial Loading (mg/cm\textsuperscript{2})} &
\theadtext{Peak dissolution ($\mu$g/h/cm\textsuperscript{2})} &
\theadtext{Contact R ($\Omega\cdot$cm\textsuperscript{2})} \\
\midrule
\rowcolor{lightgrey}
\VAR{step2_summary.get('catalyst_name', 'N/A')}
& \VAR{format_number(step2_summary.catalyst.get('I0_anode_standard_t0', 'N/A'))}
& \VAR{format_number(step2_summary.catalyst.get('HFR_growth_const', 'N/A'))}
& \VAR{format_number(step2_summary.catalyst.get('loading_mg_per_cm2', 'N/A'))}
& \VAR{format_number(step2_summary.catalyst.get('peak_loss_rate', 'N/A'))}
& \VAR{format_number(step2_summary.catalyst.get('contact_resistance', 'N/A'))}
\\
\bottomrule
\end{tabular}
\caption{Catalyst properties.}
\end{table}
\BLOCK{endif}

The model addresses the voltage contribution of thermodynamics, kinetics
and ohmic losses within the cell. The kinetic overpotential of each
electrode is modelled with the Tafel equation, and the ohmic losses are
the sum of its contributions (membrane resistivity as a function of
temperature, and a beginning-of-life fixed contact resistance). Both
forms of resistance are considered constant even if the current density
is varied over the hours of the day.

\BLOCK{if charts.get('polarization')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.polarization}}
\caption{Polarization curve of the electrolysis cell.}
\end{figure}
\BLOCK{endif}

\BLOCK{if step2_summary.get('membrane')}
\BLOCK{set memb = step2_summary.membrane}
The \VAR{step2_summary.get('membrane_name', 'membrane')} has an initial
thickness of
\textbf{\VAR{format_number(memb.get('initial_thickness_cm', 'N/A'))}~(cm)},
that leads to a resistance contribution of
\textbf{\VAR{format_number((memb.get('initial_thickness_cm', 0) / memb.get('Conductivity', 1)) if memb.get('Conductivity') else 'N/A')}~($\Omega\cdot$cm\textsuperscript{2})}
from the membrane. Improved energy efficiency due to the use of a thinner
membrane is counterbalanced by increasing the crossover flux of
H\textsubscript{2} towards the cathode, which is a net production loss.
This production loss is also affected by operating pressure at the cathode
and operating temperature; in this case, the modelled operating pressure
is
\textbf{\VAR{format_number(step2_summary.get('cathode_pressure_bar', 'N/A'))}~(bar)}.
The plot below presents crossover flux vs.\ current density.
\BLOCK{endif}

\BLOCK{if charts.get('crossover')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.crossover}}
\caption{Hydrogen crossover rate as measured in the anode.}
\end{figure}
\BLOCK{endif}

\BLOCK{else}
\textit{\color{textgrey}Cell design step not completed.}
\BLOCK{endif}
```

You must also add `\usepackage{needspace}` near the top of the preamble (after `\usepackage{titlesec}`):

```latex
\usepackage{needspace}
```

- [ ] **Step 9.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {'polarization': '/tmp/p.png', 'crossover': '/tmp/c.png'},
    'humanize': lambda k: k,
    'format_number': lambda v: str(v),
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': None,
    'step2_summary': {
        'catalyst_name': 'Iridium',
        'catalyst_loading_mg_per_cm2': 2.0,
        'membrane_name': 'Gore 80',
        'operating_temperature_K': 353.15,
        'cathode_pressure_bar': 30.0,
        'catalyst': {'I0_anode_standard_t0': 6.7e-7, 'HFR_growth_const': 1.2e-6,
                     'loading_mg_per_cm2': 2.0, 'peak_loss_rate': 7.8e-3,
                     'contact_resistance': 0.040},
        'membrane': {'initial_thickness_cm': 0.008, 'Conductivity': 0.161},
    },
    'step3_summary': None, 'step4_summary': None, 'step5_summary': None,
    'step6_summary': None,
})
assert 'Iridium' in out
assert 'Gore 80' in out
assert 'Polarization curve' in out
assert 'Hydrogen crossover' in out
print('OK')
"
```

Expected: prints `OK` (no Jinja errors).

- [ ] **Step 9.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): narrative section 3 - Electrolysis Cell Specifications

Adds 3 paragraphs sourced from Roberto Diaz's reference Word, with
catalyst name, loading, membrane name, operating temperature and
pressure substituted from step2_summary. Existing catalyst table and
polarization/crossover figures are preserved between the paragraphs.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 10: Template — Section 4, Plant Power Profile narrative + PFD figure

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 10.1: Locate and replace the section**

Find the existing `\section*{Power Profile Scenario}` block (around line 286 in the original) and the table of operation data. Replace it (and the `\newpage` blocks that came before/after the cell section) with:

```latex
\newpage
\section*{Plant Power Profile}

\BLOCK{if step1_summary and total_electrode_area_cm2}
This model assumes that all cells behave the same within the described
operation profile, independently of the number of cells per stack. The
electrolyzer incoming power is distributed equally across stacks. The
overall input power of the plant and its distribution towards each stack
can be observed in the figure below.

\begin{codeblock}
The selected area of electrode is: \VAR{format_number(total_electrode_area_cm2)}~(cm\textsuperscript{2}) \\
\BLOCK{if step3_summary and step3_summary.get('chart_pp_n_stacks')}
The number of cells in each stack is: \VAR{step3_summary.get('chart_pp_n_stacks', 'N/A')} \\
\BLOCK{endif}
The number of stacks is: \VAR{step3_summary.get('chart_pp_n_stacks', 'N/A') if step3_summary else 'N/A'}
\end{codeblock}
\BLOCK{endif}

\BLOCK{if charts.get('power_profile_stacked')}
\begin{figure}[H]
\centering
\includegraphics[width=0.90\textwidth]{\VAR{charts.power_profile_stacked}}
\caption{Power consumption across stacks in the plant.}
\end{figure}
\BLOCK{endif}

\BLOCK{if step1_summary and step3_summary}
The electrolyzer operating profile is fitted from the input data of
number of stacks and total electrode active area within the plant. The
overall energy consumption, electricity cost, and electrolyzer initial
efficiency are summarised below. Values represent beginning-of-life
efficiency; stack degradation will affect these production metrics, and
its effects are addressed in the final LCOH calculation.

\begin{codeblock}
- The average power density of the cell is: \VAR{format_number(step1_summary.get('max_power_kw', 0) / total_electrode_area_cm2 if total_electrode_area_cm2 else 'N/A')}~(kW/cm\textsuperscript{2}) \\
- The average energy consumption per kg of H\textsubscript{2} of the stack is: \VAR{step3_summary.get('avg_energy_per_kg_h2_kwh', 'N/A')}~(kWh/kg) \\
- The max power capacity of the plant is: \VAR{format_number(step1_summary.get('max_power_kw', 'N/A'))}~(kW) \\
- The average plant power is: \VAR{format_number(step1_summary.get('avg_power_kw', 'N/A'))}~(kW)
\end{codeblock}

\begin{codeblock}
- The daily Hydrogen production without degradation is: \VAR{format_number(step3_summary.get('daily_h2_production_kg', 'N/A'))}~(kg H\textsubscript{2}/day) \\
- The daily electrolyzer energy consumption without degradation is: \VAR{format_number(step3_summary.get('daily_energy_consumption_kwh', 'N/A'))}~(kWh/day) \\
- The daily electricity costs without degradation is: \VAR{format_number(step3_summary.get('daily_electricity_cost_usd', 'N/A'))}~(\$USD/day)
\end{codeblock}

\begin{codeblock}
- The yearly Hydrogen production without degradation is: \VAR{format_number(step3_summary.get('daily_h2_production_kg', 0) * 365)}~(kg H\textsubscript{2}/year) \\
- The yearly electrolyzer energy consumption without degradation is: \VAR{format_number(step3_summary.get('daily_energy_consumption_kwh', 0) * 365)}~(kWh/year) \\
- The yearly electricity costs without degradation is: \VAR{format_number(step3_summary.get('daily_electricity_cost_usd', 0) * 365)}~(\$USD/year) \\
%# TODO 2026-04-26 - yearly water consumption is derivable from BOP streams
%#   in the PFD pipeline. Once exposed in step3_summary, replace the
%#   placeholder below with the live value. For now show em-dash.
- The yearly water consumption without degradation is: ---~(ton/year)
\end{codeblock}
\BLOCK{endif}

\BLOCK{if charts.get('plant_diagram')}
\begin{figure}[H]
\centering
\includegraphics[width=\textwidth]{\VAR{charts.plant_diagram}}
\caption{Plant Flow Diagram (PFD) annotated with live scenario values.}
\end{figure}
\BLOCK{endif}
```

- [ ] **Step 10.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {'power_profile_stacked': '/tmp/pps.png', 'plant_diagram': '/tmp/pfd.png'},
    'humanize': lambda k: k,
    'format_number': lambda v: str(v),
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': 1000.0,
    'step1_summary': {'max_power_kw': 3482.0, 'avg_power_kw': 940.0},
    'step2_summary': None,
    'step3_summary': {'daily_h2_production_kg': 427.44,
                      'daily_energy_consumption_kwh': 20344.48,
                      'daily_electricity_cost_usd': 610.33,
                      'avg_energy_per_kg_h2_kwh': 46.71,
                      'chart_pp_n_stacks': 10},
    'step4_summary': None, 'step5_summary': None, 'step6_summary': None,
})
assert 'Plant Power Profile' in out
assert 'Plant Flow Diagram' in out
assert 'distributed equally across stacks' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 10.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): narrative section 4 - Plant Power Profile with PFD figure

Adds intro paragraph + 3 KPI codeblocks (cell-level, daily, yearly)
mirroring Roberto's Word output. PFD figure (chart_paths['plant_diagram'])
appears at the end of the section, closing step-3 territory before
the Balance of Plant detail. Yearly water consumption is left as TODO
em-dash pending exposure in step3_summary.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 11: Template — Section 5, Balance of Plant with longtable

**Files:**
- Modify: `app/templates/pdf/report.tex` (add new section + use `longtable` package)
- Modify: `app/services/pdf_service.py` (pass `bop_streams` to template_vars)

- [ ] **Step 11.1: Pass BOP streams to template_vars**

In `app/services/pdf_service.py`, inside `generate_pdf`, find the `template_vars: dict[str, object] = { ... }` block (around line 292). Add to the dict:

```python
            "bop_streams": await _load_bop_streams(db, scenario_id),
```

Note: this duplicates the `_load_bop_streams` call already in the PFD wiring — that's fine, it's a small DB query and avoids tightly coupling the two flows.

- [ ] **Step 11.2: Add the BOP section to the template**

In `report.tex`, the `longtable` package is already imported (line 26). Add immediately AFTER the Plant Power Profile section ends (after the `\BLOCK{endif}` of the PFD figure):

```latex
\newpage
\section*{Balance of Plant Modeling}

The Balance of Plant (BOP) energy and mass balances over the
representative day are presented in the tables below. Power consumption
covers pumps, the main cooler, and compression stages; stream properties
list the pressure, temperature, density and enthalpy of each numbered
stream defined in the Plant Flow Diagram.

\BLOCK{if step3_summary and step3_summary.get('chart_pp_pump_power')}
\needspace{60mm}
\begin{table}[H]
\centering
\footnotesize
\setlength{\tabcolsep}{6pt}
\renewcommand{\arraystretch}{1.25}
\arrayrulecolor{midgrey}
\begin{tabular}{rrrrrr}
\toprule
\rowcolor{night}
\theadtext{Hour} &
\theadtext{Pump (kW)} &
\theadtext{Cooler (kW)} &
\theadtext{Compression (kW)} &
\theadtext{Comp. cooling (kW)} &
\theadtext{BOP total (kW)} \\
\midrule
\BLOCK{for i in range(24)}
\rowcolor{\BLOCK{if loop.index is odd}lightgrey\BLOCK{else}white\BLOCK{endif}}
\VAR{i}
& \VAR{"%.3f"|format(step3_summary.chart_pp_pump_power[i])}
& \VAR{"%.3f"|format(step3_summary.chart_pp_cooler_power[i])}
& \VAR{"%.3f"|format(step3_summary.chart_pp_compression_power[i])}
& 0.000
& \VAR{"%.3f"|format(
    step3_summary.chart_pp_pump_power[i]
    + step3_summary.chart_pp_cooler_power[i]
    + step3_summary.chart_pp_compression_power[i])}
\\
\BLOCK{endfor}
\bottomrule
\end{tabular}
\caption{BOP power consumption (representative day).}
\end{table}
\BLOCK{endif}

\BLOCK{if bop_streams}
\begin{center}
\footnotesize
\setlength{\tabcolsep}{4pt}
\renewcommand{\arraystretch}{1.15}
\arrayrulecolor{midgrey}
\begin{longtable}{rllrrrrrr}
\toprule
\rowcolor{night}
\theadtext{Hour} & \theadtext{Stream} & \theadtext{Components} &
\theadtext{Flow (kg/h)} & \theadtext{P (bar)} & \theadtext{T (\textdegree C)} &
\theadtext{Density (kg/m\textsuperscript{3})} & \theadtext{Cp (kJ/kg\,K)} &
\theadtext{H (kJ/kg)} \\
\midrule
\endfirsthead
\rowcolor{night}
\theadtext{Hour} & \theadtext{Stream} & \theadtext{Components} &
\theadtext{Flow (kg/h)} & \theadtext{P (bar)} & \theadtext{T (\textdegree C)} &
\theadtext{Density (kg/m\textsuperscript{3})} & \theadtext{Cp (kJ/kg\,K)} &
\theadtext{H (kJ/kg)} \\
\midrule
\endhead
\BLOCK{for hour, streams in bop_streams.items()}
\BLOCK{for s in streams}
\VAR{hour} & \VAR{s.get('Stream', '')} & \VAR{s.get('Components', '')|replace(',', ', ')}
& \VAR{"%.2f"|format(s.get('Flow (kg/h)', 0)|float)}
& \VAR{"%.1f"|format(s.get('Pressure (bar)', 0)|float)}
& \VAR{"%.0f"|format(s.get('Temperature (C)', 0)|float)}
& \VAR{"%.1f"|format(s.get('Density (kg/m3)', 0)|float)}
& \VAR{"%.2f"|format(s.get('Heat capacity (kJ/kg*K)', 0)|float)}
& \VAR{"%.2f"|format(s.get('Enthalpy (kJ/kg)', 0)|float)} \\
\BLOCK{endfor}
\BLOCK{endfor}
\bottomrule
\caption{BOP stream properties (24-hour profile, all streams).}
\end{longtable}
\end{center}
\BLOCK{else}
\textit{\color{textgrey}BOP stream properties not available for this scenario.}
\BLOCK{endif}
```

- [ ] **Step 11.3: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': 1000.0,
    'step1_summary': {'max_power_kw': 3482.0, 'avg_power_kw': 940.0},
    'step2_summary': None,
    'step3_summary': {'daily_h2_production_kg': 427.44,
                      'daily_energy_consumption_kwh': 20344.48,
                      'daily_electricity_cost_usd': 610.33,
                      'avg_energy_per_kg_h2_kwh': 46.71,
                      'chart_pp_n_stacks': 10,
                      'chart_pp_pump_power': [0.1]*24,
                      'chart_pp_cooler_power': [0.0]*24,
                      'chart_pp_compression_power': [0.0]*24},
    'step4_summary': None, 'step5_summary': None, 'step6_summary': None,
    'bop_streams': {'0': [{'Stream': 'S-101', 'Components': 'H2O',
                           'Flow (kg/h)': 0.0, 'Pressure (bar)': 1.0,
                           'Temperature (C)': 20, 'Density (kg/m3)': 1000.0,
                           'Heat capacity (kJ/kg*K)': 4.184,
                           'Enthalpy (kJ/kg)': 83.68}]},
})
assert 'Balance of Plant Modeling' in out
assert 'longtable' in out
assert 'BOP power consumption' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 11.4: Commit**

```bash
git add app/templates/pdf/report.tex app/services/pdf_service.py
git commit -m "$(cat <<'EOF'
feat(pdf): section 5 - Balance of Plant with longtable for streams

BOP power consumption is a 24-row tabular with \needspace; BOP stream
properties is a longtable with repeating header for safe multi-page
splitting. _load_bop_streams is now also passed to template_vars so
the streams table can iterate the artifact directly.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 12: Template — Section 6, Capital Expenses narrative + tables

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 12.1: Replace the existing CAPEX block**

Find the current `\subsection*{Capital Expenses}` block (around line 506) and replace through its `\BLOCK{else}` block with:

```latex
\newpage
\section*{Capital Expenses}

\BLOCK{if step4_summary}
\BLOCK{set mea_repl = step4_summary.get('MEA_replacement_costs', {})}
\BLOCK{set installed = step4_summary.get('Plant_installed_cost', {})}
\BLOCK{set stack_ref = step4_summary.get('Stack_cost_reference', {})}
\BLOCK{set bop_ref = step4_summary.get('BOP_cost_reference', {})}
\BLOCK{set mea_up = step4_summary.get('MEA_upfront_costs', {})}
\BLOCK{set cat = step4_summary.get('catalyst_breakdown', {})}
\BLOCK{set om = step4_summary.get('Operation_and_maintenance_cost', {})}

The determined stack replacement cost is
\textbf{\VAR{format_number(mea_repl.get('MEA_replacement_cost_per_stack', 'N/A'))}~(\$USD/stack)}.
When the stacks are replaced, the total stack replacement cost rises to
\textbf{\VAR{format_number(mea_repl.get('MEA_replacement_cost', 'N/A'))}~(\$USD)}.
This value includes only the membrane electrode assembly (MEA) parts
(membrane, cathode, gas diffusion layer, anode, porous transport layer)
with catalyst recycling and all associated costs of disassembly and
reassembly labour. If all hardware from the rest of the stack is included
(coated bipolar plates, gaskets, end plates, and unipolar plates) the
stack cost with unrecycled catalyst rises to
\textbf{\VAR{format_number(stack_ref.get('complete_stack_cost', 'N/A'))}~(\$USD)}
per stack, and
\textbf{\VAR{format_number(stack_ref.get('complete_stack_cost_per_kW', 'N/A'))}~(\$USD/kW)}.
A summary of the input costs is presented below.

\needspace{30mm}
\begin{table}[H]
\centering
\footnotesize
\setlength{\tabcolsep}{8pt}
\renewcommand{\arraystretch}{1.3}
\begin{tabular}{lrr}
\toprule
\rowcolor{night}
\theadtext{} & \theadtext{Cost per kW (\$USD/kW)} & \theadtext{Total cost (\$USD)} \\
\midrule
\rowcolor{lightgrey}
Electrolyzer cost
  & \VAR{format_number(installed.get('Installed_Electrolyzer_CAPEX_cost_kW', 'N/A'))}
  & \VAR{format_number(installed.get('Electrolyzer_total_capex', 'N/A'))} \\
Project level (incl. BOP)
  & \VAR{format_number(installed.get('Installed_Electrolyzer_CAPEX_cost_kW', 'N/A'))}
  & \VAR{format_number(installed.get('Electrolyzer_total_capex', 'N/A'))} \\
\bottomrule
\end{tabular}
\caption{Costs per plant capacity.}
\end{table}

\needspace{40mm}
\begin{table}[H]
\centering
\footnotesize
\setlength{\tabcolsep}{6pt}
\renewcommand{\arraystretch}{1.3}
\begin{tabular}{lrrr}
\toprule
\rowcolor{night}
\theadtext{} &
\theadtext{Up front cost of MEA (\$USD)} &
\theadtext{Stack replacement (\$USD)} &
\theadtext{Anode catalyst (g)} \\
\midrule
\rowcolor{lightgrey}
Per cm\textsuperscript{2}
  & \VAR{format_number(mea_up.get('MEA_upfront_cost_per_cm2', 'N/A'))}
  & \VAR{format_number(mea_repl.get('MEA_replacement_cost_per_cm2', 'N/A'))}
  & \VAR{format_number(cat.get('catalyst_per_cm2_g', 'N/A'))} \\
\rowcolor{white}
Per kW
  & \VAR{format_number(mea_up.get('MEA_upfront_cost_per_kW', 'N/A'))}
  & \VAR{format_number(mea_repl.get('MEA_replacement_cost_per_kW', 'N/A'))}
  & \VAR{format_number(cat.get('catalyst_per_kW_g', 'N/A'))} \\
\rowcolor{lightgrey}
Per stack
  & \VAR{format_number(mea_up.get('MEA_upfront_cost_per_stack', 'N/A'))}
  & \VAR{format_number(mea_repl.get('MEA_replacement_cost_per_stack', 'N/A'))}
  & \VAR{format_number(cat.get('catalyst_per_stack_g', 'N/A'))} \\
\rowcolor{white}
Plant level
  & \VAR{format_number(mea_up.get('MEA_upfront_cost_in_plant', 'N/A'))}
  & \VAR{format_number(mea_repl.get('MEA_replacement_cost', 'N/A'))}
  & \VAR{format_number(cat.get('catalyst_total_g', 'N/A'))} \\
\bottomrule
\end{tabular}
\caption{Up front cost of MEA materials, stack replacement and anode catalyst.}
\end{table}

\begin{codeblock}
- This is the price of the catalyst by electrode area: \VAR{format_number(mea_up.get('MEA_upfront_cost_per_cm2', 'N/A'))}~(\$USD/cm\textsuperscript{2}) \\
- This is the total amount of OER catalyst in the plant: \VAR{format_number(cat.get('catalyst_total_g', 'N/A'))}~(g) \\
- The first year investment on MEA materials is: \VAR{format_number(mea_up.get('MEA_upfront_cost_in_plant', 'N/A'))}~(\$USD) \\
- The stack replacement cost per cm\textsuperscript{2}: \VAR{format_number(mea_repl.get('MEA_replacement_cost_per_cm2', 'N/A'))}~(\$USD/cm\textsuperscript{2}) \\
- The replacement cost of every stack is: \VAR{format_number(mea_repl.get('MEA_replacement_cost_per_stack', 'N/A'))}~(\$USD) \\
- The complete cost of the stack with no recycled catalyst is: \VAR{format_number(stack_ref.get('complete_stack_cost', 'N/A'))}~(\$USD) \\
- The complete stack cost per kW is: \VAR{format_number(stack_ref.get('complete_stack_cost_per_kW', 'N/A'))}~(\$USD/kW) \\
- This is the estimated BOP cost: \VAR{format_number(bop_ref.get('Plant_system_cost', 'N/A'))}~(\$USD) \\
- This is the electrolyzer installed CAPEX per kW: \VAR{format_number(installed.get('Installed_Electrolyzer_CAPEX_cost_kW', 'N/A'))}~(\$USD/kW) \\
- This is the total CAPEX of the project: \VAR{format_number(installed.get('Electrolyzer_total_capex', 'N/A'))}~(\$USD)
\end{codeblock}
\BLOCK{else}
\textit{\color{textgrey}CAPEX step not completed.}
\BLOCK{endif}
```

- [ ] **Step 12.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0', 'charts': {},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': None, 'step2_summary': None, 'step3_summary': None,
    'step4_summary': {
        'MEA_replacement_costs': {'MEA_replacement_cost_per_stack': 24800,
                                   'MEA_replacement_cost': 248000,
                                   'MEA_replacement_cost_per_cm2': 0.31,
                                   'MEA_replacement_cost_per_kW': 77.84},
        'MEA_upfront_costs': {'MEA_upfront_cost_per_cm2': 0.579,
                              'MEA_upfront_cost_per_kW': 145.38,
                              'MEA_upfront_cost_per_stack': 46320,
                              'MEA_upfront_cost_in_plant': 463200},
        'Stack_cost_reference': {'complete_stack_cost': 67334,
                                 'complete_stack_cost_per_kW': 211},
        'BOP_cost_reference': {'Plant_system_cost': 2265566},
        'Plant_installed_cost': {'Electrolyzer_total_capex': 3133800,
                                 'Installed_Electrolyzer_CAPEX_cost_kW': 900,
                                 'Plant_capacity_kW': 3482},
        'Operation_and_maintenance_cost': {'Operation_and_maintenance_cost_USD_per_year': 31338},
        'catalyst_breakdown': {'catalyst_per_cm2_g': 0.002, 'catalyst_per_kW_g': 0.46,
                                'catalyst_per_stack_g': 160, 'catalyst_total_g': 1600},
    },
    'step5_summary': None, 'step6_summary': None,
})
assert 'Capital Expenses' in out
assert '24800' in out
assert '463200' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 12.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): section 6 - Capital Expenses with narrative + 2 tables

Roberto's stack-replacement narrative + cost-per-capacity table +
MEA materials breakdown table (4 rows: per cm2/kW/stack/plant) +
10-line CAPEX KPI codeblock. \needspace before each tabular keeps
header and last-row together.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 13: Template — Section 7, Stack Modeling Results

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 13.1: Replace the existing Stack Modelling section**

Find `\subsection*{Stack Modelling Results}` (around line 446) and replace its block with:

```latex
\newpage
\section*{Stack Modelling Results}

\BLOCK{if step5_summary}
The model has two mechanisms of end of lifetime (EOL): (a) efficiency
degradation, when the current density has a relevant drop; and (b) unsafe
operation, where the membrane thinning has reached a configured percentage.
Based on your input data the EOL is reached, with a stack lifetime
estimated in
\textbf{\VAR{step5_summary.get('eol_hours', 'N/A')}~hours
or \VAR{step5_summary.get('eol_lifetime_years', 'N/A')}~years}.
The EOL considers the contribution of contact-resistance growth and
catalyst deactivation due to power variation. The figure below tracks the
degradation of the different stack components over its lifetime.

\begin{codeblock}
%# TODO 2026-04-26 - n_shutdowns is not yet exposed by the engine.
%#   Inputs: count of transitions in step5 model log where Current
%#           density (A/cm2) goes from >0 to <=0.
%#   Output: integer count for "Number of shutdowns" KPI.
%#   When implemented in _extract_step5, replace the em-dash below
%#   with: \VAR{step5_summary.get('n_shutdowns', '---')}.
- Number of shutdowns: --- \\
- The capacity factor of the plant is: \VAR{format_number(
    (step1_summary.get('avg_power_kw', 0) / step1_summary.get('max_power_kw', 1))
    if step1_summary and step1_summary.get('max_power_kw') else 'N/A')} \\
- The remaining membrane thickness is: \VAR{step5_summary.get('eol_membrane_thickness_um', 'N/A')}~(\textmu m) \\
- The remaining loading is: \VAR{step5_summary.get('eol_remaining_loading', 'N/A')}~(mg/cm\textsuperscript{2}) \\
- The final HFR of the cell is: \VAR{step5_summary.get('eol_final_hfr', 'N/A')}~($\Omega\cdot$cm\textsuperscript{2})
\end{codeblock}

\BLOCK{if charts.get('membrane_catalyst_deg')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.membrane_catalyst_deg}}
\caption{Degradation over stack lifetime.}
\end{figure}
\BLOCK{endif}
\BLOCK{endif}
```

- [ ] **Step 13.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {'membrane_catalyst_deg': '/tmp/m.png'},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': {'max_power_kw': 3482.0, 'avg_power_kw': 940.0},
    'step2_summary': None, 'step3_summary': None, 'step4_summary': None,
    'step5_summary': {'eol_hours': 19621, 'eol_lifetime_years': 2.24,
                      'eol_membrane_thickness_um': 54.3,
                      'eol_remaining_loading': 1.86,
                      'eol_final_hfr': 0.115},
    'step6_summary': None,
})
assert 'Stack Modelling Results' in out
assert '19621' in out
assert 'Number of shutdowns: ---' in out
assert 'Degradation over stack lifetime' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 13.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): section 7 - Stack Modelling Results narrative

EOL narrative with hours/years inline, 5-line KPI codeblock and the
degradation figure. n_shutdowns rendered as em-dash with TODO comment
explaining how to wire it once _extract_step5 surfaces the value.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 14: Template — Section 8, LCOH Year Actualization

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 14.1: Replace the existing LCOH section**

Find `\subsection*{LCOH Year Amortization}` (around line 552) and the figure blocks that follow it (down to the existing footer rule). Replace through the start of the legal footer (do NOT touch the `\vfill` legal note at the bottom) with:

```latex
\newpage
\section*{LCOH Year Actualisation}

\BLOCK{if step5_summary}
\BLOCK{set contrib = step5_summary.get('contributions', {}) %}
Once the stack reaches end of lifetime, all the stacks are replaced and
the plant begins a new cycle with its beginning-of-life efficiency.
The chosen discount rate for the project evaluation was
\textbf{\VAR{(discount_rate * 100)|round(1) if discount_rate is not none else 'N/A'}~\%},
evaluated through a project lifetime of \textbf{25 years}. The levelised
cost of hydrogen for this project was estimated in
\textbf{\VAR{step5_summary.get('lcoh_usd_per_kg', 'N/A')|round(2)}~(\$USD/kg)}.

This is the first year hydrogen production:
\textbf{\VAR{format_number(step5_summary.get('first_year_h2_production_kg', 'N/A'))}~(kg/year)}.
The production drop due to degradation on the first year is
\textbf{\VAR{format_number(step5_summary.get('h2_production_yearly_drop_kg', 'N/A'))}~(kg/year)}.

\BLOCK{if charts.get('lcoh_yearly_stacked')}
\begin{figure}[H]
\centering
\includegraphics[width=0.9\textwidth]{\VAR{charts.lcoh_yearly_stacked}}
\caption{Costs of the discounted plant LCOH in \$/kg of H\textsubscript{2}.}
\end{figure}
\BLOCK{endif}

The plot above presents different hydrogen costs over the lifetime of the
plant. The plot below shows the relative contributions to LCOH in
\$USD/kg.
\BLOCK{if contrib %}
The contribution of electricity is
\textbf{\VAR{contrib.get('Electricity', 0)|round(2)}~(\$USD/kg)}, the
total CAPEX of the project corresponds to
\textbf{\VAR{contrib.get('Capex', 0)|round(2)}~(\$USD/kg)}, the operation
and maintenance contribution without including stack replacement has a
contribution of
\textbf{\VAR{contrib.get('Operation_and_maintenance', 0)|round(2)}~(\$USD/kg)}.
Finally, the stack replacement contribution in the overall LCOH is
\textbf{\VAR{contrib.get('Stack_replacement', 0)|round(2)}~(\$USD/kg)}.
\BLOCK{endif}

\BLOCK{if charts.get('lcoh_breakdown')}
\begin{figure}[H]
\centering
\includegraphics[width=0.7\textwidth]{\VAR{charts.lcoh_breakdown}}
\caption{LCOH cost contributions in \$/kg H\textsubscript{2}.}
\end{figure}
\BLOCK{endif}

\BLOCK{if hydrogen_price_usd_per_kg is not none %}
With a hydrogen selling price of
\textbf{\VAR{hydrogen_price_usd_per_kg}~(\$USD/kg)}, the Net Actual Value
was estimated in
\textbf{\VAR{step5_summary.get('net_actual_value_musd', 'N/A')}~(\$MUSD)},
taking into consideration technology costs without taxes.
\BLOCK{endif}

\BLOCK{if charts.get('net_cash_flow')}
\begin{figure}[H]
\centering
\includegraphics[width=0.9\textwidth]{\VAR{charts.net_cash_flow}}
\caption{Accumulated net cash flow for the project's total lifetime.}
\end{figure}
\BLOCK{endif}

Finally, the figure below shows the variation in hydrogen production
that the electrolyser would experience throughout its lifetime due to
degradation.

\BLOCK{if charts.get('h2_production_yearly')}
\begin{figure}[H]
\centering
\includegraphics[width=0.9\textwidth]{\VAR{charts.h2_production_yearly}}
\caption{Hydrogen production variation over plant lifetime.}
\end{figure}
\BLOCK{endif}
\BLOCK{endif}
```

- [ ] **Step 14.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {'lcoh_yearly_stacked': '/tmp/a.png',
               'lcoh_breakdown': '/tmp/b.png',
               'net_cash_flow': '/tmp/c.png',
               'h2_production_yearly': '/tmp/d.png'},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': 0.08, 'hydrogen_price_usd_per_kg': 15.0,
    'total_electrode_area_cm2': None,
    'step1_summary': None, 'step2_summary': None, 'step3_summary': None,
    'step4_summary': None,
    'step5_summary': {'lcoh_usd_per_kg': 5.0,
                      'first_year_h2_production_kg': 151965,
                      'h2_production_yearly_drop_kg': 4051,
                      'net_actual_value_musd': 16.96,
                      'contributions': {'Electricity': 1.66, 'Capex': 1.85,
                                        'Operation_and_maintenance': 0.53,
                                        'Stack_replacement': 0.97}},
    'step6_summary': None,
})
assert 'LCOH Year Actualisation' in out
assert 'Net Actual Value' in out
assert '5.0' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 14.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): section 8 - LCOH Year Actualisation full narrative

Replaces the prior codeblock-only LCOH section with Roberto's narrative:
discount/lifetime/LCOH inline, first-year H2 + drop in prose, then 4
figures (yearly stacked, breakdown, net cash flow, H2 variation) each
preceded by a one-paragraph intro that mentions the next chart's
purpose. Contributions are listed inline in a single sentence.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 15: Template — Section 9, Appendix with diagnostic charts

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 15.1: Add the appendix immediately before the legal footer**

Find the line `% LEGAL FOOTER NOTE` (around line 622). Immediately above the footer rule, insert:

```latex
\newpage
\section*{Appendix: Additional Diagnostic Charts}

The following charts complement the Calicat standard report with
additional diagnostic views generated by the A-LCOH platform engine.
They are not part of the original Calicat reference report but provide
extra visibility into voltage drift, current-density evolution,
crossover, and the CAPEX cost breakdown.

\BLOCK{if charts.get('voltage_over_time')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.voltage_over_time}}
\caption{Voltage and HFR-free cell voltage over time.}
\end{figure}
\BLOCK{endif}

\BLOCK{if charts.get('h2_production_time')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.h2_production_time}}
\caption{Hydrogen production rate over time (mol/h).}
\end{figure}
\BLOCK{endif}

\BLOCK{if charts.get('current_density_drop')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.current_density_drop}}
\caption{Current density drop over time (A/cm\textsuperscript{2}).}
\end{figure}
\BLOCK{endif}

\BLOCK{if charts.get('membrane_crossover')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.membrane_crossover}}
\caption{Membrane degradation and hydrogen crossover.}
\end{figure}
\BLOCK{endif}

\BLOCK{if charts.get('capex_breakdown')}
\begin{figure}[H]
\centering
\includegraphics[width=0.85\textwidth]{\VAR{charts.capex_breakdown}}
\caption{CAPEX cost breakdown.}
\end{figure}
\BLOCK{endif}
```

- [ ] **Step 15.2: Smoke-test rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {'voltage_over_time': '/tmp/v.png',
               'h2_production_time': '/tmp/h.png',
               'current_density_drop': '/tmp/c.png',
               'membrane_crossover': '/tmp/m.png',
               'capex_breakdown': '/tmp/x.png'},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': None, 'step2_summary': None, 'step3_summary': None,
    'step4_summary': None, 'step5_summary': None, 'step6_summary': None,
})
assert 'Additional Diagnostic Charts' in out
assert 'Voltage and HFR-free' in out
assert 'CAPEX cost breakdown' in out
print('OK')
"
```

Expected: prints `OK`.

- [ ] **Step 15.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
feat(pdf): appendix - 5 diagnostic charts beyond Roberto's reference

voltage_over_time, h2_production_time, current_density_drop,
membrane_crossover and capex_breakdown go in an "Additional
Diagnostic Charts" appendix. Per user direction these are accepted
as platform improvements over the reference notebook output.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 16: Template — remove arbitrary `\newpage` directives, keep only section breaks

**Files:**
- Modify: `app/templates/pdf/report.tex`

- [ ] **Step 16.1: Audit and remove non-section newpages**

Read `app/templates/pdf/report.tex` end-to-end. Locate every `\newpage`. The only `\newpage`s that should remain are the ones immediately preceding the new `\section*` blocks created in Tasks 9, 10, 11, 12, 13, 14, 15 (so 7 total). Remove every other `\newpage` in the document — including the legacy `%# PAGE N` banners and their associated newpages from the original template (those were the "Page 1: Intro + Disclosure + Power Profile", "Page 2: Electrolysis Cell", etc. comments around lines 269-580).

The `%# ====` page-banner comments can be removed too — they are misleading once the layout is flow-driven.

After this edit, search:

```bash
grep -c '^\\newpage\b' /srv/docker/admin/A_LCOH/app/templates/pdf/report.tex
```

Expected: `7` (one per section break).

- [ ] **Step 16.2: Smoke-test the full rendering**

```bash
docker compose exec app python -c "
from app.services.pdf_service import _render_template
# Use the maximal mock from Task 15 + add step1/step3 from Task 10
out = _render_template({
    'scenario_name': 'X', 'session_name': 'Y', 'method_version': '1',
    'report_date': '2026-04-26', 'final_lcoh': '5', 'final_capex': '0',
    'final_h2_production': '0', 'final_efficiency': '0',
    'charts': {},
    'humanize': lambda k: k, 'format_number': str,
    'discount_rate': None, 'hydrogen_price_usd_per_kg': None,
    'total_electrode_area_cm2': None,
    'step1_summary': None, 'step2_summary': None, 'step3_summary': None,
    'step4_summary': None, 'step5_summary': None, 'step6_summary': None,
})
assert out.count(r'\newpage') == 7
print('newpage count OK')
"
```

Expected: prints `newpage count OK`.

- [ ] **Step 16.3: Commit**

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
refactor(pdf): remove arbitrary newpage directives, flow naturally

The original template had 9 hard newpage breaks plus PAGE-N banner
comments that imposed a fixed pagination unrelated to content.
Replaced with section-driven newpages only (7 total, one per
section: Cell, Plant Profile, BOP, CAPEX, Stack, LCOH, Appendix)
plus \needspace before small tables. LaTeX flows naturally between
narrative paragraphs and figures within each section.

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

---

## Task 17: End-to-end PDF compile + manual visual verification

**Files:**
- (none modified)

This task is verification, not implementation. It produces a PDF and a checklist response.

- [ ] **Step 17.1: Find or create a fixture scenario id with all 5 steps complete**

Pick an existing scenario from the database. To list candidates:

```bash
docker compose exec app python -c "
import asyncio
from app.db import get_async_session
from app.models.scenario import Scenario
from sqlalchemy import select

async def main():
    async for db in get_async_session():
        rows = (await db.execute(select(Scenario.id, Scenario.name))).all()
        for r in rows[:10]:
            print(r.id, r.name)
asyncio.run(main())
"
```

Pick one scenario_id from the output (preferably a recently completed one).

- [ ] **Step 17.2: Generate PDF end-to-end**

```bash
docker compose exec app python -c "
import asyncio
import sys
import uuid
from app.db import get_async_session
from app.services.pdf_service import generate_pdf

async def main():
    sid = uuid.UUID(sys.argv[1])
    async for db in get_async_session():
        pdf_bytes = await generate_pdf(db, sid)
        with open('/tmp/test_report.pdf', 'wb') as f:
            f.write(pdf_bytes)
        print(f'PDF size: {len(pdf_bytes):,} bytes')

asyncio.run(main())
" "<scenario-id-from-step-17.1>"
```

Expected: prints `PDF size: NNN,NNN bytes` (no traceback).

- [ ] **Step 17.3: Copy PDF out for visual inspection**

```bash
docker cp $(docker compose ps -q app):/tmp/test_report.pdf /srv/docker/admin/A_LCOH/test_report.pdf
ls -la /srv/docker/admin/A_LCOH/test_report.pdf
```

Open the PDF in a viewer (browser, evince, etc.) and verify against the checklist below. Report the result inline (do not commit the PDF — the user's repo .gitignore should already exclude it; if not, also do not stage it).

**Manual checklist (mark each):**

- [ ] Cover page is unchanged.
- [ ] Section "Electrolysis Cell Specifications" shows 3 narrative paragraphs around the catalyst table and 2 figures.
- [ ] Section "Plant Power Profile" ends with the annotated PFD figure (you can see numbers like "10 stacks", "80 cells" overlaid on the diagram).
- [ ] Section "Balance of Plant Modeling" has the 24-row power consumption table not split mid-table.
- [ ] BOP stream properties is a multi-page longtable; the header repeats on every page.
- [ ] Section "Capital Expenses" shows 2 tables and a 10-line KPI codeblock.
- [ ] Section "Stack Modelling Results" shows "Number of shutdowns: ---" (em-dash, not "None" or "N/A").
- [ ] Section "LCOH Year Actualisation" includes inline values in prose (LCOH, NAV, contributions).
- [ ] Appendix section appears with 5 diagnostic charts.
- [ ] Codeblocks render in sans-serif, NOT monospace.
- [ ] No section heading is orphaned at the bottom of a page.
- [ ] No table is split with header on one page and last row on the next.

If any item fails, file a follow-up task; do not patch in this verification step.

- [ ] **Step 17.4: Final commit (only if any minor template fixes were made during verification)**

If Step 17.3 surfaced small issues you fixed inline (e.g., a missing space, a mistyped variable name):

```bash
git add app/templates/pdf/report.tex
git commit -m "$(cat <<'EOF'
fix(pdf): minor template polish surfaced during e2e verification

[describe specific issue and fix]

Co-Authored-By: Claude Opus 4.7 (1M context) <noreply@anthropic.com>
EOF
)"
```

If Step 17.3 passed cleanly, no commit needed for Task 17.

---

## Self-Review Notes

The plan covers the spec's acceptance criteria:

- **§4 document structure** → Tasks 9–15 (one task per section).
- **§5 style** → Task 8 (sans-serif codeblocks).
- **§6 derivable data** → Task 6 (PFD inputs); Tasks 10, 13, 14 (template-side derivations).
- **§7 PFD implementation** → Tasks 1, 3, 4 (Pillow + assets + composition).
- **§8 BOP streams loading** → Task 5.
- **§9 pagination** → Task 16 + `\needspace` calls in Tasks 9, 11, 12.
- **§10 error handling** → graceful fallbacks in Tasks 5, 7 (try/except, None handling).
- **§11 testing** → Tasks 2, 3, 4, 5, 6 add automated tests; Task 17 covers manual visual.
- **§12 acceptance criteria** → Task 17 manual checklist.

Potential risks called out:

1. The exact column names of `bop_streams.json` (e.g., `Flow (kg/h)` vs `Flow`) may differ from the test mock. If Task 17 surfaces a KeyError, inspect the real artifact JSON and update the column accessors in Task 11's longtable and Task 6's `_compute_pfd_inputs`.
2. The `catalyst_per_replacement_round_g` formula was flagged TBD in spec §6 — Task 12's CAPEX section currently reports `catalyst_per_stack_g` directly, which may be the wrong number for "amount used per replacement round". Verify against Roberto's example (1,600 → 240) during Task 17 manual review.
3. The `chart_pp_n_stacks` lookup in Task 10 actually returns the number of stacks per train; if the deployed scenario has multiple trains, that's not the same as "total number of stacks in plant". Check during Task 17.
