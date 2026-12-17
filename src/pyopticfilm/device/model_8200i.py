# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 8200i model identity and genesys tables.

Tables ported from SANE genesys ``tables_*.cpp`` / ``gl846.cpp`` (GPL). See NOTICE.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace

from pyopticfilm.device.protocol import DEFAULT_GL845_MOTOR, MotorProfile
from pyopticfilm.device.tables_8200i import (
    FAST_SLOPE_TABLE_8200I,
    FEED_REGS_8200I,
    FEED_START_TABLE_8200I,
    LINE_SELECT_8200I,
    MEMORY_LAYOUT_REGS_8200I,
    MOTOR_REG_OVERRIDES_8200I,
)

# --- genesys tables (8200i / GL845) ---

_REGISTER_DPISET_8200I: dict[int, int] = {900: 150, 1800: 300, 3600: 600, 7200: 1200}
_OUTPUT_PIXEL_OFFSET_8200I: dict[int, int] = {900: 15, 1800: 30, 3600: 60, 7200: 120}

_INIT_REGS_8200I: dict[int, int] = {
    0x01: 0x22,
    0x02: 0x38,
    0x03: 0xBF,
    0x04: 0x22,
    0x05: 0x48,
    0x06: 0xF0,
    0x08: 0x00,
    0x09: 0x00,
    0x0A: 0x00,
    0x0B: 0x4A,
    0x0C: 0x00,
    0x0D: 0x00,
    0x10: 0x00,
    0x11: 0x00,
    0x12: 0x00,
    0x13: 0x00,
    0x14: 0x00,
    0x15: 0x00,
    0x16: 0xBB,
    0x17: 0x13,
    0x18: 0x10,
    0x19: 0x2A,
    0x1A: 0x34,
    0x1B: 0x00,
    0x1C: 0x20,
    0x1D: 0x06,
    0x1E: 0xF0,
    0x1F: 0x01,
    0x20: 0x55,
    0x21: 0x10,
    0x22: 0x60,
    0x23: 0x60,
    0x24: 0x60,
    0x25: 0x00,
    0x26: 0x00,
    0x27: 0x00,
    0x2C: 0x00,
    0x2D: 0x00,
    0x2E: 0x80,
    0x2F: 0x80,
    0x30: 0x00,
    0x31: 0x00,
    0x32: 0x00,
    0x33: 0x00,
    0x34: 0x14,
    0x35: 0x00,
    0x36: 0x40,
    0x37: 0x00,
    0x38: 0x2A,
    0x39: 0xF8,
    0x3D: 0x00,
    0x3E: 0x00,
    0x3F: 0x01,
    0x52: 0x02,
    0x53: 0x04,
    0x54: 0x06,
    0x55: 0x08,
    0x56: 0x0A,
    0x57: 0x00,
    0x58: 0x59,
    0x59: 0x31,
    0x5A: 0x40,
    0x5E: 0x01,
    0x5F: 0x01,
    0x60: 0x00,
    0x61: 0x00,
    0x62: 0x00,
    0x63: 0x00,
    0x64: 0x00,
    0x65: 0x00,
    0x67: 0x7F,
    0x68: 0x7F,
    0x69: 0x01,
    0x6A: 0x01,
    0x70: 0x01,
    0x71: 0x00,
    0x72: 0x02,
    0x73: 0x01,
    0x74: 0x00,
    0x75: 0x00,
    0x76: 0x00,
    0x77: 0x00,
    0x78: 0x00,
    0x79: 0x3F,
    0x7A: 0x00,
    0x7B: 0x09,
    0x7C: 0x99,
    0x7D: 0x20,
    0x7F: 0x00,
    0x80: 0x4F,
    0x87: 0x02,
    0x94: 0x00,
    0x9D: 0x00,
    0x9E: 0x00,
    0xA2: 0x0F,
    0xAB: 0x01,
    0xF8: 0x05,
}

