# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 8100 (GL845) values pinned against its SilverFast captures (issue #184)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from scanners.fake_usb import FakeUsbTransport
from scanners.trace_compare import extract_register_writes

from pyopticfilm.asic.gl845 import Gl845
from pyopticfilm.asic.motor import create_fast_slope_table
from pyopticfilm.device.model_7400 import Model7400
from pyopticfilm.device.model_8100 import MODEL_8100, Model8100
from pyopticfilm.device.model_8200i import MODEL_8200I, Model8200i
from pyopticfilm.device.select import KNOWN_MODELS, create_asic, model_for_device
from pyopticfilm.scan.geometry import compute_geometry
from pyopticfilm.scan.pipeline import ImagePipeline
from pyopticfilm.scan.session import ScanSession, create_session
from pyopticfilm.scanner import Scanner
from pyopticfilm.usb.device import PID_OPTICFILM_8100
from pyopticfilm.usb.fake import MockScannerTransport
from pyopticfilm.usb.protocol import GenesysUsbProtocol

REFERENCE = json.loads(
    (Path(__file__).parent / "data" / "8100" / "vendor_scan_reference.json").read_text()
)
#: (dpi, capture) for every captured image pass.
CAPTURED = (
    (1800, "8100_scan_1800dpi.pcapng"),
    (3600, "8100_scan_3600dpi.pcapng"),
    (7200, "8100_scan_7200dpi.pcapng"),
)


def _image_pass(capture: str) -> dict:
    return next(p for p in REFERENCE["passes"] if p["capture"] == capture)


def _setup(dpi: int):
    """ASIC ``init`` + ``ScanSession._configure`` (no motion, lamp or image)."""
    usb = FakeUsbTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    asic.init()
    geometry = compute_geometry(dpi, model=MODEL_8100)
    ScanSession(asic, MODEL_8100)._configure(geometry)
    return extract_register_writes(usb.transactions), geometry


def _register_writes(usb) -> list[tuple[int, int]]:
    out = []
    for txn in usb.transactions:
        if txn.operation == "control_write" and txn.request == 0x04 and txn.value == 0x83:
            data = txn.data or b""
            out.extend((data[i], data[i + 1]) for i in range(0, len(data) - 1, 2))
    return out


def _motor_starts(writes) -> list[dict[int, int]]:
    """Register state at each ``0x0F = 1``."""
    regs: dict[int, int] = {}
    starts = []
    for addr, value in writes:
        regs[addr] = value
        if addr == 0x0F and value == 0x01:
            starts.append(dict(regs))
    return starts


def _slope_uploads(usb) -> dict[int, bytes]:
    """Last table written to each AHB address."""
    uploads = {}
    preamble = None
    for txn in usb.transactions:
        if txn.operation == "control_write" and txn.value == 0x82:
            preamble = int.from_bytes(txn.data[:4], "little")
        elif txn.operation == "bulk_write" and preamble is not None:
            uploads[preamble] = txn.data
            preamble = None
    return uploads


def test_identity_and_routing():
    assert model_for_device(PID_OPTICFILM_8100, 0x0605) is MODEL_8100
    assert MODEL_8100 in KNOWN_MODELS
    assert MODEL_8100.name == "plustek-opticfilm-8100"
    assert MODEL_8100.model == "OpticFilm 8100"
    assert MODEL_8100.usb_product_id == 0x130C
    assert MODEL_8100.asic == "GL845"
    assert isinstance(create_asic(GenesysUsbProtocol(FakeUsbTransport()), MODEL_8100), Gl845)


def test_scan_ready_and_colour_only():
    assert MODEL_8100.scan_ready is True
    assert MODEL_8100.supports_infrared is False
    assert MODEL_8100.resolutions_dpi == (7200, 3600, 1800, 900)


def test_leaf_does_not_share_a_class_or_tables_with_a_sibling():
    for sibling in (Model8200i, Model7400):
        assert not issubclass(Model8100, sibling)
        assert not issubclass(sibling, Model8100)
    for name in ("init_regs", "sensor_custom_regs", "frontend_regs", "gpo_regs", "memory_layout_regs"):
        assert getattr(MODEL_8100, name) is not getattr(MODEL_8200I, name), name
    assert MODEL_8100.motor_profile is not MODEL_8200I.motor_profile


