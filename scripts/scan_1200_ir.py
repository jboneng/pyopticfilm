# SPDX-License-Identifier: GPL-3.0-or-later
"""Colour scan, then infrared scan, at 1200 dpi over the Scan Lab full window.

For the GL128 models with infrared (8200i SE, 8300i SE): 1200 dpi and the
``preview_safe`` bring-up window exist only there. For an ordinary scan on any
model, use ``examples/scan.py``.

Requires WinUSB/libusb binding and ``tifffile`` for TIFF output
(``uv sync --group lab``)::

    uv run python scripts/scan_1200_ir.py
    uv run python scripts/scan_1200_ir.py --out ./frames
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pyopticfilm import Scanner
from pyopticfilm.image import save_gray16_tiff
from pyopticfilm.scan.bringup import bringup_scan_geometry, is_gl128_opticfilm

DPI = 1200


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=Path("scan_1200_ir"),
        help="Output folder for colour.tif, ir.tif and ir_plane.tif",
    )
    parser.add_argument("--device", default=None, help="device_id; default: first scan-ready scanner")
    args = parser.parse_args()

    with Scanner.open(args.device) as scanner:
        model = scanner.model
        if not is_gl128_opticfilm(model) or not model.supports_infrared or getattr(model, "film_loader", False):
            print(f"{model.model}: this script needs a GL128 scanner with infrared.", file=sys.stderr)
            return 1

        out = args.out
        out.mkdir(parents=True, exist_ok=True)
        geometry, _meta = bringup_scan_geometry(model, DPI, profile="preview_safe")
        print(f"Scanning {model.model} at {DPI} dpi (preview_safe window)…")

        colour = scanner.scan(resolution=DPI, mode="color", geometry=geometry)
        colour_path = colour.save_tiff(out / "colour.tif")
        print(f"Colour: {colour.rgb.shape} → {colour_path}")

        ir = scanner.scan(resolution=DPI, mode="infrared", geometry=geometry)
        ir_path = ir.save_tiff(out / "ir.tif")
        print(f"Infrared (all three CCD rows): {ir.rgb.shape} → {ir_path}")
        if ir.ir is not None:
            plane_path = save_gray16_tiff(ir.ir, out / "ir_plane.tif", dpi=ir.dpi)
            print(f"Infrared plane: {ir.ir.shape} → {plane_path}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
