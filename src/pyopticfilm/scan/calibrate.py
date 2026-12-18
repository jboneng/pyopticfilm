# SPDX-License-Identifier: GPL-3.0-or-later
"""Dark / white / shading calibration and on-disk cache."""

from __future__ import annotations

import base64
import hashlib
import inspect
import json
import os
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np

from pyopticfilm.device.model_8200i import MODEL_8200I
from pyopticfilm.device.protocol import AsicDriver, FilmModel
from pyopticfilm.exceptions import AsicError, CalibrationError, ScanCancelled, ScanError, ScannerStuckError
from pyopticfilm.logging import get_logger
from pyopticfilm.scan.geometry import ScanGeometry, compute_calib_geometry, compute_geometry
from pyopticfilm.scan.pipeline import ImagePipeline

logger = get_logger(__name__)

CACHE_IDENT = "pyopticfilm"
#: v10: GL128 ``afe_gains`` / ``afe_offsets`` hold 0x02-0x04 / 0x05-0x07 (were swapped).
#: v11: entries carry a model/exposure/sensor-register ``fingerprint``.
#: v12: GL128 colour calibration runs with ``0x37=0xC0`` (was the ``0xB0`` readback).
#: v13: GL128 boot sets the ASIC clock (``0x8C``); older tables ran on the power-on clock.
#: v14: GL128 calibrates on the per-model scan clock (8300i SE ``0x0D``, V2 ``0x0C``).
#: v15: GL128 AFE follows SilverFast (optical-black offsets, AD9826 gains); older
#: entries hold offsets pinned at ``0x10``.
#: v16: GL128 LPERIOD follows the window (8200i SE / 8100 V2 shading strips changed).
#: v17: GL128 shading-strip clocks follow the strip width (SE / V2 dark and white strips).
#: v18: GL128 shading strips use SilverFast's ``0x1D`` and white-strip motor table.
#: v19: GL128 AFE probes after a throwaway strip (#124); older gains depended on idle time.
CACHE_VERSION = 22
DARK_SETTLE_S = 0.2
WHITE_SETTLE_S = 0.5
#: Reject host calib when dark is this bright relative to white (lamp leak).
DARK_WHITE_MAX_RATIO = 0.5
#: Rounds of the GL845 white-strip PGA search (measure → solve → re-measure).
AFE_WHITE_GAIN_ROUNDS = 4
#: White counts treated as saturated (the ADC rails just below 65535).
AFE_WHITE_SATURATED = 64000
#: Stop the PGA search when every channel's white p99 is within this of target.
AFE_WHITE_TOLERANCE = 0.03


def _pga_gain(code: int) -> float:
    """AD9826 PGA gain for a 6-bit code (``6 / (6 - 5 * code / 63)``)."""
    return 6.0 / (6.0 - 5.0 * int(code) / 63.0)


def colour_shading_failure_message(reason: str) -> str:
    """User-facing CalibrationError text mapped from ASIC reject reason."""
    text = str(reason).strip() or "ASIC shading validation failed"
    lower = text.lower()
    if "white≈dark" in text or ("white" in lower and "dark" in lower and "≈" in text):
        return f"Colour ASIC shading failed ({text}). Lamp-on white did not rise above dark — check illumination and retry."
    if "dark mean" in lower or "lamp-off" in lower:
        return f"Colour ASIC shading failed ({text}). AFE black level or illumination failed — retry; power-cycle if it persists."
    if "film" in lower:
        return (
            f"Colour ASIC shading failed ({text}). Head is not on the clear home field — ensure the carriage can park at home, then retry."
        )
    if "home" in lower or "park" in lower:
        return f"Colour ASIC shading failed ({text}). Ensure the carriage can park at home, then retry the scan."
    return f"Colour ASIC shading failed ({text}). Retry the scan; power-cycle the scanner if it persists."


def default_cache_path() -> Path:
    return Path.home() / ".cache" / "pyopticfilm" / "calib_v2.json"


def calib_fingerprint(model: object) -> str:
    """Hash of what a cached table depends on besides the scan window.

    Model identity, exposure, the boot registers and the per-scan sensor
    registers: a table measured under different values reads at a different
    level and must not be reused.
    """
    sensor = dict(getattr(model, "sensor_custom_regs", None) or {})
    init = dict(getattr(model, "init_regs", None) or {})
    parts = {
        "name": str(getattr(model, "name", "")),
        "exposure": [getattr(model, "exposure_lperiod", None), getattr(model, "exposure_short", None)],
        "init": sorted((int(a), int(v)) for a, v in init.items()),
        "clock": [
            getattr(model, "asic_clock_boot_0x8c", None),
            getattr(model, "asic_clock_scan_0x8c", None),
        ],
        "sensor": sorted((int(a), int(v)) for a, v in sensor.items()),
    }
    digest = hashlib.sha1(json.dumps(parts, sort_keys=True).encode("utf-8"), usedforsecurity=False)
    return digest.hexdigest()[:16]


def call_search_afe(
    search: Callable[..., object],
    *,
    method: str,
    resolution: int,
    measure: Callable[[object], tuple[float, float, float]] | None,
) -> object:
    """Call an ASIC's ``search_afe`` with whichever kwargs its signature takes.

    GL845's ``search_afe`` takes ``method``/``resolution``/``measure``; GL128's
    is self-contained (``config``/``method`` only) and does its own capture.
    Dispatch on the signature rather than calling the GL845 shape and catching
    ``TypeError`` — a bare except there would also swallow a genuine
    ``TypeError`` raised from inside ``measure()`` or the dichotomy internals
    and misattribute it to the GL128 signature mismatch.
    """
    params = inspect.signature(search).parameters
    if "measure" not in params:
        return search(method=method)
    kwargs: dict[str, object] = {"method": method, "measure": measure}
    if "resolution" in params:
        kwargs["resolution"] = resolution
    return search(**kwargs)


