# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 135 leaf (experimental): tables, register rules and boot against a USB capture of a 135."""

from __future__ import annotations

import pytest

from pyopticfilm.device.gl128_common import gl128_firmware_variant
from pyopticfilm.device.model_135 import MODEL_135, Model135
from pyopticfilm.device.model_135i import MODEL_135I, Model135i
from pyopticfilm.device.select import create_asic, model_for_device, model_is_scan_ready
from pyopticfilm.device.tables_135 import (
    INIT_REGS_135,
    LOADER_TRAVEL_STEPS,
    SLOPE_TABLE_BOOT_TIMING,
    SLOPE_TABLE_SCAN_TIMING,
    image_line_margin,
    scan_motor_period,
    scan_motor_step_shift,
    scan_motor_table,
    scan_step_count,
)
from pyopticfilm.device.tables_135i import INIT_REGS_135I
from pyopticfilm.scan.geometry import compute_geometry, compute_strip_geometry
from pyopticfilm.scan.session_gl128_loader import loader_feed_steps, loader_travel_end
from pyopticfilm.usb.device import PID_OPTICFILM_135, SUPPORTED_IDS, VID_PLUSTEK
from pyopticfilm.usb.fake import MockScannerTransport
from pyopticfilm.usb.protocol import GenesysUsbProtocol

# --- identity -----------------------------------------------------------------


def test_135_is_an_experimental_loader_leaf():
    assert MODEL_135.name == "plustek-opticfilm-135"
    assert MODEL_135.usb_product_id == 0x1422 == PID_OPTICFILM_135
    assert (VID_PLUSTEK, PID_OPTICFILM_135) in SUPPORTED_IDS
    assert model_for_device(PID_OPTICFILM_135) is MODEL_135
    assert model_for_device(PID_OPTICFILM_135, 0x0702) is MODEL_135
    assert model_is_scan_ready(MODEL_135) is False
    assert MODEL_135.film_loader is True
    assert MODEL_135.toggle_infrared is False
    assert MODEL_135.supports_infrared is False
    assert MODEL_135.image_lincnt_per_line == 1
    assert MODEL_135.resolutions_dpi == (3600, 1800, 1200, 900, 720, 600, 300, 150)
    # A sibling of the 135i, not a subclass of it.
    assert not issubclass(Model135, Model135i)
    assert not issubclass(Model135i, Model135)
    # The 135i keeps toggle mode.
    assert MODEL_135I.toggle_infrared is True


@pytest.mark.parametrize("serial", ["1", "20241113", None])
def test_firmware_serial_never_changes_the_135_boot_map(serial):
    assert gl128_firmware_variant(MODEL_135, serial) is MODEL_135


# --- boot -----------------------------------------------------------------------


def test_boot_table_is_the_135i_table_with_three_values_changed():
    assert set(INIT_REGS_135) == set(INIT_REGS_135I)
    diff = {a: (INIT_REGS_135I[a], INIT_REGS_135[a]) for a in INIT_REGS_135 if INIT_REGS_135[a] != INIT_REGS_135I[a]}
    assert diff == {0x35: (0xFB, 0x7B), 0x3B: (0x00, 0xFF), 0x3C: (0x00, 0x3F)}
    assert dict(MODEL_135.init_regs) == INIT_REGS_135


def _boot_transactions():
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_135)
    asic._motor_moves_enabled = False
    asic.asic_boot()
    return usb


def _register_writes(usb):
    out = []
    for txn in usb.transactions:
        if txn.operation == "control_write" and (txn.value & 0xFF) == 0x83:
            data = txn.data or b""
            high = 0x100 if txn.value & 0x100 else 0
            out.extend((data[i] | high, data[i + 1]) for i in range(0, len(data), 2))
    return out


def test_boot_replays_the_captured_start():
    usb = _boot_transactions()
    assert not [t for t in usb.transactions if t.operation == "bulk_write"]
    writes = _register_writes(usb)
    assert writes[: len(INIT_REGS_135)] == sorted(INIT_REGS_135.items())
    tail = writes[len(INIT_REGS_135):]
    # DRAM strobe, then straight to the frontend defaults (no lamp-off pair).
    assert tail[:3] == [(0x0B, 0x64), (0x13, 0x0F), (0x0B, 0x6C)]
    afe = tail[3:]
    assert afe[:6] == [(0x51, 0x00), (0x5D, 0x00), (0x5E, 0xF8), (0x51, 0x01), (0x5D, 0x00), (0x5E, 0x80)]
    assert len(afe) == 24
    assert not any(0xD0 <= addr <= 0xF8 for addr, _ in tail)


