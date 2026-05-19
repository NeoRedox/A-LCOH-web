"""Plant Flow Diagram (PFD) composition service.

Composes an annotated PFD raster image using Pillow over a static base
PNG. Live scenario values (n_stacks, n_cells, peak power, capacity
factor, H2 generation, water consumption) are drawn as text overlays
at fixed pixel coordinates that match the reference notebook
(LCOH-v1.5-40-local.ipynb, cells around line 4554-4700).

Cyclomatic complexity:
    generate_plant_diagram = 4
    _resolve_font = 2
    _clip_text = 3
    _draw_table = 3
    _draw_text_with_bg = 1
    _format_value = 3
    _prepare_streams_table = 2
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
# Water consumption label sits in the empty band between the title and the
# "DI Water" inlet, since the historical y=565 position overlapped the
# Water Tank-101 icon on the base PFD.
_WATER_XY = (73, 374)
_POWER_XY = (73, 955)
_H2_XY = (1295, 525)
_DOTS_XY = (835, 900)
_COPYRIGHT_XY = (505, 1115)
_NSTACKS_XY = (809, 1007)
_NCELLS_XY = (975, 905)
_TABLE_XY = (1155, 625)
_LOGO_XY = (1420, 60)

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

# Maps artifact column names → (short display label, pixel width, is_numeric).
# Only columns listed here appear in the PFD table; order determines left-to-right sequence.
_STREAM_COL_SPEC: list[tuple[str, str, int, bool]] = [
    ("Stream",                 "Stream",       55, False),
    ("Components",             "Comp.",        58, False),
    ("Phase",                  "Ph.",          45, False),
    ("Flow per train (kg/h)",  "Flow/train\nkg/h", 88, True),
    ("Flow (kg/h)",            "Flow plant\nkg/h", 92, True),
    ("Pressure (bar)",         "P\nbar",       60, True),
    ("Temperature (C)",        "T\n°C",        55, True),
]

# Pre-computed col widths list for _draw_table (derived from _STREAM_COL_SPEC above).
_TABLE_COL_WIDTHS = [w for _, _, w, _ in _STREAM_COL_SPEC]


def _format_value(val: float) -> str:
    """Format a numeric value with thousands separator and adaptive decimal places.

    Rules (applied to abs(val)):
      < 10   → 3 decimal places
      < 100  → 2 decimal places
      >= 100 → 1 decimal place

    Cyclomatic complexity: 3
    Algorithmic complexity: O(1)
    """
    abs_val = abs(val)
    if abs_val < 10:
        decimals = 3
    elif abs_val < 100:
        decimals = 2
    else:
        decimals = 1
    return f"{val:,.{decimals}f}"


def _prepare_streams_table(streams: list[dict]) -> list[dict]:
    """Rename column keys to short display labels and format numeric cells.

    Skips columns not listed in _STREAM_COL_SPEC. Numeric columns are
    formatted with _format_value (thousands separator + adaptive decimals).

    Cyclomatic complexity: 2
    Algorithmic complexity: O(R*C) where R is rows and C is columns
    """
    result: list[dict] = []
    for row in streams:
        new_row: dict[str, str] = {}
        for src_key, label, _width, is_numeric in _STREAM_COL_SPEC:
            val = row.get(src_key, "")
            if is_numeric and val != "":
                try:
                    val = _format_value(float(val))
                except (ValueError, TypeError):
                    val = str(val)
            else:
                val = str(val)
            new_row[label] = val
        result.append(new_row)
    return result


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


_CELL_PAD_X: int = 4  # horizontal padding inside each cell (left and right)


def _clip_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.ImageFont,
    max_px: int,
) -> str:
    """Return text truncated with '…' so it fits within max_px pixels.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(L) where L is the length of text
    """
    if draw.textlength(text, font=font) <= max_px:
        return text
    ellipsis = "…"
    while text and draw.textlength(text + ellipsis, font=font) > max_px:
        text = text[:-1]
    return text + ellipsis


def _draw_table(
    draw: ImageDraw.ImageDraw,
    top_left: tuple[int, int],
    table_data: list[dict],
    col_widths: list[int],
    row_height: int,
    font: ImageFont.ImageFont,
) -> None:
    """Draw a bordered table with fixed column widths; text is clipped to fit.

    Cyclomatic complexity: 3
    Algorithmic complexity: O(R*C) where R, C are rows and columns
    """
    if not table_data:
        return
    columns = list(table_data[0].keys())
    max_text_widths = [w - 2 * _CELL_PAD_X for w in col_widths]

    x0, y0 = top_left
    # Header row — labels may contain "\n" for two-line headers
    x = x0
    for col, w in zip(columns, col_widths):
        draw.rectangle([x, y0, x + w, y0 + row_height], outline="black", fill="lightgrey")
        draw.multiline_text((x + _CELL_PAD_X, y0 + 2), col, fill="black", font=font)
        x += w

    # Data rows — clip single-line text to column width
    for r, row in enumerate(table_data, start=1):
        y = y0 + r * row_height
        x = x0
        for col, w, max_w in zip(columns, col_widths, max_text_widths):
            draw.rectangle([x, y, x + w, y + row_height], outline="black", fill="white")
            cell_text = _clip_text(draw, str(row.get(col, "")), font, max_w)
            draw.text((x + _CELL_PAD_X, y + 8), cell_text, fill="black", font=font)
            x += w


def generate_plant_diagram(
    base_image_path: Path,
    overlay_image_path: Path,
    n_stacks: int,
    n_cells_per_stack: int,
    n_trains: int,
    max_power_kw: float,
    capacity_factor: float,
    yearly_h2_ton: float,
    yearly_water_ton: float,
    streams_at_peak: list[dict],
    output_dir: Path,
) -> Path:
    """Compose annotated PFD PNG and return its filesystem path.

    All extensive inputs (max_power_kw, yearly_h2_ton, yearly_water_ton, and
    the Flow column of streams_at_peak) are interpreted as plant-wide values;
    per-train counterparts are derived by dividing by n_trains.

    Cyclomatic complexity: 5
    Algorithmic complexity: O(P) where P is the pixel count of the base image
    """
    img = Image.open(base_image_path).convert("RGB")
    draw = ImageDraw.Draw(img)

    title_font = _resolve_font(_TITLE_FONT_SIZE)
    label_font = _resolve_font(_LABEL_FONT_SIZE)
    table_font = _resolve_font(_TABLE_FONT_SIZE)
    dots_font = _resolve_font(_DOTS_FONT_SIZE)
    copyright_font = _resolve_font(_COPYRIGHT_FONT_SIZE)

    n_trains = max(1, int(n_trains))

    # Title (top-left, large)
    draw.text(_TITLE_XY, "Train 1- PFD: \nHydrogen Plant", fill="black", font=title_font)

    # Water consumption (left side) — per train and plant
    water_per_train = yearly_water_ton / n_trains
    draw.text(
        _WATER_XY,
        (
            f"■ Average water consumption:\n"
            f"  per train: {water_per_train:,.3f} Ton/year\n"
            f"  plant:     {yearly_water_ton:,.3f} Ton/year"
        ),
        fill="black",
        font=label_font,
    )

    # Peak power + capacity factor (bottom-left) — per train and plant
    max_power_mw = max_power_kw / 1000.0
    max_power_mw_per_train = max_power_mw / n_trains
    draw.text(
        _POWER_XY,
        (
            f"■ Peak Power input generation:\n"
            f"  per train: {max_power_mw_per_train:,.3f} MW\n"
            f"  plant:     {max_power_mw:,.3f} MW\n"
            f"  Capacity factor: {capacity_factor:.3f}"
        ),
        fill="black",
        font=label_font,
    )

    # H2 generation (top-right) — per train and plant. First line is split
    # across two lines because the box hugs the right edge of the PFD image.
    h2_per_train = yearly_h2_ton / n_trains
    draw.text(
        _H2_XY,
        (
            f"■ Average Hydrogen\n"
            f"  generation:\n"
            f"  per train: {h2_per_train:,.3f} Ton/year\n"
            f"  plant:     {yearly_h2_ton:,.3f} Ton/year"
        ),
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

    # Streams table: derive per-train Flow from plant Flow, then format & draw.
    streams_with_per_train: list[dict] = []
    for row in streams_at_peak:
        try:
            plant_flow = float(row.get("Flow (kg/h)", row.get("Flow", 0.0)))
        except (TypeError, ValueError):
            plant_flow = 0.0
        streams_with_per_train.append(
            {**row, "Flow per train (kg/h)": plant_flow / n_trains}
        )

    _draw_table(
        draw=draw,
        top_left=_TABLE_XY,
        table_data=_prepare_streams_table(streams_with_per_train),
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
