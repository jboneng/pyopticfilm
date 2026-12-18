# SPDX-License-Identifier: GPL-3.0-or-later
"""A Stop during a GL845 host calibration acts at the next capture, not after the whole calibration."""

from __future__ import annotations

import threading

import pytest

from pyopticfilm.device.select import MODEL_7600I_V2, create_asic
from pyopticfilm.exceptions import ScanCancelled
from pyopticfilm.scan.calibrate import Calibrator
from pyopticfilm.scan.geometry import compute_geometry
from pyopticfilm.scan.session import create_session
from pyopticfilm.usb.fake import MockScannerTransport
from pyopticfilm.usb.protocol import GenesysUsbProtocol


def _calibrator(tmp_path):
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_7600I_V2)
    asic._motor_moves_enabled = True
    asic.init()
    return usb, asic, Calibrator(asic, cache_path=tmp_path / "calib.json", model=MODEL_7600I_V2)


def _stop_during_first_capture(monkeypatch, cal, cancel) -> list[str]:
    captures: list[str] = []
    capture_average = cal._capture_average

    def capture(*args, **kwargs):
        captures.append(kwargs.get("label", "?"))
        out = capture_average(*args, **kwargs)
        cancel.set()  # Stop pressed while the first capture ran
        return out

    monkeypatch.setattr(cal, "_capture_average", capture)
    return captures


def test_a_stop_during_calibration_acts_at_the_next_capture(tmp_path, monkeypatch):
    _usb, _asic, cal = _calibrator(tmp_path)
    cancel = threading.Event()
    captures = _stop_during_first_capture(monkeypatch, cal, cancel)
    geo = compute_geometry(900, model=MODEL_7600I_V2)

    with pytest.raises(ScanCancelled):
        cal.ensure_host_calib(geo, cancel=cancel)

    assert len(captures) == 2  # the second capture raises before it starts
    assert cal.find_for_scan(method="transparency", geometry=geo) is None  # nothing saved
    assert cal._cancel is None


def test_a_scan_stopped_during_calibration_parks(tmp_path, monkeypatch):
    usb, asic, cal = _calibrator(tmp_path)
    cancel = threading.Event()
    _stop_during_first_capture(monkeypatch, cal, cancel)

    with pytest.raises(ScanCancelled):
        create_session(asic, MODEL_7600I_V2, cal).run(resolution=900, apply_calib=True, cancel=cancel)

    assert usb.at_home


def test_calibration_without_a_stop_is_unchanged(tmp_path):
    _usb, _asic, cal = _calibrator(tmp_path)
    geo = compute_geometry(900, model=MODEL_7600I_V2)
    entry = cal.ensure_host_calib(geo, cancel=threading.Event())
    assert entry is not None and cal._cancel is None