def test_boot_vendor_requests_in_capture_order():
    usb = _boot_transactions()
    vendor = [
        (t.operation, t.value, t.index, t.data if t.operation == "control_write" else t.length)
        for t in usb.transactions
        if (t.value or 0) & 0xFF in (0x8A, 0x8B, 0x8C)
    ]
    assert vendor == [
        ("control_write", 0x8C, 0x10, b"\x0d"),
        ("control_write", 0x8C, 0x13, b"\x0d"),
        ("control_write", 0x8B, 0x07, b"\x01"),
        ("control_write", 0x8B, 0x09, bytes(4)),
        ("control_read", 0x8A, 0x10, 3),
    ]


# --- motor tables (AHB words uploaded in the capture) ---------------------------


def test_loader_ramps_match_the_capture():
    # Load feed and reverse seek, under the boot timing.
    assert SLOPE_TABLE_BOOT_TIMING[:3] == (60606, 18181, 12345)
    assert SLOPE_TABLE_BOOT_TIMING[-1] == 833
    # Uploaded before the image pass, under the scan timing.
    assert SLOPE_TABLE_SCAN_TIMING[:3] == (37878, 11363, 7716)
    assert SLOPE_TABLE_SCAN_TIMING[-1] == 520
    assert MODEL_135.slope_table_slow() == SLOPE_TABLE_BOOT_TIMING
    assert MODEL_135.slope_table_fast() == SLOPE_TABLE_SCAN_TIMING
    assert len(SLOPE_TABLE_BOOT_TIMING) == len(SLOPE_TABLE_SCAN_TIMING) == 256


def test_scan_motor_table_matches_the_3600_dpi_pass():
    period = MODEL_135.channel_exposure_for(3600)
    assert period == scan_motor_period(14000, 3600) == 7000
    table = MODEL_135.scan_motor_table(period)
    assert table[:4] == (30487, 9057, 7000, 7000)
    assert set(table[2:]) == {7000}
    assert MODEL_135.scan_motor_step_shift(period) == 0


@pytest.mark.parametrize(
    ("dpi", "steps"),
    # The vendor's step counts per resolution; 3600 is in the capture.
    [(300, 140), (600, 41), (900, 21), (1200, 13), (1800, 7), (3600, 3)],
)
def test_scan_step_count_rule(dpi, steps):
    assert scan_step_count(scan_motor_period(14000, dpi)) == steps


def test_long_pass_uses_the_step_time_shift_above_16_bits():
    assert scan_motor_step_shift(0xFFFF) == 0
    assert scan_motor_step_shift(0x10000) == 1
    assert max(scan_motor_table(100000)) <= 0xFFFF
    with pytest.raises(ValueError):
        scan_motor_step_shift(0x20000)
    assert MODEL_135.me_long_exposure_cap(3600) == 256000


# --- register rules -------------------------------------------------------------


def test_scan_overlay_matches_the_capture():
    regs = MODEL_135.scan_regs_for(3600)
    # Scan clock side, colour only: no toggle, no IR, 0x90-0x92 at 0.
    assert (regs[0x0B], regs[0x06], regs[0x18]) == (0x4C, 0xF8, 0x00)
    assert (regs[0x3B], regs[0x3C]) == (0xFF, 0x3F)
    assert (regs[0x90], regs[0x91], regs[0x92]) == (0, 0, 0)
    assert (regs[0x80], regs[0x81]) == (0x00, 35)
    assert 0x19 not in regs and 0x0C not in regs
    masked = MODEL_135.scan_masked_regs_for(3600)
    assert masked[0x32] == (0x80, 0x80)
    assert masked[0x33] == (0x88, 0x08)
    assert masked[0x35] == (0x80, 0x80)
    assert masked[0x3A] == (0x10, 0x10)
    assert 0x15 not in masked and 0x19 not in masked and 0x0C not in masked
    assert (MODEL_135.asic_clock_boot_0x8c, MODEL_135.asic_clock_scan_0x8c) == (0x0D, 0x0C)
    assert MODEL_135.sensor_custom_regs[0x0B] == 0x4C
    with pytest.raises(ValueError, match="no infrared"):
        MODEL_135.scan_regs_for(3600, infrared=True)