@dataclass
class CalibEntry:
    """One shading result keyed like SANE genesys cache.

    GL128 colour entries carry the packed AHB blob + AFE codes so a later
    process can re-upload without re-measuring strips (SilverFast order: shade
    at home, then feed to film).
    """

    method: str  # transparency | infrared
    resolution: int
    startx: int
    pixels: int
    dark: np.ndarray  # (pixels, 3) uint16
    white: np.ndarray  # (pixels, 3) uint16
    calibrated_at: float = 0.0
    #: True when this entry was produced by GL128 ASIC shading (skip host stretch).
    asic_shading: bool = False
    shading_blob: bytes | None = None
    afe_offsets: tuple[int, int, int] | None = None
    afe_gains: tuple[int, int, int] | None = None
    #: :func:`calib_fingerprint` of the model this was measured on (set by the cache).
    fingerprint: str = ""

    @property
    def has_asic_blob(self) -> bool:
        return bool(self.asic_shading and self.shading_blob and self.afe_offsets is not None and self.afe_gains is not None)

    def matches(
        self,
        *,
        method: str,
        resolution: int,
        startx: int,
        pixels: int,
    ) -> bool:
        return self.method == method and self.resolution == resolution and self.startx == startx and self.pixels == pixels

    def to_dict(self) -> dict:
        payload = {
            "method": self.method,
            "resolution": self.resolution,
            "startx": self.startx,
            "pixels": self.pixels,
            "calibrated_at": self.calibrated_at,
            "asic_shading": self.asic_shading,
            "fingerprint": self.fingerprint,
            "dark": self.dark.astype(np.uint16).ravel().tolist(),
            "white": self.white.astype(np.uint16).ravel().tolist(),
        }
        if self.shading_blob is not None:
            payload["shading_blob_b64"] = base64.b64encode(self.shading_blob).decode("ascii")
        if self.afe_offsets is not None:
            payload["afe_offsets"] = [int(v) for v in self.afe_offsets]
        if self.afe_gains is not None:
            payload["afe_gains"] = [int(v) for v in self.afe_gains]
        return payload

    @classmethod
    def from_dict(cls, data: dict) -> CalibEntry:
        pixels = int(data["pixels"])
        dark = np.asarray(data["dark"], dtype=np.uint16).reshape(pixels, 3)
        white = np.asarray(data["white"], dtype=np.uint16).reshape(pixels, 3)
        blob_b64 = data.get("shading_blob_b64")
        blob = base64.b64decode(blob_b64) if blob_b64 else None
        offs = data.get("afe_offsets")
        gains = data.get("afe_gains")
        return cls(
            method=str(data["method"]),
            resolution=int(data["resolution"]),
            startx=int(data["startx"]),
            pixels=pixels,
            dark=dark,
            white=white,
            calibrated_at=float(data.get("calibrated_at", 0.0)),
            asic_shading=bool(data.get("asic_shading", False)),
            shading_blob=blob,
            afe_offsets=tuple(int(v) for v in offs) if offs is not None else None,
            afe_gains=tuple(int(v) for v in gains) if gains is not None else None,
            fingerprint=str(data.get("fingerprint", "")),
        )


class CalibCache:
    """Versioned JSON cache of shading entries.

    With a ``fingerprint``, lookups only see entries stamped with it and
    :meth:`upsert` stamps new entries; other models' entries stay in the file.

    Unless ``reuse_saved`` is set, entries loaded from the file (earlier
    sessions) are kept for the file but never returned by :meth:`find`: the
    lamp, sensor temperature, or even the scanner itself may have changed
    since, and GL128 units all report the same USB serial, so nothing on the
    wire tells one unit from another. Each session measures once per window.

    ``max_saved_age_s`` bounds that reuse: with ``reuse_saved`` set, an entry from
    the file is returned only if it was measured at most that many seconds ago
    (``calibrated_at``). Entries measured in this session are always returned.
    """

    def __init__(
        self,
        path: Path | None = None,
        *,
        fingerprint: str | None = None,
        reuse_saved: bool = False,
        max_saved_age_s: float | None = None,
    ) -> None:
        self.path = path or default_cache_path()
        self.fingerprint = fingerprint
        self.reuse_saved = reuse_saved
        self.max_saved_age_s = max_saved_age_s
        self.entries: list[CalibEntry] = []
        #: ``id()`` of entries that came from the file rather than this session.
        self._saved: set[int] = set()

    def _same_model(self, entry: CalibEntry) -> bool:
        return self.fingerprint is None or entry.fingerprint == self.fingerprint

    def _visible(self, entry: CalibEntry) -> bool:
        if not self._same_model(entry):
            return False
        if id(entry) not in self._saved:
            return True
        if not self.reuse_saved:
            return False
        limit = self.max_saved_age_s
        return limit is None or 0.0 <= time.time() - float(entry.calibrated_at) <= limit

    def load(self) -> bool:
        if not self.path.exists():
            self.entries = []
            return False
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Ignoring unreadable calib cache at %s: %s", self.path, exc)
            self.entries = []
            return False
        if not isinstance(raw, dict) or raw.get("ident") != CACHE_IDENT or raw.get("version") != CACHE_VERSION:
            logger.warning("Ignoring incompatible calib cache at %s", self.path)
            self.entries = []
            return False
        entries = raw.get("entries", [])
        if not isinstance(entries, list):
            logger.warning("Ignoring calib cache at %s: 'entries' is not a list", self.path)
            self.entries = []
            return False
        # One damaged entry must not stop the scanner from opening: skip it (the
        # next save drops it) and remeasure that window when it is scanned.
        self.entries = []
        for index, data in enumerate(entries):
            try:
                self.entries.append(CalibEntry.from_dict(data))
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                logger.warning("Skipping damaged calib cache entry %d in %s: %s", index, self.path, exc)
        self._saved = {id(e) for e in self.entries}
        logger.info(
            "Loaded %d calib entr(y/ies) from %s%s",
            len(self.entries),
            self.path,
            "" if self.reuse_saved else " (earlier sessions: not reused)",
        )
        return True

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "ident": CACHE_IDENT,
            "version": CACHE_VERSION,
            "entries": [e.to_dict() for e in self.entries],
        }
        tmp_path = self.path.with_suffix(".tmp")
        tmp_path.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(tmp_path, self.path)
        logger.info("Wrote calib cache %s (%d entries)", self.path, len(self.entries))

    def find(
        self,
        *,
        method: str,
        resolution: int,
        startx: int,
        pixels: int,
    ) -> CalibEntry | None:
        for entry in self.entries:
            if self._visible(entry) and entry.matches(
                method=method, resolution=resolution, startx=startx, pixels=pixels
            ):
                return entry
        return None

    def upsert(self, entry: CalibEntry) -> None:
        if self.fingerprint is not None:
            entry.fingerprint = self.fingerprint
        # Replace this model's entry for the window, saved or not, so the file
        # keeps one entry per window instead of one per session.
        self.entries = [
            e
            for e in self.entries
            if not self._same_model(e)
            or not e.matches(
                method=entry.method,
                resolution=entry.resolution,
                startx=entry.startx,
                pixels=entry.pixels,
            )
        ]
        self._saved &= {id(e) for e in self.entries}
        self.entries.append(entry)

    def clear(self) -> None:
        self.entries = []
        self._saved = set()
        if self.path.exists():
            self.path.unlink()
            logger.info("Cleared calibration cache %s", self.path)


