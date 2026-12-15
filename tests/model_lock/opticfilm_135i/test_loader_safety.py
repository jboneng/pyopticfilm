# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i loader safety and recovery behaviour — do not retarget to match new code.

Each of these comes from a run on a 135i (#166).
"""

from __future__ import annotations

import pytest

from pyopticfilm.asic import gl128_loader
from pyopticfilm.device.model_135i import MODEL_135I
from pyopticfilm.exceptions import AsicError, CalibrationStripStallError, ScanError

from .conftest import reg


def test_timing_constants():
    # Strips stalled when START came within about 170 ms of the scan clock
    # command; none did at 300 ms.
    assert gl128_loader._SCAN_CLOCK_SETTLE_S == 0.3
    # A good strip answers within 0.04 s; a stalled one never does.
    assert gl128_loader._STRIP_DATA_WAIT_S == 1.0
    assert gl128_loader._PARK_START_WAIT_S == 0.5


def test_start_is_held_until_the_scan_clock_has_settled(scanner, monkeypatch):
    asic = scanner.asic
    asic.init()
    now = [100.0]
    sleeps: list[float] = []
    monkeypatch.setattr(gl128_loader.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(gl128_loader.time, "sleep", sleeps.append)
    asic.enter_scan_clock()
    sleeps.clear()
    now[0] += 0.140
    asic._wait_scan_clock_settled()
    assert sleeps == [pytest.approx(0.160)]
    sleeps.clear()
    now[0] += 0.161
    asic._wait_scan_clock_settled()
    assert sleeps == []


def test_every_calibration_start_follows_the_clock_wait(scanner, monkeypatch):
    asic = scanner.asic
    order: list[str] = []
    real_write = asic._write

    def write(addr, value):
        if addr == asic.registers.REG_START:
            order.append("start")
        return real_write(addr, value)

    monkeypatch.setattr(asic, "_wait_scan_clock_settled", lambda: order.append("wait"))
    monkeypatch.setattr(asic, "_write", write)
    scanner.load_holder()
    order.clear()
    scanner.calibrate()
    assert "start" in order
    assert all(order[i - 1] == "wait" for i, step in enumerate(order) if step == "start")


def test_stalled_strip_raises_its_own_error_after_one_second(scanner, monkeypatch):
    asic = scanner.asic
    scanner.load_holder()
    waits: list[float] = []

    def no_data(timeout_s, *, where):
        waits.append(timeout_s)
        raise ScanError(f"{where}: no stationary data ready within {timeout_s:.0f}s (last status=0xcd)")

    monkeypatch.setattr(asic, "_wait_stationary_data_ready", no_data)
    with pytest.raises(CalibrationStripStallError):
        asic.acquire_afe_strip()
    assert waits == [1.0]
    assert issubclass(CalibrationStripStallError, ScanError)


def test_stop_during_the_frame_feed_seeks_the_loader_home(scanner, rec, monkeypatch):
    # The stop ends the feed and no park follows, so the driver seeks home.
    monkeypatch.setattr(gl128_loader, "_PARK_START_WAIT_S", 0.0)
    asic = scanner.asic
    scanner.load_holder()
    asic.position_for_frame(feed_steps=6438, scan_regs={})
    asic._write(0x02, 0x30)
    asic.image_pass_since_init = True
    rec.stop_in_feed = True
    rec.starts.clear()
    asic.stop_motor()
    seeks = [(reg(s, 0x3D, 3), s[0x02], s[0x32] & 0x02) for s in rec.starts]
    assert seeks == [(MODEL_135I.loader_travel_steps(), 0x1C, 0)]
    assert asic.is_at_home() and asic.holder_loaded() and asic._park_ok


def test_stop_after_a_failed_park_does_not_wait_again(scanner, rec):
    asic = scanner.asic
    scanner.load_holder()
    asic.image_pass_since_init = True
    asic._park_ok = False
    rec.at_home = False
    rec.writes.clear()
    asic.stop_motor()
    assert rec.writes == []


def test_scan_and_calibrate_need_a_loaded_holder(scanner, rec):
    rec.starts.clear()
    assert scanner.holder_present() and not scanner.holder_loaded()
    with pytest.raises(ScanError, match="not loaded"):
        scanner.scan(resolution=600)
    with pytest.raises(ScanError, match="not loaded"):
        scanner.calibrate(resolution=600)
    assert rec.starts == []


def test_nothing_moves_a_holder_that_is_off_home_after_init(scanner, rec):
    rec.at_home = False
    rec.starts.clear()
    with pytest.raises(ScanError, match="eject it"):
        scanner.scan(resolution=600)
    with pytest.raises(AsicError, match="position is unknown"):
        scanner.home()
    with pytest.raises(AsicError, match="inside the loader"):
        scanner.load_holder()
    assert rec.starts == []


def test_load_without_a_holder_is_refused(scanner, rec):
    rec.holder_present = False
    rec.starts.clear()
    with pytest.raises(AsicError):
        scanner.load_holder()
    assert rec.starts == []


def test_ejected_holder_loads_only_after_it_is_taken_out(scanner, rec):
    rec.eject_needs_reinsert = True
    scanner.load_holder()
    scanner.eject_holder()
    with pytest.raises(AsicError, match="insert it again"):
        scanner.load_holder()
    rec.holder_present = False
    rec.holder_present = True
    scanner.load_holder()
    assert scanner.holder_loaded()