def test_fast_table_is_the_captured_one():
    table = create_fast_slope_table(profile=MODEL_8100).table
    assert table == REFERENCE["fast_table"]
    assert len(table) == 256 and table[0] == 64102 and table[-1] == 625


@pytest.mark.parametrize(("dpi", "capture"), CAPTURED)
def test_optical_setup_matches_capture(dpi, capture):
    regs, geo = _setup(dpi)
    vendor = _image_pass(capture)
    assert geo.register_dpiset == vendor["dpiset"]
    assert (regs[0x38] << 8) | regs[0x39] == vendor["lperiod"]
    assert regs[0x1C] == vendor["regs"]["0x1c"]
    assert (regs[0x58], regs[0x59]) == (vendor["regs"]["0x58"], vendor["regs"]["0x59"]) == (0x2A, 0x72)


@pytest.mark.parametrize(("dpi", "capture"), CAPTURED)
def test_motor_registers_match_capture(dpi, capture):
    regs, _geo = _setup(dpi)
    vendor = _image_pass(capture)["regs"]
    for addr in (0x5F, 0x67, 0x68, 0x6A, 0x80):
        assert regs[addr] == vendor[f"0x{addr:02x}"], hex(addr)


@pytest.mark.parametrize(("dpi", "capture"), CAPTURED)
def test_line_select_matches_capture(dpi, capture):
    regs, _geo = _setup(dpi)
    vendor = _image_pass(capture)["regs"]
    assert regs[0x1E] & 0x0F == vendor["0x1e"] & 0x0F == MODEL_8100.line_select_by_dpi[dpi]


def test_line_select_is_off_at_900_dpi():
    regs, _geo = _setup(900)
    assert regs[0x1E] & 0x0F == 0


@pytest.mark.parametrize(("dpi", "cruise"), [(900, 875), (1800, 1750), (3600, 7000), (7200, 21000)])
def test_scan_motor_table_is_slower_by_the_line_select(dpi, cruise):
    # One line every (line select + 1) exposure periods: the quarter-step time
    # is LPERIOD * (line select + 1) * dpi / 3600 / 4.
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    asic.init()
    create_session(asic, MODEL_8100)._configure(compute_geometry(dpi, model=MODEL_8100))
    uploads = _slope_uploads(usb)
    table = uploads[0x10000000]
    assert int.from_bytes(table[-2:], "little") == cruise
    assert cruise == 14000 * (MODEL_8100.line_select_by_dpi[dpi] + 1) * dpi // 3600 // 4
    assert uploads[0x10004000] == uploads[0x10008000] == table


def test_motor_off_capture_clears_the_line_select():
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    asic.init()
    session = create_session(asic, MODEL_8100)
    session._lamp_requested = False
    session._configure(compute_geometry(7200, model=MODEL_8100))
    assert usb.registers[0x1E] & 0x0F == 2
    session._hold_motor_off()
    assert usb.registers[0x1E] & 0x0F == 0
    assert usb.registers[0x02] == 0x00


def test_image_memory_matches_capture():
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    asic.init()
    vendor = _image_pass("8100_scan_7200dpi.pcapng")["regs"]
    # Boot value, then ENBDRAM off and on, as in the cold-start capture.
    assert [value for addr, value in _register_writes(usb) if addr == 0x0B] == [0x4C, 0x44, 0x4C]
    assert vendor["0x0b"] == 0x4C
    layout = {0xE2: 0x0B, 0xE4: 0x0B, 0xE6: 0x15, 0xE8: 0x15, 0xEA: 0x20, 0xEC: 0x20}
    layout |= {0xEE: 0x2A, 0xF0: 0x2A, 0xF2: 0x35, 0xF4: 0x35, 0xF6: 0x3F}
    for addr, value in layout.items():
        assert usb.registers[addr] == value, hex(addr)


