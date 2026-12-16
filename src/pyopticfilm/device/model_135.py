# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 135 model definition (GL128) — experimental.

The 135 (``07b3:1422``, ``bcdDevice=0x0702``) is the motorised film loader of
the 135i without the infrared channel. It uses the GL128 ASIC like the 8200i
SE, 8100 V2, 8300i SE and 135i, and subclasses :class:`Gl128Common`, **not**
any leaf, so sibling capture constants cannot leak through inheritance.
Values shared with the 135i (the ``Speed2`` sensor timing set, the loader
moves, the acceleration curve shape) are imported from its tables by name.

Evidence is one USB capture of a 135 under the vendor's scan software
(:mod:`pyopticfilm.device.tables_135`): start-up, a holder load, the
calibration strips, a 3600 dpi whole-strip pass and the eject. Summary:

**Boot**
    The 135i register table with ``0x35``, ``0x3B`` and ``0x3C`` changed, boot
    clock ``0x8C = 0x0D``, the ``0x0B`` DRAM strobe (``0x64`` / ``0x6C``), two
    GPIO writes and one GPIO read, then the frontend defaults.

**Timing**
    One timing set (the 135i's ``Speed2``, hardware X 3600 / D) at every
    resolution; 7200 dpi is not offered. Scan clock ``0x8C = 0x0C`` (40 MHz),
    scan ``0x0B = 0x4C``. ``LPERIOD`` follows the 135i window rule with base
    **10871**. *Measured*: 13463 for the 5184-pixel line at 3600 dpi, 11127
    for the 512-pixel AFE probe.

**Colour only**
    No toggle mode: the IR LED, the toggle bit ``0x19`` bit 3, ``0x0C`` and
    the shutter bit stay clear, ``0x90``-``0x92`` are 0, and ``LINCNT`` counts
    one sensor line per output line. One shading table at ``0x10014000``.

**Exposure and motor**
    ``REG_EXPOSURE`` 14000. The scan step period is ``exposure * Ydpi / 7200``
    (7000 at 3600 dpi) and the acceleration curve peaks at 3000 steps/s.
    Loader moves use one ramp at 4800 steps/s, computed for whichever timing
    (boot or scan) is in force when the move starts.

**Loader**
    The 135i's sensors and moves: load = 1 inch forward, then a reverse seek
    to the loader sensor; eject = 3600 steps. The vendor's whole-strip pass
    starts at the loader home and reads 36219 lines (10 in plus margin).

**Filled, not measured**
    Everything below 3600 dpi (by the 3600 dpi rules; the image ``0x2B`` and
    the shading-strip clocks are the 135i's), the frame positions (the
    135i's), multi-exposure, and the calibration targets (the 135i's
    visible-line targets).

**scan_ready**
    ``False``: nothing has been run on a 135. Opening, status and the holder
    sensors work without moving anything; loading, calibrating and scanning
    need the motor armed (Scan Lab's HW-gate override, or
    :meth:`~pyopticfilm.scanner.Scanner.arm_bringup_motor`).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import ClassVar

from pyopticfilm.device.gl128_common import BootStep, Gl128Common
from pyopticfilm.device.tables_135 import (
    BOOT_VENDOR_STEPS_135,
    COLOUR_REGS_135,
    FRAME_FEED_STEPS,
    FRAME_PITCH,
    INIT_REGS_135,
    LOADER_TRAVEL_STEPS,
    LPERIOD_BASE,
    MEMORY_LAYOUT_REGS_135,
    SCAN_CLOCK_0X8C,
    SCAN_REG_0B,
    SLOPE_TABLE_BOOT_TIMING,
    SLOPE_TABLE_SCAN_TIMING,
    STRIP_FEED_STEPS,
    STRIP_HEIGHT_STEPS,
    image_line_margin,
    scan_motor_period,
    scan_motor_step_shift,
    scan_motor_table,
    scan_step_count,
)
from pyopticfilm.device.tables_135i import (
    FULL_WIDTH_7200,
    SCAN_MOTOR_MAX_STEP_SHIFT,
    SPEED2_MASKED,
    SPEED2_REGS,
    WINDOW_ORIGIN,
)

MM_PER_INCH = 25.4

#: Sensor speed of the one timing set (``Speed2``): hardware X is 3600 / D.
_SENSOR_SPEED = 2
#: Full sensor width in the timing set's units (measured END - STR = 5184).
_FULL_WIDTH_UNITS = FULL_WIDTH_7200 // _SENSOR_SPEED

#: The vendor offers up to 3600 dpi on this model. 150 and 300 scan at ASIC
#: 600 like the other GL128 models.
RESOLUTIONS_135: tuple[int, ...] = (3600, 1800, 1200, 900, 720, 600, 300, 150)

# DPISET (0x2C) by PPI: X / 3 under Speed2.
_REGISTER_DPISET_135: dict[int, int] = {
    150: 200,  # filled (asic 600)
    300: 200,  # filled (asic 600)
    600: 200,  # filled (Speed2 rule)
    720: 240,  # filled (Speed2 rule)
    900: 300,  # filled (Speed2 rule)
    1200: 400,  # filled (Speed2 rule)
    1800: 600,  # filled (Speed2 rule)
    3600: 1200,  # measured
}
assert set(_REGISTER_DPISET_135) == set(RESOLUTIONS_135)


def _lperiod_135(asic_dpi: int, pixels: int | None = None) -> int:
    """``LPERIOD``: 10871 + pixels / 2 at 3600 dpi (measured), pixels / 4 below (filled)."""
    if pixels is None:
        pixels = FULL_WIDTH_7200 * int(asic_dpi) // 7200
    return int(LPERIOD_BASE + int(pixels) / (2 if int(asic_dpi) >= 3600 else 4))


# Full-width LPERIOD: measured 13463 at 3600.
_LPERIOD_BY_DPI_135: dict[int, int] = {dpi: _lperiod_135(max(dpi, 600)) for dpi in RESOLUTIONS_135}

# Image-pass dummy 0x2B by asic dpi.
_DUMMY_BY_DPI_135: dict[int, int] = {
    150: 0x0A,  # filled (the 135i's value)
    300: 0x0A,  # filled (the 135i's value)
    600: 0x0A,  # filled (the 135i's value)
    720: 0x0A,  # filled (the 135i's value)
    900: 0x0D,  # filled (the 135i's value)
    1200: 0x0D,  # filled (the 135i's value)
    1800: 0x10,  # filled (the 135i's value)
    3600: 0x10,  # measured
}

# Image-pass 0xA5/0xAB by asic dpi at exposure 14000: scan_step_count of that
# pass's motor table. Measured 3 at 3600; the rule also gives the step counts
# the vendor lists for 600 (41), 900 (21), 1200 (13) and 1800 (7).
_PIXEL_CLOCK_BY_DPI_135: dict[int, int] = {
    dpi: scan_step_count(scan_motor_period(14000, max(dpi, 600))) for dpi in RESOLUTIONS_135
}
#: The same rule at the filled-in 42000 long pass.
_PIXEL_CLOCK_LONG_BY_DPI_135: dict[int, int] = {
    dpi: scan_step_count(scan_motor_period(42000, max(dpi, 600))) for dpi in RESOLUTIONS_135
}

# Frame image LINCNT: one sensor line per output line, a frame pitch tall,
# plus the line margin. Filled: no frame scan was captured.
_LADDER_LINCNT_BY_DPI_135: dict[int, int] = {
    dpi: FRAME_PITCH * max(dpi, 600) // 7200 + image_line_margin(max(dpi, 600))
    for dpi in RESOLUTIONS_135
}

# Shading strips (dummy, clk_a, clk_b) by asic dpi: dark (DVDSET off) and white.
_SHADING_DARK_135: dict[int, tuple[int, int, int]] = {
    600: (0x06, 0x01, 0x30),  # filled (the 135i's values)
    1200: (0x02, 0x01, 0x30),  # filled (the 135i's values)
    3600: (0x04, 0x01, 0x30),  # measured
}
_SHADING_WHITE_135: dict[int, tuple[int, int, int]] = {
    600: (0x07, 0x0B, 0x0B),  # filled (the 135i's values)
    1200: (0x0D, 0x0B, 0x0B),  # filled (the 135i's values)
    3600: (0x13, 0x05, 0x05),  # measured
}

# Per-scan constants outside the timing set (measured, strips and image pass):
# 0x04/0x05 scan selects, 0x0B at scan, 0x1C/0x1D, window origin 0x80-0x81.
_SCAN_BASE_135: dict[int, int] = {
    0x04: 0x42, 0x05: 0x40, 0x0B: SCAN_REG_0B, 0x1C: 0x00, 0x1D: 0x00,
    0x80: (WINDOW_ORIGIN >> 8) & 0xFF, 0x81: WINDOW_ORIGIN & 0xFF,
    0x114: 0x80, 0x115: 0x80,
}
#: Masked GPIO bits of the timing set, plus the lamp bit. No IR LED, toggle
#: or shutter bit.
_SCAN_MASKED_135: dict[int, tuple[int, int]] = {0x03: (0x10, 0x10), **SPEED2_MASKED}


def _scan_regs() -> dict[int, int]:
    """Full-value scan overlay: base, colour mode and the ``Speed2`` timing set."""
    regs = dict(_SCAN_BASE_135)
    regs.update(COLOUR_REGS_135)
    regs.update(SPEED2_REGS)
    return regs


@dataclass(frozen=True)
class Model135(Gl128Common):
    """OpticFilm 135 — GL128 film loader, colour only; experimental, not hardware-tested."""

    #: Motorised film loader: selects
    #: :class:`~pyopticfilm.asic.gl128_loader.Gl128Loader`, the loader session
    #: and the frame-slot geometry.
    film_loader: ClassVar[bool] = True
    #: No infrared channel: the loader driver runs without toggle mode (one
    #: sensor line per output line, one shading table).
    toggle_infrared: ClassVar[bool] = False
    #: Loader moves pick their ramp by the timing in force (``0x06``): the
    #: boot and scan timings differ by 1.6x in step time on this model.
    loader_ramps_follow_timing: ClassVar[bool] = True

    name: str = "plustek-opticfilm-135"
    model: str = "OpticFilm 135"
    usb_product_id: int = 0x1422
    supports_infrared: bool = False
    scan_ready: bool = False
    #: Blue leads green and red trails, as on the 135i (same sensor and feed
    #: direction; seen in the captured image data at 3600 dpi).
    ld_shift_r: int = 48
    ld_shift_b: int = 0

    #: Positioning feed to the first 35 mm frame (filled: the 135i's).
    feed_to_scan_steps: int = FRAME_FEED_STEPS
    #: Image ``LINCNT`` at the one captured pass: the whole strip from the
    #: loader home.
    max_image_lincnt_by_feed2: Mapping[int, int] = field(default_factory=lambda: {0: 36219})
    ladder_feed2_steps: int = FRAME_FEED_STEPS
    ladder_lincnt_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_LADDER_LINCNT_BY_DPI_135)
    )

    #: 14000 in every measured strip and the image pass.
    exposure_lperiod: int = 14000
    exposure_short: int = 14000
    #: Filled: no multi-exposure capture. 3x the short, as on the 135i.
    me_fixed_long_exposure: int = 42000
    #: Holder pixels are left out of the adaptive long-pass metering, as on
    #: the 135i (same holder and frame slot).
    me_meter_floor_dn: ClassVar[float] = 64.0
    pixel_clock_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_PIXEL_CLOCK_BY_DPI_135)
    )
    pixel_clock_long_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_PIXEL_CLOCK_LONG_BY_DPI_135)
    )
    dummy_by_dpi: Mapping[int, int] = field(default_factory=lambda: dict(_DUMMY_BY_DPI_135))
    #: Scan overlay (one timing set at every resolution); masked GPIO bits
    #: are in :meth:`scan_masked_regs_for`.
    sensor_custom_regs: Mapping[int, int] = field(default_factory=_scan_regs)
    #: ``0x8C[0x10]`` = ``0x8C[0x13]`` = ``0x0D`` at boot (48 MHz); a scan
    #: writes ``0x0D`` then ``0x0C`` (40 MHz).
    asic_clock_boot_0x8c: int = 0x0D
    asic_clock_scan_0x8c: int = SCAN_CLOCK_0X8C
    #: ``0x0B = 0x64``, ``0x13 = 0x0F``, ``0x0B = 0x6C`` at boot.
    asic_boot_0x0b: int = 0x6C
    native_image_exposure_factor: int = 1
    image_read_chunk_bytes: int = 0xF000
    #: Bulk bytes = ``LINCNT`` x one 3-channel sensor line.
    usb_image_lincnt_half_lines: bool = False
    image_lincnt_per_line: int = 1
    #: ``0x1D`` stays 0 on the dark and white strips (measured at 3600 dpi).
    shading_linesel_by_dpi: Mapping[int, int] = field(default_factory=dict)
    resolutions_dpi: tuple[int, ...] = RESOLUTIONS_135
    register_dpiset_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_REGISTER_DPISET_135)
    )
    lperiod_by_dpi: Mapping[int, int] = field(default_factory=lambda: dict(_LPERIOD_BY_DPI_135))
    #: One motor step is 1/7200 inch (the load inch is 7200 steps).
    feed_steps_per_inch: int = 7200
    init_regs: Mapping[int, int] = field(default_factory=lambda: dict(INIT_REGS_135))
    memory_layout_regs: Mapping[int, int] = field(
        default_factory=lambda: dict(MEMORY_LAYOUT_REGS_135)
    )

    # --- boot ------------------------------------------------------------

    def boot_blobs(self) -> tuple[tuple[int, bytes], ...]:
        """None: the session starts with the register table."""
        return ()

    def boot_writes_layout_and_gpo(self) -> bool:
        """No: the layout is written before each acquire, the GPO block never."""
        return False

    def boot_vendor_steps(self) -> tuple[BootStep, ...]:
        """GPIO requests (:data:`~pyopticfilm.device.tables_135.BOOT_VENDOR_STEPS_135`)."""
        return BOOT_VENDOR_STEPS_135

    def boot_uploads_tables(self) -> bool:
        """No: the first motor tables go up with the first loader move."""
        return False

    def firmware_register_overrides(self, firmware: str | None) -> dict[int, int]:
        """None: one register set."""
        del firmware
        return {}

    # --- timing ----------------------------------------------------------

    def sensor_speed_for(self, resolution: int) -> int:
        """``SENSORSPEED`` 2 at every resolution."""
        del resolution
        return _SENSOR_SPEED

    def scan_regs_for(self, resolution: int, *, infrared: bool = False) -> dict[int, int]:
        """Full-value scan overlay; the same at every resolution."""
        del resolution
        if infrared:
            raise ValueError(f"{self.model} has no infrared channel")
        return _scan_regs()

    def scan_masked_regs_for(
        self, resolution: int, *, infrared: bool = False
    ) -> dict[int, tuple[int, int]]:
        """Masked bits ``address -> (mask, value)`` written by read-modify-write."""
        del resolution
        if infrared:
            raise ValueError(f"{self.model} has no infrared channel")
        return dict(_SCAN_MASKED_135)

    def full_width_units(self, resolution: int) -> int:
        """Full sensor width in the timing set's units (5184)."""
        del resolution
        return _FULL_WIDTH_UNITS

    def sensor_units_per_pixel(self, resolution: int) -> int:
        """Sensor units per ASIC pixel: ``3600 / asic_dpi`` (1 at 3600 dpi)."""
        return max(1, (7200 // _SENSOR_SPEED) // self.asic_dpi_for(resolution))

    def line_period_for(self, resolution: int, *, span: int | None = None) -> int:
        """``LPERIOD`` with base 10871 (:data:`~pyopticfilm.device.tables_135.LPERIOD_BASE`).

        ``span`` is ``END - STR`` in sensor units, as programmed; the default
        is the full width.
        """
        if span is None:
            span = self.full_width_units(resolution)
        pixels = int(span) // self.sensor_units_per_pixel(resolution)
        return _lperiod_135(self.asic_dpi_for(resolution), pixels)

    def image_window(self, resolution: int) -> tuple[int, int]:
        """Full-width ``(STRPIXEL, ENDPIXEL)`` in sensor units (measured 35 / 5219)."""
        return WINDOW_ORIGIN, WINDOW_ORIGIN + self.full_width_units(resolution)

    def image_line_margin(self, resolution: int) -> int:
        """Sensor lines past the requested height (:func:`~pyopticfilm.device.tables_135.image_line_margin`)."""
        return image_line_margin(self.asic_dpi_for(resolution))

    def image_exposure_for(self, resolution: int) -> int:
        """``REG_EXPOSURE`` of an image pass: 14000 at every resolution."""
        del resolution
        return int(self.exposure_lperiod)

    def exposure_regs_for(self, resolution: int, *, exposure: int | None = None) -> dict[int, int]:
        """``0x7D``-``0x7F`` for an image pass, with ``0x8A``-``0x92`` at 0 (measured)."""
        value = self.image_exposure_for(resolution) if exposure is None else int(exposure)
        out = {0x7D: (value >> 16) & 0xFF, 0x7E: (value >> 8) & 0xFF, 0x7F: value & 0xFF}
        out.update({a: 0x00 for a in range(0x8A, 0x93)})
        return out

    def me_short_exposure_for(self, resolution: int) -> int:
        """Short / Multi-Pass slot exposure: the single pass's."""
        return self.image_exposure_for(resolution)

    def me_long_exposure_cap(self, resolution: int) -> int:
        """Largest long exposure whose scan motor word fits the table.

        The word is ``exposure * Ydpi / 7200`` and may reach ``64000 << shift``
        with the step-time shift (filled: no long pass was captured).
        """
        return (64000 << SCAN_MOTOR_MAX_STEP_SHIFT) * 7200 // self.asic_dpi_for(resolution)

    def scan_step_count(self, period: int) -> int:
        """``0xA5``/``0xAB`` for a scan motor ``period``."""
        return scan_step_count(period)

    def scan_motor_step_shift(self, period: int) -> int:
        """``0x1C[2:0]`` for a scan motor ``period`` (0 unless it exceeds 16 bits)."""
        return scan_motor_step_shift(period)

    def image_linesel_for(self, resolution: int, *, exposure: int, manual: bool = False) -> int:
        """``0x1D`` LINESEL of an image pass: 0 (measured at 3600 dpi)."""
        del resolution, exposure, manual
        return 0

    def channel_exposure_for(self, resolution: int, *, exposure: int | None = None) -> int:
        """Scan motor period ``exposure * Ydpi / 7200``."""
        base = int(exposure if exposure is not None else self.image_exposure_for(resolution))
        return scan_motor_period(base, self.asic_dpi_for(resolution))

    def scan_motor_table(self, period: int) -> tuple[int, ...]:
        """Acceleration ramp clamped at ``period``."""
        return scan_motor_table(period)

    def slope_table_fast(self) -> tuple[int, ...]:
        """Loader-move ramp under the scan timing (head 37878)."""
        return SLOPE_TABLE_SCAN_TIMING

    def slope_table_slow(self) -> tuple[int, ...]:
        """Loader-move ramp under the boot timing (head 60606)."""
        return SLOPE_TABLE_BOOT_TIMING

    def shading_strip_clocks(
        self, resolution: int, *, dvdset: bool, span: int | None = None
    ) -> tuple[int, int, int]:
        """``(dummy, clk_a, clk_b)`` for a shading strip; nearest listed asic dpi."""
        del span
        table = _SHADING_WHITE_135 if dvdset else _SHADING_DARK_135
        key = self.asic_dpi_for(resolution)
        if key not in table:
            key = min(table, key=lambda k: abs(int(k) - int(key)))
        return table[key]

    def stagger_y_for(self, resolution: int) -> tuple[float, ...]:
        """None: the timing set bins column pairs, so no output column mixes parities."""
        del resolution
        return ()

    def shading_strip_linesel(self, resolution: int) -> int:
        """``0x1D`` LINESEL for a dark or white strip: 0."""
        return int(self.shading_linesel_by_dpi.get(self.asic_dpi_for(resolution), 0))

    def afe_strip_line_period(self, resolution: int, pixels: int) -> int:
        """``LPERIOD`` of an AFE strip of ``pixels``: ``10871 + px/2`` at 3600 dpi, ``px/4`` below.

        Measured 11127 / 13463 (probe / wide) at 3600 dpi.
        """
        divisor = 2 if self.asic_dpi_for(resolution) >= 3600 else 4
        return LPERIOD_BASE + int(pixels) // divisor

    def afe_timing_key(self, resolution: int) -> tuple[object, ...]:
        """What an AFE search result depends on: the strip line periods and the exposure."""
        return (
            "Speed2",
            self.afe_strip_line_period(resolution, 512),
            self.afe_strip_line_period(resolution, self.full_width_units(resolution)),
            self.image_exposure_for(resolution),
        )

    def scaled_ld_shift(self, ld: int, asic_dpi: int) -> int:
        """Round line-distance shifts, as on the 135i."""
        return round(int(ld) * int(asic_dpi) / int(self.motor_base_ydpi))

    # --- loader ----------------------------------------------------------

    def frame_feed_steps(self, frame: int) -> int:
        """Positioning feed from the loader home to 35 mm frame ``frame`` (0-based; filled)."""
        return FRAME_FEED_STEPS + int(frame) * FRAME_PITCH

    def frame_slot_steps(self, *, strip: bool = False) -> int:
        """Height of a slot in feed steps: one frame pitch, or the whole strip (72000)."""
        return STRIP_HEIGHT_STEPS if strip else FRAME_PITCH

    def frame_slot_mm(self, *, strip: bool = False) -> tuple[float, float]:
        """``(width, height)`` of a slot: the full sensor width by one frame pitch.

        ``strip=True`` is the whole strip (10 in). A scan ``area`` is
        normalised over the slot; the default covers all of it.
        """
        return (
            FULL_WIDTH_7200 * MM_PER_INCH / 7200,
            self.frame_slot_steps(strip=strip) * MM_PER_INCH / self.feed_steps_per_inch,
        )

    def strip_feed_steps(self) -> int:
        """Positioning feed to the top of the whole-strip slot: 0, the pass starts at the loader home."""
        return STRIP_FEED_STEPS

    def loader_travel_steps(self) -> int:
        """Loader travel from home (:data:`~pyopticfilm.device.tables_135.LOADER_TRAVEL_STEPS`)."""
        return LOADER_TRAVEL_STEPS


MODEL_135 = Model135()
