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


def test_rows_are_decoded_incrementally_and_match_one_whole_decode():
    """Each call decodes only its new rows (plus the look-ahead), and the result is the same image.

    7200 dpi has both colour line shifts and the 4-row CCD stagger, the hardest case to slice.
    """
    from dataclasses import replace
    from types import SimpleNamespace

    from pyopticfilm.device.select import create_asic
    from pyopticfilm.scan.geometry import compute_geometry
    from pyopticfilm.scan.session import ScanSession
    from pyopticfilm.usb.protocol import GenesysUsbProtocol

    geo = compute_geometry(7200, model=MODEL_7600I_V2, area=(0.3, 0.3, 0.32, 0.4))
    margin = geo.optical_line_count - geo.lines
    session = ScanSession(create_asic(GenesysUsbProtocol(MockScannerTransport()), MODEL_7600I_V2), MODEL_7600I_V2)
    session.calibrator = SimpleNamespace(should_apply_host_calib=lambda: True)
    rng = np.random.default_rng(186)
    width = geo.line_bytes // 6
    calib = SimpleNamespace(
        dark=rng.integers(500, 1500, (width, 3), dtype=np.uint16),
        white=rng.integers(40000, 60000, (width, 3), dtype=np.uint16),
    )
    raw = bytearray(rng.integers(0, 65535, geo.optical_line_count * width * 3, dtype=np.uint16).tobytes())

    sizes: list[int] = []
    assemble = session.pipeline.assemble

    def spy(raw_bytes, geometry, **kwargs):
        sizes.append(len(raw_bytes) // geo.line_bytes)
        return assemble(raw_bytes, geometry, **kwargs)

    session.pipeline.assemble = spy
    seen: list[np.ndarray] = []
    emit = session._partial_rows(geo, calib, lambda rows, total: seen.append(rows.copy()))
    for n in range(8, geo.optical_line_count, 8):  # the read loop's 8-line chunks
        emit(raw[: n * geo.line_bytes])

    # Bounded wherever the pass is: one chunk, plus the new rows needed to exceed the look-ahead, plus it.
    assert max(sizes) <= 8 + 2 * margin
    session.pipeline.assemble = assemble
    n = (geo.optical_line_count - 1) // 8 * 8
    whole = assemble(
        bytes(raw[: n * geo.line_bytes]),
        replace(geo, optical_line_count=n, lines=n - margin),
        dark=calib.dark,
        white=calib.white,
        planar=False,
        expose_base=False,
        usb_end_drop=0,
        quiet=True,
    )
    done = seen[-1].shape[0]
    assert np.array_equal(seen[-1], whole[:done])  # the preview is the same image, row for row
    assert whole.shape[0] - done <= margin + 8  # and lags by at most the look-ahead and a chunk
