# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 135 (experimental) loader session against a USB capture of a 135 (no hardware).

Register values below are the state at each START of that capture: the load,
the calibration strips, the 3600 dpi whole-strip image pass and the eject.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pytest

from pyopticfilm.asic.gl128_loader import Gl128Loader
from pyopticfilm.asic.registers import Gl128Registers
from pyopticfilm.device.model_135 import MODEL_135
from pyopticfilm.device.select import create_asic
from pyopticfilm.device.tables_135 import SLOPE_TABLE_BOOT_TIMING, SLOPE_TABLE_SCAN_TIMING
from pyopticfilm.exceptions import AsicError, PlustekError, ScanError
from pyopticfilm.scan.calib_gl128 import unpack_shading_table
from pyopticfilm.scan.calib_gl128_loader import AHB_SHADING_SINGLE, AHB_SHADING_VISIBLE, SHADING_GAIN_UNITY
from pyopticfilm.scan.geometry import compute_strip_geometry
from pyopticfilm.scan.session import create_session
from pyopticfilm.scan.session_gl128_loader import Gl128LoaderScanSession
from pyopticfilm.scanner import Scanner
from pyopticfilm.usb.fake import MockFilmLoaderTransport, mock_transport_for
from pyopticfilm.usb.protocol import REQUEST_BUFFER, VALUE_BUFFER, GenesysUsbProtocol

R = Gl128Registers()


@dataclass
class _Recorder(MockFilmLoaderTransport):
    """Mock 135 that keeps the register file at every START, register writes and AHB uploads."""

    afe_strip_lines: int = 1
    starts: list[dict[int, int]] = field(default_factory=list)
    writes: list[tuple[int, int]] = field(default_factory=list)
    ahb: list[tuple[int, bytes]] = field(default_factory=list)
    _pending: list | None = None

    def _after_register_write(self, addr: int, value: int) -> None:
        self.writes.append((addr, value & 0xFF))
        if addr == 0x0F and value & 0xFF == 0x01:
            self.starts.append(dict(self.registers))
        super()._after_register_write(addr, value)

    def _handle_control(self, txn):  # type: ignore[no-untyped-def]
        if (
            txn.operation == "control_write"
            and txn.request == REQUEST_BUFFER
            and txn.value == VALUE_BUFFER
            and txn.index == 0x01
        ):
            addr = int.from_bytes(txn.data[:4], "little")
            size = int.from_bytes(txn.data[4:8], "little")
            self._pending = [addr, size, bytearray()]
        return super()._handle_control(txn)

    def bulk_write(self, data, *, timeout_ms=None):  # type: ignore[no-untyped-def]
        n = super().bulk_write(data, timeout_ms=timeout_ms)
        if self._pending is not None:
            self._pending[2] += bytes(data)
            if len(self._pending[2]) >= self._pending[1]:
                self.ahb.append((self._pending[0], bytes(self._pending[2])))
                self._pending = None
        return n


def _u(regs: dict[int, int], addr: int, width: int) -> int:
    out = 0
    for i in range(width):
        out = (out << 8) | regs.get(addr + i, 0)
    return out


def _words(blob: bytes) -> tuple[int, ...]:
    return tuple(int(v) for v in np.frombuffer(blob, dtype="<u2"))


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch):
    monkeypatch.setattr("time.sleep", lambda _s: None)


@pytest.fixture
def rec() -> _Recorder:
    return _Recorder()


@pytest.fixture
def scanner(rec, tmp_path):
    sc = Scanner.open_fake(MODEL_135, rec, calib_cache=tmp_path / "calib.json")
    yield sc
    sc.close()


# --- selection ----------------------------------------------------------------


def test_135_routes_to_the_loader_driver_and_session():
    transport = mock_transport_for(MODEL_135)
    assert isinstance(transport, MockFilmLoaderTransport)
    assert transport.afe_strip_lines == 1
    asic = create_asic(GenesysUsbProtocol(transport), MODEL_135)
    assert isinstance(asic, Gl128Loader)
    assert asic._toggle is False
    assert isinstance(create_session(asic, MODEL_135), Gl128LoaderScanSession)


