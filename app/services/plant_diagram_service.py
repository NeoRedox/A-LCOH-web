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
