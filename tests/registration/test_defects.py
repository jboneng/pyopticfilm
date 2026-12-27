# SPDX-License-Identifier: GPL-3.0-or-later
"""RGB↔IR registration by film defects on synthetic colour film."""

from __future__ import annotations

import numpy as np
import pytest

from pyopticfilm import pass_align
from pyopticfilm.registration.defects import estimate_defect_shift


def _blur(noise: np.ndarray, sigma: float) -> np.ndarray:
    h, w = noise.shape
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.rfftfreq(w)[None, :]
    return np.fft.irfft2(np.fft.rfft2(noise) * np.exp(-2.0 * np.pi**2 * sigma**2 * (fx**2 + fy**2)), noise.shape)


def _film(
    shift: tuple[float, float], *, defects: bool = True, seed: int = 5, ir_softness: float = 1.0
) -> tuple[np.ndarray, np.ndarray]:
    """RGB with picture, grain and defects; IR with the defects only, displaced by ``shift``.

    ``ir_softness`` widens every defect in the IR plane by that factor and makes it
    shallower, so that it blocks the same amount of light.
    """
    rng = np.random.default_rng(seed)
    h, w = 900, 1200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    picture = _blur(rng.standard_normal((h, w)), 25.0)
    picture = 20000.0 + 6000.0 * picture / picture.std()
    spots = list(zip(rng.uniform(40, w - 40, 160), rng.uniform(40, h - 40, 160), rng.uniform(0.3, 0.9, 160), strict=True))

    def transmission(dx: float, dy: float, softness: float = 1.0) -> np.ndarray:
        out = np.ones((h, w))
        if defects:
            for x, y, depth in spots:
                window = np.s_[int(y) - 20 : int(y) + 21, int(x) - 20 : int(x) + 21]
                sigma = 1.8 * softness
                blob = np.exp(-((xx[window] - x - dx) ** 2 + (yy[window] - y - dy) ** 2) / (2 * sigma**2))
                out[window] *= 1.0 - depth / softness**2 * blob
        return out

    grain = 1.0 + 0.05 * rng.standard_normal((h, w, 3))
    rgb = picture[:, :, None] * grain * transmission(0.0, 0.0)[:, :, None]
    ir = 45000.0 * (1.0 + 0.01 * rng.standard_normal((h, w))) * transmission(*shift, ir_softness)
    return tuple(np.clip(np.rint(a), 0, 65535).astype(np.uint16) for a in (rgb, ir))


@pytest.mark.parametrize("shift", [(0.0, 0.0), (0.2, -1.8), (-4.8, 2.2), (7.4, -6.3)])
def test_recovers_the_shift_of_the_defects(shift):
    rgb, ir = _film(shift)
    found = estimate_defect_shift(rgb, ir)
    assert found is not None
    assert found.dx == pytest.approx(-shift[0], abs=0.15)
    assert found.dy == pytest.approx(-shift[1], abs=0.15)


@pytest.mark.parametrize("shift", [(0.14, -0.62), (0.44, -6.04), (-0.72, 1.41), (-13.3, 12.6)])
def test_recovers_the_shift_when_the_ir_plane_is_softer(shift):
    """A speck is two to three times wider in IR on some scanners, which makes the
    correlation peak several pixels wide."""
    rgb, ir = _film(shift, ir_softness=2.5)
    found = estimate_defect_shift(rgb, ir)
    assert found is not None
    assert found.dx == pytest.approx(-shift[0], abs=0.15)
    assert found.dy == pytest.approx(-shift[1], abs=0.15)


def test_aligned_plane_has_no_shift_left():
    rgb, ir = _film((0.2, -1.8))
    aligned, _shift = pass_align.align_ir_by_defects_result(rgb, ir)
    left = estimate_defect_shift(rgb, aligned)
    assert aligned.dtype == ir.dtype and aligned.shape == ir.shape
    assert abs(left.dx) <= 0.2 and abs(left.dy) <= 0.2


def test_unrelated_planes_are_rejected():
    rgb, _ = _film((0.0, 0.0), seed=5)
    _, ir = _film((0.0, 0.0), seed=6)
    assert estimate_defect_shift(rgb, ir) is None


def test_film_without_defects_uses_the_previous_registration(monkeypatch):
    rgb, ir = _film((0.0, 0.0), defects=False)
    assert estimate_defect_shift(rgb, ir) is None
    monkeypatch.setattr(pass_align, "align_ir_to_rgb_result", lambda _rgb, plane: (plane, (0.5, 0.25)))
    assert pass_align.align_ir_by_defects_result(rgb, ir)[1] == (0.5, 0.25)


def test_small_planes_are_left_to_the_previous_registration():
    assert estimate_defect_shift(np.ones((64, 64, 3), np.uint16), np.ones((64, 64), np.uint16)) is None


def test_fixed_columns_do_not_hold_the_shift_at_zero():
    """Sensor streaks sit on the same columns in both passes."""
    rgb, ir = _film((3.0, 1.0))
    columns = np.random.default_rng(9).choice(np.arange(20, 1180), 25, replace=False)
    rgb[:, columns] = (rgb[:, columns] * 0.7).astype(np.uint16)
    ir[:, columns] = (ir[:, columns] * 0.9).astype(np.uint16)
    found = estimate_defect_shift(rgb, ir)
    assert found is not None
    assert found.dx == pytest.approx(-3.0, abs=0.5)
    assert found.dy == pytest.approx(-1.0, abs=0.5)
