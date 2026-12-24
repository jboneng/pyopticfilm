# pyopticfilm

Python driver for Plustek OpticFilm USB film scanners, built on [PyUSB](https://github.com/pyusb/pyusb) and reverse-engineered from USB captures and the SANE `genesys` backend.

The library talks directly to the scanner's Genesys ASIC (GL842, GL843, GL845, or GL128) over USB. No vendor driver is needed once the device is bound for libusb access.

## Supported hardware

Support is one of:

- **Hardware tested**: live scan and park on physical hardware
- **Protocol validated**: USB/register traces match a golden setup without hardware; motors stay locked
- **Experimental**: tables and session code exist; scan, home, park and calibrate stay locked

| Model | USB ID | ASIC | Support |
|-------|--------|------|---------|
| OpticFilm 8200i SE | `07b3:1825` | GL128 | **Hardware tested** |
| OpticFilm 8100 (V2) | `07b3:1824` | GL128 | **Hardware tested** |
| OpticFilm 8300i SE | `07b3:181f` | GL128 | **Hardware tested** |
| OpticFilm 7600i v1 | `07b3:0c3b` (bcdDevice `0x0400`) | GL843 | **Hardware tested** ([notes](docs/opticfilm-7600i-v1.md)) |
| OpticFilm 7600i v2 | `07b3:0c3b` (bcdDevice `0x0605`) | GL845 | **Hardware tested** ([notes](docs/opticfilm-7600i-v2.md)) |
| OpticFilm 8200i | `07b3:130d` | GL845 | **Hardware tested** ([notes](docs/opticfilm-8200i.md)) |
| OpticFilm 8100 | `07b3:130c` | GL845 | **Hardware tested** ([notes](docs/opticfilm-8100.md)) |
| OpticFilm 135i | `07b3:1436` | GL128 | **Hardware tested** (film loader, RGB+IR in one pass; [usage](#film-loader-opticfilm-135i), [notes](docs/gl128-model-comparison.md#11-opticfilm-135i-07b31436--capture-synthesis)) |
| OpticFilm 135 | `07b3:1422` | GL128 | Experimental (film loader, colour only; [notes](docs/gl128-model-comparison.md#12-opticfilm-135-07b31422--experimental)) |
| OpticFilm 7500i | `07b3:0c13` | GL843 | Experimental |
| OpticFilm 7400 v1 | `07b3:0c3a` (bcdDevice `0x0400`) | GL843 | Experimental |
| OpticFilm 7400 v2 | `07b3:0c3a` (bcdDevice `0x0605`) | GL845 | Experimental |
| OpticFilm 7300 | `07b3:0c12` | GL843 | Experimental |
| OpticFilm 7200i | `07b3:0c04` | GL843 | Experimental |
| OpticFilm 7200 v2 | `07b3:0c07` | GL843 | Experimental |
| OpticFilm 7200 | `07b3:0807` | GL842 | Experimental |

The GL845 **OpticFilm 8100** (`07b3:130c`) is a different product from the GL128 **8100 (V2)** (`07b3:1824`).

What the hardware-tested models offer:

| Model | Resolutions (dpi) | Infrared | Multi-exposure | Multi-Pass |
|-------|-------------------|----------|----------------|------------|
| 8200i SE | 150, 300, 600, 720, 900, 1200, 1440, 1800, 2400, 3600, 7200 | Yes | Adaptive or fixed | Yes |
| 8100 (V2) | as the 8200i SE | No | Adaptive or fixed | Yes |
| 8300i SE | as the 8200i SE | Yes | Adaptive or fixed | Yes |
| 7600i v1 | 1440, 3600, 7200 | 3600 and 7200 dpi | No | No |
| 7600i v2 | 900, 1800, 3600, 7200 | Yes | Adaptive | No |
| 8200i | 900, 1800, 3600, 7200 | Yes | Adaptive (not yet run on hardware) | No |
| 8100 | 900, 1800, 3600, 7200 | No | Adaptive (run at 1800 dpi only) | No |
| 135i | 150, 300, 600, 720, 900, 1200, 1800, 3600, 7200 | Yes, in the same pass as colour | Adaptive or fixed | Yes |

Experimental models **enumerate and open**: you can read status, switch the lamp (where implemented) and dump registers for bring-up. `scan()`, `calibrate()`, `home()` and `park()` raise `AsicError` on them, so an untested table cannot damage a carriage or lamp. Protocol validation does **not** lift that gate. See [docs/scanner-validation.md](docs/scanner-validation.md).

`Scanner.open()` prefers a hardware-tested scanner when several Plustek film scanners are connected.

## Features

- Colour and infrared transparency scans as 16-bit `numpy` arrays; optional TIFF export via `tifffile`
- Infrared as a dust plane on `ScanImage.ir`, alone (`mode="infrared"`) or with colour in one call (`infrared=True`)
- `ScanImage.ir_tracks_image` tells you when the infrared plane shows the picture and not just dust, as on silver black-and-white film
- Multi-exposure (`multi_exposure=True`): a short and a long colour pass, merged on the host by SNR-weighted fusion
- Multi-Pass on GL128 (`n_passes=2`–`9`): repeats of one exposure, aligned and stacked for lower noise
- Crop with a normalized `area`
- Automatic dark/white shading calibration
- Progress and cancel hooks for long scans, and the rows read so far for a live preview (`on_rows`, GL845/GL843/GL842)
- QuickScan / IntelliScan button reads on GL128 models
- Pass registration (multi-exposure, Multi-Pass, IR to RGB) in pure NumPy; no OpenCV dependency
- A mock USB device (`Scanner.open_fake`) for development without hardware

On GL128 the ASIC is programmed at 600 dpi and above; lower resolutions use the 600 dpi register set and are downsampled on the host.

Out of scope: dust removal from the infrared plane (iSRD), negative-to-positive conversion, and a desktop application. Arrays are linear film measurements; post-processing belongs to the application.

## Requirements

- Python ≥ 3.11
- `numpy`, `pyusb`
- A **libusb 1.0** backend for PyUSB
  - **Windows:** `libusb-package` is installed with `pip install pyopticfilm` and bundles `libusb-1.0.dll`
  - **Linux:** system `libusb-1.0` (e.g. `libusb-1.0-0` on Debian/Ubuntu) and permission to access the device
  - **macOS:** libusb via Homebrew, or `libusb-package`

Optional: `tifffile` for TIFF export (`pip install tifffile`).

## Installation

```bash
pip install pyopticfilm
```

From source:

```bash
git clone https://github.com/jboneng/pyopticfilm.git
cd pyopticfilm
uv sync --all-groups
```

## USB access

The Plustek vendor driver must **not** own the device while this library uses it.

### Windows

Use [Zadig](https://zadig.akeo.ie/) to replace the vendor driver with **WinUSB** (or libusbK) for the scanner's USB interface. Step-by-step instructions, troubleshooting, and how to go back to the Plustek driver are in [docs/windows-setup.md](docs/windows-setup.md).

### Linux

Install libusb and add a udev rule granting your user access to Plustek film scanners, for example:

```
# /etc/udev/rules.d/99-plustek-opticfilm.rules
SUBSYSTEM=="usb", ATTR{idVendor}=="07b3", MODE="0666"
```

Reload the udev rules and replug the scanner.

## Quick start

```python
from pyopticfilm import Scanner

with Scanner.open() as scanner:
    print(scanner.model.model, scanner.device_id)
    scanner.warmup()  # init, home, lamp on
    image = scanner.scan(resolution=3600, mode="color")
    print(image.rgb.shape, image.rgb.dtype)  # H×W×3 uint16

    image.save_tiff("frame.tif")  # requires tifffile
```

3600 dpi is available on every hardware-tested model. `scan()` defaults to 1800 dpi, which the 7600i v1 does not have, so pass a resolution from `scanner.model.resolutions_dpi`.

Runnable examples:

- [examples/scan.py](examples/scan.py): pick a scanner and a resolution, optionally multi-exposure and infrared, and save 16-bit TIFFs
- [examples/buttons.py](examples/buttons.py): poll the scanner buttons

## Usage

The snippets below assume an open `scanner`.

### Infrared

On the 8200i SE, 8300i SE, 7600i v2 and 8200i at every resolution, and on the 7600i v1 at 3600 and 7200 dpi.

```python
# Colour and infrared in one call; the infrared pass follows the colour pass.
image = scanner.scan(resolution=3600, mode="color", infrared=True)
# image.rgb is H×W×3 uint16, image.ir is H×W uint16

if image.ir_tracks_image:
    print("Silver black-and-white film: the infrared plane is not a dust map")

# Infrared only.
ir = scanner.scan(resolution=3600, mode="infrared")
```

Check `model.supports_infrared`, and `model.infrared_resolutions_dpi` where the model has it, before offering infrared.

### Multi-exposure

A short colour pass is followed by a long one, and the two are merged on the host. The merge weights each pass by its signal-to-noise ratio, rolls off clipped highlights, and makes up the film base. `ScanImage.rgb` is the merged result. The noise model is fitted from each scan's own pair of passes.

```python
image = scanner.scan(resolution=1800, mode="color", multi_exposure=True)
image.save_tiff("merged.tif")

debug = scanner.last_me_debug  # the two passes and the merge statistics
if debug is not None:
    from pyopticfilm.image import save_rgb16_tiff

    save_rgb16_tiff(debug.rgb_short, "short.tif", dpi=image.dpi)
    save_rgb16_tiff(debug.rgb_long, "long.tif", dpi=image.dpi)
    print(debug.exposure_short, debug.exposure_long)  # e.g. 14000 and 42000
    print(debug.exposure_proposed, debug.exposure_reason)
```

The long exposure is chosen per frame (adaptive) within the model's limits:

| Models | Long exposure limits |
|--------|----------------------|
| 8200i SE, 8100 (V2), 8300i SE | 14000–85000; 14000–64000 at 7200 dpi (the motor table is 16-bit there) |
| 7600i v2 | up to 65000 ([notes](docs/opticfilm-7600i-v2.md)) |
| 8200i | up to 42000; multi-exposure has not been run on 8200i hardware ([notes](docs/opticfilm-8200i.md)) |
| 8100 | up to 42000; multi-exposure ran at 1800 dpi only ([notes](docs/opticfilm-8100.md)) |

**Fixed long pass (GL128).** `me_long_mode="fixed"` skips the metering and scans the long pass at the model's fixed exposure on every frame, as SilverFast does: 42000 (3× short) on the 8200i SE and 8100 (V2), 60000 (4× short) on the 8300i SE, from `model.me_fixed_long_exposure`. Alignment, merge, infrared and `n_passes` work as in adaptive mode, and `debug.exposure_reason` is `"fixed"`. GL845 models are always adaptive.

```python
image = scanner.scan(
    resolution=1800,
    mode="color",
    multi_exposure=True,
    me_long_mode="fixed",  # default "adaptive"
)
```

`infrared=True` combines with multi-exposure on models that have infrared; the infrared pass comes last.

To compare a saved pair of passes, optionally against a SilverFast multi-exposure TIFF:

```bash
uv run python -m tools.audit_me_bracket short.tif long.tif --sf sf_merged.tif
```

### Multi-Pass (GL128)

`n_passes` (1–9) repeats an exposure and stacks the aligned repeats for lower noise. No new exposure or scan speed is introduced: without multi-exposure the single pass is repeated, with it both the short and the long pass are.

```python
# Four repeats of the single exposure, stacked.
image = scanner.scan(resolution=1800, mode="color", n_passes=4)

# Four repeats each of the short and the long pass, stacked per pass and then merged.
image = scanner.scan(resolution=1800, mode="color", multi_exposure=True, n_passes=4)

debug = scanner.last_multi_pass_debug
if debug is not None:
    print(debug.short.stack_stats.mean_confidence, debug.short.align_shifts)
```

### Scan mode combinations

`multi_exposure` and `n_passes` are independent, and `me_long_mode` only matters with `multi_exposure=True`. An application usually needs just these combinations:

| Name | `multi_exposure` | `me_long_mode` | `n_passes` |
|------|:---:|:---:|:---:|
| Single-Pass | `False` | n/a | `1` |
| Multi-Pass | `False` | n/a | `2`–`9` |
| Adaptive Multi-Exposure | `True` | `"adaptive"` | `1` |
| Adaptive Multi-Pass | `True` | `"adaptive"` | `2`–`9` |
| Fixed Multi-Exposure | `True` | `"fixed"` | `1` |
| Fixed Multi-Pass | `True` | `"fixed"` | `2`–`9` |

Ask the model which resolutions allow a mode before offering it. A model without the attribute does not support the mode, and `scan()` raises when a mode is not allowed.

```python
model = scanner.model
me_dpis = getattr(model, "multi_exposure_resolutions_dpi", ())
multi_pass_dpis = getattr(model, "multi_pass_resolutions_dpi", ())
offer_me = dpi in me_dpis
offer_multi_pass = dpi in multi_pass_dpis
```

### Crop

`area` is `(x1, y1, x2, y2)` in 0–1 over the film window.

```python
image = scanner.scan(resolution=3600, mode="color", area=(0.1, 0.1, 0.9, 0.9))
```

### Progress and cancel

`progress` is called with a fraction from 0 to 1. Setting the `cancel` event stops the scan, which then raises `ScanCancelled`.

```python
import threading

from pyopticfilm import ScanCancelled

cancel = threading.Event()  # set it from another thread to stop the scan
try:
    image = scanner.scan(
        resolution=3600,
        progress=lambda fraction: print(f"{fraction:.0%}"),
        cancel=cancel,
    )
except ScanCancelled:
    print("Cancelled")
```

`on_rows` hands over a scan while it is read, for drawing a preview as the carriage moves. About four times a second it gets the rows read so far (uint16 RGB, flat-fielded, without the film-base stretch) and the final number of lines.

```python
def draw(rgb, total_lines):
    print(f"{rgb.shape[0]} of {total_lines} lines")

image = scanner.scan(resolution=3600, on_rows=draw)
```

- It applies to single-pass scans on the GL845, GL843 and GL842 models. Multi-exposure scans and the GL128 models ignore it.
- The callback runs on the scanning thread between USB reads, so it has to return quickly.
- The array may be reused between calls: copy it to keep it.

### Fixed output gain

By default `rgb` is stretched until the brightest part of the picture is near white, which suits negatives. The gain therefore depends on the picture, and the same film density gives different values in different scans. For slides, calibration targets and ICC profiles pass a fixed gain instead:

```python
image = scanner.scan(resolution=3600, mode="color", output_gain=1.35)
```

- `1.0` is the plain linear data. Raise it until clear film is just below 65535: values above full scale clip. On one 8300i SE that was 1.35.
- Use one value for the target and for every scan the profile is applied to.
- One scalar for all three channels. The infrared plane is not touched, and an infrared-only scan (`mode="infrared"`) ignores the option.
- **GL845 with auto exposure (7600i v2):** the exposure also follows the picture. Pass `single_pass_exposure` too.
- **7600i v1:** not supported; its output is never stretched.

### Manual exposure

For testing and debugging. All three overrides default to `None`.

- **GL128:** `single_pass_exposure`, `me_short_exposure` and `me_long_exposure` write an exact exposure and bypass the adaptive choice and the limits above. Two limits remain: the 24-bit register range (1–`0xFFFFFF`), and 1–65535 at 7200 dpi, where the motor table is 16-bit. A value outside them is rejected, not clamped. `me_long_exposure` takes precedence over `me_long_mode`.
- **GL845:** `single_pass_exposure` sets the line period and is clamped to the model's tested range (14000–65000 on the 7600i v2, 14000–42000 on the 8200i and 8100).
- **7600i v1:** not supported.

```python
image = scanner.scan(
    resolution=1800,
    mode="color",
    multi_exposure=True,
    me_short_exposure=14000,
    me_long_exposure=120000,  # above the adaptive limit, on purpose
)
```

### Scanner buttons (GL128)

Tested on the 8200i SE and 8300i SE. Each call reads the USB interrupt endpoint once and returns the buttons pressed since the last read, so polling every few hundred milliseconds misses nothing. With no press it returns an empty set after `timeout_ms`; a real USB failure raises `UsbError`. Other ASICs have no button support.

Poll from one thread, pause polling while a scan runs, and start scans from your normal scan path, not from the polling thread.

```python
from pyopticfilm.asic.buttons import Button

pressed = scanner.button_state(timeout_ms=250)  # set() or e.g. {Button.QUICK_SCAN}
```

[examples/buttons.py](examples/buttons.py) is a complete polling loop.

### Film loader (OpticFilm 135i)

The 135i feeds a film holder past a fixed sensor. The holder must be loaded before a scan, and `frame` picks the 35 mm frame (0 is the first):

```python
with Scanner.open() as scanner:
    scanner.load_holder()  # holder pushed into the slot until it stops
    for frame in range(4):
        image = scanner.scan(resolution=3600, frame=frame, infrared=True)
        image.save_tiff(f"frame{frame}.tif")
    scanner.eject_holder()
```

- **Infrared comes from the same pass as colour**, so `infrared=True` adds no scan time and `image.ir` needs no alignment.
- **`frame=None` scans the whole strip** in one pass. It is refused at 7200 dpi, where one pass would be 8.3 GB.
- **`area` is a crop of the frame slot** (the full sensor width by one frame pitch, 36.6 × 37.9 mm), which is larger than the 24 × 36 mm image.
- **Holder state:** `holder_present()`, `holder_loaded()`, and `watch_loader()`, which reports inserts, removals and the eject button and by default loads and ejects on them.
- **After an eject, pull the holder out and insert it again** before the next `load_holder()`; left in the slot it does not load.
- **`scan()` and `calibrate()` raise** when the holder is not loaded. They never move a holder whose position is unknown.

Tested on one 135i ([#166](https://github.com/jboneng/pyopticfilm/issues/166)):

| Path | Result |
|------|--------|
| Load, eject, and refusing to scan an unloaded holder | Works |
| Calibration | No stalls in 18 opens; AFE gains and shading in range at 600, 3600 and 7200 dpi |
| 600 dpi: frame with infrared, whole strip, Multi-Pass, multi-exposure | Works |
| 3600 dpi: frames 0 to 3, and a centre crop | Works; the crop lands within 4 px (0.03 mm) |
| 7200 dpi: plain, with infrared, and multi-exposure | Works; no pauses and no odd/even row shift |
| Cancel during the feed to a frame and during the image pass | The holder returns to the loader home in a few seconds, and the next scan lands in the same place |

Not yet checked:

- **Infrared on colour film.** Every test scan was on silver black-and-white film, which blocks infrared, so the infrared plane is confirmed as full size and aligned but not as free of image content.
- **Adaptive multi-exposure below the longest pass.** Every adaptive run chose the 64000 limit, which dense black-and-white film can need anyway.
- **150, 300, 720, 900, 1200 and 1800 dpi**, and a second scanner or holder.

### List devices

```python
from pyopticfilm.usb.device import find_devices

for info in find_devices():
    print(info.device_id, f"{info.product_id:04x}", f"{info.bcd_device:04x}", info.asic_hint)
```

Pass `info.device_id` to `Scanner.open()` to open that scanner.

### Debug logging

```python
from pyopticfilm.logging import enable_debug_logging

enable_debug_logging()
```

For calibration problems, `uv run python tools/diag_calibration.py` (source checkout) runs one forced calibration and zips a debug log, the build and model details and a USB trace to attach to an issue.

## API overview

| Entry | Purpose |
|-------|---------|
| `Scanner.open(device_id=None)` | Open the preferred or the given scanner |
| `Scanner.open_fake(model)` | Open a model against a mock USB device (no hardware) |
| `scanner.model` | The model: `resolutions_dpi`, `supports_infrared`, … |
| `scanner.warmup(home=True, lamp=True)` | Boot the ASIC, optionally home and switch the lamp on |
| `scanner.scan(...)` | Run a scan and return a `ScanImage` |
| `scanner.calibrate(...)` | Run shading calibration (not on the 7600i v1) |
| `scanner.status()` | Read the scanner status flags |
| `scanner.button_state(timeout_ms=...)` | Read the QuickScan / IntelliScan buttons (GL128) |
| `scanner.home()` / `scanner.park()` | Move the carriage |
| `scanner.lamp_on()` / `scanner.lamp_off()` | Lamp control (also on experimental models) |
| `scanner.last_me_debug` | Passes and merge statistics of the last multi-exposure scan |
| `scanner.last_multi_pass_debug` | Stacking statistics of the last scan with `n_passes > 1` |
| `scanner.advanced` | Low-level register read and write (bring-up) |
| `scanner.calibrator` | Direct access to calibration |

`scan()` parameters, all keyword-only:

| Parameter | Default | Meaning |
|-----------|---------|---------|
| `resolution` | `1800` | One of `model.resolutions_dpi` |
| `mode` | `"color"` | `"color"` or `"infrared"`; `"gray"` is not implemented |
| `area` | `None` | Crop `(x1, y1, x2, y2)` in 0–1; `None` is the full frame |
| `infrared` | `False` | Add an infrared plane to a colour scan |
| `multi_exposure` | `False` | Short and long pass, merged |
| `me_long_mode` | `"adaptive"` | `"adaptive"` or `"fixed"` long pass (GL128) |
| `n_passes` | `1` | Multi-Pass repeats, 1–9 (GL128) |
| `output_gain` | `None` | Fixed gain for `rgb` instead of the automatic stretch (not on the 7600i v1) |
| `apply_calib` | `True` | `False` scans without shading correction |
| `align_passes` | `True` | Register the passes of a multi-pass scan to each other |
| `progress` | `None` | Callback taking a fraction from 0 to 1 |
| `cancel` | `None` | `threading.Event` that stops the scan |
| `on_status` | `None` | Callback taking a status string (`"scanning"`) |
| `on_rows` | `None` | Callback taking the rows read so far and the final line count (GL845, GL843, GL842 single-pass scans) |
| `single_pass_exposure`, `me_short_exposure`, `me_long_exposure` | `None` | Manual exposure (see above) |
| `frame` | `0` | Frame of a loaded holder on film-loader models (135i); `None` scans the whole strip |
| `geometry` | `None` | A prepared scan geometry (bring-up tooling) |

`ScanImage` fields: `rgb` (uint16 H×W×3), `dpi`, `device_model`, and `ir` (uint16 H×W, or `None`). `ir_tracks_image` and `save_tiff(path)` are described above. The two passes of a multi-exposure scan are on `Scanner.last_me_debug`, not on `ScanImage`.

Errors derive from `PlustekError`. The ones an application usually handles are `DeviceNotFoundError`, `DriverBindingError` (the vendor driver still owns the device), `UsbError`, `AsicError` (including a locked model), `CalibrationError`, `ScanError` and `ScanCancelled`.

## Calibration

Each scan calibrates automatically. The first scan of a given resolution and crop in a session measures (about 6 s on the 8200i SE), and later scans of the same window in that session reuse the result.

Calibrations saved by earlier sessions are not reused by default: lamp and sensor drift between sessions, and every GL128 unit reports the same USB serial, so a swapped scanner cannot be told apart. The file `~/.cache/pyopticfilm/calib_v2.json` is written all the same; pass `calib_cache=` to `Scanner.open()` to put it elsewhere.

An application that opens one connection per scan can opt in to reusing saved calibrations, with an age limit:

```python
cache = scanner.calibrator.cache
cache.reuse_saved = True
cache.max_saved_age_s = 30 * 60  # None reuses a saved calibration of any age
```

- Force a new calibration within a session with `scanner.calibrate(force=True)`.
- `scanner.scan(..., apply_calib=False)` scans without shading.
- A calibration is keyed by resolution, crop geometry, and scan method (transparency or infrared).

Per ASIC:

- **GL128:** shading is measured and applied by the ASIC, following the order in the SilverFast captures. Colour uses measurements at home; infrared uses a white-only path read while moving.
- **GL845:** dark and white are measured near home and the flat-field is applied on the host; the white level sets the analogue gains.
- **7600i v1:** calibrates live inside every scan, without a cache. `scanner.calibrate()` is unsupported. `apply_calib=False` selects captured AFE and shading values for comparison; widened windows and derived 7200 dpi infrared still recompute the final shading gains. See the [7600i v1 notes](docs/opticfilm-7600i-v1.md).

## Experimental models

Code for more OpticFilm variants is included so that enumeration, model selection, SANE-derived tables and USB traces can be exercised without hardware. Motor moves and image acquisition are **locked** on them:

- `model.scan_ready` is `True` only for the eight hardware-tested models
- `scan()`, `calibrate()`, `home()` and `park()` raise `AsicError` on every other model
- On the OpticFilm 135 (the 135i's film loader without infrared) `load_holder()` and `eject_holder()` are locked as well; the holder sensor (`holder_present()`) can be read
- Matching a protocol trace does not make a model hardware-tested

If you own one of these scanners and want to help validate it, open an issue with its exact USB IDs (`bcdDevice` matters for some models) and we can work through a capture-based bring-up. How traces are recorded and compared is in [docs/scanner-validation.md](docs/scanner-validation.md).

## Development

See [CONTRIBUTING.md](CONTRIBUTING.md) for the model-lock policy and how to change one model without affecting another.

```bash
uv sync --all-groups
uv run ruff check .
uv run pytest -q
```

CI runs lint and tests on Python 3.11–3.13, without hardware.

Scan Lab is an optional PyQt6 bring-up GUI (source checkout only, not on PyPI). **Run against MOCK** is on by default; uncheck it to use a connected scanner. The walkthrough is in [tools/scanlab/README.md](tools/scanlab/README.md).

```bash
uv sync --group lab
uv run python -m tools.scanlab
```

The USBPcap / Wireshark `.pcapng` recordings used for reverse-engineering are published separately in [pyopticfilm_captures](https://github.com/jboneng/pyopticfilm_captures). Scan Lab's **Open capture…** decodes them offline.

Project layout:

- `src/pyopticfilm/usb/`: enumeration, claim, Genesys USB protocol, mock and recording transports
- `src/pyopticfilm/asic/`: per-ASIC drivers (GL128, GL845, …)
- `src/pyopticfilm/device/`: per-model register and geometry tables
- `src/pyopticfilm/scan/`: geometry, calibration, scan sessions, multi-exposure merge
- `src/pyopticfilm/registration/`: pass alignment
- `examples/`: runnable examples for library users
- `scripts/`: hardware reproduction scripts
- `tools/`: bring-up and diagnostic tools, and Scan Lab (`tools/scanlab/`)
- `tests/`: unit tests, golden USB traces (`tests/traces/`), frozen per-model oracles (`tests/model_lock/`)

## Changelog

See [CHANGELOG.md](CHANGELOG.md) for release notes. Latest release: [v1.4.0 on GitHub](https://github.com/jboneng/pyopticfilm/releases/tag/v1.4.0).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).

## Acknowledgements

The GL842, GL843 and GL845 register framework, boot tables and scan setup are derived from the SANE `genesys` backend (see [NOTICE](NOTICE) and [docs/sane-opticfilm.md](docs/sane-opticfilm.md)). The GL128 models and the 7600i v1 are not in SANE; their protocol was reconstructed from USB captures of the Windows driver, SilverFast and VueScan. The hardware-tested GL845 models also follow SilverFast captures where they differ from SANE.
