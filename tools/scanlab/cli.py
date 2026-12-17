# SPDX-License-Identifier: GPL-3.0-or-later
"""Headless, scriptable Scan Lab — the AI-friendly / remote-controllable
entry point requested alongside the GUI: run a real (or mock) Prescan/Scan
without touching Qt at all, get a single JSON result on stdout, and
optionally an AI bug report file. Meant to be invoked directly by an
automation harness, a CI job, or a future Claude session via the Bash
tool — no human clicking required.

Reuses exactly the same primitives the GUI's ScanWorker and run-browser use
(open_lab_scanner/lab_scan_kwargs from backend.py, ForensicRun from
forensic_session.py, decode_transaction from usb/decode.py,
detect_anomalies, build_ai_report, first_divergence) - this is a second,
independent *driver* of that shared pipeline, not a reimplementation of it.

``compare`` is the headless equivalent of the run-browser's "Set as
baseline" + "Compare" + "Export AI bug report..." sequence: two runs
recorded under the same RUNS_ROOT (including from two different
checkouts/branches sharing a runs directory, e.g. via a directory
junction, to compare a PR's behavior against main) can be diffed without
opening the GUI at all.

``scan``'s ``--crop``/``--multi-exposure`` (``--kind scan`` only) and
``--save-tiff-dir`` cover the rest of CONTRIBUTING.md's hardware sign-off
checklist (a crop, ME) and let a human visually confirm output without
opening the GUI.

Usage:
    python -m tools.scanlab.cli scan --model "OpticFilm 8100 (V2)" --mock \
        --kind prescan --dpi 1200 --name ci-smoke

    python -m tools.scanlab.cli scan --model "OpticFilm 8100 (V2)" --real \
        --kind scan --dpi 1800 --ai-report

    python -m tools.scanlab.cli scan --model "OpticFilm 8100 (V2)" --real \
        --kind scan --dpi 7200 --crop 0.25,0.25,0.75,0.75 --multi-exposure \
        --save-tiff-dir ./review

    python -m tools.scanlab.cli list-models
    python -m tools.scanlab.cli list-runs
    python -m tools.scanlab.cli compare --baseline main-run/2026-... \
        --run pr-run/2026-... --out compare.md
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from pyopticfilm.logging import get_logger
from pyopticfilm.scan.exposure_override import MAX_N_PASSES
from pyopticfilm.scan.me_exposure import ME_LONG_MODES
from pyopticfilm.usb.decode import decode_transaction
from tools.scanlab.backend import (
    is_film_loader,
    lab_scan_kwargs,
    list_lab_targets,
    open_lab_scanner,
    prescan_resolution,
    with_hw_override,
    with_mock_mode,
)
from tools.scanlab.forensic_anomaly import detect_anomalies
from tools.scanlab.forensic_diff import first_divergence, format_divergence
from tools.scanlab.forensic_report_export import build_ai_report
from tools.scanlab.forensic_session import RUNS_ROOT, ForensicRun, ForensicRunResult, get_baseline


def cmd_list_models(_args: argparse.Namespace) -> int:
    targets = list_lab_targets()
    print(json.dumps([{"model": t.model.model, "label": t.label, "connected": t.device_id is not None} for t in targets], indent=2))
    return 0


def _find_target(model_name: str, mock: bool, *, override_hw_gate: bool = False):
    targets = list_lab_targets()
    target = next((t for t in targets if t.model.model == model_name), None)
    if target is None:
        available = [t.model.model for t in targets]
        raise SystemExit(f"Unknown model {model_name!r}. Available: {available}")
    return with_hw_override(with_mock_mode(target, mock), override_hw_gate)


def _parse_frame(raw: str) -> int | None:
    """``strip`` is the whole strip of a film loader; anything else a 0-based frame."""
    if raw == "strip":
        return None
    try:
        frame = int(raw)
    except ValueError:
        raise argparse.ArgumentTypeError(f"expected a frame number >= 0 or 'strip', got {raw!r}") from None
    if frame < 0:
        raise argparse.ArgumentTypeError(f"expected a frame number >= 0 or 'strip', got {frame}")
    return frame


class _BulkInTee:
    """Transport wrapper that appends every bulk-in payload, in order, to one binary file.

    It sits inside the recorder, so ``usb_raw.jsonl``'s successful ``bulk_read``
    lengths, summed in order, give each payload's offset in the file.
    """

    def __init__(self, inner, path: Path) -> None:
        self._inner = inner
        self._file = path.open("wb")

    def __getattr__(self, name: str):
        return getattr(self._inner, name)

    def bulk_read(self, size: int, *, timeout_ms: int | None = None) -> bytes:
        data = self._inner.bulk_read(size, timeout_ms=timeout_ms)
        self._file.write(data)
        return data

    def close_file(self) -> None:
        self._file.close()


def _recording_sink(run: ForensicRun, events: list[dict]):
    """USB listener that writes each transfer, bulk payloads included, into ``run``."""

    def sink(txn) -> None:
        decoded = decode_transaction(txn)
        decoded_json = decoded.to_json() if decoded is not None else None
        run.record(txn.to_json(), decoded_json)
        if decoded_json is not None:
            events.append(decoded_json)

    return sink


def _attach_debug_log(path: Path) -> tuple[logging.Handler, int]:
    """Send pyopticfilm's DEBUG log to ``path``; returns what :func:`_detach_debug_log` restores."""
    handler = logging.FileHandler(path, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logger = get_logger()
    previous_level = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.DEBUG)
    return handler, previous_level


