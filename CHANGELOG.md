# Changelog

All notable changes to pyopticfilm are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

### Changed

- **README brought up to date and reorganised.** It now has a table of resolutions, infrared, multi-exposure and Multi-Pass per hardware-tested model, a `scan()` parameter table, and sections for progress/cancel, `ScanImage.ir_tracks_image`, `Scanner.open_fake` and the exception types. Multi-exposure and colour + infrared lists include the GL845 8200i and 8100, the 7400 and 7200 variants have their own rows with `bcdDevice`, and the quick-start and crop snippets use 3600 dpi, which every hardware-tested model has (the crop snippet's 2400 dpi exists only on GL128).
- **`examples/scan.py`** lists the scan-ready models from `KNOWN_MODELS` instead of a fixed text, and says when the infrared plane shows the picture (`ir_tracks_image`, silver black-and-white film).
- **`scripts/repro_cancel_recover.py` and `scripts/repro_reopen_scans.py`** pick a resolution the connected model has when `--dpi` is omitted, so they also run on the GL845 models and the 7600i v1. `repro_cancel_recover.py` takes `--device` and reopens the same scanner for its second pass.
- **`scripts/scan_1200_ir.py`** refuses models other than the GL128 ones with infrared, which are the only ones with 1200 dpi and its bring-up window, and also writes the infrared plane (`ir_plane.tif`).

### Fixed

- **Mock scans of the GL128 models failed in calibration** (`Scanner.open_fake(MODEL_8200I_SE)`, and Scan Lab on MOCK with **Apply calib** checked): the mock's test pattern read as a white strip that was too dark, so every colour scan raised `CalibrationError` unless `apply_calib=False` was passed. The mock now returns a flat field for captures that start at home (lit with the lamp or infrared LED on, dark with both off), where GL128 takes its calibration strips. This is the new `home_field` option of `MockScannerTransport`; `pyopticfilm.usb.fake.mock_transport_for(model)` turns it on for the GL128 models and is what `open_fake` and Scan Lab use. A `MockScannerTransport()` built directly is unchanged.

### Removed

- **`scripts/migrate_imports.py`**, the one-shot import rewriter from the extraction out of NegPy. It had nothing left to rewrite.
- **`tools/_tmp_analyze_scanlab_tiffs.py` and `tools/_tmp_tiff_roi_hunt.py`**, leftover one-off analysis scripts that read TIFFs from a fixed local folder.

## [1.3.12] - 2026-12-10

### Added

- **OpticFilm 8100** (`07b3:130c`, GL845, no infrared) is hardware-tested and can scan (`scan_ready=True`). One unit ran calibration, full-frame colour at 900, 1800, 3600 and 7200 dpi, a 3600 dpi crop, multi-exposure at 1800 dpi, and home/park ([#184](https://github.com/jboneng/pyopticfilm/issues/184)). Cancel has not been run on this model. Details are in [docs/opticfilm-8100.md](docs/opticfilm-8100.md).
- **`tools/bringup_gl845_8200i.py --model 8100`** runs the lab bring-up steps on the GL845 OpticFilm 8100.

### Fixed

- **OpticFilm 8100 motor pauses and grinding noise at 7200 dpi** ([#184](https://github.com/jboneng/pyopticfilm/issues/184)). A 7200 dpi pass produced 10.9 MB/s, all the tester's USB link carried, so the scanner's buffer filled and the carriage stopped and restarted. The 8100 now slows the carriage as SilverFast does, with line select (`0x1E`) 1 at 3600 dpi and 2 at 7200 dpi and a matching scan motor table, and uses SilverFast's larger image memory (`0x0B = 0x4C` and its memory layout). Exposure and image size are unchanged. On hardware the pauses and the noise are gone, also at the end of the calibration steps. A 7200 dpi scan now takes about 2 min 16 s and a 3600 dpi scan about 46 s; the image pass alone took about 40 s and 20 s before.

- **OpticFilm 8100 zipper pattern at 7200 dpi** ([#184](https://github.com/jboneng/pyopticfilm/issues/184)). Even and odd columns were about 8 rows apart on edges. The 4-row CCD stagger correction was indexed by buffer column, and a full frame starts on an odd sensor column, so it shifted the wrong columns. The pattern now follows the sensor column, which also keeps crops correct wherever they start. Scan registers are unchanged. SilverFast's raw 7200 dpi data shows the same offset (even sensor columns 4.0 rows behind odd ones), and re-running the correction on the tester's scan brings its columns from 8.0 rows apart to 0.0. A new 7200 dpi scan on hardware is clean.

### Changed

- **OpticFilm 8100** (`07b3:130c`, GL845) now follows SilverFast captures of a real unit (issue #184) instead of the SANE 7400 tables.
  - **Resolutions** are 900, 1800, 3600 and 7200 dpi. They were 600, 1200, 2400, 3600 and 7200.
  - **Motor, feed, homing, calibration and sensor sampling** are the settings SilverFast uses. Its 8100 scans are register-identical to its 8200i scans at 1800, 3600 and 7200 dpi apart from the frame size, so these are the values hardware-tested on the 8200i. 900 dpi and multi-exposure were not captured on the 8100; both use the 8200i's values.
  - **No infrared:** `mode="infrared"` and `infrared=True` are refused.

### Notes for integrators

- `MODEL_8100` moved from `pyopticfilm.device.model_7400` to the new `pyopticfilm.device.model_8100`, and is now an instance of its own class `Model8100` (no longer a `Model7400`). Both names are exported from `pyopticfilm` and `pyopticfilm.device`.

### Contributors

- [@CaptFant](https://github.com/CaptFant) for OpticFilm 8100 support: the SilverFast USB captures and the hardware testing.

## [1.3.11] - 2026-11-24

### Added

- **OpticFilm 8200i** (`07b3:130d`, GL845) is hardware-tested and scan-ready (`scan_ready=True`). `Scanner.open()` scans, calibrates and homes it without a lab override, and Scan Lab no longer limits it to a short strip. Tested on a real unit (bcdDevice `0x0605`, issue #181): calibration and full-frame colour at 900, 1800, 3600 and 7200 dpi, colour + infrared at 1800 dpi, home/park and cancel. Multi-exposure is enabled with a 42000 long-pass limit but has not been run on 8200i hardware yet. Lock oracles are in `tests/model_lock/opticfilm_8200i/`; notes are in [docs/opticfilm-8200i.md](docs/opticfilm-8200i.md).
- **`tools/dump_gl845_capture.py`** summarises a GL845 USB capture: the register state, front-end codes and image bytes at every motor start, and the motor slope tables. It streams the file, so large captures are fine.
- **`tools/bringup_gl845_8200i.py --log FILE`** writes a DEBUG log of the run, to attach to a hardware report. `--no-fast-feed` and `--no-auto-home` switch the 8200i back to the pre-feed scan and the reverse home seek, to compare the two on hardware; `--forward-home` homes with a forward AGOHOME capture instead of the reverse home seek (`--reverse-home` is accepted and does nothing, it is the default).

### Changed

- **OpticFilm 8200i** (`07b3:130d`, GL845) now follows SilverFast captures of a real unit instead of the plain SANE tables. The details below were confirmed on hardware in issue #181.
  - **Motor:** the fast-feed and return-home table is SilverFast's (256 steps, top speed word 625). The SANE-derived table reached 400 in 100 steps, faster than SilverFast ever moves this carriage. Motor registers `0x5F`, `0x67`, `0x68` and `0x6A` take the captured values.
  - **Calibration:** dark and white are taken near home (`calib_white_home_y_mm=1.5`) with a 1024-line dark, and the white-strip PGA gain search is on (`afe_white_target=60000`), as on the 7600i v2.
  - **Feed:** one fast feed (`0x02` FASTFED, SCAN off) covers the travel to the film and stops 400 steps short; the image pass feeds the rest. This replaces the low-resolution pre-feed scan on the 8200i.
  - **Return home:** image passes set AGOHOME, so the carriage returns by itself when the scan ends, also after a cancel or a failed read. The driver waits for the home sensor instead of running the reverse home seek.
  - **Homing:** the reverse home seek, as on the 7600i v2. On a real 8200i (issue #181) it reached home in under a second from near home, while a forward AGOHOME capture never moved the carriage. The forward variant stays available as the `forward_home` model option.
  - **Stationary captures:** dark frames run with motor power off (`0x02 = 0`, FEEDL 1), as SilverFast takes them. With motor power on the carriage travelled one line per scanned line, about 30 mm during the 1024-line dark.
  - **Fast feed safety:** it homes first when the carriage is not at home, and waits for the motor to report idle before the image pass is set up.
  - **Sensor sampling:** `0x58` / `0x59` are `0x2A` / `0x72` (SANE: `0x31` / `0x79`), the sampling point SilverFast uses at every resolution. Cached 8200i calibration is invalidated by this.
  - **Lamp watchdog:** `0x03` bit 7 is cleared for the image pass and set again for every other capture.
  - **GPIO `0x6C`:** bit 0 is no longer forced on at scan start and motor stop. On hardware the register reads back `0xFF` and that value is written back, so it does not stay at SilverFast's `0x4C`; no effect was seen.
  - The 7600i v2 is unchanged: these are overrides on `MODEL_8200I`, and `MotorProfile` gained optional `fast_table` / `reg_overrides` fields that default to the old behaviour.
- **Scan Lab device list shows `bcdDevice` and the resolved model** for connected scanners, e.g. `OpticFilm 7400 (plustek:usb:07b3:0c3a:001:005, bcd 0x0400) → OpticFilm 7400 (v1) — connected`. The 7400 and 7600i each share one product id across two hardware versions, which only `bcdDevice` tells apart, so the list now shows which one was detected.

### Contributors

- [@moritzglb](https://github.com/moritzglb) for OpticFilm 8200i support: the SilverFast USB captures and the hardware testing.

## [1.3.10] - 2026-11-14

### Added

- **OpticFilm 135i** (`07b3:1436`, GL128) model, `Model135i` / `MODEL_135I`, not scan-ready. The 135i is a motorised film loader that scans RGB and IR in one pass. The leaf carries what its VueScan captures and the Plustek model data for this scanner show:
  - **Boot:** its own boot register map, clocks and GPIO requests. `init()` replays the captured open sequence.
  - **Motor:** tables generated from the model's motor curve, which reproduce every captured table word for word.
  - **Per-resolution settings:** the two sensor timing sets, the RGB+IR (toggle) and colour scan overlays, and the window and line-period rules.
  - **Loader:** the holder sensor, load, eject and frame-feed constants.
  - **Session:** `Gl128Loader` and `Gl128LoaderScanSession` drive the loader and RGB+IR toggle mode, replaying the VueScan programs:
    - `Scanner.holder_present()`, `load_holder()` and `eject_holder()` (in the vendor's order, seeking back first when the holder is off the loader home), and `home()`, which seeks a holder the driver moved inward straight back to the loader sensor. `scan()`, `calibrate()` and `warmup()` never home this model on their own: with the holder off the loader home a scan or calibration raises, and a holder must have been loaded by `load_holder()` (`Scanner.holder_loaded()`), since the sensor also reads "at home" for an empty slot or a holder at the entry;
    - `scan(frame=n)` feeds to 35 mm frame `n` of the loaded holder; `area` is normalised over that frame's slot;
    - `scan(frame=None)` scans the whole strip in one pass, as VueScan's panorama preview does (feed 6414, 66600 steps);
    - every pass scans a visible and an IR line per output line, so `scan(infrared=True)` returns RGB and IR from one pass, registered to the same line;
    - calibration at the loader home fills a visible and an IR shading bank, and `calibrate(mode="infrared")` runs the same calibration as `"color"`;
    - multi-exposure and Multi-Pass work as on the flatbed GL128 models, 7200 dpi included, one feed per pass; the long exposure is filled in, since there is no 135i multi-exposure capture;
    - `Scanner.watch_loader(stop=...)` polls the holder sensor and eject button like VueScan, loading on insert and ejecting on the button.

    `Scanner.open_fake(MODEL_135I)` runs all of it against the new `MockFilmLoaderTransport`, and Scan Lab's MOCK mode has Frame, Whole strip, Load holder and Eject holder controls. On real USB, Scan Lab's **Override safety HW gate** also arms the 135i loader motor for bring-up. Setup goldens: `tests/traces/python/135i/`.

  **Status: experimental.** The model stays `scan_ready=False`: on real hardware `scan()`, `calibrate()`, `home()`, `park()`, `load_holder()` and `eject_holder()` stay locked unless the motor is armed for bring-up (`Scanner.arm_bringup_motor()`). In a first hardware session on an earlier commit, a 135i loaded and ejected a holder and scanned one 600 dpi RGB+IR frame. In a second session, load and eject worked but every run stopped in calibration. The fixes for those failures, the whole strip, 1200–7200 dpi, multi-exposure and Multi-Pass have not yet run on a 135i. The README's "OpticFilm 135i status" section lists what is tested. Details: `docs/gl128-model-comparison.md` §11.

### Fixed

- **GL128 flatbeds: a calibration strip after a scan could leave the motor stuck until a power-cycle** ([#165](https://github.com/jboneng/pyopticfilm/issues/165), 8100 V2, about 1 in 13 multi-exposure re-measures). Before each stationary strip the driver reset the scan engine by writing `0x0F = 0` first. Any `0x0F` write launches an operation. On the 8100 V2 the status showed one running (`MOTORENB`) in every reset, and for six or seven status polls instead of one when `0x02` still held the boot value `0x78` (motor power, return-home, fast feed), as it does after the re-initialisation that precedes the strips. The stall was seen once in that state: the carriage had left the home sensor, `MOTORENB` stayed latched (status `0xc1`), and the next open's park only ground the motor. That the write caused it is likely but not proven. The reset now clears `0x02` before `0x01` and never writes `0x0F`, as the 135i already did; no vendor capture writes `0x0F = 0`. `ScannerStuckError` (power-cycle message) now also covers a latched motor with the carriage away from home, where it used to retry and end with a plain `ScanError`.
  - **Hardware.** On an 8100 V2, `MOTORENB` appeared in 14 of 14 resets before the change and in 0 of 44 after it; the status stays `d8` through the reset. 12 multi-exposure long-pass re-measures ran without a stall, and images match the previous build. The stall did not reproduce on either build, so 12 clean runs do not confirm it is gone. On an 8200i SE, 22 scans in 8 sessions ran without a hang or a warning: consecutive colour scans at 600 to 1800 dpi, multi-exposure followed by a scan at another resolution, and colour + IR pairs. None of its 130 resets showed `MOTORENB`. The new off-home `ScannerStuckError` path has not run on hardware. Not yet tested on the 8300i SE.
- **OpticFilm 135i multi-exposure and Multi-Pass at 7200 dpi.** The short pass (and every Multi-Pass repeat) ran at 14000, half the 28000 a single 7200 dpi pass uses; it now uses the single pass's exposure (`me_short_exposure_for`). The 135i's motor word is `exposure × Ydpi / 3600`, so at 7200 dpi the 16-bit table held a long pass of at most 32000, barely above the short. A pass whose word exceeds 16 bits now sets the motor step-time shift (`0x1C[2:0] = 1`), which halves every table word, so the long pass can reach 64000 at 7200 dpi. Every captured pass needs no shift and is unchanged; loader moves and frame feeds always run with `0x1C = 0`. The shift is not yet tested on 135i hardware.
- **OpticFilm 135i: a load or home could feed a holder past the end of the loader travel.** Both started with the vendor's inch inward, even from deep in a strip (a crash or unplug mid-scan, or a lost park), which could take the holder up to 7200 steps past the longest captured travel. `load_holder()` now refuses a holder the armed sensor reads inward of the home, and `home()` seeks back without the inch when the driver moved the holder inward, and raises when the position is unknown (eject seeks back instead).
- **OpticFilm 135i 3600 dpi image pass and odd resolutions used guessed motor settings.** STEPNO (`0xA5`/`0xAB`, the scan motor's acceleration steps) is now computed from each pass's motor table; the rule reproduces every captured pass, and at 3600 dpi it gives QuickScan's `0x03` where the old table had `0x01` (720, 900 and 1800 change too, and the long pass gets its own). `0x2B` at 3600 dpi is QuickScan's `0x1B`, at 1800 the contributor's `0x10`.
- **OpticFilm 135i 3600 dpi calibration strips used the 1200 dpi timing.** The dark and white strips now write `0x1D = 1` and QuickScan's 3600 dpi clocks, and the AFE strips its doubled line period, as in QuickScan's 2400 and 3600 dpi runs.
- **OpticFilm 135i 7200 dpi scans had no odd/even unstagger.** The INI's `StaggeredLine = 4` puts even and odd sensor columns 4 rows apart; both the visible and the IR half are now unstaggered `(4, 0)`, following the sensor column. The sign is not yet checked on a 135i scan.
- **OpticFilm 135i multi-exposure re-ran the dark and white strips before the long pass.** The loader's strips ignore the pass exposure, so they came out the same; the long pass now reuses the calibration.
- **OpticFilm 135i whole-strip scans at 7200 dpi failed after the holder moved.** The 8.3 GB raw buffer was allocated after the feed and START. A pass over 3 GiB is now refused before any move.
- **GL845 on macOS: every scan after the first failed with `[Errno 19] No such device` until a power cycle** (7600i v2, seen in NegPy, which reopens the scanner for each scan). A scan or home seek that runs to its end leaves SCAN set, and the next warm `init()` took it for a scan left running by a dead process. It drained the bulk stream and flagged a USB reset; that scan then timed out (`[Errno 60]`). The reset on close re-enumerated the scanner, which libusb on macOS cannot open again in the same process. `init()` now only clears SCAN when the buffer is empty and the motor is idle, and `close()` skips the USB reset on macOS (`clear_halt` still runs). `scripts/repro_reopen_scans.py` scans several times in one process, reopening each time.
  - **Hardware.** On a 7600i v2 (macOS, libusb 1.0.30), `scripts/repro_reopen_scans.py --infrared --scans 3` (900 dpi colour + IR) passed all three scans. After each scan reg 0x01 read 0x03 (SCAN set) with the buffer empty and the motor idle; before scans 2 and 3 `init()` only cleared SCAN and booted warm. No bulk stream was aborted, so the macOS reset skip did not run; a mock test covers it.
- **GL845 900 dpi full-frame scans were sheared about 1 px per row into a diagonal X** (7600i v2; the 8200i shares the geometry). The full frame was 1287 px wide at 900 dpi, and an odd line width shears the image, as it did on the 8200i SE. The width is now made even: 1286 px, END 10544. 1800, 3600 and 7200 dpi are multiples of 16 already and are unchanged. The same rule makes the gated GL843/GL842 models' 900 dpi frame 1274 px instead of 1275; GL128 models and the 7600i v1 are unchanged.
  - **Hardware.** On a 7600i v2 at 900 dpi, each row's content lined up with the next row at ±1 px (the left of the frame +1, the right −1), and the holder edges crossed the frame as an X. The X showed after a cold boot, after a warm boot, and with auto exposure on or off. At 1286 px, rows line up at 0 px with auto exposure and with LPERIOD 14000, and the frame matches a 1800 dpi scan of the same film.
- **GL128 colour calibration could reuse infrared AFE codes** (8200i SE, 8300i SE). After a colour + IR scan the driver keeps the IR gain and offset codes. `Scanner.calibrate()`, or `warmup()` / `lamp_on()` followed by a scan, then calibrated a new colour window with those codes instead of running a colour AFE search, when the new window used the same AFE strip timing (both below 3600 dpi, or both at 3600 dpi and above). On an 8200i SE the IR codes are far from the colour ones (gains about 3 / 13 / 9 against 35 / 25 / 32, negative offsets), so that window scanned with too little analog gain and a low black level for the rest of the session. The driver now records which light source the codes were searched under and reuses only colour codes; two scans in a row were never affected.
  - **Hardware.** On an 8200i SE, a 900 dpi colour + IR scan left the IR codes stored (gains 2 / 12 / 8). `calibrate()` at 1800 dpi then ran a colour AFE search and settled on gains 35 / 25 / 32, and the 1800 dpi scan that followed had normal levels. Not tested on the 8300i SE.
- **Scan Lab crops on the OpticFilm 7600i v1 returned the mirror-opposite part of the frame.** Scan Lab flips the crop box's X for every mirrored model, which suits the GL128 scanners, where `area` sets the sensor window. The 7600i v1 cuts `area` out of the image it has already mirrored, so a box drawn on the left came back as the right-hand region (a horizontally centred box was unaffected). The model now declares that its `area` is in image space (`area_is_image_space`) and Scan Lab passes the box through unflipped. `Scanner.scan(area=...)` itself is unchanged. Reproduced on the simulated scanner, not yet checked on hardware.
- **GL128 150 and 300 dpi scans applied calibration profiles to the wrong columns** (8200i SE, 8300i SE infrared; all three flatbeds for the colour fallback). These resolutions scan at 600 dpi and are averaged down on the host, but the infrared white-strip profile and the colour host dark / white fallback kept one entry per 600 dpi column and the driver took their first entries, so the first quarter (150 dpi) or half (300 dpi) of the sensor's profile was stretched across the whole line. The profiles are now averaged over the same column blocks as the image. On infrared the per-image flatten hid most of the error (a synthetic 20% falloff left about 8% unevenness instead of 2%); the colour fallback, used only when ASIC shading is rejected, left a flat field 59% uneven.
  - **Hardware.** On an 8200i SE the effect is small. With the white-strip flatten alone, the IR column shape at 150 and 300 dpi now matches the 600 dpi scan within 0.5%, where the old code was about 5% off. After the per-image flatten the IR plane is the same with either code (max / min about 1.03). The colour fallback was not exercised on hardware.
- **GL128 infrared scans with `apply_calib=False` flattened with the previous scan's white-strip profile** (8200i SE, 8300i SE). The profile from the last calibrated infrared scan stayed in memory, so an uncalibrated infrared scan of another window or resolution divided its IR plane by columns that did not belong to it. An infrared pass that skips calibration now drops the profile and uses the per-image flatten alone. Calibrated scans are unchanged.
  - **Hardware.** On an 8200i SE, an uncalibrated 1200 dpi crop after a calibrated 900 dpi full frame dropped the profile and showed no column banding (fine column variation 0.44%, against 0.40% for a calibrated scan of the same crop). On this unit the old code gave the same image, because its white-strip profile is nearly flat.
- **GL128: a USB error in the middle of a bulk read left the stream half-read** (8200i SE, 8100 V2, 8300i SE, 135i). This applied to the image pass and to the calibration strips (AFE, dark, white). The image pass stopped the scanner but never drained and cleared the bulk IN pipe, because the session forgot the read was in flight as soon as it failed; a failed strip read did neither, and left SCAN set. The driver's own notes say a pipe left like this can make the next open time out until a power cycle. A failed or interrupted read now stops the scan or strip and then runs the bulk abort (drain, clear halt, USB reset on close). Reads that finish, and cancels between chunks, are unchanged. A strip is read as one stream of about 1 MB, so its abort drains everything still unread, not the few transfers that are enough for an image chunk.
  - **Hardware.** On an 8200i SE, a read was interrupted half-way in the image pass, an AFE strip, the dark strip and the white strip. After each, the scanner was at home, and a new open and a 900 dpi scan worked without a power cycle. With the short drain, the white strip case left about 650 kB unread and the scanner stopped answering at the next open until a power cycle; with the full drain it recovered (2 of 2). Not tested: a pulled cable, and the 8100 V2, 8300i SE and 135i.

### Notes for integrators

- GL128 family for the 135i:
  - Six fields move from `Gl128Common` to the per-leaf divergent catalog, each declared on every leaf: `resolutions_dpi`, `register_dpiset_by_dpi`, `lperiod_by_dpi`, `feed_steps_per_inch`, `init_regs`, `memory_layout_regs`. The 8200i SE, 8100 V2 and 8300i SE keep their values.
  - `Gl128.asic_boot()` / `init()` read new `Gl128Common` hooks: `boot_blobs()`, `boot_writes_layout_and_gpo()`, `boot_vendor_steps()`, `boot_uploads_tables()`.
  - `gl128_firmware_variant()` now delegates to `firmware_register_overrides()`.
  - New `GenesysUsbProtocol.write_vendor()` / `read_vendor()`.
  - `MockScannerTransport` accepts GPIO (`0x8A`/`0x8B`) requests; `FakeUsbTransport` has an `interrupt_queue` read by `read_intr()`.
  - New class flag `Gl128Common.film_loader` (`False`; `True` on `Model135i`) selects `pyopticfilm.asic.gl128_loader.Gl128Loader` in `create_asic`, `pyopticfilm.scan.session_gl128_loader.Gl128LoaderScanSession` in `create_session`, and the frame-slot geometry in `compute_geometry`.
  - `Gl128ScanSession._bulk_index(geometry, *, first)` picks each image chunk's `wIndex`; the flatbed models are unchanged.
  - `Scanner.scan(..., frame=0)`: any `frame` other than 0 raises `ValueError` on models without a film loader.
  - `clamp_me_long()` uses a model's `me_long_exposure_cap(resolution)` when it has one (135i); the flatbed models keep `64000 · oversample`.
- GL128 calibration and bulk reads:
  - `Gl128.last_afe_method` records the light source of the stored AFE codes (`"transparency"`, `"infrared"` or `None`). Code that sets `last_afe` itself should set it too; colour calibration reuses only codes tagged `"transparency"`.
  - `GenesysUsbProtocol.abort_bulk_stream()` takes an optional `pending_bytes`. A transport's `abort_bulk_in` may then be called with `max_drain_bytes`; one that takes no arguments still works. `MockScannerTransport` records the limits in `abort_drain_limits`.
  - New `pyopticfilm.scan.pipeline.block_average_columns(profile, factor)`.
  - `Gl128._stationary_reset_clears_start` is removed; no model writes `0x0F = 0` in the stationary reset.
- `Model7600iV1.area_is_image_space` is `True`: on this model `area` crops the mirrored image. `image_crop_to_scan_area()` passes a crop box through unflipped for such models. Hosts that mirror crop boxes themselves for `mirror_x` models should skip the flip when the model has this flag.

### Contributors

- [@PabloRuizCuevas](https://github.com/PabloRuizCuevas) for the OpticFilm 135i hardware work behind [#146](https://github.com/jboneng/pyopticfilm/pull/146): live sensor and register measurements on a 135i, the VueScan and QuickScan captures and their analysis (loader sensors, shading banks, AFE gains, lamp bits), runs of the loader driver on their register-level simulator, and the first two hardware sessions, which gave the first 600 dpi RGB+IR frame and found the calibration failures that the later fixes address.
- [@beegus](https://github.com/beegus) for finding, fixing and hardware-testing the two GL845 bugs on a 7600i v2 ([#164](https://github.com/jboneng/pyopticfilm/pull/164)): the failed reopen after a finished scan on macOS, and the 900 dpi diagonal shear.
- [@TobbyTravel](https://github.com/TobbyTravel) for reporting the 8100 V2 stuck-motor stall with its status trace ([#165](https://github.com/jboneng/pyopticfilm/issues/165)), and for testing the fix on the 8100 V2 with a status read after every reset write ([#167](https://github.com/jboneng/pyopticfilm/pull/167)). Their measurements showed that the motor bit also rises with motor power off, which corrected the explanation of the cause. Also for reviewing the 135i pull request ([#146](https://github.com/jboneng/pyopticfilm/pull/146)).

## [1.3.9] - 2026-11-03

### Added

- `tools/bench_me_merge.py --real DIR` scores a real short/long TIFF pair (noise, noise-free detail, dense-film colour, timing); new cases cover a black offset and row drift.
- **Fixed multi-exposure** (GL128: 8200i SE, 8100 V2, 8300i SE). `scan(multi_exposure=True, me_long_mode="fixed")` scans the long pass at one exposure per model on every frame, as SilverFast does, instead of metering the short pass: 42000 (3× short) on the 8200i SE and 8100 V2, 60000 (4× short) on the 8300i SE, the value in that model's SilverFast ME captures. The value is the new model field `me_fixed_long_exposure` and still goes through the normal long clamp (14000–85000). Everything after the long pass is unchanged, and `last_me_debug.exposure_reason` reads `"fixed"`. The default stays `"adaptive"`; a manual `me_long_exposure` still wins. Scan Lab has a **Fixed ME long (SilverFast-style)** toggle, and its CLI takes `--me-long-mode fixed`.
  - **Hardware.** Not yet run on hardware in this mode. 42000 is the long exposure the adaptive path already uses as its floor on the 8200i SE and 8100 V2; 60000 on the 8300i SE comes from its SilverFast captures and is inside the clamp the adaptive path already scans with.
- Add a sequential color + infrared scan path for IR-capable GL845 models. Covered by mock-scanner tests and supervised full-frame colour + IR runs on a 7600i v2 at 900, 1800 and 3600 dpi. The 8200i shares the path, but it has not run on that model, which stays gated.
- Add GL845 multi-exposure (`multi_exposure=True`): a short pass at the model LPERIOD, an adaptive long pass at a higher LPERIOD (clamped to the hardware-verified envelope), and the shared SNR/IVW merge. It can be combined with `infrared=True`. Bracket planes are exposed through `Scanner.last_me_debug`. On the 7600i v2 the LPERIOD envelope (up to 65000) is hardware-validated at 1800/3600/7200 dpi, and long/short is linear to ~2%. On other GL845 models it stays experimental.
- 7600i v2 per-channel AFE gain search on the open-light white strip (`afe_white_target`): table gains saturated blue.
- 7600i v2 single-pass auto exposure (`auto_exposure_target`): a 900-dpi prescan raises LPERIOD so the film peak nears the target, and the flat-field white scales by the same ratio. Read noise is pre-PGA (the input-referred floor is identical at 1.5× and 6× gain), so exposure, not gain, is the SNR lever. Densest-blue noise dropped 36%. `single_pass_exposure` now works on GL845 as a manual LPERIOD, clamped to the validated envelope.
- 7600i v2 low-resolution pre-feed (`prefeed_margin_steps`). The feed to the film ran at scan speed (time ∝ dpi × LPERIOD: 274 s at 7200 dpi/65000). A few-line 900-dpi scan now covers it, stopping 400 steps short, and a measured `prefeed_offset_steps=6` corrects its coast. A 3600-dpi crop at LPERIOD 14000 landed +0.01 px (1800 dpi) and −0.42 px (7200 dpi) from a direct feed. Feed + crop time: 50.5 → 10.4 s at 1800 and 132.5 → 19.8 s at 7200.
- `ScanImage.ir_tracks_image` (and `pyopticfilm.image.infrared_tracks_image`) flags an IR plane that records the picture instead of just dust. Silver black-and-white film (HP5, Tri-X, ...) blocks IR, so dust removal on it would erase image detail. The check uses block-averaged IR-vs-visible correlation (>0.8) together with IR spread (>0.2) or, for low-contrast frames, IR spread at least half the visible spread. On a 7600i v2, HP5 Plus measured 0.76 spread / 0.999 corr / 0.995 ratio, Tri-X 400 1.36 / 0.999 / 1.047, and a colour negative 0.036 / 0.60 / 0.053. GL845 colour + IR scans log a warning when it trips; `ir` is still returned.
- `tools/bench_me_merge`: a synthetic ground-truth benchmark of the multi-exposure merge. Its scene has log-uniform levels from 10 to 60k DN, orange-mask-like channel densities and Poisson-Gaussian noise, with extra cases with a per-channel long-pass gain error and a sub-pixel shift. Per level band it reports efficiency against the best possible merge, dB gained over the short pass alone, and bias, along with black crush and hue drift across tone. `--ref [LABEL=]REV` benchmarks other git revisions alongside the working tree.

### Fixed

- **GL128 1440 and 2400 dpi scans had a fine sawtooth on sharp edges** (8200i SE, 8100 V2, 8300i SE). The CCD's even and odd columns are offset by a fraction of a row at these resolutions, and the whole-row `(1, 0)` couldn't match it. It left 0.15–0.25 rows at 2400 (visible on the film border) and over-corrected 1440 by 0.2. The unstagger now uses measured values: 0.8 rows at 1440, and at 2400 1.25 (8200i SE, 8100 V2) or 1.15 (8300i SE). They come from the 8200i SE's own scans and the 8100 V2 and 8300i SE SilverFast captures. Both column sets are resampled by ±half the offset with a Keys cubic, so they soften equally and the image doesn't move. Scan registers and output size are unchanged (still one spare row). 1200, 1800 and 3600 have no stagger (each output column comes from one sensor parity).
- **8300i SE 7200 dpi scans had the same 4-row zipper as the 8200i SE.** Its SilverFast 7200 capture shows a 3.95-row even/odd offset, which nothing corrected. It now uses `(4, 0)` like the 8200i SE and 8100 V2. Scan registers are unchanged.
- **8200i SE 7200 dpi scans had a fine zipper on edges.** Even and odd columns were 4 rows apart (the CCD stagger), because the SE had no host unstagger at 7200. It now uses `(4, 0)` there, as the 8100 V2 does. Scan registers are unchanged; a full frame returns 4 fewer spare rows before the cut to the frame.
- **GL128 crops starting on an odd column got the unstagger pattern backwards** (8100 V2 at 7200, 1440 and 2400 dpi; 8200i SE and 8300i SE at 1440 and 2400; now also 8200i SE at 7200). The pattern was indexed by buffer column, so about half of all crops doubled the comb instead of removing it. It now follows the sensor column (`ScanGeometry.stagger_phase`, set from `pixel_startx` when the model's `stagger_follows_sensor_column` is true). Full frames start on an even column and are unchanged. Other models keep the buffer-column behaviour.
- **Multi-exposure merges lost most of the long pass on real negatives, and colour shifted in dense film.** On a real 1800 dpi pair the merge barely beat the short alone.
  - **Registration.** The long feeds at a slightly different rate from the short (-1.3 px per 1000 rows on that pair), so one translation only registered the frame centre. The long now gets a per-row warp, fitted from full-resolution tiles and resampled with Lanczos-4. The fitted noise model no longer absorbs the misregistration (alpha 13 → 4).
  - **Shift field.** Across the frame the passes also differ by up to a pixel, which on sharp silver grain read as disagreement: on HP5+ the merge rejected usable long on 15 % of green. A smooth field is now fitted from small tiles, down to 2-4 %.
  - **Level curve.** Long over short is not a constant: it falls towards black on every film measured, and a pure ratio read blue 18 % low in the densest film. The merge now takes a curve per channel from the pair itself. Dense blue from 1200 DN up is within about 1 % of the short, and repeats of a frame agree within 0.5 %.
  - **Guard.** A fixed 300 DN test, whose second condition is always true under the orange mask, dropped the long on a third of the frame. It now compares residual energy with the noise model, so about 1 % of pixels fall back.
  - **Now.** Flat-area noise falls about 2 % in green and 22 % in blue (grain included); fine detail is 96.5 % of the short in green and 97.4 % in blue, against 97.2 % in green before. Red barely changes: the long clips it on 93 % of that frame's pixels. Output changes for every multi-exposure scan. Validated on one pair only, not yet at 3600 or 7200 dpi.
- Multi-exposure merge output is rounded rather than truncated.

- **Multi-exposure and Multi-Pass turned clipped highlights black.** Where a channel was at or above 95 % of full scale in every pass, the merge had no confident input and wrote 0, the darkest value. One clipped channel gave a hard colour error (red clipped in both passes came out `0, G, B`).
  - **Reach.** It needs a short pass that reaches about 62000 DN: slides, clear or empty holder areas, light leaks. The real negative ME fixtures never get there and merge byte-identically to before.
  - **Now.** A pixel clipped in every input keeps its level: the short reading for multi-exposure, the mean of the repeats for Multi-Pass.
- **Multi-exposure and Multi-Pass crushed the densest film areas to black.** Below the 131 DN noise floor every input had zero confidence and the merge wrote 0: a long pass at 132 DN merged to 44, and one at 129 DN to 0, although it still held a usable reading. Slide shadows and dense negative highlights lost that detail.
  - **Now.** The two-exposure merge falls back to the scaled long pass, and a short pass clipped at the top keeps its reading. Only a short pass at the floor against a clipped long pass goes to 0. Multi-Pass keeps the plain mean of its frames.
- **Multi-exposure colour shifted with tone.** R, G and B shared one long/short exposure ratio, so a per-channel gain mismatch stayed in the merge and showed up as a hue shift as the weighting moved from long to short near the long pass's clip. With the long pass's green 3 % hot, G/R read 1.023 through the mid-tones and 1.000 above the clip.
  - **Now.** The ratio is estimated per channel. A channel needs 1,000 mid-tone pixels of its own (they used to be pooled across channels); with fewer it falls back to the luma ratio, then the register ratio. Small frames with few mid-tones take that fallback more often.
- **One channel clipped in the long pass made multi-exposure drop the long pass for all three.** The misregistration guard and the residual gate compared a plain mean of R, G and B between the passes. A channel clipped in the long pass, often the clear red under the orange mask, reads far below the short pass, so the pixel looked misregistered and the merge fell back to the short pass for every channel. Dense G and B lost the long pass where they need it most. In the benchmark this hit 20 % of the pixels in the 5k–15k DN band.
  - **Now.** Both checks compare only the channels confident in both passes. Where no channel is, the guard stays off. In the benchmark's hardest case, efficiency in the 5k–15k band went from 0.38 to 0.95. The benchmark scene is smooth, so real misregistration is covered by the edge unit tests instead.
- **GL128 `apply_calib=False` still applied an earlier scan's shading table** (8200i SE, 8100 V2, 8300i SE). The image pass armed ASIC shading (DVDSET) whenever a table had been loaded earlier in the session, so an uncalibrated scan after a calibrated one ran under a table measured for another resolution or window width. Columns past the old table's width read black, and the rest took the wrong per-column gains. DVDSET is now armed only on scans that run colour calibration; `apply_calib=False` gives the unshaded image the README describes.
- **GL128 IR white-strip flatten was applied left-right reversed** (8200i SE, 8300i SE). The IR white profile is stored in the strip's USB column order, but it was divided into the IR plane after `assemble` had already mirrored it. Uneven IR illumination was amplified instead of cancelled: a 2:1 falloff became about 1:3.7 before the per-image flatten, and a few percent of left/right tilt survived into the final IR plane. The profile is now reversed to match on mirrored models, and the same falloff comes out flat.
- **GL128 AFE codes depended on what was scanned earlier in the session** (8200i SE, 8100 V2, 8300i SE). After the first colour AFE search, every later colour calibration in the process reused its codes, so their meaning depended on scan history.
  - **`calibrate(force=True)`** refreshed the shading but kept the old gains and offsets, so it could not recover from a search made on a cold sensor.
  - **Resolution changes.** The AFE strips run under two line periods: below 3600 ppi and from 3600 ppi. Codes from an 1800 ppi search were reused for a 3600 or 7200 ppi table, while the same scan in a fresh process searched at its own timing. On an 8200i SE the two searches differ by at most one code, so this mattered little in practice.
  - **Now.** A forced calibration always searches. Otherwise codes are reused only when they were measured under the new resolution's strip timing (the ME long-pass remeasure, or a dpi change within the same regime). The reuse came in with the consecutive-scan `0xcd` fix; the hang itself is handled by resetting the scan engine before each stationary strip, which every AFE strip still does.
  - **Hardware.** 8200i SE, one session with a fresh cache: 1800 ppi scan, 3600 ppi scan (re-search), forced 3600 calibration (re-search), 1800 ppi scan. Every AFE strip read cleanly with no `0xcd` timeout or START retry, and image levels matched within 0.2 %.
- **Multi-exposure long pass metered the film holder** (8200i SE, 8100 V2, 8300i SE). The adaptive long exposure targets the 5th percentile of the short pass, taken over the whole frame. The default one-inch frame carries about 5 % near-black holder rows and columns, which is right at that percentile, so the proposal was set by the holder and went to the 85000 cap.
  - **Hardware.** 8200i SE, 900 ppi default frame: 38 holder rows and 12 columns read near black (5.4 % of pixels), and the proposal was 603448. Metering inside the frame gives blue p05 ≈ 1150 DN and a proposal of about 120000. That negative is dense enough to need the cap either way; a thinner one now gets the exposure its film asks for instead of the cap.
  - **Now.** The selector meters inside the same 4 % border inset the film-base makeup already uses.
- **Calibrations were reused across sessions indefinitely** (8200i SE, 8100 V2, 8300i SE). The first calibration of each resolution and crop was saved and reused by every later session: AFE codes and the per-column shading table, whatever the lamp or sensor state when it was measured (#124 showed both matter). It could not tell scanners apart either: every GL128 unit reports the same USB serial (`20241113`), so a replacement unit, or a second one on the same machine, reused the first one's shading.
  - **Now.** Each session measures once per resolution and crop, then reuses that within the session. The file keeps one entry per window (saved entries are replaced, not accumulated). `Calibrator(reuse_saved=True)` restores the old cross-session reuse for tools.
  - **Hardware.** 8200i SE, two sessions on one cache file, two scans each at 900 ppi: the first scan of each session measured (11.7 s), the second reused (7.5 s). The file held one entry afterwards.
- **`single_pass_exposure` was silently ignored with `infrared=True`** (8200i SE, 8300i SE). A colour + IR scan runs through the multi-pass path, which only honoured `single_pass_exposure` when `n_passes > 1`, so `scan(infrared=True, single_pass_exposure=…)` scanned at the default exposure without a warning. It now sets the colour pass, and the IR pass follows it, as `me_short_exposure` already did. On an 8200i SE both passes ran at the requested 20000. The scanner commands are byte-identical to `scan(infrared=True, me_short_exposure=…)`.
- **`examples/scan.py` crashed on the 7600i v1 and did not scan the default frame.** The example built a Scan Lab bring-up geometry (`bringup_scan_geometry(..., "preview_safe")`) and passed it to `scan()`.
  - **7600i v1:** it raised `AttributeError: 'Model7600iV1' object has no attribute 'oversample_for'`, although the example lists the model as scan-ready (and its session rejects `geometry=` anyway).
  - **GL128:** it scanned the Lab "Full window" (1801 rows at 1800 ppi, 7206 at 7200) instead of the default frame `scan()` returns (1800 / 7200).
  - **Now** it scans the default full frame, like the README quick start. The ME and IR prompts follow the model's `multi_exposure_resolutions_dpi` / `infrared_resolutions_dpi`, so the 7600i v1 is offered IR at 3600 and 7200 dpi.
- **A damaged calibration cache stopped the scanner from opening.** The cache loader caught unreadable JSON but not a bad entry inside valid JSON. One entry whose `dark`/`white` length did not match `pixels`, a missing key or invalid base64 made `Scanner.open()` raise (`ValueError: cannot reshape array…`), and so did a file whose top level was not an object or whose `version` was not a number. Damaged entries are now skipped with a warning (that window is measured again, and the next save drops them), and a malformed file is ignored like an unreadable one.
- **Exposure overrides accepted `True` and rejected NumPy integers.** `single_pass_exposure=True` passed validation as exposure 1, while `np.int64(20000)` (for example a value read from an array or a slider model) raised `TypeError`. `n_passes` rejected NumPy integers the same way. Both validators now accept any integer type, including NumPy's, return a plain `int`, and reject `bool` with `TypeError`.
- **GL128 error messages pointed to a file that does not exist.** The travel-limit, feed-size and home errors said "see `captures/8200i-se/MOTOR.md`", which is in neither this repo nor the published capture dataset. They now point to `docs/gl128-model-comparison.md`, section 4 (motor). Code comments citing the also-missing `CALIB.md`, `PROTOCOL.md` and `SESSION_LOG.md` now point to that doc and the dataset's `SESSIONS.md`. The unused `Gl128ScanSession._await_agohome_park` flag is removed.
- **GL128: the scanner could hang, needing a power-cycle, after a multi-exposure scan** (8200i SE, 8100 V2, 8300i SE). After an image pass at a raised exposure, the next stationary calibration strip never completed. Status stayed at `0xc9` (home, buffer empty, motor enabled) with motor power off (`0x02=0x00`), and only a power-cycle cleared it. With default settings, a multi-exposure scan (long pass at 85000) followed by a scan at another resolution or crop hung every time on an 8200i SE (3 of 3). A colour + IR scan with its colour pass at a manual 20000 hung in 2 of 5.
  - **Cause.** SilverFast rewrites the full ASIC register table before every block of stationary strips that follows an image pass: at the next scan, between the multi-exposure passes, and before the IR calibration of a colour + IR scan. pyopticfilm booted the ASIC once per session, so those strips ran on whatever state the last image pass left. Reloading only the per-channel exposure tables, or adding SilverFast's 1-step move, did not help; the move can also take the carriage off the home sensor, so it is not used.
  - **Fix.** Before the first stationary strip after an image pass, the ASIC is re-initialised (boot sequence and tables), then the scan clock is restored. AFE codes are kept, and the ASIC shading table is measured or uploaded again as usual. On an 8200i SE: 0 hangs in 10 rounds (5 × multi-exposure then a new resolution, 5 × colour + IR at 20000), with image levels unchanged against `main` (within 0.2 %, IR included).
  - **Safety net.** If a strip still gets stuck that way, the scan now stops at once with the new `ScannerStuckError` (a `ScanError`) asking for a power-cycle. It used to log "scan engine not idle", turn the IR calibration failure into a warning, try to position the carriage, and wait up to 60 s for a park, after which the scanner had dropped off USB. The check fires when the motor flag stays set through the whole 2 s idle wait with motor power off at home; a healthy settle takes about 20 ms. The older `0xcd` case (`AGOHOME` still armed), which the retry recovers, is not affected.

- **GL128 AFE gains changed with sensor temperature and idle time** (8200i SE, 8100 V2, 8300i SE; [#124](https://github.com/jboneng/pyopticfilm/issues/124)). The first AFE search after power-up gave pre-offsets around `-25` and gains 2–3 codes lower than later sessions (`-105`, `35/25/32` on an 8200i SE).
  - **Cause.** The AFE search first reads the sensor's shielded optical-black pixels at gain 0. The first line after the CCD has sat unclocked carries the charge it gathered meanwhile, so it reads high. On a warm 8200i SE the error grows with idle time: +60 counts after 0.2 s, +270 after 1 s, +590 after 10 s. It is smaller on a cold sensor, so the result depended on both. SilverFast probes the same way; its captures were taken warm and show the "after idle" reading.
  - **Fix.** The search now clocks one throwaway strip before it probes, so the probe reads true black every time. The white targets for the gain step are scaled so that this settled measurement lands on SilverFast's warm gains. The scale comes from wide-strip means measured both ways on the 8200i SE. SilverFast's own targets are kept as `AFE_SF_WHITE_TARGETS_*`.
  - **Hardware.** On the 8200i SE, searches after 30 s idle and back to back now give the same pre-offsets (`-20/-18/-20`) and gains (`35/25/32`). Before, the same scanner gave `-104` and `-31`. Colour + IR scans at 1800 ppi match `main` in level, noise and flatness. The final black offsets are unchanged, because that probe always follows another strip.
  - **Recalibration.** Calibration cache v19 discards older entries, which may hold gains from a cold search.
- **GL128 image line count and window differed from SilverFast** on full frames and crops (8200i SE, 8100 V2, 8300i SE).
  - **Line count, full frames.** SilverFast scans `frame + round(48 × dpi / 7200) + (5 at 7200 ppi, else 1)` lines: one inch, plus the blue line-distance shift, plus a short tail. That gives 605 at 600 ppi, 1209 at 1200, 2417 at 2400, 3625 at 3600 and 7253 at 7200, on all three models. `LINCNT` is that × 4 on the 8200i SE and 8100 V2, × 1 on the 8300i SE. pyopticfilm derived the count from the 25.59 mm window height plus its stagger lines. That was one line short at 600–1200 ppi, one line long at 2400 and 3600, and four lines long at 7200 on the 8100 V2.
  - **Line count, crops.** SilverFast uses the same margin on top of the crop's own height. pyopticfilm scanned only the crop height, so line-shift alignment cut the last 4–48 rows (the blue shift at that resolution) off every crop.
  - **Window.** SilverFast's STR moves from the full-frame STR (242) in whole output pixels, and the width is `round(w × dpi)` rounded down to even. pyopticfilm snapped the native span down to a multiple of 4. At 1440 ppi that dropped two pixels: the full frame came out 2072 wide with END 10602, against SilverFast's 2074 and END 10612.
  - **Now.** Image passes use SilverFast's rules. Full frames match its captures at every resolution on all three models, and its 8200i SE ladder crop is reproduced exactly at every rung (STR, END, `LINCNT`). The margin is removed after alignment, so a full frame is still exactly one frame and a crop now keeps its full requested height. A crop never travels past the end SilverFast's own full frames reach: near the bottom of the window it keeps as much margin as fits, and loses the rest as before.
  - **Hardware.** Tested on the 8200i SE against `main`, with fresh calibration per run. Row offsets stayed within the scanner's normal registration jitter (two `main` scans at 3600 ppi differed by 3 rows between themselves).
    - Full frames at 600–3600 ppi: same size and rows (correlation 0.993–0.999), and level, noise and flatness within run-to-run drift. At 600–900 ppi the carriage now stops where SilverFast's full frames end.
    - 1440 ppi full frame: 2074 wide with END 10612, like SilverFast.
    - Crops at 1800, 3600 and 7200 ppi: they kept their requested height (1088 rows at 1800 where `main` gave 1076; a 7200 ppi band 725 rows against 677). A crop to the bottom of the window stayed within travel.
- **GL128 shading strips ran with different line timing and white-strip carriage speed from SilverFast** (8200i SE, 8100 V2, 8300i SE). Two settings change together on SilverFast's dark and white strips, and pyopticfilm had neither.
  - **`0x1D` (LINESEL).** SilverFast raises it on both strips at high resolution: `0x81` at 3600 ppi and `0x82` at 7200 on the 8200i SE and 8100 V2; `0x81` at 2400 and 3600 ppi and `0x83` at 7200 on the 8300i SE. pyopticfilm wrote `0x80` on every strip. The image pass (`0x81` at 7200 ppi) and the positioning feeds already matched.
  - **White-strip motor table.** Before every white strip SilverFast uploads its own scan-motor table, `exposure × (LINESEL + 1) / 4`: 3500, 7000 and 10500 on the 8200i SE and 8100 V2, 3750, 7500 and 15000 on the 8300i SE. It does this in every capture from 150 to 7200 ppi. pyopticfilm reused the image pass's table, so the carriage moved at a different speed during the strip: 3× SilverFast's at 600 ppi on the 8200i SE, 6× on the 8300i SE.
  - **Result.** Both strips now use SilverFast's values. AFE strips, feeds and the image pass are unchanged.
  - **Recalibration.** Calibration cache v18 discards older entries, so the first scan after upgrading recalibrates.
  - **Hardware check.** On the 8200i SE, 600, 1800, 3600 ppi and a full-width 7200 ppi band ran cleanly. The wire values matched SilverFast, and image level, noise and flatness matched `main`. The 8300i SE and 8100 V2 values come from their own SilverFast captures and have not yet run on those models.
- **GL128 default full-frame scans at 1440 ppi (8200i SE, 8100 V2) and 7200 ppi (8100 V2) raised `ScanError`** (`Image LINCNT 5804 at 1440 dpi … past the 48.7 mm scan-window end`). The image-pass motor gate stopped every scan at `scan_window_end_steps` (27636), but SilverFast's own full frames run up to 12 steps further: the 8100 V2 captures scan LINCNT 5804 at 1440 ppi and end at 27648 at 600 and 720 ppi. The gate now uses that limit, `max_travel_end_steps` (27648), through the new `max_safe_lincnt_for`. Every SilverFast full-frame LINCNT on the three models fits, and anything longer is still refused. Crop sizing in Scan Lab keeps the scan-window end, so crops and the Full window are unchanged.
- **GL128 image passes overwrote the calibrated blue AFE offset** (8200i SE, 8100 V2, 8300i SE). The frontend is written through ports: `0x51` selects the AFE index and a write to `0x5E` commits the value. Before every image pass, pyopticfilm programmed the calibrated AFE codes and then rewrote its whole register cache, which includes the boot value `0x5E=0x1F`. With `0x51` still pointing at index 7, that set the blue offset to `0x1F` regardless of calibration. A pyopticfilm USB capture on the 8200i SE shows it on the wire (blue offset `0x10` → `0x1F`). The blue black level in the image no longer matched the level the shading dark terms were measured at. SilverFast never writes `0x5E` after its final AFE programming. The image-pass register write now skips `0x51`/`0x5D`/`0x5E`, so the calibrated codes stay as programmed.
- **GL128 AFE calibration pinned every offset at its floor and set the gains about half as high as SilverFast** (8200i SE, 8100 V2, 8300i SE). The offset search tried to bring the *white* level to `0x3000` (12288), which an offset can't reach once the gains put white at 45–50k. Every search therefore walked all three offsets down to the `0x10` floor: a real 8200i SE ended at `10/10/10`, and the tester's 8300i SE logged `offsets=(16, 16, 16) means=(44147,49427,46906)`. The black level was never measured. The gains came from a heuristic fitted under different strip timing, landing around half of SilverFast's (8200i SE `12/0F/12` against `26/1D/24`), so the shading table had to make up the difference digitally.
  - **What SilverFast does.** The AFE now does the same, taken from the strip pixel data in SilverFast's own captures. The first 60 pixels of the AFE strip are shielded optical-black pixels.
    1. With gains at 0, it probes offsets `0x80` and `0xFF` and sets offsets that put optical black just above 0.
    2. It reads the wide strip and sets each gain with the AD9826 law, `trunc(75.6 − 75.6·mean/target)`, using per-channel targets.
    3. It probes again at the new gains and puts optical black at `0x500` for colour, 0 for infrared. These are the registry's `LINEDARK` values.
  - **AFE strip timing.** The strips now use SilverFast's timing:
    - LPERIOD `10979`/`13445`, or `11107`/`16040` from 3600 ppi;
    - `0x2B` `0x02`/`0x17`;
    - `0xA3=0` and `0xA6`–`0xA9 = 00 01 00 01`.
  - **Checked against SilverFast.** Replaying 21 captured SilverFast searches (all three models, colour and IR, 600–7200 ppi) through the new code gives SilverFast's gain codes within 1 and its offset codes within 3.
  - **Fallback.** If a channel's black does not respond to the offset probe, that channel uses SilverFast's typical codes and a warning is logged.
  - **Recalibration.** Calibration cache v15 discards older entries, so the first scan after upgrading recalibrates.
- **GL128 `LPERIOD` (`0x28`) on the 8200i SE and 8100 V2 came from a crop, not a full frame**. pyopticfilm's per-PPI table was taken from 8200i SE session 13, a 24.2 mm crop (window span 10224), so full frames ran 3–72 counts below SilverFast's value (1800 ppi: 11490 against 11499; 7200 ppi on the SE: 15963 against 16035). The 8100 V2's and 8300i SE's own LPERIOD values were the same thing measured on full frames, not model differences.
  - **The rule.** SilverFast's value depends on the window, not the model: `10851 + pixels / 4` (`/ 2` from 3600 ppi), with `pixels = (END − STR) × ppi / 7200`. It reproduces exactly every SilverFast LPERIOD checked in the captures: image passes, shading strips and AFE strips, full frames and crops (spans 9912–10370), on all three models.
  - **What changes.** pyopticfilm now programs the rule for each pass's own window, so full frames match SilverFast and crops get SilverFast's lower values too. The AFE strip line periods from the SilverFast AFE fix come from the same rule.
  - **Recalibration.** Calibration cache v16 discards older entries, because the shading strips on the 8200i SE and 8100 V2 now run at the new value.
- **GL128 dark and white shading strips used the wrong clock settings at most resolutions** (8200i SE, 8100 V2). The dark and white strips that calibration reads at home are clocked and buffered by `0x2B`, `0xA5` and `0xAB`.
  - **Before.** pyopticfilm wrote SilverFast's dark-strip values only at 1200 and 1800 ppi, and the image pass's values everywhere else. At 600 ppi that was `01/02/02` where SilverFast writes `02/01/30`; at 3600 ppi `04/01/01` where it writes `0C/01/30`. The white strip was wrong at 2400 ppi (`A5/AB` `01` instead of `02`) and 3600 ppi (`0x2B` `04` instead of `08`). None of it followed the window width.
  - **The rule.** SilverFast's values depend on the strip width, with `pixels = (END − STR) × ppi / 7200` and 6 bytes per pixel:
    - dark: `0x2B = ceil(3 × line bytes / 8192)`, `0xA5/0xAB = 01/30`;
    - white: `0x2B = ceil(line bytes / 8192)` (doubled from 3600 ppi), `0xA5/0xAB = 02/02` (`01/01` from 3600 ppi).

    It reproduces every SilverFast dark and white strip in the 8200i SE and 8100 V2 captures (66 strips, full frames and crops) and the 8300i SE dark strips.
  - **What changes.** Both models now use the rule for each strip's own window. The 8100 V2's hand-coded 7200 ppi white override is gone; the rule gives the same `0x10`. The 8300i SE uses the rule for its dark strip and keeps its own measured white-strip clocks.
  - **Recalibration.** Calibration cache v17 discards older entries.
- **`Scanner.calibrate(mode="infrared")` never started its strips on GL128 scanners** (8200i SE, 8300i SE). The call fell through to the GL845 calibration path, which programs a stationary white strip with motor power on (`0x02=0x10`) and never writes START (`0x0F=0`). On hardware that strip cannot produce data, and the cached result was never used by IR scans anyway. GL128 `mode="infrared"` now runs the same IR calibration every IR scan runs before its IR pass (IR AFE search and IR strips). It returns an entry with the IR white profile and IR AFE codes, does not cache it, and raises `CalibrationError` if the IR calibration is rejected. Checked on an 8200i SE: both IR strips start, the call takes about 5 s, and a colour + IR scan afterwards is unaffected.
- **GL845/GL843/GL842 host calibration captured "dark" with the lamp on.** `_configure` turned LAMPPWR back on after `lamp_off()`, and calibration frames went through the film-base stretch. As a result, dark ≈ white and calibrated scans had heavy vertical streaks. Dark now stays dark, calibration frames are assembled linearly, and a dark frame brighter than half the white is rejected. The calibration cache version is bumped, so stale entries are ignored.
- **7600i v2 white strip sat on the holder edge.** The SANE TA offset (28.5 mm) puts it on the black holder plastic. A Y light profile located the open light path 0.5–5 mm from home, and calibration now uses `calib_white_home_y_mm=1.5`. Calibrated scans no longer show column banding or colour casts.
- **GL845 IR calibration assumed a zero dark level.** At high IR PGA gains the real offset reached 3.2–5.4k on a 7600i v2, about 8% of white. Leaving it in flattened the dust contrast. IR calibration now captures a lamp-off/IR-off dark frame on GL845. On a 7600i v2 sky frame, dust depth increased 13–18%, and IR sky vs film base went from 0.991 to 1.001 (dyes are IR-transparent).
- **A scan abandoned mid-run hung the GL845 until power-cycled.** A host process that died mid-scan left SCAN set and data buffered, and the next session's home command hung a 7600i v2. `init()` on a warm ASIC now clears SCAN, drains the bulk stream and soft-resets. Cold boots skip the check.
- **GL845 feed wait used a fixed 60 s timeout.** The feed runs on the scan slope, so long LPERIODs legitimately take longer (68.7 s at 1800 dpi/65000). The timeout now scales with LPERIOD, and a stall (10 s without step progress) fails early.
- **7600i v2 column banding from a noisy dark reference.** The dark was a median over the 2 mm strip (~141 lines at 1800 dpi), which left 5–8 DN of per-column error (blue 7.7 DN). That repeats on every image line. The dark is now a mean over 1024 lines (`calib_dark_lines`): per-column error is 1.5–2.4 DN, and single-column blue banding on an NC400 sky went from 0.24% to below measurement. Calibration takes ~5 s longer.

### Changed

- **GL128 multi-exposure and Multi-Pass work at 7200 dpi again** (8200i SE, 8100 V2, 8300i SE, 135i). `Scanner.scan` and `Gl128ScanSession.run` accept `multi_exposure=True` and `n_passes > 1` at 7200 dpi. `multi_exposure_resolutions_dpi` and `multi_pass_resolutions_dpi` now list every resolution. Scan Lab enables **Multi-exposure (ME)** and **Passes** at 7200. The short pass and every Multi-Pass repeat keep the 28000 motor-table floor that single-pass scans use (15000 on the 8300i SE).
  - **Why the long pass failed.** These modes were turned off because, on the 8200i SE, a 7200 dpi ME long pass at 64000 read at about 1 MB/s and the scanner dropped off USB; the 8100 V2 hung. pyopticfilm wrote LINESEL 1 (`0x1D=0x81`) and three lines of `0x2B` buffer on every 7200 dpi image pass. SilverFast writes those only on the short pass, and its ME long pass uses `0x80`, two lines of buffer and a scan motor table equal to the exposure (8100 V2 SilverFast capture). With `0x81` the ASIC timed each line at twice what the motor table said.
  - **Now.** LINESEL and `0x2B` follow the pass (`Gl128Common.image_linesel_for`, `image_dummy_for`), and the scan motor table is `exposure × (LINESEL + 1) / oversample` (`× dpi / 14400` on the 8300i SE; `scan_motor_period_for`) ([#157](https://github.com/jboneng/pyopticfilm/pull/157)). Single-pass and Multi-Pass registers are unchanged.
  - **Long pass up to 64000 at 7200 dpi**, the 16-bit motor-table limit (`me_long_clamp_max_native`). It applies to adaptive and fixed modes, so the 8300i SE's fixed long runs at its 60000. Other resolutions keep 14000–85000, and a manual `me_long_exposure` is still written verbatim.
  - **Hardware.**
    - 8100 V2: full frames at 42000 and 64000 and an adaptive full frame, no read gaps, parked at home (#157).
    - 8200i SE: an adaptive crop and full frame. Adaptive chose 64000; the full frame read the short pass at 5.56 MB/s and the long at 2.43 MB/s, with no gaps, and parked at home.
    - 8300i SE: not yet run at 7200 dpi. Its long-pass `0x2B` is derived, not captured ([#158](https://github.com/jboneng/pyopticfilm/issues/158), [#159](https://github.com/jboneng/pyopticfilm/issues/159)).
- `merge_exposures` estimates the row warp and shift field itself unless given `align_shift` or the new `align_transform`. `exposure_ratio_*` in `FusionStats` is now the upper-tone gain of the level curve.
- The multi-exposure merge runs on up to 8 threads. A 19 MP frame takes about 3 s to register and 11-27 s to warp and merge, depending on system load.
- **OpticFilm 7600i v2 is hardware-tested** (`07b3:0c3b`, bcdDevice `0x0605`, GL845): `MODEL_7600I_V2.scan_ready` is `True`, so `Scanner.open()` scans, calibrates and parks it without a lab override, including colour + IR and multi-exposure. The scan validation set is now 8200i SE + 8100 (V2) + 8300i SE + 7600i v1 + 7600i v2. Lock oracles are at `tests/model_lock/opticfilm_7600i_v2/`. The GL845 8200i and other GL845 aliases stay gated. Evidence: [docs/scanner-validation.md](docs/scanner-validation.md) and [docs/opticfilm-7600i-v2.md](docs/opticfilm-7600i-v2.md).
- **Multi-exposure fits its noise model from each scan.** The merge weighted the passes with a provisional model (`α=1, β=4096`, about 64 DN read noise) on every scanner. It now fits α and β per channel from the scan's own aligned short/long pair, with no user calibration. A channel keeps the defaults if it has too few valid pixels or the fit is out of range, and setting both `me_noise_alpha` and `me_noise_beta` on the model skips the fit. The long pass's variance now allows for the sub-pixel shift applied to it; it was overstated by up to 4× at half-pixel shifts, which underweighted the long pass. The fit adds about 1 s on a 24 MP frame. Multi-Pass stacking (`merge_n_passes`) still uses the defaults.
  - **Hardware.** On a 7600i v2 sky bracket, this and the merge fixes above cut blue noise from 5.64 % to 4.89 %.
- **GL128 IR white strip is read moving, like SilverFast's** (8200i SE, 8300i SE). SilverFast reads the IR white strip like the colour one: DVDSET armed on a unity table with zero dark terms, and the motor running. pyopticfilm read it stationary at home, so anything sitting on the white reference at that one spot went into the IR column profile. It now uses the colour white strip's path (unity table, `MTRPWR|AGOHOME`, parks after). The IR plane is unchanged on the 8200i SE (fine streaking 0.290% vs 0.29%).
  - **IR DVDSET stays off, unlike SilverFast.** SilverFast also arms DVDSET for the IR image pass with a per-pixel IR table. That was tried and measured on the 8200i SE: no clipping (the 2026-08 reason for turning it off no longer applies), but the per-pixel table imprints the white strip's column structure, about 1.4–1.8× the fine vertical streaking of the host flatten. The IR plane keeps the host flatten.
- **GL128 positioning feeds run under the image pass's registers, as SilverFast's do** (8200i SE, 8100 V2, 8300i SE).
  - **SilverFast.** It programs the scan's own registers before both positioning feeds, on every model and PPI: DPISET, pixel clocks, LPERIOD, window, exposure, `0x1D` and the depth pair `0x33`/`0xAF`. The feed itself only sets `0x01=0x22`, `0x05=0x48`, `0x02=0x18`, the feed length and `0xAF` (`0x7F` for the reference feed, `0xFF` for the scan-start feed).
  - **Before.** pyopticfilm used a fixed recipe: DPISET 200, clocks `02`, exposure 14000 even on the 8300i SE, and `0x33=0x04` against `0xAF=0xFF`. #102 showed `0xAF` changes the actual feed distance, and `0x33` is its partner.
  - **Checked against SilverFast.** The feeds now match its captures register for register on the 8300i SE (900–7200 ppi, colour and IR) and the 8100 V2 at 7200 ppi; the remaining differences belong to other registers.
  - **On the 8200i SE.** Three scans each before and after landed the frame within the scanner's normal jitter (about 0.5 rows at 1800 ppi), and feed times were unchanged.
- **GL128 dark and white shading strips write `0xA6`–`0xA9` themselves** (8200i SE, 8100 V2, 8300i SE). SilverFast writes `00 01 00 01` there on every calibration strip (AFE, dark and white) and `00 00 00 00` on feeds and the image pass. pyopticfilm wrote it only on the AFE strips, and the shading strips inherited it. When a shading run reuses the previous AFE result, the last image pass has already reset these registers to `00`, so the strips would have run with different values from SilverFast. The wire values of a normal scan are unchanged (checked on the 8200i SE: 1800 ppi colour + IR and multi-exposure).

- Rework GL845 home/park to use a SANE-style reverse mini-scan and verify that the motor stops. The direct AGOHOME/FEEDL seek timed out after a full-area 3600-dpi scan and left the motor enabled. Covered by mock tests and supervised runs on a 7600i v2 (crops and full frames at 900–7200 dpi).
- GL845 home keeps the lamp state, and image captures wait for the LED to settle after it turns on. Stop failures no longer hide the original capture error, and single-pass GL845 scans park the head after a failure. GL843/GL842 keep their previous home/stop path.
- GL845 multi-pass scans (colour + IR, multi-exposure) park the head after a cancel or failure. GL843/GL842 still reject them with `NotImplementedError`.

### Notes for integrators

- `Gl128.search_afe(method=..., resolution=...)` replaces `search_afe(config=..., method=...)`. `resolution` selects SilverFast's strip line periods for that scan. `Gl128.acquire_afe_strip` takes an optional `timing=AfeStripTiming(...)`.
- `coarse_gains_from_wide_means(means, *, targets=...)` now uses the AD9826 law with per-channel white targets instead of `round((65535 − mean) / 1155)`.
- New in `pyopticfilm.scan.calib_gl128`: `optical_black_means`, `offsets_for_black_level`, `afe_strip_timing`, `AfeStripTiming` and the `AFE_*` targets.
- Removed:
  - from `pyopticfilm.scan.calib_gl128`: `adaptive_afe_white_target`, `AFE_WHITE_TARGET_SF` / `_MIN` / `_MAX`, `AFE_OFFSET_MIN`, `AFE_GAIN_COARSE_DIVISOR` and `COLOR_AFE_SESSION04_OFFSETS`;
  - from `pyopticfilm.asic.gl128`: `IR_AFE_FALLBACK_GAINS`, `IR_AFE_FALLBACK_OFFSETS` and `IR_AFE_HEALTHY_MEAN`.
- `search_afe_codes` and `AfeSearchConfig` remain for GL845.
- `Gl128Common.line_period_for(resolution, *, span=None)` takes the window span (`END − STR`, native pixels) and defaults to SilverFast's full frame. New in `pyopticfilm.device.gl128_common`: `lperiod_for_window`, `lperiod_for_line`, `LPERIOD_BASE` and `FULL_FRAME_SPAN_NATIVE`. `lperiod_by_dpi` is now one shared full-frame table on `Gl128Common`, no longer declared per model.
- `Gl128.position_for_full_frame_scan(..., scan_regs=None)` takes the image pass's register set; both feeds then run under it. Without it the fixed feed recipe is used.
- `Gl128Common.shading_strip_clocks(resolution, *, dvdset, span=None)` takes the strip window span and defaults to SilverFast's full frame. New in `pyopticfilm.device.gl128_common`: `shading_clocks_for_window`. Removed: the `shading_dark_dummy_by_dpi` / `shading_dark_pixel_clock_a_by_dpi` / `shading_dark_pixel_clock_b_by_dpi` fields and the `SHADING_DARK_*_BY_DPI` tables.
- `Gl128Registers.AHB_CHANNEL_R` / `_G` / `_B` are renamed `AHB_SCAN_MOTOR_0` / `_1` / `_2`. The three windows at `0x10000000`/`0x10004000`/`0x10008000` all get the same scan motor table (`Gl128Model.scan_motor_table`), and a mismatch with `REG_EXPOSURE` jams the motor ([#66](https://github.com/jboneng/pyopticfilm/issues/66)); they were never per-colour exposure. The AFE and shading strip reads use the same address under its own name, `AHB_RAM_BASE`. Register values on the wire are unchanged. `exposure_table`, `channel_exposure_for` and `native_image_exposure_factor` keep their names; their docstrings now describe the motor table.
- `FusionStats` gains `exposure_ratio_per_channel`, `noise_alpha`, `noise_beta` and `noise_fitted`, one value per channel. `exposure_ratio_used` stays and now holds the mean of the per-channel ratios. `merge_exposures`, `merge_exposures_result` and `merge_n_passes` take `alpha` / `beta` as `None` by default.

### Contributors

- [@beegus](https://github.com/beegus) for OpticFilm 7600i v2 (GL845) support and its hardware sign-off ([#151](https://github.com/jboneng/pyopticfilm/pull/151), [#152](https://github.com/jboneng/pyopticfilm/pull/152), [#153](https://github.com/jboneng/pyopticfilm/pull/153)): the GL845 dark-calibration, home/park and error-handling fixes, colour + IR, multi-exposure, auto exposure, the pre-feed and `ScanImage.ir_tracks_image`, plus the hardware testing and measurements behind them on a physical 7600i v2, including the light-path profile that found the white-strip position, the read-noise and LPERIOD envelope measurements, and the HP5 Plus and Tri-X 400 infrared tests.
- [@theaino](https://github.com/theaino) for testing the `staging` branch (#131–#145) on the 8300i SE before it reached `main` ([#143](https://github.com/jboneng/pyopticfilm/issues/143)), and for the 8300i SE SilverFast USB captures and frame-position tests from [#98](https://github.com/jboneng/pyopticfilm/issues/98) and [#102](https://github.com/jboneng/pyopticfilm/issues/102). The #102 results showed that `0xAF` changes the feed distance, which led to the positioning-feed fix. The same 8300i SE PPI-ladder captures gave the 8300i SE's fractional unstagger at 2400 dpi and its `(4, 0)` at 7200 dpi ([#161](https://github.com/jboneng/pyopticfilm/pull/161)).
- [@TobbyTravel](https://github.com/TobbyTravel) for finding why the 7200 dpi multi-exposure long pass hung. They decoded the 8100 V2 SilverFast 7200 dpi ME capture register by register and wrote the LINESEL / line-buffer fix that brought multi-exposure back at 7200 dpi ([#157](https://github.com/jboneng/pyopticfilm/pull/157)). They also tested it on the 8100 V2 (crops and full frames at 42000, 64000 and adaptive) and opened the hardware-verification request for the other models ([#158](https://github.com/jboneng/pyopticfilm/issues/158)). Their 8100 V2 SilverFast captures (`04_color_7200`, `06_ppi_ladder`) gave the V2's 1440 / 2400 dpi unstagger values ([#161](https://github.com/jboneng/pyopticfilm/pull/161)).
- [@krixkrax615](https://github.com/krixkrax615) for first reporting that the boot value `0x5E=0x1F` overwrites the calibrated blue AFE offset ([#97](https://github.com/jboneng/pyopticfilm/issues/97)), and for the 4-line CCD stagger at 7200 dpi reported in the same issue, the `(4, 0)` correction that the 8200i SE and 8300i SE now use as well ([#160](https://github.com/jboneng/pyopticfilm/pull/160), [#161](https://github.com/jboneng/pyopticfilm/pull/161)).

## [1.3.8] - 2026-10-26

### Added

- **Native NumPy pass registration** (`pyopticfilm.registration`): hierarchical windowed phase correlation with Guizar-Sicairos subpixel refinement on the refine ROI, mode-specific planes (Multi-Pass luminance, Multi-Exposure clip-aware, RGB↔IR gradient maps), integer-exact and separable bilinear/Keys-cubic resampling, and Multi-Pass row-banded Y profiles. ME short/long, Multi-Pass stacking, and IR→RGB alignment use this engine only. `tools/audit_me_bracket --align` and `tools/bench_registration` report accuracy, apply MP/s, and staged timings.
- **Scanner buttons (GL128)** ([#107](https://github.com/jboneng/pyopticfilm/pull/107), [#109](https://github.com/jboneng/pyopticfilm/pull/109)): `Scanner.button_state(timeout_ms=...)` reads the USB interrupt endpoint (`0x83`) once and returns the `pyopticfilm.asic.buttons.Button` values pressed since the last read: `QUICK_SCAN` (`0x08`) and `INTELLI_SCAN` (`0x40`). With no press it returns an empty set, whether the read times out or the scanner answers with an empty packet. The scanner holds a press until it is read, so polling every few hundred milliseconds catches every press, one per poll. Tested on the 8300i SE and 8200i SE; the 8100 V2 is untested. Other ASICs don't have the method yet (see Notes for integrators).
- **Contributor guide for new models and ASICs** ([docs/adding-models-and-asics.md](docs/adding-models-and-asics.md)): where a new scanner's code goes, how to lay out a sibling leaf on `Gl128Common`, every registration point, the tests and goldens to add, the `scan_ready` sign-off steps, and pitfalls from adding the 8100 V2 and 8300i SE. Linked from `CONTRIBUTING.md`.
- **`examples/buttons.py`**: polls the buttons and prints each press with the action a host would map it to (preview or full scan). The README lists both examples and has a short buttons section.

### Fixed

- **RGB↔IR residual on pre-aligned pairs**: coarse still locks with gradients for multimodal shifts; when that coarse shift is already small, a same-scale structural-luma re-estimate is merged per-axis with the gradient seed (agree → luma; disagree → smaller |shift|) so a competing ~1–2 px X/Y lobe cannot win. Full-res luma ROI refine is only kept as a ≤0.25 px polish around that seed; RGB↔IR never integer-snaps. Larger shifts refine on integer-sliced luma ROIs (remap pre-shift, multi-ROI response-filtered median near the seed).
- **Registration remap parity**: `warp_shift` / linear / cubic / integer match banded `warp_row_shifts` (`dst = src(x - dx, y - dy)`), so Translation `apply_transform` actually aligns. ROI integer pre-shift uses the same convention. Guizar subpixel refine matches 5×5 centroid sign (ME/MP); RGB↔IR refine stays phase-only centroid.
- **GL128 frames were 24 px narrower than SilverFast at 1800 dpi and lost holder/film on the left** (8200i SE, 8100 V2, 8300i SE) ([#102](https://github.com/jboneng/pyopticfilm/issues/102)): pyopticfilm shifted the image window by 96 native clocks (STR/END 338/10706 instead of SilverFast's 242/10610) and trimmed up to 24 dark columns from the USB ENDPIXEL side, which is the image left after mirroring. The trim was added for a near-zero band that pyopticfilm, not SilverFast, produced at that edge. SilverFast's raw USB lines from the 8200i SE and 8300i SE have no such band, and a live 8200i SE scan with the current driver now shows the holder edge there instead. The trim was cutting real holder and film columns. All three models now program SilverFast's window and keep every column: 2592 px at 1800 dpi for a full frame, the same as SilverFast.
- **GL128 frames started about 0.5 mm higher than SilverFast's and moved between scans** (8200i SE, 8100 V2, 8300i SE) ([#102](https://github.com/jboneng/pyopticfilm/issues/102)). The second positioning feed reused the first feed's `0xAF = 0x7F`. Every SilverFast capture, on all three models and at every PPI from 150 to 7200, writes `0xFF` before that feed. With `0x7F` the feed ran slower and stopped about 270 steps short, so at 1800 ppi on the 8200i SE the frame began 34 rows higher than SilverFast's. pyopticfilm also checked for the end of the first feed only every 55 ms while the carriage kept moving, so the frame moved by up to 15 rows from scan to scan. It now checks every 2 ms. On the 8200i SE the frame now lands within 1 to 2 rows of SilverFast's in every scan. `docs/register-reference.md` now lists `0xAF`'s feed values.
- **GL128 carriage could run into the end stop during positioning** (8200i SE, 8100 V2, 8300i SE). The first positioning feed is not a fixed distance: it stops when the scanner signals the reference point (vendor probe `0x21 = 0x04`), about 0.9 s after it starts on every model and PPI. If the carriage started off home and missed that signal, pyopticfilm waited up to 30 s while the feed ran its full step count, driving the carriage into the end of its travel and dropping the scanner off USB. That feed now gives up after 2.5 s, cuts motor power and raises `MotorTimeoutError`.
- **GL128 second positioning feed could stop early with the motor still running** (8100 V2, 8200i SE, 8300i SE) ([#111](https://github.com/jboneng/pyopticfilm/pull/111), [#97](https://github.com/jboneng/pyopticfilm/issues/97)). pyopticfilm ended both positioning feeds when the vendor probe `0x21` read `0x04`. On the 8100 V2 that probe could read `0x04` about 50 ms into the second (scan-start) feed while the carriage was still moving, so pyopticfilm cut motor power mid-ramp: the feed stalled with a whine and the next park took 2 to 2.5 s. SilverFast never reads `0x21` on that feed, on any of the three models. It waits on status `0x101` until `FEEDFSH` is set and the motor has stopped, about 1.2 s after START. pyopticfilm now does the same on the second feed. The first (reference) feed still stops on the probe, as SilverFast's does. `docs/register-reference.md` now describes `0x21` per feed and per model, correcting its earlier claim that the V2 vendor driver never reads it.

### Changed

- **GL128 default full frames are exactly one inch tall, like SilverFast: 1800 rows at 1800 ppi** instead of 1801 ([#102](https://github.com/jboneng/pyopticfilm/issues/102)). SilverFast reads one inch plus the colour line shift plus one row, and returns the inch. pyopticfilm returned whatever was left after the line shift, so from 1800 ppi upwards the frame came out 1 to 5 rows too tall (for example 1801 at 1800 ppi and 3602 at 3600 ppi). On the 8200i SE, 8100 V2 and 8300i SE, a full-frame scan with no `area` is now cut to the inch after line shift and unstagger. Scanner registers and travel are unchanged. Crops and Scan Lab's Full window keep their current height.
- **Scan Lab prescan background** is light grey instead of near-black, so dark film-holder edges stand out against the canvas. The other image tabs keep the dark background.
- **Registration estimate** builds coarse planes before gradients/FFT (block-mean first for RGB↔IR), refines a 512² integer-sliced center ROI (no full-frame warp during estimate), uses float32 FFTs, and keeps regional 3×3 checks off by default. Fractional apply uses slice-copy bilinear (no full `mgrid`). Typical estimate on 1800/3600 dpi RGB↔IR drops from multi-second to a few hundred milliseconds.
- **`uv.lock` is committed**, so `uv sync` installs the same dependency versions on every checkout.

### Removed

- **OpenCV entirely**: `opencv-python-headless` is gone from dependency groups; `tools/audit_me_bracket --engine={opencv,both}` and `pass_align.opencv_align_available` are removed. Pass registration and audit tools are NumPy-only.

### Notes for integrators

- GL128 images are wider by `96 × dpi / 7200` px (16 / 24 / 48 at 1200 / 1800 / 3600 dpi) and show slightly more of the frame on the left. Colour shading cached for the old window is re-measured automatically on the first scan, because the cache is keyed by window start and width.
- GL128 frames start about 0.5 mm further into the scan than in 1.3.7 (34 rows at 1800 ppi on the 8200i SE), where SilverFast starts them. Saved `area` crops move with the frame.
- The second positioning feed now runs until `FEEDFSH` instead of stopping on the vendor probe ([#111](https://github.com/jboneng/pyopticfilm/pull/111)), on every GL128 model. It was tested on one 8100 V2 (36 full-length feeds). The frame position on the 8200i SE and 8300i SE has not been re-measured against SilverFast since this change.
- `Scanner.button_state()` returns an empty set when no button was pressed; a `UsbError` from it is a real USB failure, not an idle poll. On GL845, GL843 and GL842 scanners the method raises `AttributeError`, so check `hasattr(scanner.asic, "button_state")` first. Always pass `timeout_ms`: `None` falls back to the device's general USB timeout. Pause polling while a scan runs, and start scans from the host's normal scan path rather than the polling thread.

### Contributors

- [@theaino](https://github.com/theaino) for physical-button support on the 8300i SE ([#107](https://github.com/jboneng/pyopticfilm/pull/107), [#109](https://github.com/jboneng/pyopticfilm/pull/109)): finding that the vendor driver polls interrupt endpoint `0x83`, decoding the QuickScan / IntelliScan bytes, and making idle polls return an empty set. Also for reporting the GL128 frame size and position mismatch against SilverFast ([#102](https://github.com/jboneng/pyopticfilm/issues/102)) with side-by-side SilverFast scans, debug-script runs and a SilverFast USB capture, and for testing [#104](https://github.com/jboneng/pyopticfilm/pull/104) and [#106](https://github.com/jboneng/pyopticfilm/pull/106) on the 8300i SE.
- [@TobbyTravel](https://github.com/TobbyTravel) for running the #102 frame-position script on the 8100 V2 against `main` and an early [#106](https://github.com/jboneng/pyopticfilm/pull/106) build. It showed that copying SilverFast's white-strip carriage move did not move the frame, and that change was dropped from #106.
- [@krixkrax615](https://github.com/krixkrax615) for tracing the 8100 V2 second-feed stall to the vendor probe with side-by-side SilverFast and pyopticfilm USB traces from the same unit, and fixing it ([#111](https://github.com/jboneng/pyopticfilm/pull/111)).

## [1.3.7] - 2026-10-23

### Added

- **GL128 AFE field probe** (`tools/probe_afe_fields.py`): stationary lab tool (carriage at home, motor off, calibration cache untouched) that sweeps FE indices (default `0x02` and `0x05`, any of `0x02`–`0x07` via `--fields`) with the lamp on and off and reports whether each behaves as a gain (AD9826 / 6-bit wrap at `0x40`) or an offset. `--layout planar|chunky` overrides the strip decode. Writes a CSV under `tools/scanlab/runs/afe-probe/`.
- **Calibration diagnostics bundle** (`tools/diag_calibration.py`): runs one forced colour calibration at home (no film, throwaway cache) and writes a zipped folder for bug reports: `info.json` (version, install path, model, USB serial-number string and the `0x36` in use, exposure, sensor registers, cache version and fingerprint), a full DEBUG log, and a USB trace that includes the AFE and shading strip data. A rejected calibration is logged rather than raised, so the bundle is complete either way. `--resolution` picks the dpi; `--reg ADDR=VALUE` overlays a per-scan sensor register for A/B experiments (this run only); `--force ADDR=VALUE` rewrites every write to a register on the wire, including lamp, LED and GPO writes the driver computes itself; `--fake` runs against mock USB.

### Fixed

- **GL128 AFE calibration** (8200i SE, 8100 V2, 8300i SE): the analog frontend follows the AD9826 layout. FE indices `0x02`–`0x04` are 6-bit PGA gains and `0x05`–`0x07` are 9-bit sign-magnitude offsets, probed on the 8200i SE. The driver had the two named the other way round. Fixes on top of the rename:
  - AFE strips are now always decoded as chunky RGB. The lag test often picked planar, which blended all three channels, so the search could not balance them independently.
  - The offset search stays within `0`–`+255`. It used to step into codes `0x100` and up (negative offsets), where the strip gets darker as the code rises, so it ran away to the top and hit the "pegged at max" fallback.
  - PGA gains are capped at `0x3F`. The infrared gain search used to run to `0xFF`, crossing the 6-bit wrap three times.
- **OpticFilm 8300i SE colour calibration** failing with `CalibrationError: Colour ASIC shading failed (white clipped at the rail …)` on some units ([#95](https://github.com/jboneng/pyopticfilm/issues/95), [NegPy #1444](https://github.com/marcinz606/NegPy/issues/1444)): the 8300i inherited the 8200i SE per-scan sensor/AFE timing registers (`0x06`, `0x0B`, `0x52`–`0x57`, `0x5A`/`0x5B`, `0x70`–`0x73`). SilverFast and VueScan program different values on the 8300i at every resolution, and under the SE values the white strip read about twice as hot and clipped. The 8300i SE now uses its own captured values. 8200i SE and 8100 V2 are unchanged (their captures match the shared table).
- **GL128 never set the ASIC clock** (8200i SE, 8100 V2, 8300i SE), the remaining cause of `white clipped at the rail` on 8300i SE units ([#95](https://github.com/jboneng/pyopticfilm/issues/95)): the vendor driver writes the clock through `0x8C` (indices `0x10` and `0x13`) once at boot and again before every scan pass, first the boot value, then the scan value. Boot/scan values are `0x0C`/`0x0C` on the 8200i SE, `0x0E`/`0x0C` on the 8100 V2 and `0x0E`/`0x0D` on the 8300i SE. pyopticfilm skipped both, so the scanner ran on whatever clock it powered up with. On a failing 8300i SE every register, frontend value and RAM upload otherwise matched SilverFast, yet the same AFE probe read 1.54x hotter and the white strip clipped even at the lowest gain. pyopticfilm now sends the same sequence before each colour, IR and multi-exposure pass and before `Scanner.calibrate`. Like the vendor, boot then toggles DRAM enable on `0x0B` (`0x44`/`0x4C` on the 8200i SE, `0x84`/`0x8C` on the V2 and 8300i SE), and each pass rewrites `0x0B` and `0x13` to their scan values right after the clock switch: `0x0B`'s clock bits must agree with `0x8C`. Scanning the 8300i SE on the boot value instead (`0x0E`) ran the motor fast with a rattle and stalled each pass at about 60 %. Calibration caches from earlier versions are discarded.
- **GL128 colour writes `0x37=0xC0`** like the vendor driver, instead of rewriting the `0xB0` readback when switching the IR LED off. Infrared passes are unchanged (`0xB4`, as in the vendor captures).
- **GL128 infrared AFE search** (8200i SE, 8300i SE): the IR gain search switched the IR LED off as well as the white lamp, so it measured a dark strip and drove the gains up until the IR white strip clipped. IR gains now come from a wide strip under the IR LED, the same way SilverFast does it for colour and IR.
- **GL128 infrared scans were never calibrated** (8200i SE, 8300i SE): the IR pass only looked up an IR calibration entry that normal scans never created, so it ran on the colour AFE codes with no white reference. Before each IR pass the driver now runs the IR AFE search and an IR white strip at home (about 10–15 s) and uses the white profile to flatten the IR plane. If the profile is rejected, the IR pass falls back to the colour AFE codes and the per-image flatten, as before.
- **GL128 scans paused every few seconds and rattled at 7200 dpi** on large crops (8200i SE, 8100 V2, 8300i SE) ([#98](https://github.com/jboneng/pyopticfilm/issues/98)): the per-channel exposure table for a native 7200 dpi image held the plain `REG_EXPOSURE` value, half of what SilverFast uploads on the 8200i SE and 8100 V2 (28000, with `REG_EXPOSURE` still 14000). Below 7200 dpi the table already matched the vendor. At the lower value a full-width line came out faster than USB could drain it, so the scanner buffer filled and the motor stopped and restarted. Single-pass colour and IR images at 7200 dpi on the 8200i SE and 8100 V2 now use twice `REG_EXPOSURE` (28000); the 8300i SE follows its own SilverFast rule (see the 8300i SE motor-speed entry). 7200 dpi image passes also write `0x1D=0x81` like SilverFast on all three models (pyopticfilm always wrote `0x80`); with the table alone the line still ran at about 8 ms. Manual exposure overrides and calibration strips are unchanged. Hardware-verified on the 8200i SE across the ppi ladder and on the 8100 V2 (full-frame 7200 dpi single pass at 5.56 MB/s, longest read 23 ms, no motor stops).
- **OpticFilm 8300i SE scanned at half SilverFast's speed at every resolution**, slower and lower-pitched, with motor rattle at 7200 dpi ([#98](https://github.com/jboneng/pyopticfilm/issues/98)). The AHB tables at `0x10000000`/`0x10004000`/`0x10008000`, which pyopticfilm calls per-channel exposure, are the scan motor's step periods. SilverFast programs `REG_EXPOSURE × ((0x1D & 0x1F) + 1) × asic_dpi / 14400` there: 1875 at 1800 dpi, 3750 at 3600 and 15000 at 7200. It reaches that speed along its acceleration curve (registry `CURVE=10,2500,240`, head 40404, 4028, 3016, …). pyopticfilm used the 8200i SE rule, twice that period, and started at full speed with no ramp. The 8300i SE now uploads SilverFast's table, which matches every captured image pass from 600 to 7200 dpi, colour, IR and multi-exposure. At that speed the image `LINCNT` is also SilverFast's: one unit and one bulk row per output line (1813 for a full frame at 1800 dpi, 7253 at 7200), a quarter of the 8200i SE / 8100 V2 convention pyopticfilm used to program. With the old line count the carriage travelled twice the frame height and ran into the end of travel just past halfway. 8200i SE and 8100 V2 are unchanged. Hardware-verified on the 8300i SE at 1800 dpi.

### Changed

- **GL128 image read** fills one preallocated buffer instead of a growing one plus two full copies (about 1.7 GB each for a full 7200 dpi frame). The largest image announce and bulk request is a new per-model field, `image_read_chunk_bytes`; all three models use 60 KiB (one full-width 7200 dpi line per announce). Each image pass logs a `GL128 image read:` line (MB/s, instant reads, longest read, longest gap); `PYOPTICFILM_ACQUIRE_TIMING=<path.csv>` appends per-chunk timing (`dpi,offset,bytes,read_s,gap_s`). Scan Lab prints those INFO lines to the terminal it was started from.
- **GL128 boot register `0x36` follows the firmware** (8200i SE, 8100 V2, 8300i SE), as in the vendor driver: it reads the USB serial-number string, which these scanners set to their firmware date, and uses `0x1C` for `20241113` and `0x04` for anything else. pyopticfilm always used `0x1C`. Units that report `20241113`, including every unit pyopticfilm was validated on, are unchanged. On a tested 8300i SE, `0x36` made no measurable difference to signal level.
- **GL128 multi-exposure and Multi-Pass are disabled at 7200 dpi** (8200i SE, 8100 V2, 8300i SE). On the 8200i SE the multi-exposure long pass (64000) read at about 1 MB/s, stopped after 501 of 809 MB, and the scanner dropped off USB with the carriage out of position. `Scanner.scan` and `Gl128ScanSession.run` now raise `ScanError` for `multi_exposure=True` or `n_passes > 1` at 7200 dpi before touching the scanner, and Scan Lab greys out **Multi-exposure (ME)** and **Passes** at 7200. Single-pass scans (colour, IR, manual exposure) at 7200 dpi are unaffected; every lower resolution keeps both modes. Host apps can read `multi_exposure_resolutions_dpi` / `multi_pass_resolutions_dpi` on the model (see Notes for integrators).
- **Calibration cache v12**: entries are tagged with a fingerprint of the model, its exposure, its boot registers and its per-scan sensor registers, and are only reused when that matches. A table measured with different timing (or on another model sharing the cache file) is no longer applied silently, which caused banding. Older cache files (including the AFE rename-era v10 drop) are ignored, so the first scan after upgrading recalibrates once.

### Removed

- **GL128 adaptive quiet USB drain** and the Scan Lab **Adaptive quiet drain** checkbox. The host used to sleep about one line between USB chunks to keep motor creep continuous at high PPI. The 7200 dpi pauses it was meant to hide came from the line rate outrunning USB, which the 7200 dpi exposure table and `0x1D=0x81` now fix, so image reads drain as fast as USB allows at every resolution.

### Notes for integrators

- GL128 models have two new read-only properties, `multi_exposure_resolutions_dpi` and `multi_pass_resolutions_dpi`: the resolutions where `multi_exposure=True` and `n_passes > 1` are accepted (every resolution except 7200 dpi on the 8200i SE, 8100 V2 and 8300i SE). Front ends should offer those modes only at the listed resolutions, for example `dpi in getattr(model, "multi_exposure_resolutions_dpi", ())`; models without the attributes don't support the mode. `model.multi_pass_allowed_at(dpi)` and `pyopticfilm.scan.session_gl128.gl128_multi_pass_allowed(model, dpi)` answer the same question for one resolution, and `check_gl128_multi_pass` raises the `ScanError`.
- NegPy's Plustek backend imports `DEFAULT_IMAGE_USB_PACE_S` (removed below) and builds `multi_exposure` / `max_n_passes` capabilities without a resolution; it needs updating for this release.
- `pyopticfilm.asic.gl128.DEFAULT_IMAGE_USB_PACE_S`, `Gl128.image_usb_pace_s`, `pyopticfilm.scan.session_gl128.IMAGE_USB_PACE_S` and Scan Lab's `LabTarget.quiet_usb_pace` / `with_motor_acoustic(quiet_usb_pace=...)` are gone. Setting `image_usb_pace_s` on a `Gl128` no longer has any effect.
- `AfeFrontend.gains` / `.offsets` and the cache's `afe_gains` / `afe_offsets` now mean the same registers on GL128 as on GL845: gains are `0x02`–`0x04` and offsets are `0x05`–`0x07`. `FE_GAIN_*` / `FE_OFFSET_*`, `coarse_gains_from_wide_means`, `adaptive_afe_white_target`, `AFE_OFFSET_MIN`, `COLOR_AFE_SESSION04_OFFSETS` and `AFE_WHITE_TARGET_*` replace the old names. `encode_afe_offset` / `decode_afe_offset` convert signed offsets to and from the FE code. `AFE_GAIN_MAX` (and the `AfeSearchConfig.gain_max` default) is now `0x3F`, which also applies to GL845's forced dichotomy.
- GL128 `sensor_custom_regs` and the new `asic_clock_boot_0x8c` / `asic_clock_scan_0x8c` / `asic_boot_0x0b` are leaf-divergent fields (each of `Model8200iSE`, `Model8100V2` and `Model8300iSE` declares them; `Gl128Model` requires all three). Code that drives a GL128 `Calibrator` or session directly should call `Gl128.enter_scan_clock()` first; `Gl128ScanSession.run` and `Scanner.calibrate` already do. `CalibCache` takes an optional `fingerprint`; `Calibrator` passes `calib_fingerprint(model)`. GL128 IR scans call the new `Calibrator.measure_ir_host_flatten(geometry)` instead of `find_for_scan(method="infrared")`.
- GL128 models have a new leaf-divergent field `native_image_exposure_factor` (`2` on the 8200i SE and 8100 V2; `1` on the 8300i SE, whose `channel_exposure_for` already applies the `0x1D=0x81` doubling at 7200 dpi; `1` keeps the table at `REG_EXPOSURE`): at oversample 1, `Gl128ScanSession._configure` raises the per-channel exposure table of every non-manual image pass to at least `exposure_short * native_image_exposure_factor` (`native_line_floor(model)` in `pyopticfilm.scan.session_gl128`). `channel_exposure_for` itself is unchanged.
- GL128 models have a new method `scan_motor_table(period)` (the words uploaded to `0x10000000`/`0x10004000`/`0x10008000`; flat on the 8200i SE and 8100 V2, SilverFast's acceleration ramp on the 8300i SE) and a new leaf-divergent field `image_read_chunk_bytes` (`0xF000` on all three). `image_lincnt_per_line` and `usb_image_lincnt_half_lines` moved from `Gl128Common` to the leaves (`4` / `True` on the 8200i SE and 8100 V2, `1` / `False` on the 8300i SE), so 8300i SE `ladder_lincnt_by_dpi`, `max_image_lincnt_by_feed2`, `max_lincnt_for` and `lincnt_for_travel_mm` now return SilverFast's values, a quarter of the old ones.
- `Gl128ScanSession._acquire` (and so `acquire_raw` on GL128) returns a `bytearray` instead of `bytes`. Use it as a bytes-like object (`np.frombuffer`, slicing, `len`); call `bytes()` on it only if you need an immutable copy.
- `UsbDeviceInfo.serial_number` holds the USB serial-number string, read by `UsbDeviceHandle` on open (`None` from listing or when unreadable). `Scanner` passes it to `gl128_firmware_variant(model, serial)`, which returns a GL128 model with the vendor's per-firmware `init_regs[0x36]`. Pass `model=` as before; the variant is applied on top of it.

### Contributors

- [@microdoseonthebeat](https://github.com/microdoseonthebeat) for the OpticFilm 8300i SE research and patches behind the sensor-timing, ASIC-clock, infrared calibration and calibration-cache fixes: SilverFast / VueScan USB captures from a second unit, isolating the 8300i sensor/AFE timing registers, diagnosing the uncalibrated IR channel and the dpi-only cache key, AFE probe measurements that showed the remaining 1.5× hot read without `0x8C`, first pointing out that the 8300i SE motor ran slower and lower-pitched than under SilverFast, and hardware testing ([#95](https://github.com/jboneng/pyopticfilm/issues/95), [NegPy #1444](https://github.com/marcinz606/NegPy/issues/1444)).
- [@theaino](https://github.com/theaino) for reporting and diagnosing the 8300i SE 7200 dpi pause / motor-rattle issue and the half-speed scan motor ([#98](https://github.com/jboneng/pyopticfilm/issues/98)): confirming it was 7200-only in Scan Lab, motor-audio comparisons against SilverFast, SilverFast 7200 dpi colour + IR and 1800 dpi USB captures, retesting successive clock, timing, motor-table and read-path builds, read-timing logs from crashed runs, and spotting that the carriage travelled past SilverFast's stopping point, which led to the `LINCNT` fix.
- [@TobbyTravel](https://github.com/TobbyTravel) for validating [#96](https://github.com/jboneng/pyopticfilm/pull/96) on the OpticFilm 8100 V2: a 3600 dpi colour A/B against `main` showing the ASIC-clock and sensor-timing changes leave V2 colour unchanged apart from the one-time recalibration, and a full-frame 7200 dpi scan confirming the pause fix and `0x1D=0x81` on V2.

## [1.3.6] - 2026-10-14

### Fixed

- **GL128 intermittent positioning stall** (high-pitched motor whine at scan start; the scan came back almost black, with a white band at the top that fades into the black): the second positioning feed was armed, and its slope tables uploaded, while the first feed's motor was still decelerating (vendor probe `0x21=0x04` arrives with `MOTORENB` still set). The driver now follows SilverFast's handoff: drop `MTRPWR` (`0x02=0x08`), `FEEDL=1`, then poll `0x101` until `MOTORENB` clears before any feed or image-pass `START`. A motor that stays enabled for 2 s raises `MotorTimeoutError` instead of starting the next move. Shared by all GL128 leaves; hardware-verified on the 8200i SE.

## [1.3.5] - 2026-10-13

### Added

- **OpticFilm 8300i SE** (`07b3:181f`): GL128 leaf (`Model8300iSE`) with capture-derived geometry (V2-scale `LINCNT`, PPI-dependent colour-short feed2 13040…13128), V2-matched `LPERIOD`, exposure 15000, image dummy/pixel-clock maps, shading-strip clocks (white @7200 dummy `0x26`), and CUSTOM motor slope ROM (`tables_8300i_se.py`, heads `0x32BB` / `0x846A`). IR capable. Hardware-tested (`scan_ready=True`); lock oracles at `tests/model_lock/opticfilm_8300i_se/`. Setup goldens at `tests/traces/python/8300i_se/`. See `docs/gl128-model-comparison.md` §10.
- **OpticFilm 7600i v1 (GL843)** (`07b3:0c3b`, bcdDevice `0x0400`): capture-derived driver that replays SilverFast scan sequences (1440 / 3600 / 7200 dpi colour, 3600 / 7200 dpi infrared) with live AFE/shading calibration per scan. Hardware-tested (`scan_ready=True`); lock oracles at `tests/model_lock/opticfilm_7600i_v1/`. See [docs/opticfilm-7600i-v1.md](docs/opticfilm-7600i-v1.md). The GL845 7600i v2 alias is unchanged.

### Changed

- **GL128 sibling catalog**: `scan_ready`, `exposure_lperiod` / `exposure_short`, and image `pixel_clock_*` / `dummy_by_dpi` are leaf-divergent fields (SE and V2 keep their previous values). Scan Lab capture decode keeps the selected GL128 leaf instead of always forcing the 8200i SE.
- **GL128 slope uploads** read `model.slope_table_slow()` / `slope_table_fast()` instead of hard-importing the SE ROM, so the 8300i SE can use its CUSTOM tables without retargeting SE/V2.
- **8300i SE full-frame feed2** follows the capture PPI map via `feed_to_scan_steps_for_dpi` (ME-long → 13128); SE/V2 still use a constant `feed_to_scan_steps`.
- **Scan Lab capture ME labels** use the selected leaf’s `exposure_short` (and treat any higher non-IR exposure as ME-long), so 8300i 15000 / ~60000 brackets label correctly.
- **8300i SE mid-ladder** (expanded captures): correct 900/1800 image dummy, pixel clock, feed2, and shading-strip clocks (nearest-band fills were wrong); promote measured 150/600/900/1800 rows. Cold-boot startup matches SE `INIT_REGS` (116/116).
- **8300i SE edge artifacts** (Scan Lab raw TIFF analysis): round `ld_shift` scaling (clears ~1-line G/B residual at 1440) and host column unstagger `(1, 0)` at 1440/2400 for period-2 sawtooth. ASIC `STAGGER` bit stays clear.
- **8200i SE edge artifacts** (Scan Lab raw TIFF analysis): same host assemble fixes as 8300i — round `ld_shift` and column unstagger `(1, 0)` at 1440/2400. V2 unchanged; no 8300i register-table port. ASIC `STAGGER` bit stays clear.
- **Scan validation set** is now **8200i SE + 8100 (V2) + 8300i SE + 7600i v1**.
- OpticFilm 7600i v1: the main scan, colour and infrared, by default is sampled once vertically, with one CCD dummy line at 7200 dpi to avoid scanner stalls (zero at lower resolutions), a two-line buffer threshold and no backtracking.
- OpticFilm 7600i v1: shading gains are computed from each scan's white frame; the recorded gains left ~1 % unevenness across the width.
- OpticFilm 7600i v1: the scan window is the full area, 36.61 mm wide from the first lit sensor pixel (was SilverFast's 36.15 mm).
- `MODEL_7600I_V1` moved to `device/model_7600i_v1.py` (was a 7500i SANE-table alias).

### Fixed

- **GL128 stale ASIC shading across DPI**: `ensure_colour_asic_shading` no longer skips blob upload when `asic_shading_ready` is set from a prior narrower window (e.g. 1200 → 1440/2400). That left DVDSET coefficients short of the image width and painted END-side columns (displayed left after `mirror_x`) solid black.
- **8300i SE 1440/2400 assemble crash**: ladder `LINCNT` override no longer folds host Y-unstagger spare into `geometry.lines`; `apply_y_stagger` clamps short GL128 buffers like `apply_line_shifts` instead of raising.
- `default_frame_crop_norm` (called by NegPy for every scan-ready model) no longer fails on the OpticFilm 7600i v1 with "no attribute 'feed_to_scan_top_steps'": models other than the GL128 ones get the whole window.
- USB open no longer sets the configuration of an already configured device. On the OpticFilm 7600i v1 this reset only the host's bulk data toggles, so every second session lost its first packet and timed out.

### Notes for integrators

- GL128 log `host_stretch=` means **radiometric** host dark/white calib after ASIC DVDSET reject (not geometric downsample). Synthetic repro of the 8300i near-horizontal green edge fringe is in `tests/test_host_calib_edge_fringe.py`; see `docs/gl128-model-comparison.md` §10.8.
- OpticFilm 7600i v1 calibrates live inside each scan (no shading cache); `scanner.calibrate()` is unsupported on that leaf.

### Contributors

- [@bazfp](https://github.com/bazfp) for the OpticFilm 7600i v1 (GL843) capture-derived driver, SilverFast USB captures / reverse engineering, live AFE and shading calibration, and [OpenOptic](https://github.com/bazfp/OpenOptic) research ([#81](https://github.com/jboneng/pyopticfilm/pull/81)).
- [@tsoulard](https://github.com/tsoulard) for OpticFilm 7600i v1 hardware testing (including NegPy), banding / calibration feedback, and SilverFast comparison captures.
- [@theaino](https://github.com/theaino) for requesting OpticFilm 8300i SE support ([#78](https://github.com/jboneng/pyopticfilm/issues/78)), early hardware testing, and SilverFast / IR capture uploads.
- [@xmx1024](https://github.com/xmx1024) for OpticFilm 8300i SE hardware validation (NegPy and Scan Lab), fringe / sawtooth regression reports, raw TIFF and run captures, and the full colour / IR / crop / ME sign-off matrix.

## [1.3.4] - 2026-09-25

### Added

- **Cross-model GL128 safeguards**: required-field `Gl128Model` contract, sibling-diff catalog (`GL128_DIVERGENT_FIELDS`), and 8100 V2 model-lock oracles so a fix for one hardware-tested GL128 model cannot silently retarget the other. Contributor policy is in `CONTRIBUTING.md`.
- **GL128 setup goldens**: Mock-USB register programs for 8200i SE and 8100 V2 at 1200 / 1800 / 7200 dpi (`tests/traces/python/8200i_se/`, `tests/traces/python/8100_v2/`). Regenerate with `python tools/dump_gl128_setup_trace.py`.
- **Scan Lab Forensic tab**: guided evidence recording, live anomaly detection, USB timeline (Event Inspector, motor/lamp state lanes, duration brackets), Known/Unknown values panel, and a Reference page backed by a confidence-tagged register/bit catalog (`tools/register_reference.py`) for GL128 SE/V2 and GL845. Timeline milestones cover slope-table identity (FAST/SLOW/CUSTOM), feed timing, and LPERIOD/EXPOSURE/pixel-clock.
- **Scan Lab headless compare**: `list-runs` and `compare` on `python -m tools.scanlab.cli` wrap the same baseline-diff / AI bug-report path as the GUI Run browser (no Qt).
- **GL128 three-model comparison**: capture-backed tables of registers, timings, FEEDL, and geometry for 8100 V2, 8200i SE, and 135i (`docs/gl128-model-comparison.md`), with a same/different/unknown verdict per row.
- **GL128 Multi-Pass**: `Scanner.scan(n_passes=1..9)` repeats an already-validated exposure and stacks the aligned repeats. `n_passes=1` is unchanged. With `multi_exposure=True`, both the short and adaptive-long passes are stacked (Adaptive Multi-Pass). `infrared=True` with `n_passes>1` raises `ScanError`. Per-slot stats are on `Scanner.last_multi_pass_debug`. Scan Lab has a Multi-Pass N control (disabled when IR is on) and the headless CLI matches (`n_passes`, `align_passes`).

### Changed

- **GL128 adaptive ME long clamp** is **14000–85000** on both 8200i SE and 8100 (V2), except **14000–64000** at 7200 dpi (oversample 1), where the 16-bit AHB exposure table would wrap a higher value. The adaptive selection floor remains 42000. Adaptive is the only automatic long-exposure mode.
- **8100 V2 model class** no longer subclasses the 8200i SE dataclass. Shared identical GL128 tables and helpers live in `device/gl128_common.py`; capture-proven divergences are declared on each leaf.
- **8100 V2 positioning slopes** are slow-then-fast, matching the 8200i SE. The `use_slow_final_positioning_feed` flag is gone. Confirmed on V2 hardware.
- **Register reference catalog**: V2 `REG_LPERIOD` at 7200 dpi and `REG_DEPTH_A`/`REG_DEPTH_B` image/shading pairs confirmed against a fresh 8100 V2 capture set; documents the V2 cancel/park recipe matching SE session 08. `0x1D` is documented as a hazard whose real pattern is shading-vs-image (not "7200 dpi image pass only"). The opaque boot/scan blast was re-checked across ME/IR/crop captures.
- **Scan Lab headless CLI** `scan` accepts `--crop`, `--multi-exposure`, and `--save-tiff-dir`.

### Fixed

- **ME AHB exposure table**: `exposure_table()` raises `ValueError` for a channel word outside 0–65535 instead of silently wrapping it. A wrapped table desynced from 24-bit `REG_EXPOSURE` and jammed the motor at 7200 dpi ([#66](https://github.com/jboneng/pyopticfilm/issues/66)).
- **8200i SE full-frame origin**: `feed_to_scan_steps` is **13128** (true scan-window top). The old 13704 overran the window at high DPI and aborted full-frame scans ([#67](https://github.com/jboneng/pyopticfilm/issues/67)).
- **8100 V2 ladder crop height**: `ladder_lincnt_by_dpi` is V2's own table. The shared SE table was too short because the V2 ladder crop starts 432 feed steps earlier.
- **Calibration cache**: a corrupt or truncated cache is treated as empty instead of raising out of `Calibrator` construction. Saves are atomic (write temp, then replace).
- **AFE search errors**: a `TypeError` raised inside measurement is no longer swallowed and replaced with table-default calibration.
- **Scan Lab worker threading**: connect `request_*` signals after `moveToThread` so queued slots (prescan, scan, Forensic poll) run on the worker thread.

### Removed

- **GL128 priming pass**: the discarded first-scan prime, `gl128_prime`, and the Scan Lab / CLI priming controls. Both models already defaulted it off, and it does not appear in vendor captures.
- **Fixed ME long-exposure mode**: `me_exposure_mode`, `fixed_long_exposure()`, and Scan Lab's "Fixed 42k long" control. A static 42000 long exposure is the adaptive floor.

### Contributors

- [@TobbyTravel](https://github.com/TobbyTravel) for the Scan Lab Forensic tab and register reference catalog, Forensic timing milestones/timeline UX, headless `compare` and scan flags, worker threading fix, 8100 V2 slope-table order, ladder `LINCNT`, priming removal, 8200i SE scan-window top, and the `0x1D` register-catalog correction.

## [1.3.3] - 2026-08-30

### Added

- **Model-lock tests** (`tests/model_lock/`): frozen 8200i SE driver-path oracles (geometry, crop mapping, dummy trim, slope-table feed order, ME configure, Scan Lab window kwargs). Other-model fixes must specialize that model rather than retarget these asserts. Run with `uv run pytest -m model_lock`.

### Fixed

- **ME short/long width mismatch**: content-aware ENDPIXEL dummy trim could drop a different column count on short vs long (and IR) because edge DN differs — especially at 3600 dpi where the cap is larger. Multi-pass now discovers the drop on the short/first colour plane and reuses it for long and IR assemble so merge/align see matching widths. Single-pass stays content-aware.

## [1.3.2] - 2026-08-30

### Fixed

- **Scan Lab Prescan crop**: a click or too-small rubber-band no longer clears a committed crop (right-click to clear). Scan builds the hardware window on the GUI thread and logs `crop applied` vs `full window` so a dropped crop cannot silently scan the safe window (including ME/IR passes).
- **Scan Lab Prescan crop X mapping**: the rubber-band is in mirrored display space. Mapping now flips X back to TA so Color short / ME / IR match the box (cropping the right film base no longer cuts the left).
- **Left-edge frame clip**: a fixed ENDPIXEL dummy drop was removing 16/24 px of film gate after `mirror_x`. Assemble now trims only columns that look like USB dummy, capped at the old width.
- **8200i SE horizontal framing**: image STR/END are shifted by 96 native clocks (`optical_end_inactive_native`) toward ENDPIXEL so dummy-trim + `mirror_x` no longer clips the film gate on the left while showing extra holder on the right. USB span / `line_bytes` stay the same; shading still tracks the image window.
- **8200i SE positioning slope tables**: SilverFast uploads `SLOPE_TABLE_SLOW` for the first (reference) feed and `SLOPE_TABLE_FAST` for the second (final positioning) feed — 39/39 capture pairs. pyopticfilm previously used the fast ramp for both. The V2-only `use_slow_final_positioning_feed` flag is no longer on `Model8200iSE` (8100 V2 still uses fast-then-slow).

### Changed

- **8200i SE priming default**: `default_gl128_prime` is now `False` (same as the 8100 V2). `Scanner.scan()` with `gl128_prime` unset skips the discarded first-scan AGOHOME-park pass. Explicit `gl128_prime=True` still primes.

### Contributors

- [@TobbyTravel](https://github.com/TobbyTravel) for default priming off on the 8100 V2 and for scoping the slow-second-feed slope-table fix to V2.

## [1.3.1] - 2026-08-29

### Added

- **Manual exposure overrides** (GL128): `Scanner.scan(single_pass_exposure=..., me_short_exposure=..., me_long_exposure=...)` send an exact `REG_EXPOSURE` for the retained single-pass, ME short, or ME long pass, bypassing adaptive selection, PPI clamp, and `me_hardware_max_exposure`. `me_long_exposure` takes precedence over `me_exposure_mode`. Values are validated for the 24-bit register range (1–`0xFFFFFF`); out-of-range values raise `ValueError`. All three default to `None` (unchanged behavior) and never apply to the discarded GL128 priming pass. Scan Lab exposes matching **Manual exposure overrides** fields.
- **GL128 priming-pass override**: `Scanner.scan(gl128_prime=False)` skips the discarded first-scan AGOHOME-park pass for that call (debug/testing only — expect ~30 px of first-scan position drift). Skipping does not mark the scanner as primed, so a later call without the override still primes normally. `ScanStatus` / `on_status` gains `"prime_skipped"`. Defaults to `True` (unchanged behavior). Scan Lab **Disable priming pass (debug)** applies to Prescan and Scan.

### Fixed

- **Cropped 8200i SE ENDPIXEL dummy suffix**: STR/END are computed in native 7200 dpi clocks (session 03 origin STR 242 / END 10610; same crop keeps STR/END at 1800 and 3600). The last ~24 output columns at 1800 (96 native clocks; image left after `mirror_x`) are a per-line USB dummy suffix plus the invert-white transition — shrinking `ENDPIXEL` does not remove them. Decode drops that fixed width after shading; USB `line_bytes` stays locked to the programmed span. Heuristic post-decode edge trim is not used (pcap 7200 URB-wider-than-span trim stays). IR column flatten still uses inset edge levels and a gain cap so residual edge samples cannot blow up to ~56k. Pass registration fills shift borders from interior columns instead of replicating padding (which widened the IR bright band and caused NegPy ICE over-repaint). Scan Lab surfaces IR align shift in the status bar / IR caption.
- **OpticFilm 8100 (V2)** geometry/timing: five constants inherited from the 8200i SE without V2 capture proof are now V2-specific — `feed_to_scan_steps` **13128** (was 13704; fixes ~1 mm clipped at the top of full-frame scans), 7200 dpi `LPERIOD` **16035** (was 15963), 7200 white-shading strip dummy clock **0x10** (was 0x17), `max_image_lincnt_by_feed2` **{13128: 29012}** (was SE preview entry 4836), and `ladder_feed2_steps` **13128** (was SE 13560).
- **GL128 consecutive-scan AFE strip timeout**: after an image pass, stationary AFE START could hang for 5s at status `0xcd` (home, buffer empty, lamp on, motor still enabled). Scan Lab reported `AFE strip: no stationary data ready within 5s (last status=0xcd)` — including 1800→3600 with the same crop (DPI cache miss remesures calib). Stationary acquires now abort START, confirm SCAN/motor-off from hardware (park leaves `0x02` armed), program session-03 dark-strip clocks, write SCAN absolutely, and retry START once. Colour shading remesure reuses existing AFE codes when the last search was colour.

### Changed

- GL128 AFE zero-collapse recovery logs now name which offset/gain components collapsed, which fallback was used, and warn when image colour may be degraded.

### Contributors

- [@TobbyTravel](https://github.com/TobbyTravel) for OpticFilm 8100 (V2) capture-derived geometry/timing fixes and for GL128 manual exposure overrides, priming-pass skip, and improved AFE zero-collapse diagnostics.

## [1.3.0] - 2026-08-27

### Added

- **GL128 first-scan priming**: before the first retained scan after open, run a discarded small pass (default **600 dpi**, area `(0, 0, 1, 0.12)`) so image-pass `AGOHOME` parks the carriage for repeatable start position. Override with `POF_GL128_PRIME` (`full` or `<dpi>:x0,y0,x1,y1`).
- **Adaptive ME long exposure** (GL128): after the short colour pass, choose a frame-specific long `REG_EXPOSURE` from RGB dense percentiles, then clamp through a separate safety envelope (42k–85k, max ratio 7×). Failures fall back to fixed 42000. Opt out with `me_exposure_mode="fixed"`.
- Scan Lab **Fixed 42k long (A/B)** checkbox; USB/status log shows proposed / selected long exposure and clamp reason.
- `MeScanDebug.exposure_proposed` / `exposure_reason` for lab observability.
- Optional `on_status` callback on `Scanner.scan` and exported `ScanStatus` (`"priming"` / `"scanning"`) so hosts can show GL128 priming; Scan Lab status bar and USB log surface it.

### Fixed

- GL128 discarded priming pass always forces `geometry=None`, `apply_calib=False`, and `mode="color"`, so hosts that pass bring-up `geometry` (e.g. Scan Lab) no longer stretch the prime into a full request-PPI shading+scan cycle.
- GL128 adaptive quiet USB drain now sleeps the full `LPERIOD` deficit (plus a small lag) instead of capping at 3 ms/line, so 7200 dpi image creep is no longer ~15% ahead of the ASIC line clock.

### Changed

- GL128 multi-exposure colour-long `REG_EXPOSURE` is clamped by PPI (8200i SE + 8100 V2): max **42000** at 7200 dpi (SilverFast known-good); **14000–85000** at other resolutions.
- PyPI development status classifier is now **4 - Beta** (was **3 - Alpha**).
- README now points the "Latest release" link at [v1.3.0](https://github.com/jboneng/pyopticfilm/releases/tag/v1.3.0).
- README and `docs/` now document the hardware-tested set as **8200i SE + 8100 (V2)** (and distinguish GL845 8100 `07b3:130c` from GL128 8100 V2 `07b3:1824`).
- Comments, docstrings, and user-facing errors now describe the two-model scan-ready set; Scan Lab README matches. Internal bring-up helper renamed `is_opticfilm_8200i_se` → `is_gl128_opticfilm`.
- ME long-pass pixel clocks are selected via an explicit long-pass flag (not only `exposure >= 42000`); `REG_EXPOSURE` is hard-clamped to `me_hardware_max_exposure` at configure time.

### Contributors

- [@TobbyTravel](https://github.com/TobbyTravel) for GL128 first-scan priming and for OpticFilm 8100 (V2) exposure-ladder research showing `REG_EXPOSURE` has no hardware ceiling and that the multi-exposure long bin should be raised toward film-dependent ~56–64k targets (not a 42k limit).

## [1.2.0] - 2026-08-24

### Added

- **OpticFilm 8100 (V2)** (`07b3:1824`) support: GL128 sibling of the 8200i SE, hardware-validated for single-pass and multi-exposure colour scans. The 8100 V2 has no infrared channel / iSRD, so `infrared=True` and `mode="infrared"` raise a clear `ScanError` (multi-exposure short+long bracket remains available).
- `Model8100V2` / `MODEL_8100_V2` (subclass of `Model8200iSE`; register tables, geometry and motor clamps inherited from the capture-validated SE).
- IR capability guard in `Gl128ScanSession.run` for models with `supports_infrared=False`.
- `examples/scan.py`: barebones interactive Python CLI example for enumerating scanners, selecting a device, choosing PPI, optionally enabling ME / IR where supported, and saving 16-bit TIFF output.

### Changed

- Scan validation set is now **8200i SE + 8100 (V2)**; tests updated from "SE only" to the two-model validated set.
- README hardware support docs now cover the newly validated 8100 V2 path.

### Contributors

- [@TobbyTravel](https://github.com/TobbyTravel) for the OpticFilm 8100 (V2) enablement, validation updates, version bump, and release documentation polish.

## [1.1.2] - 2026-08-22

### Added

- **Multi-exposure (ME) scanning** for OpticFilm 8200i SE (GL128): short and long colour passes with host SNR/IVW merge into the deliverable `ScanImage.rgb`.
- **`MeScanDebug`** and **`Scanner.last_me_debug`** for lab-only bracket planes, fusion stats, and pass alignment shifts (not part of the public `ScanImage` type).
- **Scan Lab** (`tools/scanlab/`): PyQt6 bring-up GUI (mock or real SE), prescan crop, IR pass, ME tabs, USB log, pcap decode, calib cache controls, and adaptive quiet-drain toggle.
- **Adaptive quiet USB drain** default on GL128 (`DEFAULT_IMAGE_USB_PACE_S`, line-aligned throttle in bulk acquire).
- **`tools/audit_me_bracket`**: bracket TIFF audit; **`--align`** reports estimated pass shift and post-align luma residual.
- **Mock scanner tests** and expanded geometry / pipeline test coverage.
- **`opencv-python-headless`** in the `lab` dependency group for ME/IR pass registration in Scan Lab.

### Fixed

- **Scan orientation** on `mirror_x` models (8200i SE): left–right correction in `ImagePipeline.assemble()`; prescan crop no longer applies a compensating X flip.
- **ME shadow colour fringes** from short/long misregistration: improved OpenCV phase-correlation alignment (AREA downsampling, ROI refinement), merge guard at misaligned edges, and chunked IVW merge to avoid float32 OOM at 3600+ dpi.
- **High-PPI memory use** in the image pipeline (integer oversample sums, chunked host calib / film-base makeup / border clamp).
- **8200i SE IR scans**: correct colour DVDSET handling, flattened green IR plane on `ScanImage.ir`, grayscale preview in Scan Lab.
- **Scan Lab**: crop UI limited to Prescan tab; missing `busy_changed` worker signal; effective crop status in status bar.

### Changed

- **`ScanImage`** slimmed to NegPy-facing fields only (`rgb`, `dpi`, `device_model`, optional `ir`). ME bracket data moved to `Scanner.last_me_debug`.
- ME short/long planes stay **linear** on the bracket; film-base makeup runs **once** on the merged deliverable.
- Non-SE bring-up: short Y travel clamps, USB planar RGB toggle, and SANE-aligned session improvements for experimental models.

### Notes for integrators

- **Forward-only orientation fix:** scans saved before 1.1.2 may still appear mirrored on disk; rescan if orientation matters.
- **NegPy / other apps:** consume `ScanImage.rgb` / `ir` as returned; do not apply an extra `[:, ::-1]` flip or prescan crop mirror compensation.
- **Breaking:** removed `ScanImage` ME fields (`rgb_short`, `rgb_long`, `exposure_*`, `merge_*`, `align_shift_*`). Use `Scanner.last_me_debug` for bracket inspection.

## [1.1.1] - 2026-08-12

Prior release. See the [v1.1.1](https://github.com/jboneng/pyopticfilm/releases/tag/v1.1.1) tag for details.
