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
        f"■ Average water \n consumption: \n {yearly_water_ton:,.3f} Ton/year",
        fill="black",
        font=label_font,
    )

    # Peak power + capacity factor (bottom-left)
    max_power_mw = max_power_kw / 1000.0
    draw.text(
        _POWER_XY,
        f"■ Peak Power input \n generation: \n {max_power_mw:,.3f} MW \n Capacity factor : {capacity_factor:.3f}",
        fill="black",
        font=label_font,
    )

    # H2 generation (top-right)
    draw.text(
        _H2_XY,
        f"■ Average Hydrogen \n generation: \n {yearly_h2_ton:,.3f} Ton/year",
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