def _detach_debug_log(attached: tuple[logging.Handler, int] | None) -> None:
    if attached is None:
        return
    handler, previous_level = attached
    logger = get_logger()
    logger.removeHandler(handler)
    logger.setLevel(previous_level)
    handler.close()


def _run_parameters(args: argparse.Namespace) -> dict:
    return {k: v for k, v in vars(args).items() if k != "func"}


def _start_run(args: argparse.Namespace, target) -> tuple[ForensicRun, tuple[logging.Handler, int] | None]:
    run = ForensicRun(
        name=args.name,
        device_info={"model": target.model.model, "mock": target.mock},
        parameters=_run_parameters(args),
    )
    return run, (_attach_debug_log(run.out_dir / "debug.log") if args.debug_log else None)


def _open_or_report(target, run: ForensicRun, events: list[dict], debug_log, *, save_bulk_in: bool = False):
    """Open the scanner with ``run`` recording, as ``(scanner, tee)``; on failure finish ``run``, print the error,
    return ``(None, None)``.

    ``save_bulk_in`` also writes every bulk-in payload (AFE, dark and white strips, image) to ``bulk_in.bin``.
    """
    try:
        scanner, rec = open_lab_scanner(target, on_usb=_recording_sink(run, events))
    except Exception as exc:  # noqa: BLE001
        _detach_debug_log(debug_log)
        out_dir = run.finish(ForensicRunResult(outcome="error", notes=f"failed to open device: {exc}"))
        print(json.dumps({"outcome": "error", "notes": str(exc), "run_dir": str(out_dir)}, indent=2))
        return None, None
    tee = None
    if save_bulk_in:
        tee = rec.inner = _BulkInTee(rec.inner, run.out_dir / "bulk_in.bin")
    return scanner, tee


def _close_quietly(scanner, tee: _BulkInTee | None, debug_log) -> None:
    try:
        scanner.close()
    except Exception:  # noqa: BLE001, S110
        pass
    if tee is not None:
        tee.close_file()
    _detach_debug_log(debug_log)


def _failure_notes(exc: Exception, args: argparse.Namespace) -> str:
    notes = f"{type(exc).__name__}: {exc}"
    return notes + "\n" + traceback.format_exc() if args.traceback else notes


def _save_tiffs(image, out: Path, name: str) -> dict[str, str]:
    """16-bit RGB TIFF, plus a 16-bit mono ``_ir`` TIFF when the scan carries IR."""
    out.mkdir(parents=True, exist_ok=True)
    saved = {"tiff_path": str(image.save_tiff(out / f"{name}.tiff"))}
    if image.ir is not None:
        import tifffile

        ir_path = out / f"{name}_ir.tiff"
        tifffile.imwrite(ir_path, image.ir)
        saved["ir_tiff_path"] = str(ir_path)
    return saved


def cmd_holder(args: argparse.Namespace) -> int:
    """Read the film-loader sensors, or load or eject the holder, with the USB traffic recorded.

    ``status`` reads ``HOMESNR`` both ways: disarmed it says a holder is in the
    slot, armed it reads 0 only for a holder inward of the loader home.
    """
    target = _find_target(args.model, mock=not args.real, override_hw_gate=args.override_hw_gate)
    if not is_film_loader(target.model):
        raise SystemExit(f"{target.model.model} has no film loader")
    run, debug_log = _start_run(args, target)
    scanner, tee = _open_or_report(target, run, [], debug_log, save_bulk_in=args.save_bulk_in)
    if scanner is None:
        return 1
    outcome, notes, state = "error", "", None
    try:
        run.mark_phase(f"CLI: holder {args.action}")
        if args.action == "load":
            scanner.load_holder()
        elif args.action == "eject":
            scanner.eject_holder()
        state = {
            "holder_present": scanner.holder_present(),
            "at_loader_home": bool(scanner.asic.is_at_home()),
            "holder_loaded": scanner.holder_loaded(),
        }
        run.mark_phase(f"CLI: holder {args.action} done", state)
        outcome = "success"
    except Exception as exc:  # noqa: BLE001
        notes = _failure_notes(exc, args)
    finally:
        _close_quietly(scanner, tee, debug_log)
    out_dir = run.finish(ForensicRunResult(outcome=outcome, notes=notes, extra=state))
    print(json.dumps({"outcome": outcome, "notes": notes, "state": state, "run_dir": str(out_dir)}, indent=2))
    return 0 if outcome == "success" else 1