class Calibrator:
    """Acquire dark/white averages and manage the on-disk cache."""

    def __init__(
        self,
        asic: AsicDriver | None = None,
        *,
        cache_path: Path | None = None,
        model: FilmModel = MODEL_8200I,
        reuse_saved: bool = False,
    ) -> None:
        self.asic = asic
        self.model = model
        self.cache = CalibCache(
            cache_path, fingerprint=calib_fingerprint(model), reuse_saved=reuse_saved
        )
        self.cache.load()
        self.pipeline = ImagePipeline(model)
        self._active: CalibEntry | None = None
        #: The scan's cancel event while :meth:`run` measures (checked before each capture).
        self._cancel: threading.Event | None = None
        #: Entry whose AHB blob is currently loaded in ASIC DVDSET RAM (may lag
        #: ``_active`` when :meth:`find_for_scan` points at a different window).
        self._loaded_asic_shading: CalibEntry | None = None
        #: GL128: after ASIC shading upload, skip host dark/white stretch on scan.
        self.prefer_asic_shading = False

    @property
    def cache_path(self) -> Path | None:
        return self.cache.path

    def should_apply_host_calib(self) -> bool:
        """False when the active entry is ASIC-shading (or prefer flag + ready)."""
        if self._active is not None and self._active.asic_shading:
            return False
        if not self.prefer_asic_shading:
            return True
        asic = self.asic
        return not bool(asic is not None and getattr(asic, "asic_shading_ready", False))

    def load(self) -> bool:
        return self.cache.load()

    def clear(self) -> None:
        self.cache.clear()
        self._active = None
        self._loaded_asic_shading = None

    def find_for_scan(
        self,
        *,
        method: str,
        geometry: ScanGeometry,
    ) -> CalibEntry | None:
        entry = self.cache.find(
            method=method,
            resolution=geometry.resolution,
            startx=geometry.startx,
            pixels=geometry.pixels,
        )
        # Dummy v1 ASIC markers (no blob) are not usable — treat as miss.
        if entry is not None and entry.asic_shading and not entry.has_asic_blob:
            logger.info(
                "Ignoring ASIC calib marker without shading blob dpi=%d",
                geometry.resolution,
            )
            entry = None
        self._active = entry
        return entry

    @contextmanager
    def _stationary_motor(self) -> Iterator[None]:
        """Disarm GL128 motor moves for AFE/shading; restore previous arm state."""
        asic = self.asic
        if asic is None or not hasattr(asic, "_motor_moves_enabled"):
            yield
            return
        prev = bool(asic._motor_moves_enabled)
        asic._motor_moves_enabled = False
        try:
            yield
        finally:
            asic._motor_moves_enabled = prev

    def _asic_dpi(self, resolution: int) -> int:
        """ASIC dpi for ``resolution`` (GL128 floors at 600)."""
        asic_dpi_for = getattr(self.model, "asic_dpi_for", None)
        return int(asic_dpi_for(resolution)) if callable(asic_dpi_for) else int(resolution)

    def _afe_timing_matches(self, searched_dpi: int | None, scan_dpi: int) -> bool:
        """Whether AFE codes searched at ``searched_dpi`` may be reused at ``scan_dpi``.

        A model with ``afe_timing_key(resolution)`` (OpticFilm 135i) compares
        those keys; the others use the GL128 flatbed rule.
        """
        if searched_dpi is None:
            return False
        key_fn = getattr(self.model, "afe_timing_key", None)
        if callable(key_fn):
            return key_fn(int(searched_dpi)) == key_fn(int(scan_dpi))
        from pyopticfilm.scan.calib_gl128 import afe_timing_matches

        return afe_timing_matches(searched_dpi, scan_dpi)

    def _ensure_at_home(self) -> None:
        assert self.asic is not None
        if getattr(self.asic, "is_at_home", lambda: True)():
            return
        home = getattr(self.asic, "home", None)
        if not callable(home):
            raise CalibrationError("Carriage not at home and home() unavailable")
        logger.info("GL128 shading: carriage off home — parking before measure/apply")
        home()

    def apply_colour_asic_shading(self, entry: CalibEntry) -> None:
        """Re-upload a cached AHB blob + AFE (no strip re-acquire)."""
        if self.asic is None:
            raise CalibrationError("Calibrator has no ASIC handle")
        if not entry.has_asic_blob:
            raise CalibrationError("Calib entry has no ASIC shading blob")
        assert entry.shading_blob is not None
        assert entry.afe_offsets is not None and entry.afe_gains is not None
        from pyopticfilm.scan.calib_gl128 import AfeFrontend

        with self._stationary_motor():
            self._ensure_at_home()
            fe = AfeFrontend(offsets=entry.afe_offsets, gains=entry.afe_gains)
            apply = getattr(self.asic, "apply_frontend", None)
            if callable(apply):
                apply(fe)
            self.asic.last_afe = fe  # type: ignore[attr-defined]
            self.asic.last_afe_dpi = self._asic_dpi(entry.resolution)  # type: ignore[attr-defined]
            self.asic.last_afe_method = "transparency"  # type: ignore[attr-defined]
            upload = getattr(self.asic, "upload_shading_table", None)
            if not callable(upload):
                raise CalibrationError("ASIC has no upload_shading_table")
            upload(entry.shading_blob)
            self.asic.asic_shading_ready = True  # type: ignore[attr-defined]
        self.prefer_asic_shading = True
        self._active = entry
        self._loaded_asic_shading = entry
        logger.info(
            "GL128 applied cached ASIC shading dpi=%d blob=%d bytes",
            entry.resolution,
            len(entry.shading_blob),
        )

    def measure_colour_asic_shading(self, geometry: ScanGeometry, *, research_afe: bool = False) -> CalibEntry:
        """AFE + dark/white at home; save blob. Retries once after re-home on film-like fail.

        Colour AFE codes from earlier in the session are reused when they were
        measured under this resolution's AFE strip timing (ME long-pass
        remeasure, a dpi change within the same timing regime). Codes from an
        infrared search (``last_afe_method``) are never reused: after a colour +
        IR scan ``last_afe`` holds the IR codes, whatever the current scan
        method is.
        ``research_afe`` always runs a new search (``calibrate(force=True)``).
        """
        if self.asic is None:
            raise CalibrationError("Calibrator has no ASIC handle")
        search = getattr(self.asic, "search_afe", None)
        shade = getattr(self.asic, "run_asic_shading", None)
        if not callable(shade):
            raise CalibrationError("ASIC has no run_asic_shading")
        scan_dpi = self._asic_dpi(geometry.resolution)
        last_reason = "unknown"
        for attempt in range(2):
            with self._stationary_motor():
                self._ensure_at_home()
                last_afe = getattr(self.asic, "last_afe", None)
                reuse_afe = (
                    not (research_afe and attempt == 0)
                    and last_afe is not None
                    and getattr(self.asic, "last_afe_method", None) == "transparency"
                    and self._afe_timing_matches(getattr(self.asic, "last_afe_dpi", None), scan_dpi)
                )
                if callable(search) and not reuse_afe:
                    logger.info("GL128 running stationary AFE search (attempt %d)", attempt + 1)
                    search(method="transparency", resolution=geometry.resolution)
                elif reuse_afe:
                    logger.info(
                        "GL128 reusing colour AFE codes for dpi=%d shading remesure (attempt %d)",
                        geometry.resolution,
                        attempt + 1,
                    )
                logger.info(
                    "GL128 measuring ASIC shading dpi=%d window=%d..%d dpiset=%d (attempt %d)",
                    geometry.resolution,
                    geometry.pixel_startx,
                    geometry.pixel_endx,
                    geometry.register_dpiset,
                    attempt + 1,
                )
                blob = shade(
                    resolution=geometry.resolution,
                    method="transparency",
                    strpixel=geometry.pixel_startx,
                    endpixel=geometry.pixel_endx,
                    dpiset=geometry.register_dpiset,
                )
            ready = bool(getattr(self.asic, "asic_shading_ready", False))
            if ready:
                last_afe = getattr(self.asic, "last_afe", None)
                if last_afe is None:
                    raise CalibrationError("ASIC shading ready but last_afe missing")
                entry = CalibEntry(
                    method="transparency",
                    resolution=geometry.resolution,
                    startx=geometry.startx,
                    pixels=geometry.pixels,
                    dark=np.zeros((geometry.pixels, 3), dtype=np.uint16),
                    white=np.full((geometry.pixels, 3), 65535, dtype=np.uint16),
                    calibrated_at=time.time(),
                    asic_shading=True,
                    shading_blob=bytes(blob),
                    afe_offsets=tuple(int(v) for v in last_afe.offsets),
                    afe_gains=tuple(int(v) for v in last_afe.gains),
                )
                self.cache.upsert(entry)
                self.cache.save()
                self._active = entry
                self._loaded_asic_shading = entry
                self.prefer_asic_shading = True
                logger.info(
                    "GL128 ASIC shading measured dpi=%d blob=%d bytes",
                    geometry.resolution,
                    len(entry.shading_blob or b""),
                )
                return entry
            if getattr(self.asic, "last_color_shading_host_ok", False) is True:
                last_afe = getattr(self.asic, "last_afe", None)
                if last_afe is None:
                    raise CalibrationError("Host shading fallback missing last_afe")
                dark_cols = getattr(self.asic, "last_host_calib_dark", None) or []
                white_cols = getattr(self.asic, "last_host_calib_white", None) or []
                if len(dark_cols) < 8 or len(white_cols) < 8:
                    raise CalibrationError("Host shading fallback missing strip columns")
                dark_arr = np.asarray(dark_cols, dtype=np.uint16)
                white_arr = np.asarray(white_cols, dtype=np.uint16)
                need = int(geometry.pixels)
                if dark_arr.shape[0] < need:
                    pad = need - dark_arr.shape[0]
                    dark_arr = np.vstack([dark_arr, np.repeat(dark_arr[-1:], pad, axis=0)])
                    white_arr = np.vstack([white_arr, np.repeat(white_arr[-1:], pad, axis=0)])
                else:
                    dark_arr = dark_arr[:need]
                    white_arr = white_arr[:need]
                entry = CalibEntry(
                    method="transparency",
                    resolution=geometry.resolution,
                    startx=geometry.startx,
                    pixels=geometry.pixels,
                    dark=dark_arr,
                    white=white_arr,
                    calibrated_at=time.time(),
                    asic_shading=False,
                    shading_blob=None,
                    afe_offsets=tuple(int(v) for v in last_afe.offsets),
                    afe_gains=tuple(int(v) for v in last_afe.gains),
                )
                self.cache.upsert(entry)
                self.cache.save()
                self._active = entry
                self._loaded_asic_shading = None
                self.prefer_asic_shading = False
                logger.info(
                    "GL128 host dark/white calib dpi=%d pixels=%d (ASIC DVDSET off)",
                    geometry.resolution,
                    need,
                )
                return entry
            last_reason = str(getattr(self.asic, "last_color_shading_reject_reason", None) or "ASIC shading validation failed")
            if attempt == 0:
                logger.warning(
                    "GL128 colour shading rejected (%s) — re-homing and retrying once",
                    last_reason,
                )
                home = getattr(self.asic, "home", None)
                if callable(home):
                    # Temporarily need motor for home; stationary context already exited.
                    prev = bool(getattr(self.asic, "_motor_moves_enabled", True))
                    self.asic._motor_moves_enabled = True  # type: ignore[attr-defined]
                    try:
                        home()
                    finally:
                        self.asic._motor_moves_enabled = prev  # type: ignore[attr-defined]

        raise CalibrationError(colour_shading_failure_message(last_reason))

    def _asic_shading_matches(self, entry: CalibEntry) -> bool:
        """True when DVDSET RAM already holds this entry's table (same window)."""
        if not getattr(self.asic, "asic_shading_ready", False):
            return False
        loaded = self._loaded_asic_shading
        if loaded is None or not loaded.has_asic_blob:
            return False
        # Narrower stale tables (e.g. 1200→2400) leave END-side columns black
        # under DVDSET; never treat a different resolution/width as ready.
        return (
            loaded.resolution == entry.resolution
            and loaded.startx == entry.startx
            and loaded.pixels == entry.pixels
            and loaded.shading_blob == entry.shading_blob
        )

    def ensure_colour_asic_shading(self, geometry: ScanGeometry) -> CalibEntry:
        """Apply cached blob if present; otherwise measure at home (SF order)."""
        hit = self.find_for_scan(method="transparency", geometry=geometry)
        if hit is not None and hit.has_asic_blob:
            if self._asic_shading_matches(hit):
                self.prefer_asic_shading = True
                self._active = hit
            else:
                self.apply_colour_asic_shading(hit)
            return hit
        if (
            hit is not None
            and not hit.asic_shading
            and hit.afe_offsets is not None
            and hit.afe_gains is not None
            and hit.dark is not None
            and hit.white is not None
        ):
            from pyopticfilm.scan.calib_gl128 import AfeFrontend

            if self.asic is not None:
                fe = AfeFrontend(offsets=hit.afe_offsets, gains=hit.afe_gains)
                apply = getattr(self.asic, "apply_frontend", None)
                if callable(apply):
                    apply(fe)
                self.asic.last_afe = fe  # type: ignore[attr-defined]
                self.asic.last_afe_dpi = self._asic_dpi(hit.resolution)  # type: ignore[attr-defined]
                self.asic.last_afe_method = "transparency"  # type: ignore[attr-defined]
                self.asic.asic_shading_ready = False  # type: ignore[attr-defined]
            self.prefer_asic_shading = False
            self._active = hit
            self._loaded_asic_shading = None
            logger.info(
                "GL128 using cached host dark/white calib dpi=%d",
                geometry.resolution,
            )
            return hit
        return self.measure_colour_asic_shading(geometry)

    def measure_ir_host_flatten(self, geometry: ScanGeometry) -> bool:
        """GL128 IR: AFE search + IR white strip at home, before the IR pass.

        IR never arms DVDSET, so the white profile feeds the host flatten in
        the session's IR plane. The IR AFE codes are kept only when that profile
        validates; otherwise the colour AFE codes are restored and the IR pass
        falls back to the per-image flatten. Returns ``ir_host_flatten_ready``.
        """
        asic = self.asic
        if asic is None:
            return False
        search = getattr(asic, "search_afe", None)
        shade = getattr(asic, "run_asic_shading", None)
        if not callable(search) or not callable(shade):
            return False
        colour_afe = getattr(asic, "last_afe", None)
        colour_afe_dpi = getattr(asic, "last_afe_dpi", None)
        colour_afe_method = getattr(asic, "last_afe_method", None)
        reason = None
        try:
            with self._stationary_motor():
                self._ensure_at_home()
                logger.info("GL128 running stationary IR AFE search dpi=%d", geometry.resolution)
                search(method="infrared", resolution=geometry.resolution)
                shade(
                    resolution=geometry.resolution,
                    method="infrared",
                    strpixel=geometry.pixel_startx,
                    endpixel=geometry.pixel_endx,
                    dpiset=geometry.register_dpiset,
                )
        except ScannerStuckError:
            # Not an IR-calibration problem: the scanner needs a power-cycle, and
            # carrying on would start feeding with the motor stuck.
            raise
        except (AsicError, CalibrationError, ScanError) as exc:
            reason = str(exc)
        ready = reason is None and bool(getattr(asic, "ir_host_flatten_ready", False))
        if not ready:
            asic.ir_host_flatten_ready = False  # type: ignore[attr-defined]
            asic.last_ir_host_white = None  # type: ignore[attr-defined]
            if colour_afe is not None:
                apply = getattr(asic, "apply_frontend", None)
                if callable(apply):
                    apply(colour_afe)
                asic.last_afe = colour_afe  # type: ignore[attr-defined]
                asic.last_afe_dpi = colour_afe_dpi  # type: ignore[attr-defined]
                asic.last_afe_method = colour_afe_method  # type: ignore[attr-defined]
            logger.warning(
                "GL128 IR calibration unavailable (%s); IR pass uses colour AFE codes "
                "and the per-image flatten",
                reason or "IR white profile rejected",
            )
        return ready

    def _gl128_infrared_entry(self, geometry: ScanGeometry) -> CalibEntry:
        """Public GL128 IR calibration: :meth:`measure_ir_host_flatten`, as a :class:`CalibEntry`.

        The entry reports the IR white profile (IR dark terms are 0) and the IR
        AFE codes. It is not cached; every IR pass re-measures before it scans.
        """
        if not self.measure_ir_host_flatten(geometry):
            raise CalibrationError(
                "GL128 infrared calibration failed (IR AFE search or IR white strip "
                "rejected); see the log. IR scans fall back to the per-image flatten."
            )
        pixels = int(geometry.pixels)
        white = np.zeros((pixels, 3), dtype=np.uint16)
        profile = list(getattr(self.asic, "last_ir_host_white", None) or [])[:pixels]
        if profile:
            white[: len(profile)] = np.asarray(profile, dtype=np.uint16)[:, None]
        afe = getattr(self.asic, "last_afe", None)
        return CalibEntry(
            method="infrared",
            resolution=int(geometry.resolution),
            startx=int(geometry.startx),
            pixels=pixels,
            dark=np.zeros((pixels, 3), dtype=np.uint16),
            white=white,
            calibrated_at=time.time(),
            afe_offsets=None if afe is None else tuple(afe.offsets),
            afe_gains=None if afe is None else tuple(afe.gains),
        )

    def _apply_host_afe(self, entry: CalibEntry) -> None:
        """Re-apply cached FE codes so image configure matches the calib strips."""
        if self.asic is None:
            return
        if entry.afe_offsets is None or entry.afe_gains is None:
            return
        apply = getattr(self.asic, "apply_afe_frontend", None)
        if callable(apply):
            from pyopticfilm.scan.calib_gl128 import AfeFrontend

            apply(
                AfeFrontend(offsets=entry.afe_offsets, gains=entry.afe_gains),
                method=entry.method,
                resolution=entry.resolution,
            )
            return
        # GL845 also accepts last_* + apply_frontend_for_scan.
        if hasattr(self.asic, "last_afe_gains"):
            self.asic.last_afe_gains = entry.afe_gains  # type: ignore[attr-defined]
            self.asic.last_afe_offsets = entry.afe_offsets  # type: ignore[attr-defined]
            apply_fe = getattr(self.asic, "apply_frontend_for_scan", None)
            if callable(apply_fe):
                apply_fe(resolution=entry.resolution, method=entry.method)

    def ensure_host_calib(
        self,
        geometry: ScanGeometry,
        *,
        method: str = "transparency",
        mode: str = "color",
        cancel: threading.Event | None = None,
    ) -> CalibEntry:
        """Genesys path: cached host dark/white, or measure via :meth:`run`.

        Never calls :meth:`ensure_colour_asic_shading` (SE / GL128 only). ``cancel`` stops a
        measurement at its next capture.
        """
        if method not in {"transparency", "infrared"}:
            raise ValueError(f"Unsupported method {method!r}")
        if mode not in {"color", "infrared"}:
            raise ValueError(f"Unsupported mode {mode!r}")
        hit = self.find_for_scan(method=method, geometry=geometry)
        if hit is not None and not hit.asic_shading:
            self.prefer_asic_shading = False
            self._active = hit
            self._apply_host_afe(hit)
            logger.info(
                "Using cached host calib method=%s dpi=%d pixels=%d",
                method,
                geometry.resolution,
                geometry.pixels,
            )
            return hit
        return self.run(
            resolution=geometry.resolution,
            mode=mode,
            geometry=geometry,
            cancel=cancel,
        )

    def upload_asic_shading(
        self,
        geometry: ScanGeometry,
        *,
        method: str = "transparency",
    ) -> None:
        """Measure or apply colour ASIC shading for ``geometry``."""
        if method != "transparency":
            return
        self.ensure_colour_asic_shading(geometry)

    def run(
        self,
        *,
        resolution: int = 1800,
        mode: str = "color",
        force: bool = False,
        area: tuple[float, float, float, float] | None = None,
        geometry: ScanGeometry | None = None,
        cancel: threading.Event | None = None,
    ) -> CalibEntry:
        """Run dark (if color) + white shading for ``resolution`` / ``mode``.

        ``cancel`` stops the calibration at its next capture, or during one. Without it, a
        Stop pressed during a calibration waited for the whole calibration (about a minute
        at 3600 dpi on the 7600i v2).
        """
        self._cancel = cancel
        try:
            return self._run(resolution=resolution, mode=mode, force=force, area=area, geometry=geometry)
        finally:
            self._cancel = None

    def _run(
        self,
        *,
        resolution: int,
        mode: str,
        force: bool,
        area: tuple[float, float, float, float] | None,
        geometry: ScanGeometry | None,
    ) -> CalibEntry:
        if self.asic is None:
            raise CalibrationError("Calibrator has no ASIC handle")
        if mode == "gray":
            raise ValueError("Grayscale calibration is not implemented")
        if mode not in {"color", "infrared"}:
            raise ValueError(f"Unsupported mode {mode!r}")

        method = "infrared" if mode == "infrared" else "transparency"
        # Match scan geometry keys so apply is 1:1 for full-TA (or given area).
        scan_geo = geometry if geometry is not None else compute_geometry(resolution, model=self.model, area=area)
        resolution = scan_geo.resolution
        if method == "infrared" and getattr(self.model, "asic", "") == "GL128":
            # GL128 IR is the calibration every IR scan runs before its IR pass
            # (IR AFE + IR white strip). It is never cached: the IR pass re-measures.
            return self._gl128_infrared_entry(scan_geo)
        existing = self.cache.find(
            method=method,
            resolution=resolution,
            startx=scan_geo.startx,
            pixels=scan_geo.pixels,
        )
        if existing is not None and not force and (not existing.asic_shading or existing.has_asic_blob):
            logger.info(
                "Using cached calib method=%s dpi=%d pixels=%d",
                method,
                resolution,
                scan_geo.pixels,
            )
            self._active = existing
            if (
                existing.has_asic_blob
                and method == "transparency"
                and not getattr(self.asic, "asic_shading_ready", False)
            ):
                self.apply_colour_asic_shading(existing)
            return existing

        if not self.asic._initialized:
            self.asic.init()

        from pyopticfilm.scan.session import create_session

        session = create_session(self.asic, self.model)
        calib_geo = self._calib_geometry_for(scan_geo, method=method)

        self.asic.set_scan_method(method)

        is_gl128 = getattr(self.model, "asic", "") == "GL128"

        # SE colour: measure (or force re-measure) at home; persist blob+AFE.
        if is_gl128 and method == "transparency":
            if force:
                return self.measure_colour_asic_shading(scan_geo, research_afe=True)
            return self.ensure_colour_asic_shading(scan_geo)

        # Genesys / non-GL128: AFE search before dark/white strips.
        # OpticFilm ADI FESET uses table defaults (SANE skip). When dichotomy
        # applies, measure strip means via a stationary capture.
        search = getattr(self.asic, "search_afe", None)
        if callable(search):
            measure = None
            applicable = getattr(self.asic, "afe_dichotomy_applicable", None)
            if callable(applicable) and applicable():

                def measure(fe: object) -> tuple[float, float, float]:
                    avg = self._capture_average(
                        session,
                        calib_geo,
                        method=method,
                        lamp_on=True,
                        start_motor=False,
                        settle_s=0.05,
                        label="afe",
                    )
                    return (
                        float(avg[:, 0].mean()),
                        float(avg[:, 1].mean()),
                        float(avg[:, 2].mean()),
                    )

            call_search_afe(search, method=method, resolution=resolution, measure=measure)

        def _safe_home() -> None:
            """GL845 repark; SE has no reverse-home — noop only when already home."""
            if is_gl128:
                try:
                    if self.asic.is_at_home():
                        return
                except Exception:  # noqa: BLE001, S110
                    pass
                logger.debug("SE calib: skip home (no capture-proven reverse-home)")
                return
            self.asic.home()

        white_target = getattr(self.model, "afe_white_target", None)
        if white_target is not None and not is_gl128:
            self._search_white_gains(
                session,
                calib_geo,
                method=method,
                target=float(white_target),
                safe_home=_safe_home,
            )

        ir_dark = getattr(self.model, "asic", "") == "GL845"
        if mode == "infrared" and not ir_dark:
            dark = np.zeros((scan_geo.pixels, 3), dtype=np.uint16)
            logger.info("IR calib: skipping dark (genesys behaviour)")
        else:
            dark = self._capture_average(
                session,
                self._dark_geometry_for(scan_geo, calib_geo, method=method),
                method=method,
                lamp_on=False,
                start_motor=False,
                settle_s=DARK_SETTLE_S,
                label="dark",
                reduce="mean",
            )
            _safe_home()

        white = self._capture_average(
            session,
            calib_geo,
            method=method,
            lamp_on=True,
            # SE shading stays put; GL845 white strip may use a short feed.
            start_motor=not is_gl128,
            settle_s=WHITE_SETTLE_S,
            label="white",
        )
        _safe_home()

        if (mode != "infrared" or ir_dark) and not is_gl128:
            dark_mean = float(dark.mean())
            white_mean = float(white.mean())
            if dark_mean > DARK_WHITE_MAX_RATIO * white_mean:
                raise CalibrationError(
                    f"Dark capture is not dark (dark mean {dark_mean:.0f} vs white "
                    f"{white_mean:.0f}); the lamp stayed on during the dark capture"
                )

        afe_offsets = getattr(self.asic, "last_afe_offsets", None)
        afe_gains = getattr(self.asic, "last_afe_gains", None)
        if afe_offsets is None:
            last = getattr(self.asic, "last_afe", None)
            if last is not None:
                afe_offsets = tuple(int(v) for v in last.offsets)
                afe_gains = tuple(int(v) for v in last.gains)

        entry = CalibEntry(
            method=method,
            resolution=resolution,
            startx=scan_geo.startx,
            pixels=scan_geo.pixels,
            dark=dark,
            white=white,
            calibrated_at=time.time(),
            asic_shading=False,
            afe_offsets=tuple(int(v) for v in afe_offsets) if afe_offsets else None,
            afe_gains=tuple(int(v) for v in afe_gains) if afe_gains else None,
        )
        self.cache.upsert(entry)
        self.cache.save()
        self._active = entry
        self.prefer_asic_shading = False
        logger.info(
            "Calib done method=%s dpi=%d dark_mean=%.0f white_mean=%.0f afe_gains=%s",
            method,
            resolution,
            float(dark.mean()),
            float(white.mean()),
            entry.afe_gains,
        )
        return entry

    def _dark_geometry_for(
        self, scan_geo: ScanGeometry, calib_geo: ScanGeometry, *, method: str
    ) -> ScanGeometry:
        """Taller strip for the dark reference when the model asks for more lines.

        Read noise left in a per-column dark average repeats on every image line
        (offset-type column banding). Lamp off, so the extra travel is harmless.
        """
        from pyopticfilm.scan.geometry import MM_PER_INCH

        lines = int(getattr(self.model, "calib_dark_lines", 0) or 0)
        if lines <= calib_geo.lines:
            return calib_geo
        asic_fn = getattr(self.model, "asic_dpi_for", None)
        asic_dpi = int(asic_fn(scan_geo.resolution)) if callable(asic_fn) else scan_geo.resolution
        return self._calib_geometry_for(
            scan_geo, method=method, height_mm=lines * MM_PER_INCH / asic_dpi
        )

    def _calib_geometry_for(
        self, scan_geo: ScanGeometry, *, method: str, height_mm: float | None = None
    ) -> ScanGeometry:
        """Calibration strip geometry whose columns match ``scan_geo`` 1:1."""
        from pyopticfilm.device.sensor_lookup import dummy_pixel_for, exposure_lperiod_for

        resolution = scan_geo.resolution
        calib_geo = compute_calib_geometry(resolution, model=self.model, height_mm=height_mm)
        # Force the calib strip to match scan startx/pixels so shading applies
        # 1:1. Everything else — line count, stagger, oversampling — stays as
        # the calibration geometry computed it. USB calib depth stays 16-bit
        # even when the image stream is 8-bit (GL128).
        calib_depth = int(getattr(self.model, "usb_calib_depth", calib_geo.depth))
        return replace(
            calib_geo,
            pixels=scan_geo.pixels,
            startx=scan_geo.startx,
            pixel_startx=scan_geo.pixel_startx,
            pixel_endx=scan_geo.pixel_endx,
            optical_pixels=scan_geo.optical_pixels,
            output_pixel_offset=scan_geo.output_pixel_offset,
            depth=calib_depth,
            line_bytes=scan_geo.pixels * calib_geo.channels * (calib_depth // 8),
            disable_buffer_full_move=True,
            exposure_lperiod=exposure_lperiod_for(self.model, resolution, method=method),
            dummy_pixel=dummy_pixel_for(self.model, resolution),
        )

    def _search_white_gains(
        self,
        session: object,
        geometry: ScanGeometry,
        *,
        method: str,
        target: float,
        safe_home: Callable[[], None],
    ) -> None:
        """Set AD9826 PGA codes so the white strip's bright columns land at ``target``.

        SANE skips coarse gain for ADI FESET and leaves the table codes, which
        on the 7600i v2 saturate blue on the open light path while red has
        headroom. Uses ``gain = 6 / (6 - 5 * code / 63)``; a saturated channel
        is backed off by a fixed step because its true level is unknown.
        """
        assert self.asic is not None
        from pyopticfilm.scan.calib_gl128 import AFE_GAIN_MAX, AfeFrontend

        gains = list(self.asic.last_afe_gains or (0, 0, 0))
        offsets = tuple(self.asic.last_afe_offsets or (0, 0, 0))
        for round_idx in range(AFE_WHITE_GAIN_ROUNDS):
            self.asic.apply_afe_frontend(
                AfeFrontend(offsets=offsets, gains=tuple(gains)),  # type: ignore[arg-type]
                method=method,
                resolution=geometry.resolution,
            )
            if method == "infrared" and getattr(self.model, "asic", "") != "GL845":
                dark = np.zeros(3)
            else:
                dark = self._capture_average(
                    session, geometry, method=method, lamp_on=False,
                    start_motor=False, settle_s=DARK_SETTLE_S, label="afe dark",
                ).mean(axis=0)
                # Line capture steps the motor even without a feed start; the
                # white feed must begin at home or it lands on the holder edge.
                safe_home()
            white = self._capture_average(
                session, geometry, method=method, lamp_on=True,
                start_motor=True, settle_s=WHITE_SETTLE_S, label="afe white",
            )
            safe_home()
            peak = np.percentile(white.astype(np.float64), 99.0, axis=0)
            new_gains = []
            for c in range(3):
                code = gains[c]
                current = _pga_gain(code)
                if peak[c] >= AFE_WHITE_SATURATED:
                    wanted = current * 0.75
                else:
                    wanted = current * (target - dark[c]) / max(1.0, peak[c] - dark[c])
                wanted = min(6.0, max(1.0, wanted))
                new_gains.append(max(0, min(AFE_GAIN_MAX, round(75.6 * (1.0 - 1.0 / wanted)))))
            logger.info(
                "AFE white search %s round %d: gains=%s p99=%s dark=%s → %s",
                method,
                round_idx,
                tuple(gains),
                tuple(int(v) for v in peak),
                tuple(int(v) for v in dark),
                tuple(new_gains),
            )
            # One PGA code is ~1-2% here; stop once every channel is close
            # rather than flip-flopping between neighbouring codes.
            settled = all(
                abs(peak[c] - target) <= AFE_WHITE_TOLERANCE * target for c in range(3)
            )
            if new_gains == gains or settled:
                break
            gains = new_gains
        self.asic.apply_afe_frontend(
            AfeFrontend(offsets=offsets, gains=tuple(gains)),  # type: ignore[arg-type]
            method=method,
            resolution=geometry.resolution,
        )

    def _capture_average(
        self,
        session: object,
        geometry: ScanGeometry,
        *,
        method: str,
        lamp_on: bool,
        start_motor: bool,
        settle_s: float,
        label: str,
        reduce: str = "median",
    ) -> np.ndarray:
        assert self.asic is not None
        from pyopticfilm.scan.session import ScanSession

        assert isinstance(session, ScanSession)  # Gl128ScanSession is a subclass
        cancel = self._cancel
        if cancel is not None and cancel.is_set():
            raise ScanCancelled("cancelled during calibration")
        self.asic.set_scan_method(method)
        if lamp_on:
            self.asic.lamp_on()
        else:
            self.asic.lamp_off()
        time.sleep(settle_s)

        raw = session.acquire_raw(
            geometry,
            method=method,
            lamp_on=lamp_on,
            start_motor=start_motor,
            cancel=cancel,
        )
        # Raw linear columns: the film-base stretch would lift dark to white's peak.
        rgb = self.pipeline.assemble(raw, geometry, expose_base=False)
        # Median rejects dust on light strips; mean is the efficient estimator
        # for a dark frame (pure noise, ~1.25x lower than the median).
        avg = (np.mean if reduce == "mean" else np.median)(rgb.astype(np.float32), axis=0)
        out = np.clip(np.rint(avg), 0, 65535).astype(np.uint16)
        logger.info(
            "%s calib average shape=%s mean=%.1f",
            label,
            out.shape,
            float(out.mean()),
        )
        return out
