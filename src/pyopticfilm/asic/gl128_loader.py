# SPDX-License-Identifier: GPL-3.0-or-later
"""GL128 driver for the OpticFilm 135i film loader.

Same chip, register map and boot path as :class:`~pyopticfilm.asic.gl128.Gl128`
(the model hooks select the 135i boot). What differs, all from the VueScan
usbmon captures of a 135i and the Plustek model INI
(``docs/gl128-model-comparison.md`` §11):

* **Moves** drive the film holder, not a carriage. Every move programs a
  255-step ramp at each end (``0xAE``-``0xAF``) and ``FEEDL = n - 510``, and
  ends on the ``0x101`` status alone (no ``wIndex = 0x21`` probe). Loading a
  holder from the entry is one inch forward then a reverse seek of up to ten
  inches to the loader sensor (``HOMESNR``); a frame is one forward feed from
  there; the image pass parks with ``AGOHOME``. A holder the driver moved
  inward is sought straight back; one at an unknown position is left to an
  eject. There is no host-side motor stop: only the armed loader sensor ends
  a reverse seek early.
* **Sensors**: with ``0x32`` bit 1 set, ``HOMESNR`` reads "holder in the slot".
  With it clear (stop armed) it reads 0 for a holder inward of the loaded
  position and 1 otherwise, which includes an empty slot and a holder at the
  entry, so "at home" says nothing about a load: only a finished load or seek
  does (:meth:`Gl128Loader.holder_loaded`). ``0x32`` bit 2 follows ``HOMESNR``.
* **Light**: the white lamp is ``0x03`` bit 4, the IR LED ``0x32`` bit 5 and
  the toggle bit ``0x19`` bit 3. ``0x37`` is never written after boot.
  ``0x32`` also carries the timing-set bit (7) and the loader outputs (0-4).
  Its readback does not match what was written (bits 3-5 change from read to
  read with the toggle on), so every write starts from the last value written.
* **Toggle mode**: every scan line is an IR line then a visible line. The
  calibration strips are VueScan's (two-line AFE strips, 256-line dark and
  stationary white), and shading fills two banks.
* **Depth**: ``0x33`` stays ``0x0E`` and ``0xAF`` is the ramp count, so the
  family ``DEPTH16`` pair is never written.

A loader model without infrared (OpticFilm 135, ``toggle_infrared`` False on
the model) uses the same moves and sensors with toggle mode off: the IR LED
and toggle bit are never set, a strip or pass has one sensor line per output
line (one-line AFE strips, 128-line dark and white strips) and shading fills
the single bank at ``0x10014000``.
"""

from __future__ import annotations

import time
from collections.abc import Mapping

from pyopticfilm.asic.gl128 import (
    _CALIB_STRIP_A6_A9,
    _STATIONARY_IDLE_WAIT_S,
    Gl128,
    _encode_offsets,
)
from pyopticfilm.asic.status import ScannerStatus
from pyopticfilm.device.protocol import Gl128Model
from pyopticfilm.device.tables_135i import (
    EJECT_EVENT,
    EJECT_LED_REGS,
    EJECT_REG_09,
    HOLDER_SENSOR_REG,
    LOADER_DELAY_S,
    LOADER_EJECT_STEPS,
    LOADER_HOME_SENSOR_BIT,
    LOADER_LOAD_FORWARD_STEPS,
    LOADER_LOAD_REVERSE_STEPS,
    LOADER_RECOVERY_SEEK_STEPS,
    STATUS2_MOTMFLG,
    STATUS2_REG,
    WINDOW_ORIGIN,
    feedl_for_move,
    ramp_steps_for_move,
)
from pyopticfilm.exceptions import AsicError, CalibrationStripStallError, MotorTimeoutError, ScanError
from pyopticfilm.logging import get_logger
from pyopticfilm.scan.calib_gl128 import (
    AFE_BLACK_TARGET_COLOR,
    AFE_FALLBACK_OFFSETS_COLOR,
    AFE_FALLBACK_PRE_OFFSETS,
    AFE_OFFSET_PROBE_HIGH,
    AFE_OFFSET_PROBE_LOW,
    AFE_PRE_OFFSET_BLACK,
    COLOR_SHADING_DARK_SETTLE_S,
    AfeFrontend,
    coarse_gains_from_wide_means,
    offsets_for_black_level,
    shading_columns_mean,
    validate_color_shading_strip,
)
from pyopticfilm.scan.calib_gl128_loader import (
    AFE_DPISET,
    AFE_LINE_GAIN,
    AFE_PROBE_PIXELS,
    AFE_STRIP_LINES,
    AFE_STRIP_LINES_SINGLE,
    AHB_SHADING_IR,
    AHB_SHADING_SINGLE,
    AHB_SHADING_VISIBLE,
    SHADING_LINES,
    SHADING_LINES_SINGLE,
    SHADING_WHITE_TARGET_IR,
    SHADING_WHITE_TARGET_VISIBLE,
    afe_strip_clocks,
    check_single_shading_blob,
    lit_channel_peaks,
    measured_shading_table,
    optical_black_means,
    shading_gains_from_white,
    single_column_means,
    split_shading_blob,
    strip_bytes,
    strip_column_means,
    unity_shading_table,
    validate_gains,
    validate_ir_white,
)

logger = get_logger(__name__)

#: IR LED (``IRMASK``), timing-set bit, toggle bit and shutter bit.
_IR_LED_BIT = 0x20
_TIMING_BIT = 0x80
_REG_TOGGLE = 0x19
_TOGGLE_BIT = 0x08
_REG_SHUTTER = 0x15
_SHUTTER_BIT = 0x10
_REG_06 = 0x06
_REG_09 = 0x09
#: Registers the light state owns: never rewritten from a register table.
LIVE_REGS: frozenset[int] = frozenset({0x03, HOLDER_SENSOR_REG, 0x37})

#: A move's own registers; a frame feed takes everything else from the image
#: pass, as VueScan's do.
_MOVE_OWN_REGS: frozenset[int] = frozenset(
    {0x02, 0x0D, 0x0F, 0x25, 0x26, 0x27, 0x3D, 0x3E, 0x3F, 0xAE, 0xAF}
)
#: Frame-feed values that differ from the image pass's (every positioning
#: feed in the previews and the 7200 dpi scan). ``0x1C = 0``: the feed ramp is
#: built without a step-time shift, even when the image pass needs one.
_FRAME_FEED_REGS: dict[int, int] = {
    0x01: 0x22, 0x05: 0x48, 0x1C: 0x00, 0xA6: 0x00, 0xA7: 0x00, 0xA8: 0x00, 0xA9: 0x00,
}
#: Load reverse seek (``insert 35mm carrier``, second feed): ``0x1C = 0``,
#: exposure 30000 and ``0x8A``-``0x92`` cleared.
_REVERSE_SEEK_REGS: dict[int, int] = {
    0x1C: 0x00, 0x7D: 0x00, 0x7E: 0x75, 0x7F: 0x30,
    **{a: 0x00 for a in range(0x8A, 0x93)},
}
#: Calibration strip registers common to the AFE, dark and white strips.
_STRIP_REGS: dict[int, int] = {
    0x02: 0x00, 0x04: 0x42, 0x05: 0x40, 0x1C: 0x00, 0x1D: 0x00,
    0xA2: 0x00, 0xA4: 0x00, 0xAA: 0x00, 0xAC: 0x00, 0xAD: 0x01, 0xAE: 0x00, 0xAF: 0x00,
}
#: ``0x01`` while a strip is set up: ``SHDAREA`` (AFE, dark) or
#: ``SHDAREA | DVDSET`` (white). START sets ``SCAN`` on top.
_STRIP_REG01 = 0x02
_STRIP_REG01_DVDSET = 0x22
#: ``0x0D`` before a strip's START, as before VueScan's first strip.
_STRIP_CLRCNT_STEPS: tuple[int, ...] = (0x00, 0x01, 0x05, 0x07)