def _resolve_run_dir(raw: str) -> Path:
    """Accept either an absolute/relative run directory, or the
    ``<name>/<run_id>`` shorthand printed by ``list-runs`` and ``scan``
    (resolved against ``RUNS_ROOT``, same convention the GUI's run browser
    uses)."""
    candidate = Path(raw)
    if candidate.exists():
        return candidate
    shorthand = RUNS_ROOT / raw
    if shorthand.exists():
        return shorthand
    raise SystemExit(f"Run directory not found: {raw!r} (checked {candidate} and {shorthand})")


def cmd_list_runs(_args: argparse.Namespace) -> int:
    baseline = get_baseline()
    runs = [
        {
            "run": f"{run_dir.parent.name}/{run_dir.name}",
            "path": str(run_dir),
            "is_baseline": run_dir == baseline,
        }
        for run_dir in sorted(RUNS_ROOT.glob("*/*")) if run_dir.is_dir()
    ]
    print(json.dumps(runs, indent=2))
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    target = _find_target(args.model, mock=not args.real, override_hw_gate=args.override_hw_gate)
    loader = is_film_loader(target.model)
    if not loader and args.frame != 0:
        raise SystemExit("--frame needs a film-loader model (OpticFilm 135i)")
    if not loader and args.eject_after:
        raise SystemExit("--eject-after needs a film-loader model (OpticFilm 135i)")

    crop_norm = None
    if args.crop:
        if args.kind != "scan":
            raise SystemExit("--crop requires --kind scan")
        parts = [float(v) for v in args.crop.split(",")]
        if len(parts) != 4:
            raise SystemExit("--crop expects 'x0,y0,x1,y1'")
        crop_norm = tuple(parts)

    if args.multi_exposure and args.kind != "scan":
        raise SystemExit("--multi-exposure requires --kind scan")

    if args.me_long_mode != "adaptive" and not args.multi_exposure:
        raise SystemExit(f"--me-long-mode {args.me_long_mode} requires --multi-exposure")

    if not (1 <= args.n_passes <= MAX_N_PASSES):
        raise SystemExit(f"--n-passes must be between 1 and {MAX_N_PASSES}, got {args.n_passes}")

    run, debug_log = _start_run(args, target)
    events_buffer: list[dict] = []
    scanner, tee = _open_or_report(target, run, events_buffer, debug_log, save_bulk_in=args.save_bulk_in)
    if scanner is None:
        return 1

    outcome, notes, image_info = "error", "", None

    try:
        dpi = args.dpi or prescan_resolution(target.model)
        kw = lab_scan_kwargs(target.model, dpi=dpi, kind=args.kind, crop_norm=crop_norm, frame=args.frame)
        if loader and not scanner.holder_loaded():
            # Loaded is driver state that every open clears, so each run loads again.
            run.mark_phase("CLI: load holder")
            scanner.load_holder()
        run.mark_phase(f"CLI: {args.kind} started", {"dpi": dpi, "mock": target.mock, "model": target.model.model})
        image = scanner.scan(
            mode="color",
            apply_calib=args.apply_calib,
            multi_exposure=args.multi_exposure,
            infrared=args.ir,
            single_pass_exposure=args.single_pass_exposure,
            me_short_exposure=args.me_short_exposure,
            me_long_exposure=args.me_long_exposure,
            me_long_mode=args.me_long_mode,
            n_passes=args.n_passes,
            align_passes=args.align_passes,
            **kw,
        )
        image_info = {"shape": list(image.rgb.shape), "dpi": image.dpi}
        if image.ir is not None:
            image_info["ir_shape"] = list(image.ir.shape)
        run.mark_phase(f"CLI: {args.kind} received", image_info)
        outcome = "success"
        if args.save_tiff_dir:
            image_info.update(_save_tiffs(image, Path(args.save_tiff_dir), args.name))
        if args.eject_after:
            run.mark_phase("CLI: eject holder")
            scanner.eject_holder()
    except Exception as exc:  # noqa: BLE001
        outcome = "error"
        notes = _failure_notes(exc, args)
    finally:
        _close_quietly(scanner, tee, debug_log)

    out_dir = run.finish(ForensicRunResult(outcome=outcome, notes=notes, extra=image_info))

    try:
        anomalies = detect_anomalies(events_buffer)
    except Exception as exc:  # noqa: BLE001
        anomalies = []
        notes += f" (anomaly detection failed: {exc})"

    severity_counts: dict[str, int] = {}
    for a in anomalies:
        severity_counts[a.severity] = severity_counts.get(a.severity, 0) + 1

    result = {
        "outcome": outcome,
        "notes": notes,
        "run_dir": str(out_dir),
        "image": image_info,
        "n_events": len(events_buffer),
        "n_anomalies": len(anomalies),
        "anomaly_severity_counts": severity_counts,
        # Compact by design - an AI consuming this should read run_dir's
        # anomalies.json / ai_report.md for full detail, not parse a huge
        # inline array here. Only non-"info" anomalies are worth surfacing
        # immediately; "info" (e.g. routine unsafe-address writes during a
        # normal scan) would otherwise dominate and bury anything unusual.
        "notable_anomalies": [a.to_json() for a in anomalies if a.severity != "info"][:20],
    }
    (out_dir / "anomalies.json").write_text(json.dumps([a.to_json() for a in anomalies], indent=2))
    result["anomalies_file"] = str(out_dir / "anomalies.json")

    if args.ai_report:
        try:
            report = build_ai_report(out_dir)
            report_path = out_dir / "ai_report.md"
            report_path.write_text(report, encoding="utf-8")
            result["ai_report_path"] = str(report_path)
        except Exception as exc:  # noqa: BLE001
            result["ai_report_error"] = str(exc)

    print(json.dumps(result, indent=2))
    return 0 if outcome == "success" else 1


