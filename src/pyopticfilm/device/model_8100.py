# SPDX-License-Identifier: GPL-3.0-or-later
"""OpticFilm 8100 model definition (GL845).

The 8100 (``07b3:130c``, bcdDevice ``0x0605``) uses the GL845 ASIC. It is a
different product from the GL128 8100 V2 (``07b3:1824``, ``model_8100_v2.py``).
It has no infrared channel.

:class:`Model8100` is a leaf of its own. It does not subclass
:class:`~pyopticfilm.device.model_8200i.Model8200i` or share its tables, so a
change to the 8200i cannot reach the 8100. Every value below is declared here.

**Why the values equal the 8200i's**
    SilverFast drives the two scanners the same way. Compared at every motor
    start (11 per scan), the 8100 captures (issue #184) and the 8200i captures
    (``captures/8200i/06_ppi_ladder``, ``04_color_7200``) agree as follows:

    - 1800 and 3600 dpi: every register is equal except ``LINCNT`` of the
      image pass (7252 against 7228 at 1800 dpi), which follows the frame
      selected in SilverFast.
    - 7200 dpi: also the scan window (198..10566 against 222..10422 pixels)
      and the fields derived from it.
    - All motor slope tables are equal word for word.
    - The analogue front-end codes and the shading data differ, as they are
      calibrated per unit.

    *Capture evidence*: ``8100_scan_1800dpi.pcapng``, ``8100_scan_3600dpi.pcapng``,
    ``8100_scan_7200dpi.pcapng``; the image-pass and fast-feed register states
    are in ``tests/data/8100/vendor_scan_reference.json``.

**Resolutions 900 / 1800 / 3600 / 7200**
    ``DPISET`` is 300 / 600 / 1200 at 1800 / 3600 / 7200 dpi in the captures.
    900 dpi (``DPISET`` 150) was not captured on the 8100; it continues the
    same ladder. The SANE 7400 ladder (600 / 1200 / 2400) this model used
    before is not what SilverFast programs.

**Line select and image memory**
    SilverFast slows the carriage as resolution rises: the image pass has
    ``0x1E`` line select 0 / 1 / 2 at 1800 / 3600 / 7200 dpi, and reads
    2.8 / 2.8 / 2.0 MB/s. Without it a 7200 dpi pass produces 10.9 MB/s, which
    is all the tester's USB link carried; whenever the host fell behind, the
    scanner's buffer filled and the carriage stopped and restarted (heard as
    pauses and a periodic grinding noise, issue #184). SilverFast also declares
    a larger image memory (``0x0B = 0x4C``, layout ``0xE2``–``0xF6`` up to
    ``0x3F``) than the SANE GL846 table this model had.

**Not captured on the 8100**
    900 dpi and multi-exposure. Their values are the 8200i's; both ran on the
    8100 in the hardware test.

**scan_ready**
    True. Tested on one 8100 (issue #184): calibration, full-frame colour at
    900, 1800, 3600 and 7200 dpi, a 3600 dpi crop, multi-exposure at 1800 dpi,
    home and park. Details are in ``docs/opticfilm-8100.md``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field

from pyopticfilm.device.protocol import MotorProfile
from pyopticfilm.device.tables_8100 import (
    FAST_SLOPE_TABLE_8100,
    FEED_REGS_8100,
    FEED_START_TABLE_8100,
    FRONTEND_REGS_8100,
    GPO_REGS_8100,
    INIT_REGS_8100,
    MEMORY_LAYOUT_REGS_8100,
    MOTOR_REG_OVERRIDES_8100,
    SENSOR_CUSTOM_REGS_8100,
)

#: Supported resolutions, highest first.
RESOLUTIONS_8100: tuple[int, ...] = (7200, 3600, 1800, 900)

_REGISTER_DPISET_8100: dict[int, int] = {
    900: 150,  # filled (ladder; no capture)
    1800: 300,  # measured
    3600: 600,  # measured
    7200: 1200,  # measured
}
_OUTPUT_PIXEL_OFFSET_8100: dict[int, int] = {900: 15, 1800: 30, 3600: 60, 7200: 120}
_STAGGER_Y_8100: dict[int, tuple[int, ...]] = {900: (), 1800: (), 3600: (), 7200: (4, 0)}
#: ``LPERIOD`` is 14000 in every captured image pass.
_LPERIOD_8100: dict[tuple[str, int], int] = {
    ("transparency", 900): 14000,  # filled (no capture)
    ("transparency", 1800): 14000,  # measured
    ("transparency", 3600): 14000,  # measured
    ("transparency", 7200): 14000,  # measured
}
assert set(_REGISTER_DPISET_8100) == set(RESOLUTIONS_8100)
assert set(_OUTPUT_PIXEL_OFFSET_8100) == set(RESOLUTIONS_8100)
assert set(_STAGGER_Y_8100) == set(RESOLUTIONS_8100)
#: Line select (``0x1E`` low nibble) of the image pass in the captures. One
#: line is output every ``n + 1`` exposure periods and the carriage moves that
#: much slower, so the data rate stays below what USB carries.
_LINE_SELECT_8100: dict[int, int] = {
    900: 0,  # filled (no capture)
    1800: 0,  # measured
    3600: 1,  # measured
    7200: 2,  # measured
}
assert {dpi for _method, dpi in _LPERIOD_8100} == set(RESOLUTIONS_8100)
assert set(_LINE_SELECT_8100) == set(RESOLUTIONS_8100)

#: Computed scan slope (SANE profile) with SilverFast's fast / home table,
#: motor registers and fast-feed setup from the 8100 captures.
MOTOR_8100 = MotorProfile(
    initial_w=64102 * 4,
    max_w=400 * 4,
    slope_steps=100,
    step_type=2,
    vref=3,
    slope_table_max=1024,
    fast_table=FAST_SLOPE_TABLE_8100,
    reg_overrides=MOTOR_REG_OVERRIDES_8100,
    feed_start_table=FEED_START_TABLE_8100,
    feed_regs=FEED_REGS_8100,
)


@dataclass(frozen=True)
class Model8100:
    """OpticFilm 8100 — GL845, colour only; hardware-tested."""

    name: str = "plustek-opticfilm-8100"
    vendor: str = "PLUSTEK"
    model: str = "OpticFilm 8100"
    asic: str = "GL845"
    usb_vendor_id: int = 0x07B3
    usb_product_id: int = 0x130C

    #: Hardware-tested on one 8100 (issue #184).
    scan_ready: bool = True

    resolutions_dpi: tuple[int, ...] = RESOLUTIONS_8100
    bpp_gray: tuple[int, ...] = (16,)
    bpp_color: tuple[int, ...] = (16,)
    supports_infrared: bool = False

    x_size_mm: float = 36.0
    y_size_mm: float = 44.0
    x_offset_ta_mm: float = 0.5
    y_offset_ta_mm: float = 28.5
    x_size_ta_mm: float = 36.33
    y_size_ta_mm: float = 25.0

    x_size_calib_mm: float = 36.83
    y_size_calib_ta_mm: float = 2.0
    y_offset_calib_white_ta_mm: float = 0.0
    y_offset_sensor_to_ta_mm: float = 0.0

    ld_shift_r: int = 0
    ld_shift_g: int = 12
    ld_shift_b: int = 24

    #: CCD stagger: even and odd columns are 4 rows apart at 7200 dpi only.
    stagger_y_by_dpi: Mapping[int, tuple[int, ...]] = field(
        default_factory=lambda: dict(_STAGGER_Y_8100)
    )
    #: The pattern follows the sensor column, not the buffer column. A full
    #: frame starts on an odd sensor column (261); with the pattern on the
    #: buffer column the 7200 dpi scans had even and odd columns 8 rows apart
    #: (issue #184).
    stagger_follows_sensor_column: bool = True
    register_dpiset_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_REGISTER_DPISET_8100)
    )
    output_pixel_offset_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_OUTPUT_PIXEL_OFFSET_8100)
    )

    register_dpihw: int = 1200
    exposure_lperiod: int = 14000
    lperiod_by_dpi: Mapping[tuple[str, int], int] = field(
        default_factory=lambda: dict(_LPERIOD_8100)
    )
    #: Line select per resolution for captures that move the carriage.
    line_select_by_dpi: Mapping[int, int] = field(
        default_factory=lambda: dict(_LINE_SELECT_8100)
    )
    #: SilverFast clears and sets ENBDRAM (``0x0B`` bit 3) after the boot table.
    boot_dram_toggle: bool = True
    #: LED settle after the lamp turns on before an image capture (s).
    lamp_settle_s: float = 0.5
    #: White strip on the open light path, measured from home (mm). SilverFast
    #: takes dark and white at home (FEEDL 1 in the captures).
    calib_white_home_y_mm: float | None = 1.5
    #: White-strip p99 target for the per-channel gain search. SilverFast
    #: searches the gains every scan (27 / 17 / 30 on the captured unit).
    afe_white_target: float | None = 60000
    #: Lines averaged for the dark reference.
    calib_dark_lines: int = 1024
    #: The fast feed stops this many steps short; the image pass feeds the rest.
    prefeed_margin_steps: int = 400
    prefeed_offset_steps: int = 0
    #: Feed to the film with one FASTFED move (``0x02 = 0x18``, SCAN off), as
    #: in the captures.
    fast_feed: bool = True
    fast_feed_offset_steps: int = 0
    #: Image passes set AGOHOME (``0x02 = 0x30`` in the captures).
    scan_auto_home: bool = True
    #: Home with the reverse home seek, as hardware-tested on the 8200i.
    forward_home: bool = False
    #: Dark captures run with motor power off (``0x02 = 0``, FEEDL 1), as in
    #: the captures.
    stationary_motor_off: bool = True
    #: The image pass clears the lamp watchdog (``0x03 = 0x3F`` in the captures).
    image_pass_lamp_watchdog_off: bool = True
    #: ``0x6C`` stays at its boot value ``0x4C`` through every capture.
    home_sensor_gpio_mask: int = 0x40
    #: No auto-exposure prescan.
    auto_exposure_target: float | None = None

    # Multi-exposure was not captured on the 8100; these are the 8200i limits.
    supports_multi_exposure: bool = True
    exposure_long: int = 42000
    me_long_clamp_min: int = 28000
    me_long_clamp_max: int = 42000
    me_max_exposure_ratio: float = 3.0

    dummy_pixel: int = 20
    motor_base_ydpi: int = 3600
    optical_resolution: int = 7200
    motor_profile: MotorProfile = MOTOR_8100

    init_regs: Mapping[int, int] = field(default_factory=lambda: dict(INIT_REGS_8100))
    sensor_custom_regs: Mapping[int, int] = field(
        default_factory=lambda: dict(SENSOR_CUSTOM_REGS_8100)
    )
    frontend_regs: Mapping[int, int] = field(default_factory=lambda: dict(FRONTEND_REGS_8100))
    gpo_regs: Mapping[int, int] = field(default_factory=lambda: dict(GPO_REGS_8100))
    memory_layout_regs: Mapping[int, int] = field(
        default_factory=lambda: dict(MEMORY_LAYOUT_REGS_8100)
    )

    @property
    def max_area_mm(self) -> tuple[float, float]:
        return (self.x_size_ta_mm, self.y_size_ta_mm)

    @property
    def multi_exposure_resolutions_dpi(self) -> tuple[int, ...]:
        """Resolutions where ``scan(multi_exposure=True)`` is accepted."""
        return self.resolutions_dpi if self.supports_multi_exposure else ()

    def boot_register_map(self) -> dict[int, int]:
        """Boot table with the sensor overlay and DPIHW = 1200 applied."""
        regs = dict(self.init_regs)
        regs.update(self.sensor_custom_regs)
        regs[0x05] = (regs.get(0x05, 0) & ~0xC0) | 0x40
        return regs


MODEL_8100 = Model8100()
