# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i model flags and tables — do not retarget to match new code."""

from __future__ import annotations

import pytest

from pyopticfilm.asic.gl128_loader import Gl128Loader
from pyopticfilm.device.model_135i import MODEL_135I
from pyopticfilm.device.select import create_asic, model_for_device
from pyopticfilm.scan.session import create_session
from pyopticfilm.scan.session_gl128_loader import Gl128LoaderScanSession
from pyopticfilm.usb.fake import MockFilmLoaderTransport
from pyopticfilm.usb.protocol import GenesysUsbProtocol


def test_identity_and_scan_flags():
    m = MODEL_135I
    assert m.name == "plustek-opticfilm-135i"
    assert m.asic == "GL128"
    assert (m.usb_vendor_id, m.usb_product_id) == (0x07B3, 0x1436)
    assert model_for_device(0x1436, 0x0702) is m
    assert m.scan_ready is True
    assert m.supports_infrared is True
    assert m.film_loader is True
    assert m.resolutions_dpi == (7200, 3600, 1800, 1200, 900, 720, 600, 300, 150)


def test_routes_to_the_loader_driver_and_session():
    asic = create_asic(GenesysUsbProtocol(MockFilmLoaderTransport()), MODEL_135I)
    assert isinstance(asic, Gl128Loader)
    assert isinstance(create_session(asic, MODEL_135I), Gl128LoaderScanSession)


def test_line_order_is_blue_first():
    # The loader feeds film past a fixed sensor: blue leads, red trails (#166).
    assert (MODEL_135I.ld_shift_r, MODEL_135I.ld_shift_b) == (48, 0)


def test_exposure_and_read_settings():
    m = MODEL_135I
    assert (m.exposure_lperiod, m.exposure_short, m.me_fixed_long_exposure) == (14000, 14000, 42000)
    assert m.native_image_exposure_factor == 1
    assert m.image_read_chunk_bytes == 0xF000
    assert m.image_lincnt_per_line == 2
    assert m.usb_image_lincnt_half_lines is False
    assert (m.asic_clock_boot_0x8c, m.asic_clock_scan_0x8c, m.asic_boot_0x0b) == (0x0D, 0x0E, 0x6C)
    assert m.feed_steps_per_inch == 7200


@pytest.mark.parametrize(
    ("dpi", "exposure", "linesel"),
    [
        (600, 14000, 0),
        (3600, 14000, 0),
        (7200, 14000, 1),
        (7200, 27999, 1),
        (7200, 28000, 0),
        (7200, 42000, 0),
        (7200, 64000, 0),
    ],
)
def test_image_pass_line_select(dpi, exposure, linesel):
    # 7200 dpi drops every second line below exposure 28000; a long pass does not.
    assert MODEL_135I.image_exposure_for(dpi) == 14000
    assert MODEL_135I.image_linesel_for(dpi, exposure=exposure) == linesel


@pytest.mark.parametrize(
    ("dpi", "exposure", "period"),
    [
        (600, None, 2333),
        (1200, None, 4666),
        (3600, None, 14000),
        (7200, None, 56000),
        (7200, 42000, 84000),
        (7200, 64000, 128000),
    ],
)
def test_scan_motor_period(dpi, exposure, period):
    assert MODEL_135I.channel_exposure_for(dpi, exposure=exposure) == period


def test_long_exposure_cap_and_step_shift():
    assert MODEL_135I.me_long_exposure_cap(7200) == 64000
    assert MODEL_135I.me_long_exposure_cap(3600) == 128000
    assert [MODEL_135I.scan_motor_step_shift(p) for p in (56000, 65535, 84000, 128000)] == [0, 0, 1, 1]


def test_per_resolution_tables():
    m = MODEL_135I
    assert dict(m.register_dpiset_by_dpi) == {
        150: 200, 300: 200, 600: 200, 720: 240, 900: 300,
        1200: 400, 1800: 600, 3600: 1200, 7200: 1200,
    }  # fmt: skip
    assert dict(m.dummy_by_dpi) == {
        150: 0x0A, 300: 0x0A, 600: 0x0A, 720: 0x0A, 900: 0x0D,
        1200: 0x0D, 1800: 0x10, 3600: 0x1B, 7200: 0x17,
    }  # fmt: skip
    assert dict(m.pixel_clock_by_dpi) == {
        150: 35, 300: 35, 600: 35, 720: 25, 900: 18,
        1200: 11, 1800: 6, 3600: 3, 7200: 1,
    }  # fmt: skip
    assert {dpi: m.lperiod_by_dpi[dpi] for dpi in (600, 1200, 3600, 7200)} == {
        600: 11023, 1200: 11239, 3600: 13399, 7200: 15991,
    }  # fmt: skip


def test_shading_strip_settings():
    m = MODEL_135I
    assert m.shading_strip_clocks(600, dvdset=False) == (0x06, 0x01, 0x30)
    assert m.shading_strip_clocks(600, dvdset=True) == (0x07, 0x0B, 0x0B)
    assert m.shading_strip_clocks(3600, dvdset=True) == (0x1F, 0x04, 0x04)
    assert m.shading_strip_clocks(7200, dvdset=True) == (0x0D, 0x0B, 0x0B)
    assert [m.shading_strip_linesel(dpi) for dpi in (600, 3600, 7200)] == [0, 1, 0]


def test_afe_search_is_not_shared_between_3600_and_7200():
    m = MODEL_135I
    assert m.afe_timing_key(3600) == ("Speed2", 11063, 13399, 14000)
    assert m.afe_timing_key(7200) == ("Speed1", 11063, 15991, 14000)
    assert m.afe_timing_key(600) == m.afe_timing_key(1200) == ("Speed2", 10935, 12103, 14000)


def test_stagger_and_metering_floor():
    m = MODEL_135I
    assert m.stagger_y_for(7200) == (4.0, 0.0)
    assert [m.stagger_y_for(dpi) for dpi in (600, 1200, 3600)] == [(), (), ()]
    # The holder beside the film is left out of the adaptive long-pass metering.
    assert m.me_meter_floor_dn == 64.0


def test_loader_positions():
    m = MODEL_135I
    assert [m.frame_feed_steps(i) for i in range(6)] == [6438, 17190, 27942, 38694, 49446, 60198]
    assert m.strip_feed_steps() == 6414
    assert (m.frame_slot_steps(), m.frame_slot_steps(strip=True)) == (10752, 66600)
    assert m.loader_travel_steps() == 73722
    width, height = m.frame_slot_mm()
    assert (width, height) == (pytest.approx(36.576), pytest.approx(37.931, abs=0.001))