def cmd_compare(args: argparse.Namespace) -> int:
    """Headless equivalent of the Forensic tab's run-browser "Set as
    baseline" + "Compare" + "Export AI bug report..." sequence — same
    underlying functions (first_divergence, build_ai_report), no Qt.

    Runs are addressed by ``<name>/<run_id>`` (as printed by ``scan`` and
    ``list-runs``) or a full path — both resolved relative to RUNS_ROOT so
    two checkouts sharing one runs directory (e.g. via a directory
    junction) can compare each other's recordings without either knowing
    the other's filesystem layout.
    """
    run_dir = _resolve_run_dir(args.run) if args.run is not None else None
    if run_dir is None:
        runs = sorted(RUNS_ROOT.glob("*/*"))
        if not runs:
            raise SystemExit("No recorded runs found and --run was not given.")
        run_dir = runs[-1]

    if args.baseline is not None:
        baseline_dir = _resolve_run_dir(args.baseline)
    else:
        baseline_dir = get_baseline()
        if baseline_dir is None:
            raise SystemExit("No --baseline given and no baseline is set (see the GUI's 'Set as baseline').")

    divergence = first_divergence(baseline_dir, run_dir)

    report = build_ai_report(run_dir, baseline_dir=baseline_dir)
    out_path = Path(args.out) if args.out else run_dir / "ai_report.md"
    out_path.write_text(report, encoding="utf-8")

    result = {
        "baseline_dir": str(baseline_dir),
        "run_dir": str(run_dir),
        "divergence": {
            "index": divergence.index,
            "kind": divergence.kind,
            "note": divergence.note,
            "baseline_len": divergence.a_len,
            "run_len": divergence.b_len,
        },
        "diverges": divergence.index is not None,
        "report_path": str(out_path),
    }
    print(json.dumps(result, indent=2))
    if args.text:
        print()
        print(format_divergence(divergence, label_a="baseline", label_b="run"))
    return 0


