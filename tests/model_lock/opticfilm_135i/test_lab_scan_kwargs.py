# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i Scan Lab scan kwargs — do not retarget to match new code."""

from __future__ import annotations

from pyopticfilm.device.model_135i import MODEL_135I
from tools.scanlab.backend import is_film_loader, lab_scan_kwargs


def test_lab_scans_one_frame_slot():
    assert is_film_loader(MODEL_135I)
    kwargs = lab_scan_kwargs(MODEL_135I, dpi=3600, kind="scan", crop_norm=None, frame=2)
    assert kwargs == {"resolution": 3600, "area": None, "frame": 2}


def test_lab_prescan_ignores_the_crop():
    kwargs = lab_scan_kwargs(
        MODEL_135I, dpi=600, kind="prescan", crop_norm=(0.25, 0.25, 0.75, 0.75), frame=0
    )
    assert kwargs == {"resolution": 600, "area": None, "frame": 0}


def test_lab_whole_strip_passes_no_frame():
    kwargs = lab_scan_kwargs(MODEL_135I, dpi=600, kind="scan", crop_norm=None, frame=None)
    assert kwargs == {"resolution": 600, "area": None, "frame": None}


def test_lab_crop_is_a_crop_of_the_frame_slot():
    kwargs = lab_scan_kwargs(
        MODEL_135I, dpi=3600, kind="scan", crop_norm=(0.25, 0.25, 0.75, 0.75), frame=0
    )
    assert kwargs["frame"] == 0
    assert kwargs["area"] is not None
    assert len(kwargs["area"]) == 4