def test_fast_feed_writes_the_captured_motor_setup():
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    asic.init()
    create_session(asic, MODEL_8100)._fast_feed(compute_geometry(1800, model=MODEL_8100))

    (feed,) = _motor_starts(_register_writes(usb))
    vendor = REFERENCE["fast_feed"]
    for name, value in vendor["regs"].items():
        addr = int(name, 16)
        if addr == 0x01:
            assert not feed[addr] & 0x01  # SCAN off; DVDSET differs by design
            continue
        assert feed[addr] == value, name

    uploads = _slope_uploads(usb)
    start = b"".join(v.to_bytes(2, "little") for v in vendor["scan_slot_table"])
    fast = b"".join(v.to_bytes(2, "little") for v in REFERENCE["fast_table"])
    assert uploads[0x10000000] == uploads[0x10004000] == uploads[0x10008000] == start
    assert uploads[0x1000C000] == uploads[0x10010000] == fast


def test_scan_is_a_fast_feed_then_an_auto_home_image_pass():
    usb = MockScannerTransport()
    asic = create_asic(GenesysUsbProtocol(usb), MODEL_8100)
    image = create_session(asic, MODEL_8100).run(resolution=1800, apply_calib=False)
    geo = compute_geometry(1800, model=MODEL_8100)
    assert image.rgb.shape[:2] == (geo.lines, geo.pixels)

    writes = _register_writes(usb)
    feed, scan = _motor_starts(writes)
    vendor = _image_pass("8100_scan_1800dpi.pcapng")["regs"]
    assert feed[0x02] == REFERENCE["fast_feed"]["regs"]["0x02"] == 0x18  # MTRPWR | FASTFED
    assert not feed[0x01] & 0x01
    assert scan[0x02] == vendor["0x02"] == 0x30  # MTRPWR | AGOHOME
    assert scan[0x01] & 0x01
    # The lamp watchdog is cleared for the image pass, the lamp is on.
    assert scan[0x03] & 0xF0 == vendor["0x03"] & 0xF0 == 0x30
    # 0x6C stays at its boot value.
    assert {value for addr, value in writes if addr == 0x6C} == {vendor["0x6c"]} == {0x4C}
    assert asic.read_status().is_at_home


def test_calibrated_scan_takes_dark_frames_with_motor_power_off(tmp_path):
    usb = MockScannerTransport()
    scanner = Scanner.open_fake(MODEL_8100, usb, calib_cache=tmp_path / "calib.json")
    scanner.scan(resolution=900, mode="color")
    starts = _motor_starts(_register_writes(usb))
    held = [regs for regs in starts if regs[0x02] == 0x00]
    assert held
    for regs in held:
        assert (regs[0x3D], regs[0x3E], regs[0x3F]) == (0, 0, 1)
        assert not regs[0x03] & 0x10  # lamp off
    assert any(regs[0x02] == 0xB4 for regs in starts)  # reverse home seek
    assert scanner.asic.read_status().is_at_home


def test_infrared_is_refused(tmp_path):
    scanner = Scanner.open_fake(MODEL_8100, calib_cache=tmp_path / "calib.json")
    try:
        with pytest.raises(ValueError, match="does not support infrared"):
            scanner.scan(resolution=900, mode="infrared", apply_calib=False)
        with pytest.raises(ValueError, match="does not support infrared"):
            scanner.scan(resolution=900, mode="color", infrared=True, apply_calib=False)
    finally:
        scanner.close()


def test_unstagger_follows_the_sensor_column():
    # A full frame starts on an odd sensor column, so buffer column 0 takes
    # the second entry of the (4, 0) pattern.
    geo = compute_geometry(7200, model=MODEL_8100)
    assert geo.stagger_y == (4, 0)
    assert geo.pixel_startx == 261
    assert geo.stagger_phase == 261

    rows, cols = geo.lines + geo.num_staggered_lines, 8
    raw = np.zeros((rows, cols, 3), np.uint16)
    raw[:, :, :] = np.arange(rows, dtype=np.uint16)[:, None, None]
    out = ImagePipeline().apply_y_stagger(raw, geo)
    assert out.shape[0] == geo.lines
    assert out[0, 0::2, 0].tolist() == [0, 0, 0, 0]  # odd sensor columns: no shift
    assert out[0, 1::2, 0].tolist() == [4, 4, 4, 4]  # even sensor columns: 4 rows


def test_sane_7400_ladder_is_not_offered():
    for dpi in (600, 1200, 2400):
        with pytest.raises(ValueError, match="Unsupported resolution"):
            compute_geometry(dpi, model=MODEL_8100)