def test_memory_layout_selects_one_shading_bank():
    layout = MODEL_135.memory_layout_regs
    assert (layout[0xD0], layout[0xD1], layout[0xD2]) == (0x0A, 0x0A, 0x0A)
    assert (layout[0xE1], layout[0xE3], layout[0xF7], layout[0xF8]) == (0x48, 0xE5, 0xFB, 0x05)


def test_line_periods_match_the_capture():
    assert MODEL_135.line_period_for(3600) == 13463
    assert MODEL_135.lperiod_by_dpi[3600] == 13463
    assert MODEL_135.afe_strip_line_period(3600, 512) == 11127
    assert MODEL_135.afe_strip_line_period(3600, 5184) == 13463
    # Filled below 3600: base + pixels / 4.
    assert MODEL_135.line_period_for(1200) == 10871 + 1728 // 4


def test_exposure_registers_leave_0x8a_to_0x92_clear():
    regs = MODEL_135.exposure_regs_for(3600)
    assert (regs[0x7D], regs[0x7E], regs[0x7F]) == (0x00, 0x36, 0xB0)
    assert all(regs[a] == 0 for a in range(0x8A, 0x93))
    long = MODEL_135.exposure_regs_for(3600, exposure=42000)
    assert (long[0x7D] << 16 | long[0x7E] << 8 | long[0x7F]) == 42000
    assert all(long[a] == 0 for a in range(0x8A, 0x93))


def test_image_and_strip_values_at_3600_match_the_capture():
    assert MODEL_135.image_window(3600) == (35, 5219)
    assert MODEL_135.register_dpiset_by_dpi[3600] == 1200
    assert MODEL_135.dummy_by_dpi[3600] == 0x10
    assert MODEL_135.pixel_clock_for_image(3600) == 3
    assert MODEL_135.image_linesel_for(3600, exposure=14000) == 0
    assert MODEL_135.shading_strip_clocks(3600, dvdset=False) == (0x04, 0x01, 0x30)
    assert MODEL_135.shading_strip_clocks(3600, dvdset=True) == (0x13, 0x05, 0x05)
    assert MODEL_135.shading_strip_linesel(3600) == 0
    assert MODEL_135.stagger_y_for(3600) == ()


# --- geometry ---------------------------------------------------------------------


def test_whole_strip_at_3600_matches_the_captured_pass():
    g = compute_strip_geometry(3600, model=MODEL_135)
    assert (g.pixels, g.lines) == (5184, 36000)
    assert image_line_margin(3600) == 219
    assert g.lincnt_register == 36219
    assert g.lincnt_per_line == 1
    assert (g.pixel_startx, g.pixel_endx, g.register_dpiset) == (35, 5219, 1200)
    assert g.exposure_lperiod == 13463
    # The pass starts at the loader home and ends at the measured travel.
    assert loader_feed_steps(MODEL_135, g, None) == 0
    assert loader_travel_end(MODEL_135, g, None) == LOADER_TRAVEL_STEPS == 72438


@pytest.mark.parametrize("dpi", sorted(MODEL_135.resolutions_dpi))
def test_frames_stay_inside_the_loader_travel(dpi):
    g = compute_geometry(dpi, model=MODEL_135)
    assert g.lincnt_per_line == 1
    assert g.lincnt_register == g.lines + MODEL_135.image_line_margin(dpi)
    assert g.total_bytes == g.line_bytes * g.lincnt_register
    # Frame positions are the 135i's (filled).
    assert [MODEL_135.frame_feed_steps(i) for i in range(3)] == [6438, 17190, 27942]
    for frame in range(6):
        assert loader_travel_end(MODEL_135, g, frame) <= MODEL_135.loader_travel_steps()


@pytest.mark.parametrize("dpi", sorted(MODEL_135.resolutions_dpi))
def test_whole_strip_stays_inside_the_loader_travel(dpi):
    g = compute_strip_geometry(dpi, model=MODEL_135)
    assert loader_travel_end(MODEL_135, g, None) <= MODEL_135.loader_travel_steps()
    # The margin still covers the colour line distance (red trails blue by 48 native rows).
    assert MODEL_135.image_line_margin(dpi) > g.shift_r


def test_7200_dpi_is_not_offered():
    with pytest.raises(ValueError, match="Unsupported resolution"):
        compute_geometry(7200, model=MODEL_135)