_SENSOR_CUSTOM_8200I: dict[int, int] = {
    0x08: 0x00,
    0x09: 0x00,
    0x0A: 0x00,
    0x16: 0x27,
    0x17: 0x0C,
    0x18: 0x10,
    0x19: 0x2A,
    0x1A: 0x00,
    0x1B: 0x00,
    0x1C: 0x20,
    0x1D: 0x84,
    0x52: 0x09,
    0x53: 0x0D,
    0x54: 0x0F,
    0x55: 0x01,
    0x56: 0x04,
    0x57: 0x07,
    0x58: 0x31,
    0x59: 0x79,
    0x5A: 0xC0,
    0x70: 0x0A,
    0x71: 0x0B,
    0x72: 0x0C,
    0x73: 0x0D,
    0x74: 0x00,
    0x75: 0x00,
    0x76: 0x00,
    0x77: 0x00,
    0x78: 0x00,
    0x79: 0x00,
    0x7A: 0x00,
    0x7B: 0x00,
    0x7C: 0x00,
    0x7D: 0x00,
    0x87: 0x00,
}

_FRONTEND_8200I: dict[int, int] = {
    0x00: 0xF8,
    0x01: 0x80,
    0x02: 0x28,
    0x03: 0x20,
    0x04: 0x28,
    0x05: 0x2F,
    0x06: 0x2D,
    0x07: 0x23,
}

_GPO_8200I: dict[int, int] = {
    0x6B: 0x30,
    0x6C: 0x4C,
    0x6D: 0x80,
    0x6E: 0x4C,
    0x6F: 0x80,
    0xA6: 0x00,
    0xA7: 0x07,
    0xA8: 0x20,
    0xA9: 0x01,
}

_MEMORY_LAYOUT_8200I: dict[int, int] = {
    0x81: 0x6D,
    0x82: 0x00,
    0x83: 0x00,
    0x84: 0x00,
    0x85: 0x00,
    0x86: 0x00,
    0xD0: 0x0A,
    0xD1: 0x0A,
    0xD2: 0x0A,
    0xE0: 0x00,
    0xE1: 0x68,
    0xE2: 0x03,
    0xE3: 0x00,
    0xE4: 0x03,
    0xE5: 0x01,
    0xE6: 0x05,
    0xE7: 0x99,
    0xE8: 0x05,
    0xE9: 0x9A,
    0xEA: 0x08,
    0xEB: 0x32,
    0xEC: 0x08,
    0xED: 0x33,
    0xEE: 0x0A,
    0xEF: 0xCB,
    0xF0: 0x0A,
    0xF1: 0xCC,
    0xF2: 0x0D,
    0xF3: 0x64,
    0xF4: 0x0D,
    0xF5: 0x65,
    0xF6: 0x0F,
    0xF7: 0xFD,
}


