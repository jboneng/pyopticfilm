# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 135 register tables, loader constants and motor ramps (GL128).

Source: a USB capture of an OpticFilm 135 (``07b3:1422``, ``bcdDevice=0x0702``)
under the vendor's scan software: start-up, loading a holder, the calibration
strips, one 3600 dpi whole-strip image pass and the eject. "measured" below
means that capture. Nothing here has been run on a 135 by this driver.

The 135 is the 135i's loader without the infrared channel. The wire protocol,
the loader moves and the ``Speed2`` sensor timing set are the 135i's
(:mod:`pyopticfilm.device.tables_135i`); what differs is listed here:

* three boot registers (``0x35``, ``0x3B``, ``0x3C``);
* a 40 MHz scan clock (``0x8C = 0x0C``) with scan ``0x0B = 0x4C``;
* no toggle mode: one sensor line per output line, one shading table, and
  ``0x90``-``0x92`` left at 0;
* ``LPERIOD`` base 10871 (one shading table leaves more line buffer);
* a motor curve peaking at 3000 steps/s, and a scan step period of
  ``exposure * Ydpi / 7200`` (two motor steps per line at 3600 dpi).
"""

from __future__ import annotations

import math
from functools import cache

from pyopticfilm.device.tables_135i import (
    FIRST_FRAME_FEED_STEPS,
    FRAME_PITCH_STEPS,
    INIT_REGS_135I,
    LINE_SPACE,
    MOTOR_STEP_SHIFT,
    SCAN_MOTOR_MAX_STEP_SHIFT,
    curve_periods,
    motor_table_divider,
)

# --------------------------------------------------------------------------
# Boot
# --------------------------------------------------------------------------

#: Boot register table: the 135i's with three values changed (measured: the
#: 118-register write that opens every session).
INIT_REGS_135: dict[int, int] = {**INIT_REGS_135I, 0x35: 0x7B, 0x3B: 0xFF, 0x3C: 0x3F}

#: Vendor requests between the DRAM strobe and the frontend defaults
#: (measured): two GPIO writes and one GPIO read. The 135i's further GPIO
#: request and lamp-off pair are not sent.
BOOT_VENDOR_STEPS_135: tuple[tuple[object, ...], ...] = (
    ("out", 0x8B, 0x07, b"\x01"),
    ("out", 0x8B, 0x09, bytes(4)),
    ("in", 0x8A, 0x10, 3),
)

#: Memory layout block written before every strip and the image pass
#: (measured, identical each time). ``0xD0``-``0xD2`` all select shading bank
#: 10 (``0x10014000``): there is one table.
MEMORY_LAYOUT_REGS_135: dict[int, int] = {
    0xD0: 0x0A, 0xD1: 0x0A, 0xD2: 0x0A,
    0xE0: 0x00, 0xE1: 0x48, 0xE2: 0x0A, 0xE3: 0xE5, 0xE4: 0x0A, 0xE5: 0xE6,
    0xE6: 0x15, 0xE7: 0x83, 0xE8: 0x15, 0xE9: 0x84, 0xEA: 0x20, 0xEB: 0x21,
    0xEC: 0x20, 0xED: 0x22, 0xEE: 0x2A, 0xEF: 0xBF, 0xF0: 0x2A, 0xF1: 0xC0,
    0xF2: 0x35, 0xF3: 0x5D, 0xF4: 0x35, 0xF5: 0x5E, 0xF6: 0x3F, 0xF7: 0xFB,
    0xF8: 0x05,
}

# --------------------------------------------------------------------------
# Scan mode
# --------------------------------------------------------------------------

#: Scan-time values on top of the ``Speed2`` timing set (measured: the register
#: table rewritten after the scan clock command). ``0x3B``/``0x3C`` keep their
#: boot values and ``0x90``-``0x92`` stay 0 at every strip and the image pass.
COLOUR_REGS_135: dict[int, int] = {0x3B: 0xFF, 0x3C: 0x3F, 0x90: 0x00, 0x91: 0x00, 0x92: 0x00}
#: ``0x0B`` at scan (the 135i writes ``0x8C``).
SCAN_REG_0B = 0x4C
#: ``0x8C`` scan clock value: 40 MHz (the 135i runs ``0x0E``, 60 MHz).
SCAN_CLOCK_0X8C = 0x0C
SCAN_CLOCK_MHZ = 40

#: ``LPERIOD`` base: 11127 for the 512-pixel AFE probe and 13463 for the
#: 5184-pixel strips and image pass at 3600 dpi (measured), both ``base +
#: pixels / 2``. The 135i, with a second shading table in the line buffer, has
#: 10807.
LPERIOD_BASE = 10871

# --------------------------------------------------------------------------
# Motor ramps
# --------------------------------------------------------------------------

#: Acceleration curve (start percent, peak steps/s, shape): the 135i's shape
#: with a 3000 steps/s peak. With the dividers below it reproduces all three
#: measured motor tables word for word.
MOTOR_CURVE: tuple[int, int, int] = (30, 3000, 180)
#: Peak of the fast (loader move) ramps: 80 % of ``3000 << 1``.
FAST_PEAK = (MOTOR_CURVE[1] << MOTOR_STEP_SHIFT) * 80 // 100
#: Scan motor: a step is 1/7200 inch and one line at ``Ydpi`` is ``7200 /
#: Ydpi`` steps, so the step period is ``exposure * Ydpi / 7200``. (The 135i
#: divides by 3600: toggle mode exposes twice per output line.)
SCAN_MOTOR_DPI = 7200

#: Boot timing (``0x06 = 0x18``, 48 MHz), no step-time shift.
_DIVIDER_BOOT = motor_table_divider(0x18, 48)
#: Scan timing (``0x06 = 0xF8``, 40 MHz).
_DIVIDER_SCAN = motor_table_divider(0xF8, SCAN_CLOCK_MHZ)

#: Loader-move ramp under the boot timing, head ``60606``, tail ``833``
#: (measured: the load feed and reverse seek, AHB ``0x1000C000`` and
#: ``0x10010000``).
SLOPE_TABLE_BOOT_TIMING: tuple[int, ...] = curve_periods(
    MOTOR_CURVE[0], FAST_PEAK, MOTOR_CURVE[2], _DIVIDER_BOOT
)
#: The same ramp under the scan timing, head ``37878``, tail ``520`` (measured:
#: uploaded before the image pass, whose park uses it).
SLOPE_TABLE_SCAN_TIMING: tuple[int, ...] = curve_periods(
    MOTOR_CURVE[0], FAST_PEAK, MOTOR_CURVE[2], _DIVIDER_SCAN
)


@cache
def _scan_ramp(shift: int) -> tuple[int, ...]:
    """Scan acceleration ramp (head ``30487``) for a ``0x1C[2:0]`` step-time shift."""
    return curve_periods(
        MOTOR_CURVE[0],
        MOTOR_CURVE[1] << MOTOR_STEP_SHIFT,
        MOTOR_CURVE[2],
        motor_table_divider(0xF8, SCAN_CLOCK_MHZ, step_time_shift=shift),
    )


def scan_motor_step_shift(period: int) -> int:
    """Smallest ``0x1C[2:0]`` step-time shift whose table words fit 16 bits.

    0 for the measured pass (7000). Raises ``ValueError`` above
    :data:`~pyopticfilm.device.tables_135i.SCAN_MOTOR_MAX_STEP_SHIFT`.
    """
    body = int(period)
    if body < 0:
        raise ValueError(f"scan motor period {body} is negative")
    for shift in range(SCAN_MOTOR_MAX_STEP_SHIFT + 1):
        if body >> shift <= 0xFFFF:
            return shift
    raise ValueError(
        f"scan motor period {body} does not fit the AHB table's 16-bit words "
        f"even with step-time shift {SCAN_MOTOR_MAX_STEP_SHIFT}"
    )


def scan_motor_period(exposure: int, y_dpi: int, *, reg_1d_lines: int = 0) -> int:
    """Scan motor step period ``exposure * (0x1D[4:0] + 1) * Ydpi / 7200`` (measured: 7000 at 3600 dpi)."""
    return int(exposure) * (int(reg_1d_lines) + 1) * int(y_dpi) // SCAN_MOTOR_DPI


def scan_motor_table(period: int) -> tuple[int, ...]:
    """AHB ``0x10000000``/``0x10004000``/``0x10008000`` table for a scan move.

    Every entry is ``max(ramp[i], period)``: measured ``30487, 9057, 7000,
    7000, ...`` at 3600 dpi.
    """
    body = int(period)
    shift = scan_motor_step_shift(body)
    return tuple(max(v, body >> shift) for v in _scan_ramp(shift))


def scan_step_count(period: int) -> int:
    """``0xA5``/``0xAB`` for a scan pass: table entries above the period, plus 1.

    Measured 3 at 3600 dpi (period 7000). The same rule gives the 135i's
    values.
    """
    body = int(period)
    word = body >> scan_motor_step_shift(body)
    return sum(1 for v in scan_motor_table(body) if v > word) + 1


# --------------------------------------------------------------------------
# Loader geometry
# --------------------------------------------------------------------------

#: Whole-strip slot: the vendor's 3600 dpi pass starts at the loader home with
#: no positioning feed and covers 36000 lines, 72000 steps (10 in).
STRIP_FEED_STEPS = 0
STRIP_HEIGHT_STEPS = 72000
#: Lines read past the slot at 3600 dpi: ``LINCNT`` 36219 = 36000 + 219
#: (measured; 25 of them cover the colour line distance, as on the 135i).
#: Scaled with the resolution below 3600 dpi (filled: no capture).
LINE_MARGIN_AT_3600 = 219
#: Longest holder travel measured: the whole-strip pass ends 36219 lines
#: (72438 steps) from the loader home. A feed plus the image pass must end
#: inside it.
LOADER_TRAVEL_STEPS = 36219 * 2
#: Frame positions: no frame scan of a 135 was captured, so these are the
#: 135i's (same holder and loader; filled).
FRAME_FEED_STEPS = FIRST_FRAME_FEED_STEPS
FRAME_PITCH = FRAME_PITCH_STEPS


def image_line_margin(y_dpi: int) -> int:
    """Sensor lines read past the requested height: 219 at 3600 dpi (measured).

    Below 3600 dpi :data:`LINE_MARGIN_AT_3600` is scaled by ``Y / 3600`` and
    rounded down, so a whole strip still ends inside the measured travel. It
    is never less than the colour line distance needs (``ceil(2 * LineSpace *
    Y / 7200) + 1``, as on the 135i).
    """
    y = int(y_dpi)
    colour = math.ceil(2 * LINE_SPACE * y / 7200) + 1
    return max(colour, LINE_MARGIN_AT_3600 * y // 3600)
