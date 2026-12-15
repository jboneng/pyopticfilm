# SPDX-License-Identifier: GPL-3.0-or-later
"""Unit tests for adaptive ME long-pass exposure selection."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from pyopticfilm.device.model_8100_v2 import MODEL_8100_V2
from pyopticfilm.device.model_8200i_se import MODEL_8200I_SE
from pyopticfilm.device.model_8300i_se import MODEL_8300I_SE
from pyopticfilm.scan.me_exposure import (
    choose_long_exposure,
    clamp_long_exposure,
    lit_pixels,
    select_long_exposure,
)
from pyopticfilm.scan.session_gl128 import clamp_me_long


def _rgb(value: float, shape: tuple[int, int] = (32, 32)) -> np.ndarray:
    h, w = shape
    return np.full((h, w, 3), value, dtype=np.float64)


def test_choose_long_dense_frame_raises_exposure():
    # p05 ≈ 1765 → need ~5.7× to reach target 10000
    short = _rgb(1765.0)
    proposed = choose_long_exposure(short, 14000, target_dense_dn=10000.0)
    assert proposed > 42000
    assert proposed == pytest.approx(14000 * (10000.0 / 1765.0), rel=1e-6)


def test_choose_long_thin_frame_low_ratio():
    # Already bright dense region → ratio near 1
    short = _rgb(12000.0)
    proposed = choose_long_exposure(short, 14000, target_dense_dn=10000.0)
    assert proposed < 42000
    assert proposed == pytest.approx(14000 * (10000.0 / 12000.0), rel=1e-6)


def test_clamp_above_hardware_max():
    selected, reason = clamp_long_exposure(
        100000,
        short_exposure=14000,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=7.0,
    )
    assert selected == 85000
    assert "hardware" in reason


def test_clamp_below_adaptive_min():
    selected, reason = clamp_long_exposure(
        20000,
        short_exposure=14000,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=7.0,
    )
    assert selected == 42000
    assert "minimum" in reason


def test_clamp_respects_max_ratio():
    # short*5 = 70000 caps before adaptive/hardware 85000
    selected, reason = clamp_long_exposure(
        100000,
        short_exposure=14000,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=5.0,
    )
    assert selected == 70000
    assert "hardware" in reason


def test_select_dense_rises_toward_max():
    # Very dense: p05=1000 → proposed ≈ 140000 → clamp to 85000
    short = _rgb(1000.0)
    decision = select_long_exposure(
        short,
        14000,
        target_dense_dn=10000.0,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=7.0,
        default_long=42000,
    )
    assert decision.proposed > 85000
    assert decision.selected == 85000
    assert decision.reason.startswith("clamped")


def test_select_thin_stays_at_adaptive_min():
    short = _rgb(12000.0)
    decision = select_long_exposure(
        short,
        14000,
        target_dense_dn=10000.0,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=7.0,
        default_long=42000,
    )
    assert decision.selected == 42000
    assert "minimum" in decision.reason


def test_select_nan_fallback():
    short = np.full((8, 8, 3), np.nan, dtype=np.float64)
    decision = select_long_exposure(
        short,
        14000,
        default_long=42000,
        adaptive_min=42000,
        adaptive_max=85000,
        hardware_max=85000,
        max_ratio=7.0,
    )
    assert decision.selected == 42000
    assert decision.reason == "fallback"


def test_select_empty_fallback():
    short = np.zeros((0, 0, 3), dtype=np.float64)
    decision = select_long_exposure(short, 14000, default_long=42000)
    assert decision.selected == 42000
    assert decision.reason == "fallback"


def test_model_adaptive_envelope_defaults():
    assert MODEL_8200I_SE.exposure_long == 42000
    assert MODEL_8200I_SE.me_adaptive_min_exposure == 42000
    assert MODEL_8200I_SE.me_adaptive_max_exposure == 85000
    assert MODEL_8200I_SE.me_hardware_max_exposure == 85000
    assert MODEL_8200I_SE.me_long_clamp_min == 14000
    assert MODEL_8200I_SE.me_long_clamp_max == 85000
    assert MODEL_8200I_SE.me_max_exposure_ratio == 7.0
    assert MODEL_8200I_SE.me_target_dense_dn == 10000.0


def test_v2_me_long_clamp_matches_se():
    """V2 uses the same 14000–85000 envelope, cut to 64000 at 7200 dpi."""
    assert MODEL_8100_V2.me_long_clamp_min == 14000
    assert MODEL_8100_V2.me_long_clamp_max == 85000
    assert MODEL_8100_V2.me_long_clamp_max_native == 64000
    assert clamp_me_long(MODEL_8100_V2, 1800, 85000) == 85000
    assert clamp_me_long(MODEL_8100_V2, 1800, 90000) == 85000
    assert clamp_me_long(MODEL_8100_V2, 7200, 85000) == 64000


@pytest.mark.parametrize("model", [MODEL_8200I_SE, MODEL_8100_V2, MODEL_8300I_SE])
def test_me_long_capped_at_64000_only_at_7200(model):
    """The 16-bit scan motor table margin at oversample 1; a model may lower it."""
    assert clamp_me_long(model, 7200, 85000) == 64000
    assert clamp_me_long(model, 7200, 64000) == 64000
    assert clamp_me_long(model, 3600, 85000) == 85000
    lowered = replace(model, me_long_clamp_max_native=42000)
    assert clamp_me_long(lowered, 7200, 64000) == 42000


def test_native_cap_never_exceeds_16_bit_table():
    """A model raising the native cap still cannot pass the 64000 table margin."""
    raised = replace(MODEL_8200I_SE, me_long_clamp_max_native=80000)
    assert clamp_me_long(raised, 7200, 85000) == 64000


def _frame_in_holder(film: float) -> np.ndarray:
    """A 100x100 frame: film in the middle 60 columns, holder (7, 0, 0) beside it."""
    frame = np.zeros((100, 100, 3), dtype=np.uint16)
    frame[..., 0] = 7
    frame[:, 20:80, :] = int(film)
    return frame


def test_holder_in_the_window_drives_the_proposal_to_the_cap():
    decision = select_long_exposure(
        _frame_in_holder(3000), 14000, adaptive_max=64000, hardware_max=64000
    )
    assert decision.dense_p05 == (7.0, 0.0, 0.0)
    assert decision.selected == 64000


def test_lit_pixels_leave_the_holder_out_of_the_metering():
    from pyopticfilm.device.model_135i import MODEL_135I

    metered = lit_pixels(_frame_in_holder(3000), MODEL_135I.me_meter_floor_dn)
    assert metered.shape == (6000, 1, 3)
    decision = select_long_exposure(metered, 14000, adaptive_max=64000, hardware_max=64000)
    assert decision.dense_p05 == (3000.0, 3000.0, 3000.0)
    assert decision.selected == round(14000 * 10000 / 3000)
    assert decision.reason == "adaptive"


def test_lit_pixels_without_a_floor_or_without_film_return_the_frame():
    frame = _frame_in_holder(3000)
    assert lit_pixels(frame, 0.0) is frame
    dark = np.zeros((8, 8, 3), dtype=np.uint16)
    assert lit_pixels(dark, 64.0) is dark
