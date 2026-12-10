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

**Status: hardware-tested on one unit (`scan_ready=True`),** with lock oracles
in `tests/model_lock/opticfilm_8100/`. `Scanner.open()` and `Scanner.scan()`
work as on the other scan-ready models.

## Hardware test

Run on one 8100 by an external tester (macOS, Apple Silicon), recorded in
[issue #184](https://github.com/jboneng/pyopticfilm/issues/184).

First round, with the lab tool:

| Run | Result |
|---|---|
| Home, small uncalibrated scan, park | Passed |
| Calibrated full frames at 900, 1800, 3600 and 7200 dpi | Passed, with three motor pauses at 7200 dpi |
| Calibrated 3600 dpi crop from the middle of the frame | Passed |
| Multi-exposure, full frame at 1800 dpi | Passed |

The lamp was visibly on during the scans, and the carriage was at home after
every run. Scan Lab scans of that build had a periodic grinding noise at
7200 dpi, and the 7200 dpi images had a zipper pattern on edges.

Second round, in Scan Lab, after the line select, image memory and stagger
changes described below:

| Run | Result |
|---|---|
| 3600 dpi scan | Passed, 46 s including about 4 s before the scan starts |
| 7200 dpi scan | Passed, 2 min 16 s. No pauses or grinding, and no noise at the end of the calibration steps |
| 7200 dpi scan with the stagger correction | Passed. Edges and detail are clean, with no vertical lines |

Not run on the 8100: cancel during a scan, and multi-exposure at 3600 and
7200 dpi (where the line select applies).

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
- **CCD stagger:** even and odd columns are 4 rows apart at 7200 dpi. The
  host correction follows the sensor column (`stagger_follows_sensor_column`):
  a full frame starts on sensor column 261, which is odd. With the pattern on
  the buffer column, as on the 8200i, the first hardware scans had the columns
  8.0 rows apart (a zipper on edges). SilverFast's raw 7200 dpi data
  (`8100_scan_7200dpi.pcapng`, window starting on even column 198) has even
  sensor columns 4.0 rows behind odd ones in all three channels. Re-running
  the correction with the sensor-column phase on the tester's 7200 dpi scan
  leaves 0.0 rows, and a new 7200 dpi scan on hardware is clean.
- **Line select:** `0x1E` low nibble 0 / 0 / 1 / 2 at 900 / 1800 / 3600 /
  7200 dpi, with a scan motor table that much slower (see below).
- **Image memory:** `0x0B = 0x4C` and SilverFast's memory layout (`0xE2`–`0xF6`
  up to `0x3F`), with ENBDRAM cleared and set after the boot table.

## Carriage speed and data rate

The first hardware runs used line select 0 at every resolution. A 7200 dpi
pass then produced 10.9 MB/s, which is all the tester's USB link carried.
Whenever the host fell behind, the scanner's buffer filled and the carriage
stopped and restarted: three pauses in a full frame from the lab tool, and a
periodic grinding noise in Scan Lab, which reads more slowly.

SilverFast avoids this by slowing the carriage as resolution rises:

| | SilverFast line select | SilverFast data rate | Line select 0 |
|---|---|---|---|
| 1800 dpi | 0 | 2.8 MB/s | 2.7 MB/s |
| 3600 dpi | 1 | 2.8 MB/s | 5.5 MB/s |
| 7200 dpi | 2 | 2.0 MB/s | 10.9 MB/s |

With line select `n` the scanner outputs one line every `n + 1` exposure
periods. The exposure is unchanged; the scan motor table is `n + 1` times
slower so the lines stay the same distance apart. The 8100 now uses
SilverFast's values for every capture that moves the carriage (image pass and
white strip). Dark frames, taken with motor power off, keep line select 0.

The data rate becomes about 2.7 MB/s at 3600 dpi and 3.7 MB/s at 7200 dpi
(calculated, not measured). On hardware the pauses and the grinding noise are
gone, and a 7200 dpi scan takes 2 min 16 s instead of about 40 seconds for the
image pass alone. SilverFast's 7200 dpi pass is slower still (about four
minutes), because it also takes two motor steps per line on a 42000 table.

### Buffer-full registers

Meanings are from the GL841 datasheet (v1.7), the documented older member of
this ASIC family; the GL845 has no public datasheet.

| Register | Meaning | SilverFast (image pass) | Driver |
|---|---|---|---|
| `0x1E` LINESEL | Dummy lines between output lines, "to reduce scanner stop and wait events (buffer full)" | 0 / 1 / 2 | Same |
| `0x35`–`0x37` MAXWD | The buffer counts as full when less than this is free; the carriage then stops and backs up | 5.9 / 3.5 / 2.1 lines | 6 lines |
| `0x20` BUFSEL | "Buffer condition", unit 4k words, compared with MAXWD to move forward again | 6 / 16 / 54 | 85 |
| `0x21` STEPNO, `0x24` FASTNO | Acceleration steps of the forward and backward scan tables | 2 / 2 / 1 | Length of the driver's table |
| `0x22` FWDSTEP, `0x23` BWDSTEP | Steps taken forward and backward around a buffer-full stop | 1 | Half the table length, less one |
| `0x1F` SCANFED | Steps on the scan table before scanning in a two-table feed, which the driver does not use | 0 | 1 |

These are left as they are. STEPNO, FASTNO, FWDSTEP and BWDSTEP describe the
motor table in use: SilverFast's tables are flat (one speed), the driver's
have an acceleration ramp, so SilverFast's counts would be wrong for the
driver's tables. MAXWD and BUFSEL are thresholds, and the driver's are the
more cautious ones. With the larger image memory (about 4M words instead of
1M, going by the layout addresses) they are a small part of the buffer.

## Not captured on the 8100

- **900 dpi.** The values continue the captured ladder.
- **Multi-exposure.** The limits are the 8200i's (long pass up to 42000).

Both ran in the hardware test above.

## Lab bring-up

The first stages of the hardware test. Keep a hand near the power switch for
every motor step.

```bash
uv run python tools/bringup_gl845_8200i.py --model 8100 --steps open,status
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home --log bringup_8100.log
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home,tiny,park --log bringup_8100.log
uv run python tools/bringup_gl845_8200i.py --model 8100 \
    --allow-unvalidated --steps init,home,calib --log bringup_8100.log
```

## Open questions

- **7200 dpi line time in SilverFast.** Its 7200 dpi image pass outputs a
  line every six exposure periods with line select 2 and a 42000 motor table;
  three periods would be expected. The driver uses line select 2 with a table
  that gives three. Line select 5 with a 42000 table would reproduce
  SilverFast's speed at twice the scan time.
- **Lamp with `lamp_on` alone.** With the earlier SANE 7400 tables the lamp
  stayed dark after `init` and `lamp_on`, although the ASIC reported it on
  (`0x03 = 0xBF`, status `0x41` lamp bit set). With the current tables the
  lamp lights during scans. `lamp_on` by itself has not been tried again.
- **Front-end offsets.** SilverFast settles this unit's offsets at 265 / 262 /
  267, which are 9-bit codes with the top bit set (`0x3A = 0x01`). The 8200i
  unit settled at 4 / 2 / 1. The GL845 driver writes offsets as 8-bit codes.
  The black level of the test scans has not yet been compared with a
  SilverFast scan of the same frame.
- **Boot table.** The driver boots with the SANE GL846 table. SilverFast's own
  cold-start table (`8100_cold_start.pcapng`) differs in several registers
  (for example `0x1E = 0x10`, `0x80 = 0x00`); the scan-time
  values it programs afterwards are the ones compared above.
