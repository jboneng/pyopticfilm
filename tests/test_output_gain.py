# SPDX-License-Identifier: GPL-3.0-or-later
"""``Scanner.scan(output_gain=...)``: a fixed gain instead of the picture-dependent film-base stretch."""

from __future__ import annotations

import numpy as np
import pytest

from pyopticfilm.device.model_7600i_v1 import MODEL_7600I_V1
from pyopticfilm.device.model_8300i_se import MODEL_8300I_SE
from pyopticfilm.device.select import MODEL_7600I_V2
from pyopticfilm.scan.exposure_override import validate_output_gain
from pyopticfilm.scan.pipeline import ImagePipeline
from pyopticfilm.scanner import Scanner
from pyopticfilm.usb.fake import MockScannerTransport


def _frame(highlight: int) -> np.ndarray:
    """The same mid grey in two pictures that differ in their brightest part, with a hot holder margin."""
    rgb = np.full((100, 100, 3), 8000, dtype=np.uint16)
    rgb[40:60, 40:60] = highlight
    rgb[:2] = 45000
    return rgb


def _finish(pipe: ImagePipeline, rgb: np.ndarray, **kwargs) -> np.ndarray:
    return pipe.clamp_border_highlights(pipe.expose_film_base(rgb, source="test", **kwargs))


@pytest.mark.parametrize("preserve_headroom", [False, True])
def test_a_fixed_gain_does_not_depend_on_the_picture(preserve_headroom):
    pipe = ImagePipeline(MODEL_8300I_SE)
    auto = [_finish(pipe, _frame(h), preserve_headroom=preserve_headroom)[20, 20, 0] for h in (12000, 30000)]
    assert auto[0] > 1.5 * auto[1]

    pipe.output_gain = 1.35
    for highlight in (12000, 30000):
        rgb = _frame(highlight)
        out = _finish(pipe, rgb, preserve_headroom=preserve_headroom)
        assert np.array_equal(out, np.rint(rgb * np.float32(1.35)).astype(np.uint16))  # margin included


def test_gain_one_is_the_linear_data_and_large_values_clip():
    pipe = ImagePipeline(MODEL_8300I_SE)
    rgb = _frame(30000)
    pipe.output_gain = 1.0
    assert np.array_equal(_finish(pipe, rgb), rgb)
    pipe.output_gain = 3.0
    assert _finish(pipe, rgb).max() == 65535


@pytest.mark.parametrize("value", [0, -1.0, float("nan"), float("inf")])
def test_out_of_range_gains_are_rejected(value):
    with pytest.raises(ValueError, match="output_gain"):
        validate_output_gain(value)


@pytest.mark.parametrize("value", ["1.0", True])
def test_gains_of_the_wrong_type_are_rejected(value):
    with pytest.raises(TypeError, match="output_gain"):
        validate_output_gain(value)


@pytest.mark.parametrize(
    ("model", "kwargs"),
    [
        (MODEL_7600I_V2, {"single_pass_exposure": 14000}),
        (MODEL_7600I_V2, {"multi_exposure": True}),
        (MODEL_8300I_SE, {}),
        (MODEL_8300I_SE, {"infrared": True}),
        (MODEL_8300I_SE, {"multi_exposure": True}),
    ],
    ids=["gl845", "gl845-me", "gl128", "gl128-ir", "gl128-me"],
)
def test_scan_scales_the_linear_image_and_leaves_infrared_alone(tmp_path, model, kwargs):
    def scan(output_gain):
        scanner = Scanner.open_fake(model, MockScannerTransport(), calib_cache=tmp_path / "calib.json")
        return scanner.scan(resolution=900, area=(0.3, 0.3, 0.4, 0.4), apply_calib=False,
                            output_gain=output_gain, **kwargs)

    linear, half = scan(1.0), scan(0.5)
    assert linear.rgb.max() > 0
    assert np.array_equal(half.rgb, np.rint(linear.rgb * np.float32(0.5)).astype(np.uint16))
    if kwargs.get("infrared"):
        assert np.array_equal(half.ir, linear.ir)


def test_the_gain_lasts_for_one_scan(tmp_path):
    def second_scan(first_gain):  # the mock's data moves on with every scan, so compare equal positions
        scanner = Scanner.open_fake(MODEL_7600I_V2, MockScannerTransport(), calib_cache=tmp_path / "calib.json")
        kwargs = {"resolution": 900, "area": (0.3, 0.3, 0.4, 0.4), "apply_calib": False, "single_pass_exposure": 14000}
        scanner.scan(output_gain=first_gain, **kwargs)
        return scanner.scan(**kwargs).rgb

    assert np.array_equal(second_scan(0.5), second_scan(None))


def test_the_7600i_v1_rejects_it(tmp_path):
    scanner = Scanner.open_fake(MODEL_7600I_V1, calib_cache=tmp_path / "calib.json")
    with pytest.raises(NotImplementedError, match="never stretched"):
        scanner.scan(resolution=3600, output_gain=1.0)
