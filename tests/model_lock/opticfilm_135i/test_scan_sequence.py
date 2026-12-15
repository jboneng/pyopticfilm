# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i loader moves and scan pass order — do not retarget to match new code."""

from __future__ import annotations

import pytest

from pyopticfilm.device.model_135i import MODEL_135I

from .conftest import reg

_FEED = 0x18  # forward move
_SEEK = 0x1C  # reverse seek to the loader sensor
_IMAGE = 0x30  # image pass
_STRIP = 0x00  # stationary calibration strip


def _moves(rec):
    return [(s[0x02], reg(s, 0x3D, 3)) for s in rec.starts]


def test_load_is_an_inch_forward_then_a_seek_home(scanner, rec):
    scanner.asic.init()
    rec.starts.clear()
    scanner.load_holder()
    assert _moves(rec) == [(_FEED, 6690), (_SEEK, 71490)]
    assert scanner.holder_loaded()


def test_eject_is_half_an_inch_out(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    scanner.eject_holder()
    assert _moves(rec) == [(_FEED, 3090)]
    assert not scanner.holder_loaded()
    # The ejected holder stays in the slot and reads at home (#166).
    assert scanner.holder_present() and scanner.asic.is_at_home()


@pytest.mark.parametrize(
    ("dpi", "shape", "lincnt", "white_linesel"),
    [(600, (896, 864), 1802, 0), (3600, (5376, 5184), 10802, 1)],
)
def test_frame_scan_with_infrared(scanner, rec, dpi, shape, lincnt, white_linesel):
    scanner.load_holder()
    rec.starts.clear()
    img = scanner.scan(resolution=dpi, infrared=True)
    kinds = [s[0x02] for s in rec.starts]
    # Five AFE strips, dark and white shading, the feed to frame 0, the image pass.
    assert kinds == [_STRIP] * 7 + [_FEED, _IMAGE]
    afe, shading = rec.starts[:5], rec.starts[5:7]
    assert [reg(s, 0x25, 3) for s in afe] == [2] * 5
    assert [reg(s, 0x25, 3) for s in shading] == [256, 256]
    assert [s[0x1D] & 0x1F for s in shading] == [white_linesel] * 2
    feed, image = rec.starts[7:]
    assert reg(feed, 0x3D, 3) == 6438
    assert reg(image, 0x25, 3) == lincnt
    assert reg(image, 0x7D, 3) == 14000
    # The infrared plane comes from the same pass, at the same size.
    assert img.rgb.shape == (*shape, 3)
    assert img.ir.shape == shape


def test_plain_colour_scan_has_no_infrared_plane(scanner):
    scanner.load_holder()
    img = scanner.scan(resolution=600, apply_calib=False)
    assert img.rgb.shape == (896, 864, 3)
    assert img.ir is None


@pytest.mark.parametrize(("frame", "feedl"), [(0, 6438), (1, 17190), (4, 49446)])
def test_each_frame_feeds_from_the_loader_home(scanner, rec, frame, feedl):
    scanner.load_holder()
    rec.starts.clear()
    scanner.scan(resolution=600, frame=frame, apply_calib=False)
    assert _moves(rec) == [(_FEED, feedl), (_IMAGE, 1)]


def test_whole_strip_at_600(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    img = scanner.scan(resolution=600, frame=None, apply_calib=False)
    feed, image = rec.starts
    assert reg(feed, 0x3D, 3) == 6414
    assert reg(image, 0x25, 3) == 11110
    assert img.rgb.shape == (5550, 864, 3)


def test_multi_pass_feeds_the_frame_again(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    scanner.scan(resolution=600, n_passes=2, frame=1, apply_calib=False)
    assert _moves(rec) == [(_FEED, 17190), (_IMAGE, 1)] * 2


def test_600_multi_exposure_fixed_long(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    img = scanner.scan(resolution=600, multi_exposure=True, me_long_mode="fixed", infrared=True)
    feeds = [s for s in rec.starts if s[0x02] == _FEED]
    images = [s for s in rec.starts if s[0x02] == _IMAGE]
    assert [reg(s, 0x3D, 3) for s in feeds] == [6438, 6438]
    assert [(reg(s, 0x7D, 3), reg(s, 0x90, 3)) for s in images] == [(14000, 11000), (42000, 33000)]
    assert [s[0xA5] for s in images] == [35, 6]
    # One calibration serves both passes.
    assert sum(1 for s in rec.starts if s[0x02] == _STRIP) == 7
    assert (scanner.last_me_debug.exposure_short, scanner.last_me_debug.exposure_long) == (14000, 42000)
    assert img.rgb.shape == (896, 864, 3) and img.ir.shape == (896, 864)


def test_7200_multi_exposure_passes(scanner, rec):
    scanner.load_holder()
    rec.starts.clear()
    scanner.scan(
        resolution=7200,
        multi_exposure=True,
        me_long_mode="fixed",
        area=(0.0, 0.0, 0.1, 0.1),
        apply_calib=False,
    )
    feeds = [s for s in rec.starts if s[0x02] == _FEED]
    images = [s for s in rec.starts if s[0x02] == _IMAGE]
    assert [reg(s, 0x7D, 3) for s in images] == [14000, 42000]
    # Short pass: every second line dropped. Long pass: step-time shift, no line drop.
    assert [s[0x1D] & 0x1F for s in images] == [1, 0]
    assert [s[0x1C] & 0x07 for s in images] == [0, 1]
    # Frame feeds and the eject after a shifted pass run without the shift.
    assert all(s[0x1C] & 0x07 == 0 for s in feeds)
    rec.starts.clear()
    scanner.eject_holder()
    assert rec.starts and all(s[0x1C] & 0x07 == 0 for s in rec.starts)


def test_7200_after_3600_runs_its_own_afe_search(scanner, rec):
    scanner.load_holder()
    scanner.scan(resolution=3600, area=(0.0, 0.0, 0.1, 0.1))
    rec.starts.clear()
    scanner.scan(resolution=7200, area=(0.0, 0.0, 0.1, 0.1))
    assert sum(1 for s in rec.starts if s[0x02] == _STRIP and reg(s, 0x25, 3) == 2) == 5


def test_whole_strip_at_7200_is_refused_before_any_move(scanner, rec):
    from pyopticfilm.exceptions import ScanError

    scanner.load_holder()
    rec.starts.clear()
    with pytest.raises(ScanError, match="per pass"):
        scanner.scan(resolution=7200, frame=None)
    assert rec.starts == []
    assert MODEL_135I.loader_travel_steps() == 73722
