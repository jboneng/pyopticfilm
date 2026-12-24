# SPDX-License-Identifier: GPL-3.0-or-later
"""High-level scanner façade."""

from __future__ import annotations

import inspect
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal, Self

from pyopticfilm.advanced import AdvancedRegisters
from pyopticfilm.asic.gl843_v1 import Gl843V1
from pyopticfilm.asic.status import ScannerStatus
from pyopticfilm.device.gl128_common import GL128_FIRMWARE_CURRENT, gl128_firmware_variant
from pyopticfilm.device.model_7600i_v1 import Model7600iV1
from pyopticfilm.device.protocol import ScanMethod
from pyopticfilm.device.select import (
    FilmModel,
    create_asic,
    model_for_device,
    model_is_scan_ready,
)
from pyopticfilm.exceptions import AsicError, PlustekError
from pyopticfilm.image import ScanImage
from pyopticfilm.logging import get_logger
from pyopticfilm.scan.calibrate import CalibEntry, Calibrator, default_cache_path
from pyopticfilm.scan.exposure_override import validate_manual_exposure, validate_n_passes, validate_output_gain
from pyopticfilm.scan.me_exposure import validate_me_long_mode
from pyopticfilm.usb.device import UsbDeviceHandle
from pyopticfilm.usb.fake import FakeDeviceHandle, mock_transport_for
from pyopticfilm.usb.protocol import GenesysUsbProtocol, UsbTransport

logger = get_logger(__name__)

ScanMode = Literal["color", "infrared", "gray"]
MeLongMode = Literal["adaptive", "fixed"]
ScanStatus = Literal["scanning"]