def _add_device_args(p: argparse.ArgumentParser) -> None:
    """Arguments every command that opens a scanner takes."""
    p.add_argument("--model", required=True, help="exact model name, see list-models")
    mock_group = p.add_mutually_exclusive_group()
    mock_group.add_argument("--mock", action="store_true", default=True, help="MockScannerTransport (default, safe)")
    mock_group.add_argument("--real", action="store_true", help="real connected hardware - requires explicit intent")
    p.add_argument(
        "--override-hw-gate",
        action="store_true",
        help="real USB only: unlock a model that is not scan_ready (Scan Lab's Override safety HW gate); "
        "on a film loader that is not scan_ready (OpticFilm 135) this also arms the loader motor. "
        "Stay at the scanner.",
    )
    p.add_argument("--name", default="cli-session")
    p.add_argument("--traceback", action="store_true", help="include a Python traceback in notes on failure")
    p.add_argument(
        "--debug-log", action="store_true", help="write pyopticfilm's DEBUG log to debug.log in the run directory"
    )
    p.add_argument(
        "--save-bulk-in",
        action="store_true",
        help="write every bulk-in payload (calibration strips and image) to bulk_in.bin in the run directory; "
        "large at high dpi",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list-models", help="list known/connected models as JSON").set_defaults(func=cmd_list_models)

    p_scan = sub.add_parser("scan", help="run one Prescan/Scan headlessly, print a JSON result")
    _add_device_args(p_scan)
    p_scan.add_argument("--kind", choices=["prescan", "scan"], default="prescan")
    p_scan.add_argument("--dpi", type=int, default=None, help="default: model's prescan resolution")
    p_scan.add_argument("--apply-calib", action="store_true", default=True)
    p_scan.add_argument("--no-apply-calib", dest="apply_calib", action="store_false")
    p_scan.add_argument("--ai-report", action="store_true", help="also write ai_report.md into the run directory")
    p_scan.add_argument(
        "--frame",
        type=_parse_frame,
        default=0,
        help="film loaders: 0-based frame of the loaded holder, or 'strip' for the whole strip (default: 0); "
        "the holder is loaded first when the driver has not loaded it in this run",
    )
    p_scan.add_argument("--ir", action="store_true", help="also return the infrared plane")
    p_scan.add_argument(
        "--eject-after", action="store_true", help="film loaders: eject the holder after a scan that succeeds"
    )
    p_scan.add_argument(
        "--crop",
        default=None,
        help="normalized crop 'x0,y0,x1,y1' (0..1), scan kind only",
    )
    p_scan.add_argument(
        "--multi-exposure",
        action="store_true",
        help="2-bracket multi-exposure color scan (scan kind only)",
    )
    p_scan.add_argument(
        "--me-long-mode",
        choices=list(ME_LONG_MODES),
        default="adaptive",
        help="ME long pass: frame-adaptive (default) or the model's fixed SilverFast-style value",
    )
    p_scan.add_argument(
        "--n-passes",
        type=int,
        default=1,
        help=f"repeat and stack the short (and, with ME, long) pass this many times, 1-{MAX_N_PASSES} (default: 1)",
    )
    p_scan.add_argument("--align-passes", action="store_true", default=True, help="align repeats before stacking (default)")
    p_scan.add_argument("--no-align-passes", dest="align_passes", action="store_false")
    p_scan.add_argument(
        "--single-pass-exposure",
        type=int,
        default=None,
        help="REG_EXPOSURE override for a single (non-ME) pass; debug only, bypasses clamps",
    )
    p_scan.add_argument(
        "--me-short-exposure",
        type=int,
        default=None,
        help="REG_EXPOSURE override for the ME short pass; debug only, bypasses clamps",
    )
    p_scan.add_argument(
        "--me-long-exposure",
        type=int,
        default=None,
        help="REG_EXPOSURE override for the ME long pass; debug only, bypasses clamps",
    )
    p_scan.add_argument(
        "--save-tiff-dir",
        default=None,
        help="write the resulting image as a 16-bit TIFF into this directory, with an _ir TIFF when it has IR "
        "(human review only, not stored in the run dir)",
    )
    p_scan.set_defaults(func=cmd_scan)

    p_holder = sub.add_parser("holder", help="film loaders: read the holder sensors, or load or eject the holder")
    _add_device_args(p_holder)
    p_holder.add_argument("--action", choices=["status", "load", "eject"], default="status")
    p_holder.set_defaults(func=cmd_holder)

    sub.add_parser("list-runs", help="list recorded runs (RUNS_ROOT) as JSON").set_defaults(func=cmd_list_runs)

    p_compare = sub.add_parser(
        "compare",
        help="diff two recorded runs headlessly (run-browser Compare, no Qt)",
    )
    p_compare.add_argument(
        "--run", default=None, help="run to compare, '<name>/<run_id>' or a path; default: most recent run"
    )
    p_compare.add_argument(
        "--baseline", default=None, help="baseline run, '<name>/<run_id>' or a path; default: the GUI-set baseline"
    )
    p_compare.add_argument("--out", default=None, help="report path; default: <run_dir>/ai_report.md")
    p_compare.add_argument("--text", action="store_true", help="also print the human-readable divergence text")
    p_compare.set_defaults(func=cmd_compare)

    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv[1:])
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