def test_real_open_is_locked_until_the_motor_is_armed(rec, tmp_path):
    sc = Scanner.open_fake(MODEL_135, rec, calib_cache=tmp_path / "c.json")
    # A real open of a model that is not scan-ready starts like this.
    sc._allow_unvalidated_scan = False
    sc.disarm_bringup_motor()
    assert sc.holder_present() is True
    with pytest.raises(AsicError, match="locked out"):
        sc.scan(resolution=3600)
    with pytest.raises(PlustekError):
        sc.load_holder()
    assert rec.starts == []
    sc.close()


# --- loader moves ---------------------------------------------------------------


def test_load_holder_matches_the_capture(scanner, rec):
    scanner.asic.init()
    rec.starts.clear()
    rec.ahb.clear()
    scanner.load_holder()
    forward, reverse = rec.starts
    # One inch forward: 0x32 bit 1 cleared, 02=18, ramp 255, FEEDL 6690.
    assert forward[0x32] & 0x02 == 0
    assert (forward[0x02], forward[0xAE], forward[0xAF], _u(forward, 0x3D, 3)) == (0x18, 0x00, 0xFF, 6690)
    # Reverse seek: FEEDL 71490, 0x1C=0, exposure 30000, 0x8A-0x92 cleared.
    assert (reverse[0x02], _u(reverse, 0x3D, 3), reverse[0x1C], _u(reverse, 0x7D, 3)) == (0x1C, 71490, 0x00, 30000)
    assert all(reverse[a] == 0 for a in range(0x8A, 0x93))
    # Both moves run under the boot timing (0x06 = 0x18) with its ramp.
    assert forward[0x06] == reverse[0x06] == 0x18
    assert [a for a, _ in rec.ahb] == [R.AHB_SLOPE_SCAN, R.AHB_SLOPE_FAST] * 2
    assert all(_words(blob) == SLOPE_TABLE_BOOT_TIMING for _, blob in rec.ahb)
    assert scanner.holder_loaded() is True


