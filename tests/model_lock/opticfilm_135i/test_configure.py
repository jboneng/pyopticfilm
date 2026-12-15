# SPDX-License-Identifier: GPL-3.0-or-later
"""Frozen 135i image-pass registers and motor tables — do not retarget to match new code."""

from __future__ import annotations

import numpy as np
import pytest

from pyopticfilm.asic.registers import Gl128Registers
from pyopticfilm.device.model_135i import MODEL_135I
from pyopticfilm.scan.geometry import compute_geometry
from pyopticfilm.scan.session import create_session
from pyopticfilm.scan.session_gl128 import clamp_me_long
from pyopticfilm.scanner import Scanner

from .conftest import reg

_SCAN_MOTOR = Gl128Registers().AHB_SCAN_MOTOR_0


def _configure(rec, tmp_path, dpi, exposure=None):
    """Registers and scan motor table after configuring a full frame at ``dpi``."""
    sc = Scanner.open_fake(MODEL_135I, rec, calib_cache=tmp_path / "c.json")
    asic = sc.asic
    asic.init()
    asic._motor_moves_enabled = False
    session = create_session(asic, MODEL_135I)
    if exposure is not None:
        session._pass_exposure = exposure
    rec.ahb.clear()
    session._configure(compute_geometry(dpi, model=MODEL_135I))
    regs = dict(rec.registers)
    blob = next(data for addr, data in rec.ahb if addr == _SCAN_MOTOR)
    sc.close()
    return regs, tuple(int(v) for v in np.frombuffer(blob, dtype="<u2"))


@pytest.mark.parametrize(
    ("dpi", "dpiset", "end", "lperiod", "lincnt", "dummy", "stepno"),
    [
        (600, 200, 5219, 11023, 1802, 0x0A, 35),
        (1200, 400, 5219, 11239, 3602, 0x0D, 11),
        (1800, 600, 5219, 11455, 5402, 0x10, 6),
        (3600, 1200, 5219, 13399, 10802, 0x1B, 3),
        (7200, 1200, 10403, 15991, 21610, 0x17, 1),
    ],
)
def test_image_pass_registers(rec, tmp_path, dpi, dpiset, end, lperiod, lincnt, dummy, stepno):
    regs, _ = _configure(rec, tmp_path, dpi)
    assert reg(regs, 0x2C, 2) == dpiset
    assert (reg(regs, 0x82, 3), reg(regs, 0x85, 3)) == (35, end)
    assert reg(regs, 0x28, 3) == lperiod
    assert reg(regs, 0x25, 3) == lincnt
    assert (regs[0x2B], regs[0xA5], regs[0xAB]) == (dummy, stepno, stepno)
    # Exposure 14000 and 0x90 = 11000 at every resolution.
    assert (reg(regs, 0x7D, 3), reg(regs, 0x90, 3)) == (14000, 11000)
    assert (regs[0x04], regs[0x06]) == (0x42, 0xF8)
    assert regs[0x1C] & 0x07 == 0


@pytest.mark.parametrize(("dpi", "linesel", "reg18"), [(600, 0, 0x00), (3600, 0, 0x00), (7200, 1, 0x10)])
def test_line_select_only_at_7200(rec, tmp_path, dpi, linesel, reg18):
    regs, _ = _configure(rec, tmp_path, dpi)
    assert regs[0x1D] & 0x1F == linesel
    assert regs[0x18] == reg18


@pytest.mark.parametrize(
    ("dpi", "head", "cruise", "distinct"),
    [
        (600, (54484, 16345, 11122, 8887), 2333, 35),
        (1200, (54484, 16345, 11122, 8887), 4666, 11),
        (3600, (54484, 16345, 14000, 14000), 14000, 3),
        (7200, (56000, 56000, 56000, 56000), 56000, 1),
    ],
)
def test_scan_motor_table(rec, tmp_path, dpi, head, cruise, distinct):
    _, table = _configure(rec, tmp_path, dpi)
    assert len(table) == 256
    assert table[:4] == head
    assert table[-1] == cruise
    assert len(set(table)) == distinct


@pytest.mark.parametrize(
    ("requested", "exposure", "reg90", "step_shift", "cruise"),
    [
        (28000, 28000, 22000, 0, 56000),
        (42000, 42000, 33000, 1, 42000),
        (64000, 64000, 50286, 1, 64000),  # long pass run on hardware
        (84000, 64000, 50286, 1, 64000),  # clamped before the motor table
    ],
)
def test_7200_long_pass(rec, tmp_path, requested, exposure, reg90, step_shift, cruise):
    regs, table = _configure(rec, tmp_path, 7200, requested)
    assert (reg(regs, 0x7D, 3), reg(regs, 0x90, 3)) == (exposure, reg90)
    # One line period per line from exposure 28000; the step-time shift
    # halves a motor word above 16 bits.
    assert regs[0x1D] & 0x1F == 0
    assert regs[0x1C] & 0x07 == step_shift
    assert table == (cruise,) * 256
    assert reg(regs, 0x28, 3) == 15991


@pytest.mark.parametrize(("dpi", "stepno", "cruise"), [(600, 6, 7000), (3600, 2, 42000)])
def test_long_pass_below_7200(rec, tmp_path, dpi, stepno, cruise):
    regs, table = _configure(rec, tmp_path, dpi, 42000)
    assert (reg(regs, 0x7D, 3), reg(regs, 0x90, 3)) == (42000, 33000)
    assert (regs[0xA5], regs[0xAB]) == (stepno, stepno)
    assert regs[0x1C] & 0x07 == 0
    assert table[-1] == cruise


@pytest.mark.parametrize(
    ("dpi", "requested", "used"),
    [
        (600, 42000, 42000),
        (600, 200000, 85000),
        (3600, 200000, 85000),
        (7200, 42000, 42000),
        (7200, 64000, 64000),
        (7200, 200000, 64000),
    ],
)
def test_long_exposure_clamp(dpi, requested, used):
    assert clamp_me_long(MODEL_135I, dpi, requested) == used