#: Image-pass end (``64bit rgbi 35mm film preview``, after each frame): lamp
#: pair, clear SCAN, shutter off, AGOHOME, lamp off. VueScan also writes two
#: GPIO requests here; they only drive the front-panel LEDs.
_END_LAMP_PRE: tuple[int, ...] = (0x30, 0x20)
_END_LAMP_POST: tuple[int, ...] = (0x10, 0x00)
#: Between the two clock commands of every scan (all three scan captures):
#: lamp pulses, then 65-79 ms before the scan clock. They leave the lamp on.
_CLOCK_LAMP_PULSES: tuple[int, ...] = (0x20, 0x30, 0x20, 0x30)
_CLOCK_SWITCH_GAP_S = 0.075
#: Shortest time from the scan clock command to the next START. On a 135i the
#: first AFE strip returned no data (status ``0xcd`` until a new ``init()``)
#: in 13 of 24 opens that started it 135-169 ms after the clock command, and
#: in none of 16 at 236 ms or more (#166). VueScan and QuickScan start their
#: first strip about 250 ms after it, having rewritten and read back the
#: register table in between.
_SCAN_CLOCK_SETTLE_S = 0.3
_END_REG01 = 0x22
#: Interval between status samples while a move runs.
_MOVE_POLL_S = 0.015
#: After a move or park: wait up to this long for both motor bits to clear,
#: then :data:`_SETTLE_S` more. On a 135i the first AFE START hung when it came
#: 9-15 ms after a load and ran at 29-60 ms (QuickScan: 63 ms).
_MOTOR_IDLE_WAIT_S = 2.0
_SETTLE_S = 0.1
#: Before a shading upload after a strip. A white strip read with about half
#: its columns at 0 when the tables went up 3-10 ms after the dark strip, and
#: clean at 10-21 ms; the captures leave 40-144 ms.
_UPLOAD_SETTLE_S = 0.1
#: How long a started AFE strip may take to report data. On a 135i 35 good
#: strips answered within 0.04 s, and a stalled one never did (#166).
_STRIP_DATA_WAIT_S = 1.0
#: After the stop writes of an image pass: motor off and holder off the home
#: for this long means the park did not start.
_PARK_START_WAIT_S = 0.5