def test_eject_before_a_scan_uses_the_boot_timing_ramp(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    rec.ahb.clear()
    scanner.eject_holder()
    (eject,) = rec.starts
    assert (eject[0x02], eject[0x09], _u(eject, 0x3D, 3)) == (0x18, 0x08, 3090)
    assert all(_words(blob) == SLOPE_TABLE_BOOT_TIMING for _, blob in rec.ahb)
    assert scanner.holder_loaded() is False


def test_nothing_moves_without_a_holder(scanner, rec):
    # The holder was taken out after an earlier session left the scanner
    # initialised: a new init, load, eject, home or scan must not start the motor.
    rec.holder_present = False
    scanner.asic.init(force=True)
    assert scanner.holder_present() is False
    with pytest.raises(AsicError, match="No film holder"):
        scanner.load_holder()
    scanner.eject_holder()
    scanner.asic.home()
    with pytest.raises(ScanError, match="no film holder"):
        scanner.scan(resolution=3600)
    with pytest.raises(ScanError, match="no film holder"):
        scanner.calibrate(resolution=3600)
    assert rec.starts == []
    assert not [v for a, v in rec.writes if a == 0x02 and v & R.MTRPWR and (a, v) != (0x02, 0x78)]
    assert rec.ahb == []


# --- calibration and image pass ---------------------------------------------------


def _calibrate(scanner, rec):
    """Load, then run the 3600 dpi calibration; returns the seven strip STARTs."""
    scanner.load_holder()
    rec.starts.clear()
    rec.ahb.clear()
    scanner.calibrate(resolution=3600)
    return list(rec.starts)


def _configure_strip(scanner, rec):
    """Program the 3600 dpi whole-strip image pass (no START, no image read)."""
    session = create_session(scanner.asic, MODEL_135, scanner._calibrator)
    session._use_asic_shading = True
    session._frame = None
    session._lamp_requested = True
    rec.ahb.clear()
    rec.starts.clear()
    session._configure(compute_strip_geometry(3600, model=MODEL_135))
    return dict(rec.registers)


def test_3600_calibration_runs_the_captured_strips(scanner, rec):
    starts = _calibrate(scanner, rec)
    assert len(starts) == 7
    probe1, probe2, wide, probe3, probe4, dark, white = starts

    for s in starts:
        # Colour only: no toggle, no IR LED, no shutter bit, 0x90-0x92 at 0.
        assert (s[0x19], s[0x0C], s[0x15]) == (0x00, 0x00, 0x80)
        assert s[0x32] & 0x20 == 0
        assert s[0x32] & 0x80
        assert _u(s, 0x90, 3) == 0
        assert (s[0x06], s[0x0B]) == (0xF8, 0x4C)
        assert (s[0x33], s[0x35], s[0x3A], s[0x3B], s[0x3C]) == (0x0E, 0xFB, 0x10, 0xFF, 0x3F)
        assert _u(s, 0x7D, 3) == 14000
        assert (_u(s, 0x2C, 2), _u(s, 0x82, 3), s[0x1D], s[0x02]) == (1200, 35, 0, 0x00)
        assert (s[0xD0], s[0xD1], s[0xD2]) == (0x0A, 0x0A, 0x0A)

    # AFE strips: one line each. (ENDPIXEL, LPERIOD, 0x2B)
    for s in (probe1, probe2, wide, probe3, probe4):
        assert (s[0x01], s[0x03], _u(s, 0x25, 3), _u(s, 0x3D, 3)) == (0x03, 0x30, 1, 1)
        assert (s[0xA5], s[0xAB]) == (0x01, 0x30)
    assert [(_u(s, 0x85, 3), _u(s, 0x28, 3), s[0x2B]) for s in (probe1, probe2, wide, probe3, probe4)] == [
        (547, 11127, 1),
        (547, 11127, 1),
        (5219, 13463, 4),
        (547, 13463, 4),
        (547, 13463, 4),
    ]

    # Dark: 128 lines, lamp off. White: 128 lines with DVDSET.
    assert (dark[0x01], dark[0x03], _u(dark, 0x25, 3), dark[0xA3]) == (0x03, 0x20, 128, 0x01)
    assert (dark[0x2B], dark[0xA5], dark[0xAB]) == (0x04, 0x01, 0x30)
    assert (white[0x01], white[0x03], _u(white, 0x25, 3), white[0xA3]) == (0x23, 0x30, 128, 0x00)
    assert (white[0x2B], white[0xA5], white[0xAB]) == (0x13, 0x05, 0x05)
    for s in (dark, white):
        assert (_u(s, 0x85, 3), _u(s, 0x28, 3)) == (5219, 13463)


def test_scan_clock_is_40_mhz(scanner, rec):
    _calibrate(scanner, rec)
    clocks = [
        (t.index, t.data)
        for t in rec.transactions
        if t.operation == "control_write" and (t.value or 0) & 0xFF == 0x8C
    ]
    assert clocks[-4:] == [(0x10, b"\x0d"), (0x13, b"\x0d"), (0x10, b"\x0c"), (0x13, b"\x0c")]


def test_shading_fills_one_bank_twice(scanner, rec):
    _calibrate(scanner, rec)
    assert [a for a, _ in rec.ahb] == [AHB_SHADING_SINGLE, AHB_SHADING_SINGLE]
    unity, measured = (blob for _, blob in rec.ahb)
    # The captured upload is 0xF6D8 bytes for the 5184-pixel window.
    assert len(unity) == len(measured) == 0xF6D8
    assert set(unpack_shading_table(unity)[2592]["gain"]) == {SHADING_GAIN_UNITY}
    assert SHADING_GAIN_UNITY not in unpack_shading_table(measured)[2592]["gain"]
    assert scanner.asic.asic_shading_ready is True


def test_3600_strip_image_pass_matches_the_capture(scanner, rec):
    _calibrate(scanner, rec)
    img = _configure_strip(scanner, rec)
    # The whole strip from the loader home; START then sets SCAN (0x23).
    assert (img[0x01], img[0x02], img[0x03]) == (0x22, 0x30, 0x30)
    assert (_u(img, 0x3D, 3), _u(img, 0x25, 3), _u(img, 0x28, 3)) == (1, 36219, 13463)
    assert (_u(img, 0x2C, 2), _u(img, 0x82, 3), _u(img, 0x85, 3)) == (1200, 35, 5219)
    assert (img[0x2B], img[0xA5], img[0xAB], img[0x1C], img[0x1D]) == (0x10, 0x03, 0x03, 0x00, 0x00)
    assert (img[0xAE], img[0xAF]) == (0x00, 0xFF)
    assert all(img[a] == 0 for a in (0xA6, 0xA7, 0xA8, 0xA9))
    assert _u(img, 0x7D, 3) == 14000
    assert all(img[a] == 0 for a in range(0x8A, 0x93))
    assert (img[0x19], img[0x0C], img[0x15], img[0x0B]) == (0x00, 0x00, 0x80, 0x4C)
    assert img[0x32] & 0x20 == 0

    # No positioning feed: the pass starts at the loader home. The move ramp
    # for the park still goes up, under the scan timing, then the scan table
    # to its three windows.
    assert rec.starts == []
    motor = [(a, _words(b)) for a, b in rec.ahb]
    assert [a for a, _ in motor] == [
        R.AHB_SLOPE_SCAN,
        R.AHB_SLOPE_FAST,
        R.AHB_SCAN_MOTOR_0,
        R.AHB_SCAN_MOTOR_0 + 0x4000,
        R.AHB_SCAN_MOTOR_0 + 0x8000,
    ]
    assert motor[0][1] == motor[1][1] == SLOPE_TABLE_SCAN_TIMING
    for _, words in motor[2:]:
        assert words[:4] == (30487, 9057, 7000, 7000)


def test_600_strip_scan_runs_from_the_loader_home_and_parks(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    image = scanner.scan(resolution=600, frame=None)
    assert image.rgb.shape == (6000, 864, 3)
    assert image.ir is None
    # Seven strips and the image pass; no positioning feed.
    assert len(rec.starts) == 8
    assert not [s for s in rec.starts if s[0x02] & R.FASTFED]
    img = rec.starts[-1]
    assert (img[0x01], img[0x02], _u(img, 0x25, 3)) == (0x23, 0x30, 6000 + MODEL_135.image_line_margin(600))
    assert scanner.status().is_at_home
    assert scanner.holder_loaded() is True

    # After a scan the scan timing is in force: the eject takes its ramp.
    rec.starts.clear()
    rec.ahb.clear()
    scanner.eject_holder()
    (eject,) = rec.starts
    assert (eject[0x02], eject[0x06], _u(eject, 0x3D, 3)) == (0x18, 0xF8, 3090)
    assert all(_words(blob) == SLOPE_TABLE_SCAN_TIMING for _, blob in rec.ahb)


def test_frame_scan_feeds_to_the_frame(scanner, rec):
    # Frame positions are the 135i's (no frame scan of a 135 was captured).
    scanner.load_holder()
    rec.starts.clear()
    image = scanner.scan(resolution=600, frame=1, area=(0.0, 0.0, 1.0, 0.25))
    assert image.rgb.shape[1] == 864
    feed, img = rec.starts[-2:]
    assert (feed[0x02], _u(feed, 0x3D, 3)) == (0x18, 17190)
    assert (img[0x02], _u(img, 0x3D, 3), img[0x19]) == (0x30, 1, 0x00)
    assert _u(img, 0x25, 3) == image.rgb.shape[0] + MODEL_135.image_line_margin(600)
    assert scanner.status().is_at_home


def test_infrared_is_refused(scanner):
    scanner.load_holder()
    with pytest.raises(ValueError, match="no infrared"):
        scanner.scan(resolution=600, infrared=True)
    with pytest.raises(ValueError, match="no infrared"):
        scanner.scan(resolution=600, mode="infrared")
    with pytest.raises(ValueError, match="no infrared"):
        scanner.calibrate(resolution=600, mode="infrared")


def test_calibration_is_reused_from_the_cache(scanner, rec):
    scanner.load_holder()
    scanner.scan(resolution=600, area=(0.0, 0.0, 1.0, 0.25))
    rec.starts.clear()
    rec.ahb.clear()
    scanner.scan(resolution=600, area=(0.0, 0.0, 1.0, 0.25))
    # Second scan: feed and image pass only, with the cached table re-uploaded.
    assert [s[0x02] for s in rec.starts] == [0x18, 0x30]
    assert len([a for a, _ in rec.ahb if a == AHB_SHADING_SINGLE]) <= 1
    assert not [a for a, _ in rec.ahb if a == AHB_SHADING_VISIBLE]