@dataclass(frozen=True)
class Model8200i:
    name: str = "plustek-opticfilm-8200i"
    vendor: str = "PLUSTEK"
    model: str = "OpticFilm 8200i"
    asic: str = "GL845"
    usb_vendor_id: int = 0x07B3
    usb_product_id: int = 0x130D

    #: Locked out until live-validated in a future release (SANE tables only).
    scan_ready: bool = False

    resolutions_dpi: tuple[int, ...] = (7200, 3600, 1800, 900)
    bpp_gray: tuple[int, ...] = (16,)
    bpp_color: tuple[int, ...] = (16,)
    supports_infrared: bool = True

    x_size_mm: float = 36.0
    y_size_mm: float = 44.0
    x_offset_ta_mm: float = 0.5
    y_offset_ta_mm: float = 28.5
    x_size_ta_mm: float = 36.33
    y_size_ta_mm: float = 25.0

    # Shading calib strip (tables_model.cpp)
    x_size_calib_mm: float = 36.83
    y_size_calib_ta_mm: float = 2.0
    y_offset_calib_white_ta_mm: float = 0.0
    y_offset_sensor_to_ta_mm: float = 0.0

    ld_shift_r: int = 0
    ld_shift_g: int = 12
    ld_shift_b: int = 24

    # Per-DPI Y stagger (tables_sensor.cpp); only 7200 uses StaggerConfig{4,0}
    stagger_y_by_dpi: Mapping[int, tuple[int, ...]] = field(
        default_factory=lambda: {900: (), 1800: (), 3600: (), 7200: (4, 0)}
    )
    #: The stagger pattern follows the sensor column, not the buffer column.
    #: Off: buffer column 0 takes the first entry wherever the window starts.
    stagger_follows_sensor_column: bool = False
    register_dpiset_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_REGISTER_DPISET_8200I)
    )
    output_pixel_offset_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_OUTPUT_PIXEL_OFFSET_8200I)
    )

    register_dpihw: int = 1200
    exposure_lperiod: int = 14000
    #: SANE tables_sensor: constant 14000 for colour and IR.
    lperiod_by_dpi: Mapping[tuple[str, int] | int, int] = field(
        default_factory=lambda: {
            ("transparency", 900): 14000,
            ("transparency", 1800): 14000,
            ("transparency", 3600): 14000,
            ("transparency", 7200): 14000,
            ("infrared", 900): 14000,
            ("infrared", 1800): 14000,
            ("infrared", 3600): 14000,
            ("infrared", 7200): 14000,
        }
    )
    #: Line select (``0x1E`` low nibble) per resolution for captures that move
    #: the carriage; a missing resolution is 0. One line is output every
    #: ``n + 1`` exposure periods and the scan motor table is that much slower.
    line_select_by_dpi: Mapping[int, int] = field(default_factory=dict)
    #: Drop the line select to 0 once LPERIOD alone reaches the table's line
    #: period (``exposure_lperiod * (n + 1)``); below that the table value is
    #: used, with no values in between. Off: the table value is used at every
    #: exposure.
    line_select_tracks_exposure: bool = False
    #: Clear and set ENBDRAM (``0x0B`` bit 3) after the boot table, as SilverFast does.
    boot_dram_toggle: bool = False
    #: LED settle after the lamp turns on before an image capture (s).
    lamp_settle_s: float = 0.5
    #: Absolute white-strip Y from home (mm); ``None`` keeps the SANE TA offset.
    calib_white_home_y_mm: float | None = None
    #: Per-channel PGA search target for the white strip p99; ``None`` keeps table gains.
    afe_white_target: float | None = None
    #: Lines averaged for the dark reference (0 = same strip as white).
    calib_dark_lines: int = 0
    #: Image-pass feed left after a low-res pre-feed (0 disables pre-feed).
    prefeed_margin_steps: int = 0
    #: Measured extra travel of the pre-feed scan beyond its nominal distance.
    prefeed_offset_steps: int = 0
    #: Feed to the film with one FASTFED move on the fast table instead of a pre-feed scan.
    fast_feed: bool = False
    #: Measured extra travel of the fast feed beyond its nominal distance.
    fast_feed_offset_steps: int = 0
    #: Image passes set AGOHOME: the carriage returns home by itself when the scan ends.
    scan_auto_home: bool = False
    #: Home with a short forward AGOHOME capture (the ASIC returns the carriage)
    #: instead of the reverse home seek. If it fails the carriage stays put.
    forward_home: bool = False
    #: Captures taken without a motor start run with motor power off (``0x02 = 0``,
    #: FEEDL 1), as SilverFast does. With MTRPWR set the carriage travels at
    #: scan speed for the whole capture even though no feed was started.
    stationary_motor_off: bool = False
    #: Clear the lamp watchdog (``0x03`` bit 7) for image passes, as SilverFast does.
    image_pass_lamp_watchdog_off: bool = False
    #: Bits ORed into GPIO ``0x6C`` on every scan start and motor stop (SANE: ``0x41``).
    home_sensor_gpio_mask: int = 0x41
    #: Single-pass prescan target for the film peak (raw counts); ``None`` disables.
    auto_exposure_target: float | None = None

    # Multi-Exposure: the long pass raises LPERIOD (reg 0x38); the scan slope
    # table scales motor speed with it. Clamp max is the hardware-verified
    # ceiling — raise it only after a supervised long-exposure scan.
    supports_multi_exposure: bool = True
    exposure_long: int = 42000
    me_long_clamp_min: int = 28000
    me_long_clamp_max: int = 42000
    me_max_exposure_ratio: float = 3.0

    dummy_pixel: int = 20
    motor_base_ydpi: int = 3600
    optical_resolution: int = 7200
    motor_profile: MotorProfile = DEFAULT_GL845_MOTOR

    init_regs: Mapping[int, int] = field(default_factory=lambda: dict(_INIT_REGS_8200I))
    sensor_custom_regs: Mapping[int, int] = field(
        default_factory=lambda: dict(_SENSOR_CUSTOM_8200I)
    )
    frontend_regs: Mapping[int, int] = field(default_factory=lambda: dict(_FRONTEND_8200I))
    gpo_regs: Mapping[int, int] = field(default_factory=lambda: dict(_GPO_8200I))
    memory_layout_regs: Mapping[int, int] = field(
        default_factory=lambda: dict(_MEMORY_LAYOUT_8200I)
    )

    @property
    def max_area_mm(self) -> tuple[float, float]:
        return (self.x_size_ta_mm, self.y_size_ta_mm)

    @property
    def multi_exposure_resolutions_dpi(self) -> tuple[int, ...]:
        """Resolutions where ``scan(multi_exposure=True)`` is accepted."""
        return self.resolutions_dpi if self.supports_multi_exposure else ()

    def boot_register_map(self) -> dict[int, int]:
        """Init regs with sensor custom overlay and dpihw applied."""
        regs = dict(self.init_regs)
        regs.update(self.sensor_custom_regs)
        regs[0x05] = (regs.get(0x05, 0) & ~0xC0) | 0x40  # dpihw=1200
        return regs