class Scanner:
    """User-facing entry point for OpticFilm scanners."""

    def __init__(
        self,
        handle: UsbDeviceHandle,
        protocol: GenesysUsbProtocol | None = None,
        asic: Any | None = None,
        *,
        model: FilmModel | None = None,
        calib_cache: Path | None = None,
    ) -> None:
        self._handle = handle
        self._protocol = protocol or GenesysUsbProtocol(handle)
        base_model = model or model_for_device(
            handle.info.product_id,
            getattr(handle.info, "bcd_device", 0),
        )
        firmware = getattr(handle.info, "serial_number", None)
        self._model = gl128_firmware_variant(base_model, firmware)
        if self._model is not base_model:
            logger.info(
                "%s firmware %r is not %s: using the vendor's plain register set (0x36=0x%02X)",
                self._model.name,
                firmware,
                GL128_FIRMWARE_CURRENT,
                self._model.init_regs[0x36],
            )
        self._asic = asic or create_asic(self._protocol, self._model)
        self._advanced = AdvancedRegisters(self._asic.usb if isinstance(self._asic, Gl843V1) else self._protocol)
        self._calibrator = Calibrator(
            self._asic,
            cache_path=calib_cache if calib_cache is not None else default_cache_path(),
            model=self._model,  # type: ignore[arg-type]
        )
        self._closed = False
        self._last_me_debug = None
        self._last_multi_pass_debug = None
        self._last_align_shift_ir = None
        #: Lab / session may disarm GL128 briefly for stationary shading.
        self._bringup_motor_armed = bool(model_is_scan_ready(self._model))
        #: When True, scan/home/park are allowed even if ``scan_ready`` is False.
        #: Set only by :meth:`open_fake` (mock USB). Real hardware stays gated.
        self._allow_unvalidated_scan = False

    @classmethod
    def open(
        cls,
        device_id: str | None = None,
        *,
        calib_cache: Path | None = None,
    ) -> Self:
        """Open a scan-ready device when present, else the first matching OpticFilm."""
        handle = UsbDeviceHandle.open(device_id)
        scanner = cls(handle, calib_cache=calib_cache)
        logger.info(
            "Scanner open: %s model=%s asic=%s scan_ready=%s",
            handle.info.device_id,
            scanner._model.name,
            scanner._model.asic,
            model_is_scan_ready(scanner._model),
        )
        return scanner

    @classmethod
    def open_fake(
        cls,
        model: FilmModel,
        transport: UsbTransport | None = None,
        *,
        calib_cache: Path | None = None,
    ) -> Self:
        """Open ``model`` against a mock USB device (no hardware, no ``scan_ready``).

        Does not change ``model.scan_ready``. Real :meth:`open` stays gated.
        """
        inner = transport
        if inner is None:
            from pyopticfilm.usb.fake_gl843_v1 import SimulatedGl843V1Transport

            inner = SimulatedGl843V1Transport() if isinstance(model, Model7600iV1) else mock_transport_for(model)
        handle = FakeDeviceHandle.for_model(model)
        protocol = GenesysUsbProtocol(inner)
        scanner = cls(handle, protocol, model=model, calib_cache=calib_cache)
        scanner._allow_unvalidated_scan = True
        scanner._bringup_motor_armed = True
        if hasattr(scanner._asic, "_motor_moves_enabled"):
            scanner._asic._motor_moves_enabled = True
        logger.info(
            "Scanner open_fake: model=%s asic=%s (mock USB)",
            scanner._model.name,
            scanner._model.asic,
        )
        return scanner

    def close(self) -> None:
        if not self._closed:
            try:
                if self._asic._initialized:
                    self._asic.lamp_off()
                    self._asic.stop_motor()
            except Exception as exc:  # noqa: BLE001
                logger.debug("close cleanup: %s", exc)
            self._handle.close()
            self._closed = True

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def device_id(self) -> str:
        return self._handle.info.device_id

    @property
    def model(self) -> FilmModel:
        return self._model

    @property
    def protocol(self) -> GenesysUsbProtocol:
        self._ensure_open()
        return self._protocol

    @property
    def asic(self) -> Any:
        self._ensure_open()
        return self._asic

    @property
    def advanced(self) -> AdvancedRegisters:
        """Low-level register access (debug / bring-up only)."""
        self._ensure_open()
        return self._advanced

    @property
    def calibrator(self) -> Calibrator:
        self._ensure_open()
        return self._calibrator

    def status(self) -> ScannerStatus:
        self._ensure_open()
        return self._asic.read_status_reliable()

    def button_state(self, timeout_ms: int | None = None):
        return self._asic.button_state(timeout_ms=timeout_ms)

    def warmup(self, *, home: bool = True, lamp: bool = True) -> None:
        """ASIC boot, frontend init, optional home + lamp on."""
        self._ensure_scan_ready()
        self._ensure_open()
        self._asic.init()
        if home and not self._film_loader():
            self._asic.home()
        if lamp:
            self._asic.set_scan_method("transparency")
            self._asic.lamp_on()

    def lamp_on(self, method: ScanMethod = "transparency") -> None:
        """Turn the lamp on. Allowed on probe-only models that implement lamp."""
        self._ensure_open()
        self._asic.set_scan_method(method)
        self._asic.lamp_on()

    def lamp_off(self) -> None:
        self._ensure_open()
        self._asic.lamp_off()

    def home(self, *, timeout_s: float = 30.0) -> None:
        self._ensure_scan_ready()
        self._ensure_open()
        self._asic.home(timeout_s=timeout_s)

    def park(self, *, timeout_s: float = 30.0) -> None:
        self._ensure_scan_ready()
        self._ensure_open()
        self._asic.park(timeout_s=timeout_s)

    def calibrate(
        self,
        *,
        resolution: int = 1800,
        mode: ScanMode = "color",
        force: bool = False,
        area: tuple[float, float, float, float] | None = None,
        geometry: object | None = None,
    ) -> CalibEntry:
        """Run dark/white shading (or IR white-only) and update the cache.

        GL128 AFE/ASIC shading runs with the motor disarmed, then re-arms so
        the following image feed can move. GL128 ``mode="infrared"`` runs the
        IR calibration every IR scan runs before its IR pass (IR AFE + IR white
        strip) and returns it without caching it; it raises
        :class:`~pyopticfilm.exceptions.CalibrationError` when rejected.

        Film-loader models (OpticFilm 135i) calibrate visible and IR together,
        so ``mode="infrared"`` runs the same calibration as ``"color"``. A
        loader without infrared (OpticFilm 135) refuses ``mode="infrared"``.
        """
        self._ensure_scan_ready()
        self._ensure_open()
        if isinstance(self._model, Model7600iV1):
            raise NotImplementedError(f"{self._model.model} calibrates within each scan")
        if getattr(self._model, "film_loader", False) and mode == "infrared":
            if not getattr(self._model, "supports_infrared", False):
                raise ValueError(f"{self._model.model} has no infrared channel: use mode='color'.")
            mode = "color"
        if not self._asic._initialized:
            self._asic.init()
            if not self._film_loader() and not self._asic.is_at_home():
                self._asic.home()
        if self._film_loader():
            self._loader().require_holder_loaded("Calibration")
        was_armed = self._bringup_motor_armed
        try:
            if getattr(self._model, "asic", "") == "GL128":
                self.disarm_bringup_motor()
                self._asic.enter_scan_clock()
            return self._calibrator.run(
                resolution=resolution,
                mode=mode,
                force=force,
                area=area,
                geometry=geometry,  # type: ignore[arg-type]
            )
        finally:
            if was_armed:
                self.arm_bringup_motor()

    @property
    def last_me_debug(self):
        """Bracket planes / IVW stats from the last ME scan (GL128 only), or ``None``."""
        return self._last_me_debug

    @property
    def last_multi_pass_debug(self):
        """Per-slot Multi-Pass stacking stats from the last scan with
        ``n_passes > 1`` (GL128 only), or ``None``."""
        return self._last_multi_pass_debug

    @property
    def last_align_shift_ir(self) -> tuple[float, float] | None:
        """IR→colour-short alignment shift from the last multi-pass scan, or ``None``."""
        return self._last_align_shift_ir

    def scan(
        self,
        *,
        resolution: int = 1800,
        mode: ScanMode = "color",
        area: tuple[float, float, float, float] | None = None,
        geometry: object | None = None,
        progress: Callable[[float], None] | None = None,
        cancel: threading.Event | None = None,
        on_status: Callable[[ScanStatus], None] | None = None,
        apply_calib: bool = True,
        multi_exposure: bool = False,
        infrared: bool = False,
        align_passes: bool = True,
        single_pass_exposure: int | None = None,
        me_short_exposure: int | None = None,
        me_long_exposure: int | None = None,
        me_long_mode: MeLongMode = "adaptive",
        n_passes: int = 1,
        output_gain: float | None = None,
        frame: int | None = 0,
        on_rows: Callable[[Any, int], None] | None = None,
    ) -> ScanImage:
        """Scan one image.

        ``frame`` (0-based) picks the 35 mm frame of a loaded holder on
        film-loader models (OpticFilm 135i); ``area`` is then normalised over
        that frame's slot. ``frame=None`` scans the whole strip (panorama),
        with ``area`` normalised over the strip. Other models accept only
        ``frame=0``.

        ``output_gain`` replaces the automatic film-base stretch of ``rgb`` with a
        fixed scalar gain, so the same film density gives the same value in every
        scan (needed for ICC profiles, targets and slides). ``1.0`` is the plain
        linear data; values above full scale clip. The infrared plane is not
        touched, and an infrared-only scan (``mode="infrared"``) ignores it. Not
        for the 7600i v1, whose output is never stretched.

        ``on_rows(rgb, total_lines)`` draws a scan while it is read: about four times a
        second it gets the rows read so far (uint16 RGB, flat-fielded but without the
        film-base stretch) and the final number of lines. It runs on the scanning thread,
        for GL845, GL843 and GL842 single-pass scans; other scans ignore it. Meant for
        previews: the rows are decoded again on each call.
        """
        loader = bool(getattr(self._model, "film_loader", False))
        if not loader and frame != 0:
            raise ValueError(f"{self._model.model} has no film loader: frame must be 0")
        # Fail fast on bad manual-exposure input before touching the ASIC.
        validate_manual_exposure(single_pass_exposure, label="single_pass_exposure")
        validate_manual_exposure(me_short_exposure, label="me_short_exposure")
        validate_manual_exposure(me_long_exposure, label="me_long_exposure")
        validate_me_long_mode(me_long_mode)
        validate_n_passes(n_passes)
        output_gain = validate_output_gain(output_gain)
        if output_gain is not None and isinstance(self._model, Model7600iV1):
            raise NotImplementedError(f"output_gain: not for {self._model.model}, whose output is never stretched")
        if getattr(self._model, "asic", "") == "GL128":
            from pyopticfilm.scan.session_gl128 import check_gl128_multi_pass

            check_gl128_multi_pass(
                self._model,
                int(getattr(geometry, "resolution", None) or resolution),
                multi_exposure=multi_exposure,
                n_passes=n_passes,
            )
        self._ensure_scan_ready()
        self._ensure_open()
        if not self._asic._initialized:
            self._asic.init()
            if not self._film_loader() and not self._asic.is_at_home():
                self._asic.home()
        from pyopticfilm.scan.session import create_session

        run_kwargs = {
            "resolution": resolution,
            "mode": mode,
            "area": area,
            "geometry": geometry,
            "progress": progress,
            "cancel": cancel,
            "apply_calib": apply_calib,
            "multi_exposure": multi_exposure,
            "infrared": infrared,
            "align_passes": align_passes,
            "single_pass_exposure": single_pass_exposure,
            "me_short_exposure": me_short_exposure,
            "me_long_exposure": me_long_exposure,
            "me_long_mode": me_long_mode,
            "n_passes": n_passes,
        }
        if loader:
            run_kwargs["frame"] = None if frame is None else int(frame)
        if on_status is not None:
            on_status("scanning")
        session = create_session(self._asic, self._model, self._calibrator)
        if output_gain is not None:
            session.pipeline.output_gain = output_gain
        if on_rows is not None and "on_rows" in inspect.signature(session.run).parameters:
            run_kwargs["on_rows"] = on_rows
        image = session.run(**run_kwargs)  # type: ignore[arg-type]
        self._last_me_debug = getattr(session, "last_me_debug", None)
        self._last_multi_pass_debug = getattr(session, "last_multi_pass_debug", None)
        self._last_align_shift_ir = getattr(session, "last_align_shift_ir", None)
        return image

    def holder_loaded(self) -> bool:
        """Film-loader models: True once a holder is loaded, until an eject or a lost park."""
        self._ensure_open()
        return bool(self._loader().holder_loaded())

    def holder_present(self) -> bool:
        """Film-loader models: True while a film holder is in the loader."""
        self._ensure_open()
        return bool(self._loader().holder_present())

    def load_holder(self, *, timeout_s: float = 60.0) -> None:
        """Film-loader models: pull an inserted holder in and park it at the loader home."""
        self._ensure_scan_ready()
        self._ensure_open()
        self._loader().load_holder(timeout_s=timeout_s)

    def eject_holder(self, *, timeout_s: float = 30.0) -> None:
        """Film-loader models: push the film holder out of the loader."""
        self._ensure_scan_ready()
        self._ensure_open()
        self._loader().eject_holder(timeout_s=timeout_s)

    def watch_loader(
        self,
        *,
        stop: threading.Event,
        on_event: Callable[[str], None] | None = None,
        auto_load: bool = True,
        auto_eject: bool = True,
        interval_s: float = 0.19,
    ) -> None:
        """Film-loader models: poll the loader until ``stop`` is set, as VueScan does.

        Every ``interval_s`` (VueScan: about 190 ms) the holder sensor and the
        interrupt endpoint are sampled. Events passed to ``on_event``:
        ``"inserted"``, ``"removed"``, ``"eject"`` (the eject button), and,
        with ``auto_load`` / ``auto_eject``, ``"loaded"`` / ``"load_failed"``
        and ``"ejected"`` / ``"eject_failed"`` after the move. Run it on its
        own thread and stop it before scanning: it uses the same USB handle.
        """
        self._ensure_open()
        asic = self._loader()
        if not asic._initialized:
            asic.init()
        asic._holder_seen = None

        def emit(event: str) -> None:
            logger.info("loader event: %s", event)
            if on_event is not None:
                on_event(event)

        while not stop.is_set():
            event = asic.poll_loader()
            if event is not None:
                emit(event)
            if event == "inserted" and auto_load:
                try:
                    self.load_holder()
                    emit("loaded")
                except (AsicError, PlustekError) as exc:
                    logger.warning("loader auto-load failed: %s", exc)
                    emit("load_failed")
            elif event == "eject" and auto_eject:
                try:
                    self.eject_holder()
                    emit("ejected")
                except (AsicError, PlustekError) as exc:
                    logger.warning("loader auto-eject failed: %s", exc)
                    emit("eject_failed")
            stop.wait(interval_s)

    def _film_loader(self) -> bool:
        """Film-loader models never home on their own.

        After a fresh ``init()`` a holder off the loader home may be at the end
        of a strip or just outside the slot, and the home's first move suits
        only the second. Moving it is left to an explicit ``home()`` or
        ``eject_holder()``; a scan or calibration raises instead.
        """
        return bool(getattr(self._model, "film_loader", False))

    def _loader(self) -> Any:
        if not self._film_loader():
            raise PlustekError(f"{self._model.model} has no film loader")
        return self._asic

    def arm_bringup_motor(self) -> None:
        """Enable GL128 motor moves (default on for scan-ready GL128).

        Lab also uses this to re-arm after :meth:`disarm_bringup_motor` around
        stationary IR shading.
        """
        self._ensure_open()
        self._bringup_motor_armed = True
        if hasattr(self._asic, "_motor_moves_enabled"):
            self._asic._motor_moves_enabled = True
        logger.debug("Motor armed for %s", self._model.model)

    def disarm_bringup_motor(self) -> None:
        """Temporarily disable GL128 motor moves (stationary shading safety)."""
        self._bringup_motor_armed = False
        if hasattr(self._asic, "_motor_moves_enabled"):
            self._asic._motor_moves_enabled = False

    def _ensure_scan_ready(self) -> None:
        if getattr(self, "_allow_unvalidated_scan", False):
            return
        if self._bringup_motor_armed and getattr(self._model, "asic", "") == "GL128":
            return
        if not model_is_scan_ready(self._model):
            raise AsicError(
                f"{self._model.model} ({self._model.asic}) is locked out in this "
                "release: only OpticFilm 8200i SE (07b3:1825), OpticFilm 8100 "
                "(V2) (07b3:1824), OpticFilm 8300i SE (07b3:181f), OpticFilm "
                "7600i v1 and v2 (07b3:0c3b), OpticFilm 8200i (07b3:130d), "
                "OpticFilm 8100 (07b3:130c), and OpticFilm 135i (07b3:1436) "
                "are validated for scanning. "
                "Open, status, lamp and register dumps still work."
            )

    def _ensure_open(self) -> None:
        if self._closed or not self._handle.is_open:
            raise PlustekError("Scanner is closed.")
