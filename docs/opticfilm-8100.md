# OpticFilm 8100 (GL845)

`07b3:130c`, bcdDevice `0x0605` (1541). Genesys Logic GL845, colour only (no
infrared). This is not the [8100 V2](gl128-model-comparison.md) (`07b3:1824`),
which is a GL128 scanner on a different driver path. To check an attached unit:

```bash
python -c "from pyopticfilm.usb.device import list_devices; [print(d.device_id, hex(d.bcd_device), d.asic_hint) for d in list_devices()]"
```

The model is `MODEL_8100` in `device/model_8100.py`, with its tables in
`device/tables_8100.py`, on the shared `asic/gl845.py` / `scan/session.py`
path. `Model8100` is a leaf of its own: it does not subclass the 8200i or the
7400 v2 and shares no tables with them.

**Status: not hardware-tested (`scan_ready=False`).** `Scanner.open()` opens
the scanner for status, lamp and register access; `scan()`, `calibrate()`,
`home()` and `park()` are locked. Motor steps run only through the lab tool
below.

## Where the values come from

SilverFast USB captures of one 8100, recorded for
[issue #184](https://github.com/jboneng/pyopticfilm/issues/184): a cold start
and full-frame colour scans at 1800, 3600 and 7200 dpi. The image-pass and
fast-feed register states are summarised in
`tests/data/8100/vendor_scan_reference.json`.

Compared with the [8200i](opticfilm-8200i.md) captures at the same resolution,
at each of the 11 motor starts of a scan:

| | 8100 against 8200i |
|---|---|
| Registers, 1800 and 3600 dpi | Equal, except the image-pass `LINCNT` (7252 against 7228 at 1800 dpi) |
| Registers, 7200 dpi | Equal, except the scan window (198..10566 against 222..10422 pixels) and the fields derived from it |
| Motor slope tables | Equal, word for word |
| GPIO table, lamp bits | Equal |
| Front-end gains and offsets, shading data | Different (calibrated per unit) |

The `LINCNT` and window differences follow the frame selected in SilverFast.
The 8100 therefore uses the same settings that were hardware-tested on the
8200i, declared again in its own leaf:

- **Resolutions:** 900, 1800, 3600 and 7200 dpi (`DPISET` 150 / 300 / 600 /
  1200). The model previously used the SANE 7400 ladder (600 / 1200 / 2400 /
  3600 / 7200), which is not what SilverFast programs.
- **Feed:** one fast feed (`0x02 = 0x18`, SCAN off) on SilverFast's 256-step
  table (64102 → 625), stopping 400 steps short of the frame.
- **Return after a scan:** image passes set AGOHOME (`0x02 = 0x30`).
- **Homing:** the reverse home seek (`0x02 = 0xB4`).
- **Dark frames:** taken at home with motor power off (`0x02 = 0`, FEEDL 1).
- **Calibration:** white strip 1.5 mm from home, 1024-line dark, gain search
  to a 60000 white target.
- **Sensor sampling:** `0x58` / `0x59` = `0x2A` / `0x72`.

## Not captured on the 8100

- **900 dpi.** The values continue the captured ladder.
- **Multi-exposure.** The limits are the 8200i's (long pass up to 42000).

## Lab bring-up

Keep a hand near the power switch for every motor step.

```bash
uv run python tools/bringup_gl845_8200i.py --model 8100 --steps open,status
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home --log bringup_8100.log
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home,tiny,park --log bringup_8100.log
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home,calib --log bringup_8100.log
```

`scan_ready` is flipped only after the sign-off checklist in
[scanner-validation.md](scanner-validation.md#hardware-sign-off-scan-ready--lock-oracle-edits)
passes on an 8100.

## Open questions

- **Lamp.** On the tester's unit the lamp stayed dark after `init` and
  `lamp_on`, although the ASIC reported it on (`0x03 = 0xBF`, status `0x41`
  lamp bit set). That run used the SANE 7400 boot table. SilverFast lights the
  lamp with the same bits (`0x03 = 0xBF`, `0xA8 = 0x20`), and at cold start it
  switches the lamp off (`0x9F`, then `0x8F`). Whether the lamp works with the
  current tables is not known until a calibration run compares the white strip
  with the dark frame.
- **Front-end offsets.** SilverFast settles this unit's offsets at 265 / 262 /
  267, which are 9-bit codes with the top bit set (`0x3A = 0x01`). The 8200i
  unit settled at 4 / 2 / 1. The GL845 driver writes offsets as 8-bit codes, so
  the black level on the 8100 needs checking on the first calibrated scan.
- **Boot table.** The driver boots with the SANE GL846 table. SilverFast's own
  cold-start table (`8100_cold_start.pcapng`) differs in several registers
  (for example `0x0B = 0x4C`, `0x1E = 0x10`, `0x80 = 0x00`); the scan-time
  values it programs afterwards are the ones compared above.
