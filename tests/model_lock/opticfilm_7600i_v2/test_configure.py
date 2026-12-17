# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 7600i v2 GL845 configure / home-seek registers — do not retarget to match new code."""

from __future__ import annotations

from dataclasses import replace

import pytest

from pyopticfilm.asic.gl845 import HOME_FEED_STEPS, Gl845
from pyopticfilm.device.select import MODEL_7600I_V2
from pyopticfilm.scan.geometry import compute_geometry
from pyopticfilm.scan.session import ScanSession
from pyopticfilm.usb.fake import MockScannerTransport
from pyopticfilm.usb.protocol import GenesysUsbProtocol


def _session():
    usb = MockScannerTransport()
    asic = Gl845(GenesysUsbProtocol(usb), MODEL_7600I_V2)
    asic.init()
    return usb, ScanSession(asic, MODEL_7600I_V2, None)


def _r16(regs, addr):
    return (regs.get(addr, 0) << 8) | regs.get(addr + 1, 0)


def _r24(regs, addr):
    return (regs.get(addr, 0) << 16) | (regs.get(addr + 1, 0) << 8) | regs.get(addr + 2, 0)


def _slope_uploads(usb):
    """Bulk payloads keyed by the AHB address of the preceding buffer preamble."""
    out: dict[int, bytes] = {}
    addr = None
    for txn in usb.transactions:
        if txn.operation == "control_write" and txn.request == 0x04 and txn.value == 0x82:
            addr = int.from_bytes((txn.data or b"")[:4], "little")
        elif txn.operation == "bulk_write" and addr is not None:
            out[addr] = bytes(txn.data or b"")
            addr = None
    return out


@pytest.mark.parametrize(
    ("dpi", "strpixel", "endpixel", "maxwd", "feedl"),
    [
        (900, 256, 10544, 5787, 16133),
        (1800, 260, 10500, 11520, 16148),
        (3600, 260, 10532, 23112, 16152),
        (7200, 261, 10549, 46296, 16153),
    ],
)
def test_full_frame_registers(dpi, strpixel, endpixel, maxwd, feedl):
    usb, session = _session()
    geo = compute_geometry(dpi, model=MODEL_7600I_V2)
    session._configure(geo)
    r = usb.registers
    assert _r16(r, 0x38) == 14000  # LPERIOD
    assert _r16(r, 0x2C) == dpi // 6  # DPISET
    assert (_r16(r, 0x30), _r16(r, 0x32)) == (strpixel, endpixel)
    assert _r24(r, 0x25) == geo.lincnt_register
    assert _r24(r, 0x35) == maxwd
    assert _r24(r, 0x3D) == feedl
    assert r[0x02] == 0x10  # MTRPWR, forward
    assert r[0x03] & 0x10  # LAMPPWR
    assert r[0x04] == 0x62  # 16-bit colour, ADI FESET


def test_me_long_pass_writes_lperiod():
    usb, session = _session()
    geo = compute_geometry(1800, model=MODEL_7600I_V2)
    session._configure(replace(geo, exposure_lperiod=64400))
    assert _r16(usb.registers, 0x38) == 64400
    assert _r16(usb.registers, 0x2C) == 300


@pytest.mark.parametrize(
    ("dpi", "lperiod", "line_select", "cruise"),
    [
        (900, 14000, 0, 875),
        (1800, 14000, 0, 1750),
        (3600, 14000, 0, 3500),
        (7200, 14000, 2, 21000),
        # 3600 dpi runs without line select at every exposure.
        (3600, 20000, 0, 5000),
        (3600, 28000, 0, 7000),
        # 7200 dpi keeps line select 2 until LPERIOD alone reaches the table's
        # line period of 42000, then drops to 0. Line select 1 is never used
        # at 7200 dpi: it does not scan on this model.
        (7200, 20000, 2, 30000),
        (7200, 21000, 2, 31500),
        (7200, 41999, 2, 62998),
        (7200, 42000, 0, 21000),
        # The hardware-validated long exposures keep their motor speed.
        (3600, 65000, 0, 16250),
        (7200, 56000, 0, 28000),
        (7200, 65000, 0, 32500),
    ],
)
def test_line_select_and_scan_motor_table(dpi, lperiod, line_select, cruise):
    # 7200 dpi line select as on the 8200i and 8100 (issue #186), not from a
    # 7600i v2 capture; 3600 dpi ran without stops at line select 0 on hardware.
    # The quarter-step time is LPERIOD * (line select + 1) * dpi / 3600 / 4.
    usb, session = _session()
    geo = replace(compute_geometry(dpi, model=MODEL_7600I_V2), exposure_lperiod=lperiod)
    session._configure(geo)
    assert usb.registers[0x1E] & 0x0F == line_select
    assert _r16(usb.registers, 0x38) == lperiod  # exposure is unchanged
    tables = _slope_uploads(usb)
    assert int.from_bytes(tables[0x10000000][-2:], "little") == cruise


def test_image_memory_registers_are_unchanged():
    usb, _ = _session()
    r = usb.registers
    assert r[0x0B] == 0x4A
    assert r[0xE2] == 0x03


def test_dark_capture_keeps_lamp_off():
    usb, session = _session()
    session._lamp_requested = False
    session._configure(compute_geometry(1800, model=MODEL_7600I_V2))
    assert not usb.registers[0x03] & 0x10


def test_reverse_home_seek_registers():
    assert Gl845.REVERSE_SCAN_HOME is True
    usb, session = _session()
    session.start_home_seek(starty=HOME_FEED_STEPS)
    r = usb.registers
    assert r[0x02] == 0xB4  # MTRPWR | AGOHOME | NOTHOME | MTRREV
    assert r[0x04] == 0x2A  # 8-bit green
    assert _r24(r, 0x25) == 3
    assert _r16(r, 0x2C) == 150  # lowest resolution (900 dpi)
