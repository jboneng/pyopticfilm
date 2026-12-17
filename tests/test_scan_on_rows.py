# SPDX-License-Identifier: GPL-3.0-or-later
"""``Scanner.scan(on_rows=...)``: the rows read so far, for a preview drawn while it scans."""

from __future__ import annotations

import numpy as np

import pyopticfilm.scan.session as sess
from pyopticfilm.device.select import MODEL_7600I_V2
from pyopticfilm.scanner import Scanner
from pyopticfilm.usb.fake import MockScannerTransport


def _scan(tmp_path, **kwargs) -> np.ndarray:
    scanner = Scanner.open_fake(MODEL_7600I_V2, MockScannerTransport(), calib_cache=tmp_path / "calib.json")
    image = scanner.scan(resolution=900, apply_calib=False, single_pass_exposure=14000, **kwargs)
    return np.asarray(image.rgb)


def test_on_rows_gets_growing_rows_and_leaves_the_image_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(sess, "ON_ROWS_INTERVAL_S", 0.0)
    calls: list[tuple[tuple[int, ...], int, np.dtype]] = []
    image = _scan(tmp_path, on_rows=lambda rows, total: calls.append((rows.shape, total, rows.dtype)))

    assert np.array_equal(image, _scan(tmp_path))
    assert len(calls) > 2
    heights = [shape[0] for shape, _total, _dtype in calls]
    assert heights == sorted(heights) and heights[0] >= 1 and heights[-1] < image.shape[0]
    assert {shape[1] for shape, _total, _dtype in calls} == {calls[0][0][1]}
    assert abs(calls[0][0][1] - image.shape[1]) <= 16  # the final image may trim USB-end columns
    assert {total for _shape, total, _dtype in calls} == {image.shape[0]}
    assert {dtype for _shape, _total, dtype in calls} == {np.dtype(np.uint16)}


def test_a_failing_on_rows_does_not_fail_the_scan(tmp_path, monkeypatch):
    monkeypatch.setattr(sess, "ON_ROWS_INTERVAL_S", 0.0)

    def broken(_rows, _total):
        raise RuntimeError("preview broke")

    assert np.array_equal(_scan(tmp_path, on_rows=broken), _scan(tmp_path))