class Gl128Loader(Gl128):
    """GL128 film-loader driver (OpticFilm 135i; OpticFilm 135 without toggle mode)."""

    def __init__(self, protocol, model: Gl128Model) -> None:  # type: ignore[no-untyped-def]
        super().__init__(protocol, model)
        #: Toggle mode (an IR line before every visible line). False on a
        #: loader model without infrared: one sensor line per output line.
        self._toggle = bool(getattr(model, "toggle_infrared", True))
        self._afe_lines = AFE_STRIP_LINES if self._toggle else AFE_STRIP_LINES_SINGLE
        self._shading_lines = SHADING_LINES if self._toggle else SHADING_LINES_SINGLE
        #: Toggle mode keeps the visible and IR halves of every line apart, so
        #: USB is always chunky per line.
        self.usb_planar_rgb = False
        #: Holder sensor state at the last :meth:`poll_loader` (``None``: not polled).
        self._holder_seen: bool | None = None
        #: ``time.monotonic()`` of the last scan clock command (``None``: none yet).
        self._scan_clock_at: float | None = None
        #: A seek ended on the loader sensor and no eject or init followed.
        self._holder_loaded = False
        #: Where the holder is relative to the loader home, as far as this
        #: driver commanded it: ``True`` inward (a feed left home and no seek
        #: or park has returned it), ``False`` at the home or outward,
        #: ``None`` unknown (after ``init()``, e.g. a new process after a
        #: crash mid-strip). The armed sensor reads 0 inward of home, so it
        #: cannot tell a deep holder from one it never saw move.
        self._holder_inward: bool | None = None

    def init(self, *, force: bool = False) -> None:
        if self._initialized and not force:
            return
        self._holder_loaded = False
        self._holder_inward = None
        self._scan_clock_at = None
        super().init(force=force)
        self._reg_cache[HOLDER_SENSOR_REG] = int(self.model.init_regs[HOLDER_SENSOR_REG]) & 0xFF

    # --- light ------------------------------------------------------------

    def _write_bits(self, address: int, mask: int, value: int) -> int:
        """Set ``mask`` bits of ``address`` to ``value``; skip a no-op.

        ``0x32`` starts from the last value written, the rest from a read.
        """
        if address == HOLDER_SENSOR_REG:
            current = self._gpio_written()
        else:
            current = int(self.protocol.read_register(address)) & 0xFF
        new = (current & ~mask & 0xFF) | (value & mask)
        if new != current:
            self._write(address, new)
        else:
            self._reg_cache[address] = new
        return new

    def _gpio_written(self) -> int:
        """Last value written to ``0x32`` (the init table's before any write)."""
        return self._reg_cache.get(HOLDER_SENSOR_REG, int(self.model.init_regs[HOLDER_SENSOR_REG])) & 0xFF

    def _apply_infrared(self, *, enabled: bool) -> None:
        """IR LED on ``0x32`` bit 5; ``0x37`` keeps its boot value."""
        if not self._toggle:
            return
        self._write_bits(HOLDER_SENSOR_REG, _IR_LED_BIT, _IR_LED_BIT if enabled else 0)

    def _set_toggle(self, *, enabled: bool) -> None:
        if not self._toggle:
            return
        self._write_bits(_REG_TOGGLE, _TOGGLE_BIT, _TOGGLE_BIT if enabled else 0)

    def lamp_on(self) -> None:
        """White lamp, IR LED and toggle bit on: every pass is RGB+IR.

        The scan method does not change the light: the visible and IR lines
        of one pass need both sources (VueScan: ``03=30``, ``19`` bit 3,
        ``32`` bit 5 on every lit pass). Without toggle mode only the white
        lamp is switched.
        """
        r = self.registers
        self._write(r.REG_0x03, r.XPASEL | r.LAMPPWR)
        self._set_toggle(enabled=True)
        self._apply_infrared(enabled=True)
        logger.info("GL128 loader lamp + IR LED on (toggle)" if self._toggle else "GL128 loader lamp on")

    def lamp_off(self) -> None:
        if not self._initialized:
            logger.debug("GL128 loader lamp_off before init — nothing to do")
            return
        self._reassert_lamp_off()
        logger.info("GL128 loader lamp off")

    def _reassert_lamp_off(self) -> None:
        """Lamp, toggle bit and IR LED off: the dark strip state (``03=20 19=00 32`` bit 5 clear)."""
        r = self.registers
        self._write(r.REG_0x03, r.XPASEL)
        self._set_toggle(enabled=False)
        self._apply_infrared(enabled=False)

    def _between_scan_clocks(self) -> None:
        for value in _CLOCK_LAMP_PULSES:
            self._write(self.registers.REG_0x03, value)
        time.sleep(_CLOCK_SWITCH_GAP_S)

    def enter_scan_clock(self) -> None:
        super().enter_scan_clock()
        self._scan_clock_at = time.monotonic()

    def _wait_scan_clock_settled(self) -> None:
        """Hold a START until :data:`_SCAN_CLOCK_SETTLE_S` after the scan clock command."""
        if self._scan_clock_at is None:
            return
        remaining = _SCAN_CLOCK_SETTLE_S - (time.monotonic() - self._scan_clock_at)
        if remaining > 0:
            logger.debug("GL128 loader waiting %.0f ms for the scan clock to settle", remaining * 1000)
            time.sleep(remaining)

    def _strike_lamp_on(self) -> None:
        self.lamp_on()

    def _upload_fast_slopes(self, *, use_slow: bool = False, reg06: int | None = None) -> None:
        """Upload the loader-move ramp.

        A model with ``loader_ramps_follow_timing`` (OpticFilm 135) has one
        ramp computed for the boot timing and one for the scan timing, and
        takes the one matching ``0x06`` as it stands (``reg06`` when the
        caller is about to write it), whatever the kind of move.
        """
        if getattr(self.model, "loader_ramps_follow_timing", False):
            if reg06 is None:
                reg06 = int(self.protocol.read_register(_REG_06))
            use_slow = (int(reg06) & 0xFF) == (int(self.model.init_regs[_REG_06]) & 0xFF)
        super()._upload_fast_slopes(use_slow=use_slow)

    def apply_timing_gpio(self, resolution: int) -> None:
        """``0x32`` bit 7 for the timing set of ``resolution`` (``Speed2`` sets it)."""
        masked = self.model.scan_masked_regs_for(resolution)
        mask, value = masked.get(HOLDER_SENSOR_REG, (0, 0))
        mask &= _TIMING_BIT
        if mask:
            self._write_bits(HOLDER_SENSOR_REG, mask, value)

    # --- holder -----------------------------------------------------------

    def holder_present(self) -> bool:
        """True while a film holder is in the loader slot, wherever it sits.

        Reads ``HOMESNR`` with the stop disarmed: armed, it and ``0x32`` bit 2
        read 0 for a holder off the loader home. Idle only, since the read
        briefly disarms the stop.
        """
        if not self._initialized:
            self.init()
        return self._homesnr(armed=False)

    def _set_home_stop(self, *, armed: bool) -> None:
        """``0x32`` bit 1: clear arms the loader stop, set disarms it (``HOMESNR`` = holder in the slot)."""
        self._write_bits(HOLDER_SENSOR_REG, LOADER_HOME_SENSOR_BIT, 0 if armed else LOADER_HOME_SENSOR_BIT)

    def _homesnr(self, *, armed: bool) -> bool:
        """``HOMESNR`` with the stop armed (:meth:`is_at_home`) or not (holder in the slot).

        ``0x32`` bit 1 is restored afterwards.
        """
        before = self._gpio_written() & LOADER_HOME_SENSOR_BIT
        self._set_home_stop(armed=armed)
        try:
            return self.read_status_reliable().is_at_home
        finally:
            self._write_bits(HOLDER_SENSOR_REG, LOADER_HOME_SENSOR_BIT, before)

    def is_at_home(self) -> bool:
        """``HOMESNR`` with the stop armed: False for a holder inward of the loader home.

        Also True with an empty slot or a holder at the entry, so it does not
        mean a holder is loaded (:meth:`holder_loaded`).
        """
        return self._homesnr(armed=True)

    def holder_loaded(self) -> bool:
        """True after a load or seek to the loader sensor, until an eject, init or lost park."""
        return self._holder_loaded and self._park_ok

    def _require_carriage_at_home(self, where: str) -> None:
        if not self.is_at_home():
            raise ScanError(
                f"{where}: the film holder is not at the loader home. If it is deep in "
                "the strip, eject it (Scanner.eject_holder); if it is at the entry, pull "
                "it out and insert it again."
            )

    def _motor_idle(self, status: ScannerStatus) -> bool:
        """Motor off on both status registers (``0x101`` bit 0 and ``0x100`` bit 1)."""
        if status.is_motor_enabled:
            return False
        return not int(self.protocol.read_register(STATUS2_REG)) & STATUS2_MOTMFLG

    def eject_requested(self, timeout_ms: int = 10) -> bool:
        """True when the interrupt endpoint reports the eject button (``0x48``).

        ``timeout_ms`` must be positive: libusb waits forever on 0.
        """
        data = self.protocol.read_intr(timeout_ms=max(1, int(timeout_ms)))
        return bool(data) and data[0] == EJECT_EVENT

    def poll_loader(self) -> str | None:
        """One idle sample of the loader: ``"inserted"``, ``"removed"``, ``"eject"`` or ``None``.

        The holder sensor (:meth:`holder_present`) going present is an
        insert and going absent a removal; interrupt byte ``0x48`` is the
        eject button (``holder eject``). The first call only records the
        sensor state.
        """
        present = self.holder_present()
        previous = self._holder_seen
        self._holder_seen = present
        if self.eject_requested():
            return "eject"
        if previous is None or present == previous:
            return None
        self._holder_loaded = False
        self._holder_inward = False
        return "inserted" if present else "removed"

    def require_holder_loaded(self, where: str) -> None:
        """Refuse a scan unless a holder is in and parked at the loader home."""
        if not self.holder_present():
            self._holder_loaded = False
            raise ScanError(f"{where}: no film holder in the loader. Insert a holder and load it first.")
        self._require_carriage_at_home(where)
        if not self.holder_loaded():
            raise ScanError(f"{where}: the film holder is not loaded. Load it first (Scanner.load_holder).")

    def _feed_in_then_seek_home(self, *, timeout_s: float) -> bool:
        """The vendor's home: arm the stop, one inch in, then the ten-inch reverse seek.

        A reverse seek stops only on the armed sensor's edge, and only when it
        starts off the sensor; from the outward side it gets no edge and runs
        its full 72000 steps toward the entry. So the seek runs only when
        ``HOMESNR`` reads 0 after the inward inch, with the motor idle.
        Returns False, without seeking, when ``HOMESNR`` stayed set.
        """
        self._set_home_stop(armed=True)
        self._holder_inward = True
        self._loader_move(LOADER_LOAD_FORWARD_STEPS, use_slow_slope=True, timeout_s=timeout_s)
        status = self.read_status_reliable()
        if status.is_at_home:
            # The holder never left the sensor: it did not engage.
            self._holder_inward = False
            return False
        if not self._motor_idle(status):
            raise MotorTimeoutError("Loader motor still running after the one-inch feed; reverse seek not started.")
        self._seek_home(timeout_s=timeout_s)
        return True

    def load_holder(self, *, timeout_s: float = 60.0) -> None:
        """Pull an inserted holder in and seek back to the loader sensor.

        ``insert 35mm carrier``: 0.5 s after the holder sensor changes, clear
        ``0x32`` bit 1, move 7200 steps forward (load ramp), then reverse with
        ``MTRREV`` until ``HOMESNR``. If the loader sensor does not clear on
        the forward move, the holder is ejected again.
        """
        self._require_motor_enabled()
        if not self._initialized:
            self.init()
        if not self.holder_present():
            raise AsicError("No film holder in the loader: insert one, then load it.")
        if not self.is_at_home():
            # Armed, HOMESNR reads 1 at the entry, at the home and ejected, and
            # 0 inward of the home. A load starts with an inch inward, which
            # from deep in the strip would pass the loader travel.
            raise AsicError(
                "The film holder is inside the loader, past the loader home; a load "
                "would feed it further in. Eject it (Scanner.eject_holder) first."
            )
        time.sleep(LOADER_DELAY_S)
        if not self._feed_in_then_seek_home(timeout_s=timeout_s):
            logger.warning("GL128 loader sensor did not clear on the load feed; ejecting the holder")
            self.eject_holder(timeout_s=timeout_s)
            # An ejected holder that was not taken out reads like a fresh insert
            # and does not engage on the load feed (135i, #166).
            raise AsicError(
                "Film holder did not load (loader sensor stayed set); it was ejected. "
                "Pull the holder out and insert it again."
            )
        logger.info("GL128 film holder loaded at the loader home")

    def eject_holder(self, *, timeout_s: float = 30.0) -> None:
        """Push the holder out, in the vendor's order (``holder eject``, QuickScan).

        1. arm the stop (``0x32`` bit 1 clear) and, off the loader home, seek
           back to it straight away (no inward inch: that is the generic home);
        2. holder LED (``36=fc``, ``33=8e``);
        3. disarm the stop: ``HOMESNR`` now reads "holder in the slot";
        4. only with a holder in: ``09 |= 08``, 3600 steps forward, ``09=00``.

        From the loader home 3600 steps bring the holder out; from a frame
        position they would not. The seek reaches the whole loader travel,
        since a failed park can leave the holder at the end of a strip.
        """
        self._require_motor_enabled()
        if not self._initialized:
            self.init()
        if not self._homesnr(armed=False):
            logger.info("GL128 loader eject: no holder in the slot")
            self._holder_loaded = False
            self._holder_inward = False
            return
        self._set_home_stop(armed=True)
        if not self.read_status_reliable().is_at_home:
            self._seek_home(steps=LOADER_RECOVERY_SEEK_STEPS, timeout_s=timeout_s)
        self._holder_loaded = False
        for address, value in EJECT_LED_REGS:
            self._write(address, value)
        self._set_home_stop(armed=False)
        if not self.read_status_reliable().is_at_home:
            logger.warning("GL128 loader eject: holder no longer seen in the slot")
            return
        self._write_bits(_REG_09, EJECT_REG_09, EJECT_REG_09)
        try:
            self._loader_move(LOADER_EJECT_STEPS, timeout_s=timeout_s)
        finally:
            self._write(_REG_09, 0x00)
        self._holder_inward = False
        logger.info("GL128 film holder ejected")

    # --- motion -----------------------------------------------------------

    def _move_regs(self, steps: int, *, reverse: bool = False) -> dict[int, int]:
        r = self.registers
        ramp = ramp_steps_for_move(steps)
        feedl = feedl_for_move(steps)
        motor = r.MTRPWR | r.FASTFED | (r.MTRREV if reverse else 0)
        return {
            r.REG_0x02: motor,
            # No step-time shift: every captured loader move has 0x1C = 0, and
            # a long image pass may have left 0x1C[2:0] set.
            0x1C: 0x00,
            0xAE: (ramp >> 8) & 0xFF,
            0xAF: ramp & 0xFF,
            0x3D: (feedl >> 16) & 0xFF,
            0x3E: (feedl >> 8) & 0xFF,
            0x3F: feedl & 0xFF,
        }

    def _start_move(self, regs: Mapping[int, int], *, use_slow_slope: bool) -> None:
        r = self.registers
        self.wait_motor_idle("before a loader move")
        self._write_many(dict(regs))
        self._upload_fast_slopes(use_slow=use_slow_slope)
        self._wait_scan_clock_settled()
        self._write(r.REG_START, r.START_GO)

    def _wait_move(self, *, timeout_s: float, until_home: bool, steps: int) -> ScannerStatus:
        """Poll ``0x101`` until the move ends: ``FEEDFSH`` (or ``HOMESNR``) with the motor off.

        A completion counts only after ``MOTORENB`` has been seen: the status
        bits of the previous move are still set when START is written.
        """
        deadline = time.monotonic() + timeout_s
        moving_seen = False
        started = time.monotonic()
        status: ScannerStatus | None = None
        while time.monotonic() < deadline:
            status = self.read_status_reliable()
            if status.is_motor_enabled:
                moving_seen = True
            elif moving_seen or time.monotonic() - started > _STATIONARY_IDLE_WAIT_S:
                if until_home and status.is_at_home:
                    return status
                if not until_home and status.is_feeding_finished:
                    return status
                if until_home and status.is_feeding_finished:
                    raise MotorTimeoutError(
                        f"Loader reverse seek ran its full {steps} steps without reaching "
                        "the loader sensor. Eject the holder and insert it again."
                    )
            time.sleep(_MOVE_POLL_S)
        # No host write is known to stop a 135i move (clearing MTRPWR may not),
        # so the motor is not treated as stopped and the position is unknown.
        self._park_ok = False
        raw = "?" if status is None else f"0x{int(status.raw) & 0xFF:02x}"
        logger.error("GL128 loader move of %d steps timed out after %.0fs (status=%s)", steps, timeout_s, raw)
        raise MotorTimeoutError(
            f"Loader move of {steps} steps did not finish within {timeout_s:.0f}s (status={raw}). "
            "The motor may still be running; wait for it to stop, then eject the holder and load it again."
        )

    def _loader_move(self, steps: int, *, use_slow_slope: bool = False, timeout_s: float = 30.0) -> None:
        """Forward move of ``steps`` (``0x02 = 0x18``) with no other register changes."""
        self._start_move(self._move_regs(steps), use_slow_slope=use_slow_slope)
        end = self._wait_move(timeout_s=timeout_s, until_home=False, steps=steps)
        logger.info("GL128 loader moved %d steps (status 0x%02x)", steps, int(end.raw) & 0xFF)
        self._settle_after_move()

    def _settle_after_move(self) -> None:
        """Wait for ``0x101`` bit 0 and ``0x100`` bit 1 to clear, then :data:`_SETTLE_S`."""
        deadline = time.monotonic() + _MOTOR_IDLE_WAIT_S
        while not self._motor_idle(self.read_status_reliable()):
            if time.monotonic() >= deadline:
                logger.warning("GL128 loader motor bits still set %.0f s after the move", _MOTOR_IDLE_WAIT_S)
                break
            time.sleep(_MOVE_POLL_S)
        time.sleep(_SETTLE_S)

    def _seek_home(self, *, steps: int = LOADER_LOAD_REVERSE_STEPS, timeout_s: float = 30.0) -> None:
        """Reverse seek to the loader sensor (``insert 35mm carrier``, second feed)."""
        regs = dict(_REVERSE_SEEK_REGS)
        regs.update(self._move_regs(steps, reverse=True))
        self._start_move(regs, use_slow_slope=True)
        self._wait_move(timeout_s=timeout_s, until_home=True, steps=steps)
        self._settle_after_move()
        self._park_ok = True
        self._holder_loaded = True
        self._holder_inward = False
        logger.info("GL128 loader at home")

    def feed(self, steps: int, *, timeout_s: float = 30.0) -> None:
        """Forward loader move of ``steps`` (holder travel, FEED ramp)."""
        self._require_motor_enabled()
        self._loader_move(int(steps), timeout_s=timeout_s)

    def position_for_frame(
        self,
        *,
        feed_steps: int,
        scan_regs: Mapping[int, int],
        timeout_s: float = 30.0,
    ) -> None:
        """From the loader home, feed ``feed_steps`` (``FEEDL``) to the scan start.

        VueScan writes ``FEEDL`` = the frame feed itself (6438, 17190, 27942)
        with the 255-step ramps, under the image pass's registers.
        """
        self._require_motor_enabled()
        if not self._park_ok:
            raise AsicError(
                "GL128 loader park failed in the previous scan (AGOHOME timed out). "
                "Eject the holder and load it again before scanning."
            )
        # The feed and the AGOHOME park after the image pass both run armed.
        self._set_home_stop(armed=True)
        start = self.read_status_reliable()
        if not start.is_at_home:
            raise AsicError(
                "Film holder is not at the loader home. If it is deep in the strip, eject it; "
                "if it is at the entry, pull it out and insert it again."
            )
        r = self.registers
        steps = int(feed_steps)
        regs = {a: v for a, v in scan_regs.items() if a not in _MOVE_OWN_REGS and a not in LIVE_REGS}
        regs.update(_FRAME_FEED_REGS)
        ramp = ramp_steps_for_move(steps)
        regs.update(
            {
                r.REG_0x02: r.MTRPWR | r.FASTFED,
                0xAE: (ramp >> 8) & 0xFF,
                0xAF: ramp & 0xFF,
                0x3D: (steps >> 16) & 0xFF,
                0x3E: (steps >> 8) & 0xFF,
                0x3F: steps & 0xFF,
            }
        )
        if steps <= 0:
            # The pass starts at the loader home (a whole strip on a model
            # whose strip slot begins there): nothing to feed.
            # The park after the pass still uses the move ramp.
            logger.info("GL128 loader pass starts at the loader home (no frame feed)")
            self._holder_inward = True
            self._upload_fast_slopes(reg06=scan_regs.get(_REG_06))
            return
        logger.info("GL128 loader frame feed FEEDL=%d from home (status 0x%02x)", steps, start.raw)
        self._holder_inward = True
        self._start_move(regs, use_slow_slope=False)
        end = self._wait_move(timeout_s=timeout_s, until_home=False, steps=steps)
        if end.is_at_home:
            raise AsicError(
                f"GL128 loader still reads at home after a {steps}-step frame feed; "
                "the holder likely did not move."
            )

    def position_for_full_frame_scan(
        self,
        *,
        scan_steps: int | None = None,
        timeout_s: float = 60.0,
        scan_regs: Mapping[int, int] | None = None,
    ) -> None:
        """Loader models feed once from home: :meth:`position_for_frame`."""
        steps = int(self.model.feed_to_scan_steps) if scan_steps is None else int(scan_steps)
        self.position_for_frame(feed_steps=steps, scan_regs=dict(scan_regs or {}), timeout_s=timeout_s)

    def _wait_park(self, *, timeout_s: float) -> bool:
        """Wait for the AGOHOME park after an image pass; False when it did not start.

        A stop that arrives during the feed to the frame ends the move and no
        park follows: on a 135i the motor went off within 50 ms and the holder
        stayed inward of the home (#166). A running park keeps the motor on.
        """
        deadline = time.monotonic() + timeout_s
        idle_since: float | None = None
        while time.monotonic() < deadline:
            status = self.read_status_reliable()
            if status.is_at_home and not status.is_motor_enabled:
                self._park_ok = True
                return True
            if self._motor_idle(status):
                now = time.monotonic()
                if idle_since is None:
                    idle_since = now
                elif now - idle_since >= _PARK_START_WAIT_S:
                    return False
            else:
                idle_since = None
            time.sleep(_MOVE_POLL_S)
        raise MotorTimeoutError(f"Carriage did not reach home within {timeout_s:.0f}s (AGOHOME park)")

    def stop_motor(self) -> None:
        """End an image pass the way VueScan does, then wait for the AGOHOME park.

        When the park does not start (:meth:`_wait_park`), the holder is sought
        straight back to the loader sensor, as an eject from a frame does.
        """
        r = self.registers
        if not self._initialized:
            logger.debug("GL128 loader stop_motor before init — nothing to do")
            return
        if not self._park_ok:
            # The park or a move already failed: a second stop (close after a
            # failed scan) would only wait for the same park again.
            logger.debug("GL128 loader stop_motor: holder position unknown, not waiting for a park")
            return
        try:
            reg02 = self._reg_cache.get(r.REG_0x02)
            if reg02 is None:
                reg02 = int(self.protocol.read_register(r.REG_0x02))
            # The init table's 0x02 = 0x78 already has AGOHOME: without an image
            # pass there is nothing to end and no park to start.
            if not reg02 & r.AGOHOME or not self.image_pass_since_init:
                self._update_bits(r.REG_0x01, clear_bits=r.SCAN)
                return
            for value in _END_LAMP_PRE:
                self._write(r.REG_0x03, value)
            self._write(r.REG_0x01, _END_REG01)
            self._write_bits(_REG_SHUTTER, _SHUTTER_BIT, 0)
            self._set_home_stop(armed=True)
            self._write(r.REG_0x02, r.MTRPWR | r.AGOHOME)
            for value in _END_LAMP_POST:
                self._write(r.REG_0x03, value)
            self._apply_infrared(enabled=False)
            self._set_toggle(enabled=False)
            try:
                if self._wait_park(timeout_s=60.0):
                    self._settle_after_move()
                    self._reg_cache[r.REG_0x02] = int(reg02) & ~r.AGOHOME
                    self._holder_inward = False
                    logger.info("GL128 loader parked at home after the scan")
                else:
                    logger.warning("GL128 loader park did not start after the stop; seeking the loader home")
                    self._seek_home(steps=LOADER_RECOVERY_SEEK_STEPS, timeout_s=60.0)
            except MotorTimeoutError as exc:
                self._park_ok = False
                logger.error("GL128 loader did not park at home: %s", exc)
        except Exception as exc:  # noqa: BLE001
            self._park_ok = False
            logger.error("GL128 loader stop_motor: %s (holder position unknown)", exc)

    def home(self, *, timeout_s: float = 30.0, wait: bool = True) -> None:
        """Bring a holder that is inward of the loader home back to it.

        Nothing moves when the armed sensor reads the home (also an empty
        slot, a holder at the entry or ejected) or when no holder is in the
        slot. Off the home, the holder is sought straight back to the sensor
        only when this driver moved it inward (a frame feed or load inch with
        no seek or park since, or a lost park). With the position unknown
        (after ``init()``) it raises instead: the vendor's home starts with an
        inch inward, which from deep in a strip would pass the loader travel,
        and a reverse seek from outward of the home gets no sensor edge.
        """
        del wait
        self._require_motor_enabled()
        if self.is_at_home():
            logger.debug("GL128 loader already at home")
            return
        if not self._homesnr(armed=False):
            logger.info("GL128 loader home: no holder in the slot, nothing to move")
            return
        if self._holder_inward or not self._park_ok:
            self._set_home_stop(armed=True)
            self._seek_home(steps=LOADER_RECOVERY_SEEK_STEPS, timeout_s=timeout_s)
            return
        raise AsicError(
            "Film holder is off the loader home and its position is unknown (for example "
            "after a restart mid-scan). Eject it (Scanner.eject_holder): the eject seeks "
            "back to the loader sensor first. If it is at the entry, pull it out and insert it again."
        )

    def park(self, *, timeout_s: float = 30.0) -> None:
        self.home(timeout_s=timeout_s)
        self.lamp_off()

    # --- re-init ----------------------------------------------------------

    def reinit_before_stationary_strips(self) -> None:
        """Rewrite the register table and AFE defaults after an image pass.

        VueScan does this before every frame (register blast, frontend
        defaults, scan clock). There is no DRAM toggle, and the shading banks
        survive it: frames 2 and 3 of the preview reuse frame 1's tables.
        """
        if not self.image_pass_since_init:
            return
        logger.info("GL128 loader rewriting registers before stationary strips")
        self._write_many(dict(self.model.init_regs))
        self.set_frontend_init()
        self.image_pass_since_init = False
        self.enter_scan_clock()

    # --- calibration strips -------------------------------------------------

    def _strip_regs(
        self,
        *,
        resolution: int,
        pixels: int,
        lines: int,
        strpixel: int,
        endpixel: int,
        dpiset: int,
        lperiod: int,
        clocks: tuple[int, int, int],
        dark: bool,
    ) -> dict[int, int]:
        """Register block of one calibration strip, over the scan's timing set."""
        r = self.registers
        regs = dict(self.model.scan_regs_for(resolution))
        for addr, (mask, value) in self.model.scan_masked_regs_for(resolution).items():
            if addr in LIVE_REGS:
                continue
            base = regs.get(addr, self.model.init_regs.get(addr, 0))
            regs[addr] = (int(base) & ~mask & 0xFF) | (value & mask)
        regs.update(self.model.memory_layout_regs)
        regs.update(_STRIP_REGS)
        regs.update(_CALIB_STRIP_A6_A9)
        # The image pass's exposure, so the AFE gains and the shading white are
        # sized for the light the image will see: 14000 / 0x90 11000, as in
        # every captured strip.
        regs.update(self.model.exposure_regs_for(resolution))
        dummy, clk_a, clk_b = clocks
        regs[0x2B] = int(dummy)
        regs[0xA5] = int(clk_a)
        regs[0xAB] = int(clk_b)
        regs[0xA3] = 0x01 if dark else 0x00
        if dark:
            regs[_REG_TOGGLE] = int(regs.get(_REG_TOGGLE, 0)) & ~_TOGGLE_BIT
        for addr, width, value in (
            (r.REG_LINCNT, 3, int(lines)),
            (r.REG_DPISET, 2, int(dpiset)),
            (r.REG_STRPIXEL, 3, int(strpixel)),
            (r.REG_ENDPIXEL, 3, int(endpixel)),
            (r.REG_FEEDL, 3, 1),
            (r.REG_LPERIOD, 3, int(lperiod)),
        ):
            for i in range(width):
                regs[addr + i] = (value >> (8 * (width - 1 - i))) & 0xFF
        del pixels
        return regs

    def _acquire_loader_strip(
        self,
        regs: Mapping[int, int],
        *,
        size: int,
        dvdset: bool,
        where: str,
        timeout_s: float = 10.0,
    ) -> bytes:
        """Program a stationary strip, START it and read ``size`` bytes from RAM."""
        r = self.registers
        self._reset_stationary_scan_engine(where=where)
        regs = dict(regs)
        reg01 = _STRIP_REG01_DVDSET if dvdset else _STRIP_REG01
        regs[r.REG_0x01] = reg01
        self._write_many(regs)
        for value in _STRIP_CLRCNT_STEPS:
            self._write(r.REG_CLRCNT, value)
        self._write(r.REG_0x01, reg01 | r.SCAN)
        self._wait_scan_clock_settled()
        self._write(r.REG_START, r.START_GO)
        try:
            self._wait_stationary_data_ready(timeout_s, where=where)
        except ScanError as exc:
            raise CalibrationStripStallError(
                f"{exc}. The strip stalled; close the scanner and open it again."
            ) from exc
        buf = self._read_strip_stream(
            size, chunk_max=65536, stop=lambda: self._write(r.REG_0x01, reg01)
        )
        self._write(r.REG_0x01, reg01)
        if len(buf) < size:
            raise ScanError(f"{where}: short read {len(buf)} of {size} bytes")
        return bytes(buf[:size])

    def acquire_afe_strip(  # type: ignore[override]
        self,
        size: int = 0,
        *,
        timeout_s: float = _STRIP_DATA_WAIT_S,
        timing=None,
        wide: bool = False,
        resolution: int = 1200,
        after_wide: bool = False,
    ) -> bytes:
        """One AFE strip (two lines in toggle mode): the 512-pixel probe, or the full width with ``wide``.

        ``after_wide``: a probe that follows the wide strip keeps the wide
        strip's ``LPERIOD`` and ``0x2B``, as VueScan (1200) and QuickScan (600,
        2400, 3600) do for the probe pair under the new gains.
        """
        del size, timing
        if not self._initialized:
            self.init()
        units = self.model.full_width_units(resolution)
        pixels = units if wide else AFE_PROBE_PIXELS
        asic_dpi = self.model.asic_dpi_for(resolution)
        timing_pixels = units if (wide or after_wide) else pixels
        dummy, clk_a, clk_b = afe_strip_clocks(asic_dpi, wide=wide)
        if after_wide:
            dummy = afe_strip_clocks(asic_dpi, wide=True)[0]
        regs = self._strip_regs(
            resolution=resolution,
            pixels=pixels,
            lines=self._afe_lines,
            strpixel=WINDOW_ORIGIN,
            endpixel=WINDOW_ORIGIN + pixels,
            dpiset=AFE_DPISET,
            lperiod=self.model.afe_strip_line_period(resolution, timing_pixels),
            clocks=(dummy, clk_a, clk_b),
            dark=False,
        )
        self.apply_timing_gpio(resolution)
        return self._acquire_loader_strip(
            regs,
            size=strip_bytes(pixels, self._afe_lines),
            dvdset=False,
            where="AFE strip",
            timeout_s=timeout_s,
        )

    def _probe_black(
        self,
        gains: tuple[int, int, int],
        target: float,
        *,
        fallback: tuple[int, int, int],
        resolution: int,
        stage: str,
        after_wide: bool = False,
    ) -> tuple[int, int, int]:
        black: list[tuple[float, float, float]] = []
        for code in (AFE_OFFSET_PROBE_LOW, AFE_OFFSET_PROBE_HIGH):
            self.apply_frontend(AfeFrontend(gains=gains, offsets=(code, code, code)))
            strip = self.acquire_afe_strip(resolution=resolution, after_wide=after_wide)
            black.append(optical_black_means(strip, lines=self._afe_lines))
        solved = offsets_for_black_level(black[0], black[1], target)
        offsets = tuple(fallback[c] if v is None else v for c, v in enumerate(solved))
        if None in solved:
            logger.warning(
                "GL128 loader AFE %s: optical black barely moved between offsets %#x and %#x "
                "(%s -> %s); using fallback codes %s on those channels",
                stage,
                AFE_OFFSET_PROBE_LOW,
                AFE_OFFSET_PROBE_HIGH,
                tuple(round(v) for v in black[0]),
                tuple(round(v) for v in black[1]),
                fallback,
            )
        return (offsets[0], offsets[1], offsets[2])

    def search_afe(self, *, method=None, resolution: int | None = None) -> AfeFrontend:  # type: ignore[override]
        """VueScan's AFE order on the 135i: probe pair, wide strip, probe pair.

        1. gains 0, optical black at offsets ``0x80`` / ``0xFF``: offsets that
           put black at ~48;
        2. full-width strip at those offsets: gain codes from the visible
           line's peaks;
        3. the probe pair again under the gains: offsets for black ``0x500``.

        Lamp and IR LED stay on (toggle); the motor stays off.
        """
        if not self._initialized:
            self.init()
        self.reinit_before_stationary_strips()
        if method is not None:
            self.set_scan_method(method)
        dpi = int(resolution if resolution is not None else 1200)
        scan_dpi = self.model.asic_dpi_for(dpi)
        self.lamp_on()
        time.sleep(0.1)
        zero = (0, 0, 0)
        pre = self._probe_black(zero, AFE_PRE_OFFSET_BLACK, fallback=AFE_FALLBACK_PRE_OFFSETS, resolution=dpi, stage="pre-offset")
        self.apply_frontend(AfeFrontend(gains=zero, offsets=_encode_offsets(pre)))
        wide_pixels = self.model.full_width_units(dpi)
        wide = self.acquire_afe_strip(wide=True, resolution=dpi)
        peaks = lit_channel_peaks(wide, pixels=wide_pixels, lines=self._afe_lines)
        gains = coarse_gains_from_wide_means(peaks, targets=(AFE_LINE_GAIN,) * 3)
        offsets = self._probe_black(
            gains,
            AFE_BLACK_TARGET_COLOR,
            fallback=AFE_FALLBACK_OFFSETS_COLOR,
            resolution=dpi,
            stage="black offset",
            after_wide=True,
        )
        result = AfeFrontend(gains=gains, offsets=_encode_offsets(offsets))
        self.apply_frontend(result)
        self.last_afe = result
        self.last_afe_dpi = scan_dpi
        # Toggle mode: one set of codes serves the visible and the IR line.
        self.last_afe_method = "transparency"
        logger.info(
            "GL128 loader AFE dpi=%d pre_offsets=%s visible_peaks=(%.0f,%.0f,%.0f) gains=%s offsets=%s",
            scan_dpi,
            pre,
            peaks[0],
            peaks[1],
            peaks[2],
            gains,
            offsets,
        )
        return result

    def upload_shading_table(self, blob: bytes) -> None:
        """Write a two-bank blob: IR to ``0x10014000``, visible to ``0x10034000``.

        Without toggle mode the blob is the one table, written to ``0x10014000``.
        """
        if not self._toggle:
            table = check_single_shading_blob(bytes(blob))
            time.sleep(_UPLOAD_SETTLE_S)
            self.protocol.write_ahb(AHB_SHADING_SINGLE, table)
            logger.info("GL128 loader uploaded shading table (%d bytes)", len(table))
            return
        ir, visible = split_shading_blob(bytes(blob))
        time.sleep(_UPLOAD_SETTLE_S)
        self.protocol.write_ahb(AHB_SHADING_IR, ir)
        self.protocol.write_ahb(AHB_SHADING_VISIBLE, visible)
        logger.info("GL128 loader uploaded shading tables (2 x %d bytes)", len(ir))

    def acquire_shading_strip(  # type: ignore[override]
        self,
        *,
        resolution: int,
        strpixel: int,
        endpixel: int,
        dpiset: int,
        dvdset: bool = False,
        lines: int | None = None,
        timeout_s: float = 30.0,
        pixels: int | None = None,
    ) -> bytes:
        """256-line dark (``dvdset=False``) or white strip through the image window.

        ``lines`` defaults to 256 in toggle mode and 128 without it.
        """
        if lines is None:
            lines = self._shading_lines
        span = int(endpixel) - int(strpixel)
        n = int(pixels) if pixels is not None else span // self.model.sensor_units_per_pixel(resolution)
        regs = self._strip_regs(
            resolution=resolution,
            pixels=n,
            lines=lines,
            strpixel=strpixel,
            endpixel=endpixel,
            dpiset=dpiset,
            lperiod=self.model.line_period_for(resolution, span=span),
            clocks=self.model.shading_strip_clocks(resolution, dvdset=dvdset),
            dark=not dvdset,
        )
        linesel = int(self.model.shading_strip_linesel(resolution)) & 0x1F
        regs[0x1D] = (int(regs.get(0x1D, 0)) & ~0x1F & 0xFF) | linesel
        self.apply_timing_gpio(resolution)
        return self._acquire_loader_strip(
            regs,
            size=strip_bytes(n, lines),
            dvdset=dvdset,
            where="Shading white strip" if dvdset else "Shading dark strip",
            timeout_s=timeout_s,
        )

    def run_asic_shading(  # type: ignore[override]
        self,
        *,
        resolution: int = 1200,
        method=None,
        strpixel: int | None = None,
        endpixel: int | None = None,
        dpiset: int | None = None,
    ) -> bytes:
        """Dark -> unity tables -> white -> measured tables, both banks, at home.

        Returns the two-bank blob (IR table then visible table) and sets
        ``asic_shading_ready`` when both validate. The image pass then keeps
        ``DVDSET`` and the ASIC flattens visible and IR lines alike.
        """
        if not self._initialized:
            self.init()
        if self._motor_moves_enabled:
            raise ScanError("ASIC shading requires motor disarmed — call disarm_bringup_motor before run_asic_shading")
        self.reinit_before_stationary_strips()
        if method is not None:
            self.set_scan_method(method)
        self._require_carriage_at_home("ASIC shading start")
        default_start, default_end = self.model.image_window(resolution)
        start = default_start if strpixel is None else int(strpixel)
        end = default_end if endpixel is None else int(endpixel)
        used_dpiset = int(dpiset if dpiset is not None else self.model.register_dpiset_by_dpi[int(resolution)])
        n = (end - start) // self.model.sensor_units_per_pixel(resolution)
        window = {"strpixel": start, "endpixel": end, "dpiset": used_dpiset, "pixels": n}
        self.asic_shading_ready = False
        self.ir_host_flatten_ready = False
        self.last_ir_host_white = None
        self.last_host_calib_dark = None
        self.last_host_calib_white = None
        self.last_color_shading_host_ok = False
        if self.last_afe is not None:
            self.apply_frontend(self.last_afe)
        if not self._toggle:
            return self._run_single_bank_shading(resolution=resolution, window=window)

        self._reassert_lamp_off()
        time.sleep(COLOR_SHADING_DARK_SETTLE_S)
        dark_raw = self.acquire_shading_strip(resolution=resolution, **window)
        dark_vis, dark_ir = strip_column_means(dark_raw, pixels=n, lines=SHADING_LINES)
        unity = unity_shading_table(dark_ir) + unity_shading_table(dark_vis)
        self.upload_shading_table(unity)

        self.lamp_on()
        time.sleep(0.5)
        white_raw = self.acquire_shading_strip(resolution=resolution, dvdset=True, **window)
        white_vis, white_ir = strip_column_means(white_raw, pixels=n, lines=SHADING_LINES)
        gains_vis = shading_gains_from_white(white_vis, target=SHADING_WHITE_TARGET_VISIBLE)
        gains_ir = shading_gains_from_white(white_ir, target=SHADING_WHITE_TARGET_IR)

        strip_ok, reason = validate_color_shading_strip(dark_vis, white_vis, acquire_width=n)
        ok = strip_ok
        for check in (
            lambda: validate_gains(gains_vis),
            lambda: validate_ir_white(white_ir),
            lambda: validate_gains(gains_ir),
        ):
            if not ok:
                break
            ok, reason = check()
        self._require_carriage_at_home("ASIC shading end")
        if ok:
            blob = measured_shading_table(dark_ir, gains_ir) + measured_shading_table(dark_vis, gains_vis)
            self.upload_shading_table(blob)
            self.asic_shading_ready = True
            self.last_color_shading_reject_reason = None
            logger.info(
                "GL128 loader shading ready dpi=%d pixels=%d window=%d..%d dpiset=%d "
                "dark=%.0f/%.0f white=%.0f/%.0f (visible/IR)",
                resolution,
                n,
                start,
                end,
                used_dpiset,
                shading_columns_mean(dark_vis),
                shading_columns_mean(dark_ir),
                shading_columns_mean(white_vis),
                shading_columns_mean(white_ir),
            )
            return blob
        self.last_color_shading_reject_reason = reason
        if strip_ok:
            self.last_host_calib_dark = [(int(c[0]), int(c[1]), int(c[2])) for c in dark_vis]
            self.last_host_calib_white = [(int(c[0]), int(c[1]), int(c[2])) for c in white_vis]
            self.last_color_shading_host_ok = True
        logger.warning(
            "GL128 loader shading rejected (%s); DVDSET left off, unity tables kept, host_stretch=%s",
            reason,
            strip_ok,
        )
        return unity

    def _run_single_bank_shading(self, *, resolution: int, window: Mapping[str, int]) -> bytes:
        """Shading without toggle mode: dark -> unity table -> white -> measured table.

        Every line of the 128-line strips is a visible line and the one table
        goes to ``0x10014000``. The white target is the toggle-mode visible
        bank's (no table of the vendor's was measured on this layout).
        """
        n = int(window["pixels"])
        lines = self._shading_lines
        self._reassert_lamp_off()
        time.sleep(COLOR_SHADING_DARK_SETTLE_S)
        dark_raw = self.acquire_shading_strip(resolution=resolution, **window)
        dark = single_column_means(dark_raw, pixels=n, lines=lines)
        unity = unity_shading_table(dark)
        self.upload_shading_table(unity)

        self.lamp_on()
        time.sleep(0.5)
        white_raw = self.acquire_shading_strip(resolution=resolution, dvdset=True, **window)
        white = single_column_means(white_raw, pixels=n, lines=lines)
        gains = shading_gains_from_white(white, target=SHADING_WHITE_TARGET_VISIBLE)

        strip_ok, reason = validate_color_shading_strip(dark, white, acquire_width=n)
        ok = strip_ok
        if ok:
            ok, reason = validate_gains(gains)
        self._require_carriage_at_home("ASIC shading end")
        if ok:
            blob = measured_shading_table(dark, gains)
            self.upload_shading_table(blob)
            self.asic_shading_ready = True
            self.last_color_shading_reject_reason = None
            logger.info(
                "GL128 loader shading ready dpi=%d pixels=%d window=%d..%d dpiset=%d dark=%.0f white=%.0f",
                resolution,
                n,
                int(window["strpixel"]),
                int(window["endpixel"]),
                int(window["dpiset"]),
                shading_columns_mean(dark),
                shading_columns_mean(white),
            )
            return blob
        self.last_color_shading_reject_reason = reason
        if strip_ok:
            self.last_host_calib_dark = [(int(c[0]), int(c[1]), int(c[2])) for c in dark]
            self.last_host_calib_white = [(int(c[0]), int(c[1]), int(c[2])) for c in white]
            self.last_color_shading_host_ok = True
        logger.warning(
            "GL128 loader shading rejected (%s); DVDSET left off, unity table kept, host_stretch=%s",
            reason,
            strip_ok,
        )
        return unity
