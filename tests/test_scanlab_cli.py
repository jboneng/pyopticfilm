# SPDX-License-Identifier: GPL-3.0-or-later
"""Scan Lab CLI option parsing and passthrough to Scanner.scan()."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
import pytest

from tools.scanlab import cli
from tools.scanlab.cli import build_parser


def _parse(argv: list[str]):
    return build_parser().parse_args(argv)


_BASE = ["scan", "--model", "OpticFilm 8200i SE", "--mock", "--kind", "scan"]


def test_defaults_match_scanner_scan_defaults():
    args = _parse(_BASE)
    assert args.n_passes == 1
    assert args.align_passes is True
    assert args.single_pass_exposure is None
    assert args.me_short_exposure is None
    assert args.me_long_exposure is None


def test_no_align_passes_flag():
    args = _parse([*_BASE, "--no-align-passes"])
    assert args.align_passes is False


def test_n_passes_and_manual_overrides_parse_as_ints():
    args = _parse(
        [
            *_BASE,
            "--n-passes",
            "5",
            "--single-pass-exposure",
            "30000",
            "--me-short-exposure",
            "14000",
            "--me-long-exposure",
            "42000",
        ]
    )
    assert args.n_passes == 5
    assert args.single_pass_exposure == 30000
    assert args.me_short_exposure == 14000
    assert args.me_long_exposure == 42000


class _FakeTarget:
    def __init__(self):
        self.model = SimpleNamespace(model="OpticFilm 8200i SE", asic="GL128")
        self.mock = True


class _FakeScanner:
    def __init__(self):
        self.scan = MagicMock(return_value=SimpleNamespace(rgb=np.zeros((4, 4, 3), dtype=np.uint16), dpi=300, ir=None))
        self.close = MagicMock()


def _patch_scan_pipeline(monkeypatch, fake_scanner):
    monkeypatch.setattr(cli, "_find_target", lambda *_a, **_k: _FakeTarget())
    monkeypatch.setattr(cli, "open_lab_scanner", lambda *_a, **_k: (fake_scanner, MagicMock()))
    monkeypatch.setattr(cli, "lab_scan_kwargs", lambda *_a, **_k: {})
    monkeypatch.setattr(cli, "prescan_resolution", lambda *_a, **_k: 300)
    monkeypatch.setattr(cli, "detect_anomalies", lambda *_a, **_k: [])
    fake_run = MagicMock()
    fake_run.finish.return_value = MagicMock(__str__=lambda self: "fake-run-dir")
    monkeypatch.setattr(cli, "ForensicRun", lambda *_a, **_k: fake_run)


def test_n_passes_out_of_range_is_rejected(monkeypatch):
    fake_scanner = _FakeScanner()
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    with pytest.raises(SystemExit):
        cli.main(["scanlab", *_BASE, "--n-passes", "20"])
    fake_scanner.scan.assert_not_called()


def test_new_flags_reach_scanner_scan(monkeypatch):
    fake_scanner = _FakeScanner()
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    rc = cli.main(
        [
            "scanlab",
            *_BASE,
            "--multi-exposure",
            "--n-passes",
            "5",
            "--no-align-passes",
            "--single-pass-exposure",
            "30000",
            "--me-short-exposure",
            "14000",
            "--me-long-exposure",
            "42000",
        ]
    )
    assert rc == 0
    fake_scanner.scan.assert_called_once()
    kwargs = fake_scanner.scan.call_args.kwargs
    assert kwargs["multi_exposure"] is True
    assert kwargs["n_passes"] == 5
    assert kwargs["align_passes"] is False
    assert kwargs["single_pass_exposure"] == 30000
    assert kwargs["me_short_exposure"] == 14000
    assert kwargs["me_long_exposure"] == 42000


def test_me_long_mode_defaults_to_adaptive():
    assert _parse(_BASE).me_long_mode == "adaptive"


def test_me_long_mode_fixed_reaches_scanner_scan(monkeypatch):
    fake_scanner = _FakeScanner()
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    rc = cli.main(["scanlab", *_BASE, "--multi-exposure", "--me-long-mode", "fixed"])
    assert rc == 0
    assert fake_scanner.scan.call_args.kwargs["me_long_mode"] == "fixed"


def test_me_long_mode_fixed_requires_multi_exposure(monkeypatch):
    fake_scanner = _FakeScanner()
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    with pytest.raises(SystemExit):
        cli.main(["scanlab", *_BASE, "--me-long-mode", "fixed"])
    fake_scanner.scan.assert_not_called()


_LOADER = ["--model", "OpticFilm 135i", "--mock"]


def _loader_scanner(*, loaded: bool):
    """Fake 135i scanner that records the holder and scan calls in order."""
    calls: list[str] = []
    scanner = _FakeScanner()
    scanner.holder_loaded = MagicMock(side_effect=lambda: loaded)
    scanner.load_holder = MagicMock(side_effect=lambda: calls.append("load"))
    scanner.eject_holder = MagicMock(side_effect=lambda: calls.append("eject"))
    scanner.scan.side_effect = lambda **_k: (
        calls.append("scan") or SimpleNamespace(rgb=np.zeros((4, 4, 3), dtype=np.uint16), dpi=600, ir=None)
    )
    return scanner, calls


def _patch_loader_pipeline(monkeypatch, fake_scanner):
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    target = _FakeTarget()
    target.model = SimpleNamespace(model="OpticFilm 135i", asic="GL128", film_loader=True)
    monkeypatch.setattr(cli, "_find_target", lambda *_a, **_k: target)


@pytest.mark.parametrize(("raw", "frame"), [("strip", None), ("0", 0), ("5", 5)])
def test_frame_parses_strip_and_frame_numbers(raw, frame):
    assert _parse([*_BASE, "--frame", raw]).frame == frame


@pytest.mark.parametrize("raw", ["-1", "two"])
def test_frame_rejects_negative_and_words(raw):
    with pytest.raises(SystemExit):
        _parse([*_BASE, "--frame", raw])


@pytest.mark.parametrize("flags", [["--frame", "2"], ["--frame", "strip"], ["--eject-after"]])
def test_loader_flags_on_a_flatbed_refuse_before_open(monkeypatch, flags):
    fake_scanner = _FakeScanner()
    _patch_scan_pipeline(monkeypatch, fake_scanner)
    opened = MagicMock()
    monkeypatch.setattr(cli, "open_lab_scanner", opened)
    with pytest.raises(SystemExit):
        cli.main(["scanlab", *_BASE, *flags])
    opened.assert_not_called()


def test_bad_arguments_refuse_before_the_scanner_opens(monkeypatch):
    _patch_scan_pipeline(monkeypatch, _FakeScanner())
    opened = MagicMock()
    monkeypatch.setattr(cli, "open_lab_scanner", opened)
    with pytest.raises(SystemExit):
        cli.main(["scanlab", "scan", "--model", "OpticFilm 8200i SE", "--kind", "prescan", "--crop", "0,0,1,1"])
    opened.assert_not_called()


def test_loader_scan_loads_first_then_scans_then_ejects(monkeypatch):
    fake_scanner, calls = _loader_scanner(loaded=False)
    _patch_loader_pipeline(monkeypatch, fake_scanner)
    rc = cli.main(["scanlab", "scan", *_LOADER, "--kind", "scan", "--frame", "strip", "--ir", "--eject-after"])
    assert rc == 0
    assert calls == ["load", "scan", "eject"]
    kwargs = fake_scanner.scan.call_args.kwargs
    assert kwargs["infrared"] is True


def test_loader_scan_skips_load_when_already_loaded(monkeypatch):
    fake_scanner, calls = _loader_scanner(loaded=True)
    _patch_loader_pipeline(monkeypatch, fake_scanner)
    assert cli.main(["scanlab", "scan", *_LOADER, "--kind", "scan"]) == 0
    assert calls == ["scan"]


def test_failed_scan_does_not_eject(monkeypatch):
    fake_scanner, calls = _loader_scanner(loaded=True)
    fake_scanner.scan.side_effect = RuntimeError("white strip clipped")
    _patch_loader_pipeline(monkeypatch, fake_scanner)
    assert cli.main(["scanlab", "scan", *_LOADER, "--kind", "scan", "--eject-after"]) == 1
    assert "eject" not in calls
    fake_scanner.close.assert_called_once()


def _bulk_read_bytes(run_dir) -> int:
    rows = [json.loads(line) for line in (run_dir / "usb_raw.jsonl").read_text().splitlines()]
    return sum(r["length"] for r in rows if r["op"] == "bulk_read" and "error" not in r)


def test_mock_135i_run_keeps_strips_debug_log_and_ir(monkeypatch, tmp_path, capsys):
    """End to end on the 135i mock: the evidence bundle the hardware runs attach to the issue."""
    from tools.scanlab import forensic_session

    monkeypatch.setattr(forensic_session, "RUNS_ROOT", tmp_path / "runs")
    tiffs = tmp_path / "tiffs"
    rc = cli.main(
        [
            "scanlab",
            "scan",
            *_LOADER,
            "--kind",
            "scan",
            "--dpi",
            "600",
            "--ir",
            "--debug-log",
            "--save-bulk-in",
            "--save-tiff-dir",
            str(tiffs),
            "--name",
            "t",
        ]
    )
    result = json.loads(capsys.readouterr().out)
    assert rc == 0, result["notes"]
    run_dir = Path(result["run_dir"])
    bulk = run_dir / "bulk_in.bin"
    assert bulk.stat().st_size == _bulk_read_bytes(run_dir) > 0
    assert "shading ready" in (run_dir / "debug.log").read_text()
    phases = (run_dir / "phase_markers.jsonl").read_text()
    assert "CLI: load holder" in phases
    assert (tiffs / "t_ir.tiff").is_file()
    assert json.loads((run_dir / "manifest.json").read_text())["parameters"]["ir"] is True


def test_mock_135i_holder_status(monkeypatch, tmp_path, capsys):
    from tools.scanlab import forensic_session

    monkeypatch.setattr(forensic_session, "RUNS_ROOT", tmp_path / "runs")
    assert cli.main(["scanlab", "holder", *_LOADER, "--action", "load"]) == 0
    state = json.loads(capsys.readouterr().out)["state"]
    assert state == {"holder_present": True, "at_loader_home": True, "holder_loaded": True}


def test_holder_refuses_a_flatbed(monkeypatch):
    with pytest.raises(SystemExit):
        cli.main(["scanlab", "holder", "--model", "OpticFilm 8200i SE", "--mock"])
