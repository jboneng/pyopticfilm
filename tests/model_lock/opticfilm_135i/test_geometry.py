# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i frame, crop and strip geometry — do not retarget to match new code."""

from __future__ import annotations

import pytest

from pyopticfilm.device.model_135i import MODEL_135I
from pyopticfilm.scan.geometry import compute_geometry, compute_strip_geometry
from pyopticfilm.scan.session_gl128_loader import (
    MAX_PASS_RAW_BYTES,
    loader_feed_steps,
    loader_travel_end,
)


@pytest.mark.parametrize(
    ("dpi", "pixels", "lines", "end", "lperiod", "dpiset", "lincnt"),
    [
        (150, 864, 896, 5219, 11023, 200, 1802),
        (300, 864, 896, 5219, 11023, 200, 1802),
        (600, 864, 896, 5219, 11023, 200, 1802),  # run on hardware
        (720, 1036, 1075, 5215, 11066, 240, 2162),
        (900, 1296, 1344, 5219, 11131, 300, 2702),
        (1200, 1728, 1792, 5219, 11239, 400, 3602),
        (1800, 2592, 2688, 5219, 11455, 600, 5402),
        (3600, 5184, 5376, 5219, 13399, 1200, 10802),  # run on hardware
        (7200, 10368, 10752, 10403, 15991, 1200, 21610),  # run on hardware
    ],
)
def test_full_frame_geometry(dpi, pixels, lines, end, lperiod, dpiset, lincnt):
    g = compute_geometry(dpi, model=MODEL_135I)
    assert (g.pixels, g.lines) == (pixels, lines)
    assert (g.pixel_startx, g.pixel_endx) == (35, end)
    assert (g.exposure_lperiod, g.register_dpiset) == (lperiod, dpiset)
    # LINCNT counts a visible and an infrared line per output line.
    assert g.lincnt_register == lincnt
    assert g.total_bytes == lincnt * pixels * 6


@pytest.mark.parametrize(
    ("dpi", "shifts"),
    [(600, (4, 2, 0)), (720, (5, 2, 0)), (1200, (8, 4, 0)), (3600, (24, 12, 0)), (7200, (48, 24, 0))],
)
def test_line_shifts(dpi, shifts):
    g = compute_geometry(dpi, model=MODEL_135I)
    assert (g.shift_r, g.shift_g, g.shift_b) == shifts


def test_7200_unstaggers_by_sensor_column():
    g = compute_geometry(7200, model=MODEL_135I)
    assert (g.stagger_y, g.num_staggered_lines, g.stagger_phase) == ((4, 0), 4, 35)
    for dpi in (600, 1200, 3600):
        assert compute_geometry(dpi, model=MODEL_135I).stagger_y == ()


def test_3600_centre_crop():
    # --crop 0.25,0.25,0.75,0.75 gave 2592 x 2688 px on hardware (#166).
    g = compute_geometry(3600, model=MODEL_135I, area=(0.25, 0.25, 0.75, 0.75))
    assert (g.pixels, g.lines) == (2592, 2688)
    assert (g.pixel_startx, g.pixel_endx) == (1331, 3923)
    assert g.starty == 2688
    assert (g.exposure_lperiod, g.lincnt_register) == (12103, 5426)
    assert loader_feed_steps(MODEL_135I, g, 0) == 6438 + 2688


def test_frame_feeds_and_travel():
    full = compute_geometry(3600, model=MODEL_135I)
    assert [loader_feed_steps(MODEL_135I, full, i) for i in range(5)] == [6438, 17190, 27942, 38694, 49446]
    g7200 = compute_geometry(7200, model=MODEL_135I)
    ends = [loader_travel_end(MODEL_135I, g7200, i) for i in range(7)]
    assert ends == [17243, 27995, 38747, 49499, 60251, 71003, 81755]
    # Frames 0 to 5 fit the loader travel; a seventh does not.
    assert ends[5] <= MODEL_135I.loader_travel_steps() < ends[6]


@pytest.mark.parametrize(
    ("dpi", "pixels", "lines", "lincnt", "travel_end"),
    [(600, 864, 5550, 11110, 73074), (3600, 5184, 33300, 66650, 73064)],
)
def test_whole_strip_geometry(dpi, pixels, lines, lincnt, travel_end):
    # The 600 dpi strip came out as 5550 x 864 on hardware (#166).
    g = compute_strip_geometry(dpi, model=MODEL_135I)
    assert (g.pixels, g.lines, g.lincnt_register) == (pixels, lines, lincnt)
    assert loader_feed_steps(MODEL_135I, g, None) == 6414
    assert loader_travel_end(MODEL_135I, g, None) == travel_end


def test_pass_size_limit():
    assert compute_geometry(7200, model=MODEL_135I).total_bytes == 1344314880
    assert compute_geometry(7200, model=MODEL_135I).total_bytes < MAX_PASS_RAW_BYTES
    assert compute_strip_geometry(3600, model=MODEL_135I).total_bytes < MAX_PASS_RAW_BYTES
    assert compute_strip_geometry(7200, model=MODEL_135I).total_bytes > MAX_PASS_RAW_BYTES
