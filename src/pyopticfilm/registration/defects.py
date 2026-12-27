# SPDX-License-Identifier: GPL-3.0-or-later
"""RGB↔IR translation from film defects (dust, hairs, scratches).

Dye film is almost transparent in IR, so the picture is missing from the IR
plane and whole-frame correlation has little to hold on to. Defects block light
in both passes: keep only small details that are dark in both planes and
correlate those.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from pyopticfilm.registration.preprocess import structural_luminance
from pyopticfilm.registration.pyramid import block_mean

_TILE = 512
#: Tile border dropped after the band-pass (FFT wrap-around).
_MARGIN = 24
#: Band-pass sigmas in pixels: grain below, picture tones above.
_SIGMA_FINE = 1.0
_SIGMA_COARSE = 8.0
#: A defect is this many robust sigmas darker than its surroundings.
_THRESHOLD = 4.0
_CEILING = 12.0
#: IR below this fraction of the frame median is holder, not film.
_HOLDER_FRACTION = 0.4
#: Below this the two passes have no defects in common. On 8300i SE scans matching
#: planes score 0.15 to 0.60, and planes that do not belong together under 0.05.
_MIN_SCORE = 0.10
#: Half-width in pixels of the window for the sub-pixel peak. A speck can be two to
#: three times wider in IR than in RGB, and the peak is then wider than a few pixels.
#: A window that cuts the peak off pulls the result towards the whole-pixel maximum.
_PEAK_RADIUS = 8
#: Wider frames are reduced by 2 first (7200 dpi).
_MAX_WIDTH = 6000


@dataclass(frozen=True)
class DefectShift:
    """Shift to apply to the IR plane, in full-resolution pixels."""

    dx: float
    dy: float
    #: Normalized correlation at the peak (0..1).
    score: float


def _defect_map(tile: np.ndarray, band: np.ndarray, valid: np.ndarray) -> np.ndarray:
    logged = np.log(tile + 50.0)
    detail = np.fft.irfft2(np.fft.rfft2(logged - logged.mean()) * band, tile.shape)
    inside = detail[valid]
    sigma = 1.4826 * float(np.median(np.abs(inside - np.median(inside))))
    if sigma <= 0.0:
        return np.zeros(tile.shape, dtype=np.float32)
    depth = -detail / sigma
    return np.where(valid & (depth > _THRESHOLD), np.minimum(depth, _CEILING), 0.0).astype(np.float32)


def _centre(window: np.ndarray, py: int, px: int) -> tuple[float, float]:
    """Centroid of the upper half of the peak. The IR image is softer and its scale
    differs slightly, so the peak can be several pixels wide with an uneven top."""
    y0, x0 = max(py - _PEAK_RADIUS, 0), max(px - _PEAK_RADIUS, 0)
    patch = window[y0 : py + _PEAK_RADIUS + 1, x0 : px + _PEAK_RADIUS + 1]
    weight = np.maximum(patch - 0.5 * float(window[py, px]), 0.0)
    yy, xx = np.mgrid[y0 : y0 + patch.shape[0], x0 : x0 + patch.shape[1]]
    total = float(weight.sum())
    return float((weight * yy).sum()) / total, float((weight * xx).sum()) / total


def estimate_defect_shift(rgb: np.ndarray, ir: np.ndarray, *, max_shift: int = 16) -> DefectShift | None:
    """Shift that puts the IR defects on the RGB ones, or ``None`` without a common peak."""
    ref, mov = np.asarray(rgb), np.asarray(ir)
    if ref.shape[:2] != mov.shape[:2] or min(ref.shape[:2]) < _TILE:
        return None
    scale = 1
    if ref.shape[1] > _MAX_WIDTH:
        scale = 2
        ref, mov = block_mean(ref, 2), block_mean(mov, 2)
    h, w = mov.shape[:2]
    if min(h, w) < _TILE:
        return None

    fy, fx = np.fft.fftfreq(_TILE)[:, None], np.fft.rfftfreq(_TILE)[None, :]
    radius = -2.0 * np.pi**2 * (fx * fx + fy * fy)
    lowpass = np.exp(radius * _SIGMA_COARSE**2).astype(np.float32)
    band = np.exp(radius * _SIGMA_FINE**2).astype(np.float32) - lowpass
    holder = _HOLDER_FRACTION * float(np.median(mov[::8, ::8]))
    border = np.zeros((_TILE, _TILE), dtype=bool)
    border[_MARGIN:-_MARGIN, _MARGIN:-_MARGIN] = True

    cross = np.zeros((_TILE, _TILE // 2 + 1), dtype=np.complex128)
    energy_ref = energy_mov = 0.0
    step = _TILE - 2 * _MARGIN
    ys = sorted({*range(0, h - _TILE + 1, step), h - _TILE})
    xs = sorted({*range(0, w - _TILE + 1, step), w - _TILE})
    for y in ys:
        for x in xs:
            ir_tile = mov[y : y + _TILE, x : x + _TILE].astype(np.float32)
            smooth = np.fft.irfft2(np.fft.rfft2(ir_tile) * lowpass, ir_tile.shape)
            valid = border & (smooth > holder)
            if valid.mean() < 0.25:
                continue
            a = np.fft.rfft2(_defect_map(structural_luminance(ref[y : y + _TILE, x : x + _TILE]), band, valid))
            b = np.fft.rfft2(_defect_map(ir_tile, band, valid))
            # Constant rows and columns are sensor or calibration streaks, not film.
            for spectrum in (a, b):
                spectrum[0, :] = 0.0
                spectrum[:, 0] = 0.0
            cross += a * np.conj(b)
            energy_ref += _energy(a)
            energy_mov += _energy(b)
    if energy_ref <= 0.0 or energy_mov <= 0.0:
        return None

    reach = max(4, max_shift // scale)
    corr = np.fft.irfft2(cross, (_TILE, _TILE)) / np.sqrt(energy_ref * energy_mov)
    # The peak is searched within ``reach``; the margin keeps the sub-pixel window whole
    # for a peak near the limit.
    pad = reach + _PEAK_RADIUS
    window = np.roll(corr, (pad, pad), axis=(0, 1))[: 2 * pad + 1, : 2 * pad + 1]
    search = window[_PEAK_RADIUS:-_PEAK_RADIUS, _PEAK_RADIUS:-_PEAK_RADIUS]
    py, px = (int(v) for v in np.unravel_index(int(search.argmax()), search.shape))
    if not (0 < py < 2 * reach and 0 < px < 2 * reach):
        return None
    py, px = py + _PEAK_RADIUS, px + _PEAK_RADIUS
    peak = float(window[py, px])
    if peak < _MIN_SCORE:
        return None
    cy, cx = _centre(window, py, px)
    dx, dy = cx - pad, cy - pad
    return DefectShift(dx * scale, dy * scale, peak)


def _energy(spectrum: np.ndarray) -> float:
    """Spatial energy of a real tile from its half spectrum."""
    power = np.abs(spectrum) ** 2
    return float((2.0 * power.sum() - power[:, 0].sum() - power[:, -1].sum()) / (_TILE * _TILE))