#: SANE profile with SilverFast's fast/home table and motor registers.
MOTOR_8200I = replace(
    DEFAULT_GL845_MOTOR,
    fast_table=FAST_SLOPE_TABLE_8200I,
    reg_overrides=MOTOR_REG_OVERRIDES_8200I,
    feed_start_table=FEED_START_TABLE_8200I,
    feed_regs=FEED_REGS_8200I,
)

# Class defaults stay the SANE tables (the 7600i v2 is built from them in
# ``device/select.py``). These overrides follow the SilverFast captures.
MODEL_8200I = Model8200i(
    # Hardware sign-off: issue #181 (bcdDevice 0x0605) and docs/opticfilm-8200i.md.
    scan_ready=True,
    # SilverFast takes dark and white at home; the SANE TA offset is the holder edge.
    calib_white_home_y_mm=1.5,
    calib_dark_lines=1024,
    # SilverFast searches the PGA gains every pass (about 33/25/36 colour,
    # 53/56/55 infrared); the table codes are only the seed.
    afe_white_target=60000,
    # SilverFast fast-feeds to the film and scans with AGOHOME set. The image
    # pass feeds the last 400 steps on the scan slope.
    prefeed_margin_steps=400,
    fast_feed=True,
    scan_auto_home=True,
    # Homing is the reverse home seek: on hardware the forward AGOHOME capture
    # never moved the carriage, while the reverse seek reached home every time.
    stationary_motor_off=True,
    motor_profile=MOTOR_8200I,
    # SilverFast samples the sensor one clock earlier and twice as wide
    # (0x58 video sample, 0x59 black sample) at every resolution.
    sensor_custom_regs={**_SENSOR_CUSTOM_8200I, 0x58: 0x2A, 0x59: 0x72},
    image_pass_lamp_watchdog_off=True,
    # SilverFast leaves 0x6C at its boot value (0x4C); it never sets bit 0.
    home_sensor_gpio_mask=0x40,
    # SilverFast slows the carriage as resolution rises (line select 1 at 3600
    # dpi, 2 at 7200 dpi). Without it a 7200 dpi pass produces about 10.9 MB/s
    # against SilverFast's 3.6 MB/s; on the 8100 that filled the scanner's
    # buffer and the carriage stopped and restarted (issues #184, #186).
    line_select_by_dpi=LINE_SELECT_8200I,
    # SilverFast's image memory: 0x0B = 0x4C with its own buffer layout, and
    # ENBDRAM cleared and set after the boot table.
    init_regs={**_INIT_REGS_8200I, 0x0B: 0x4C},
    memory_layout_regs=MEMORY_LAYOUT_REGS_8200I,
    boot_dram_toggle=True,
    # A full frame starts on sensor column 261, which is odd. SilverFast's raw
    # 7200 dpi data has even sensor columns 4 rows behind odd ones, as on the
    # 8100, so the (4, 0) pattern has to follow the sensor column (issue #186).
    stagger_follows_sensor_column=True,
)
