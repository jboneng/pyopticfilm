# Contributing

Hardware-tested models today: the GL128 flatbed trio (OpticFilm 8200i SE,
OpticFilm 8100 V2, OpticFilm 8300i SE), the GL128 OpticFilm 135i film loader,
the GL843 OpticFilm 7600i v1, and the GL845
OpticFilm 7600i v2, OpticFilm 8200i and OpticFilm 8100. The GL128 flatbed models share one driver path (`asic/gl128.py`,
`scan/session_gl128.py`, geometry, pipeline, calibration). The 135i has its own
driver and session on top of it (`asic/gl128_loader.py`,
`scan/session_gl128_loader.py`, `device/model_135i.py`); the experimental
OpticFilm 135 (`device/model_135.py`) runs on the same loader driver with
toggle mode off, so a change there must keep the 135i lock tests green. Slope ROMs are
leaf-specific (`tables_8200i_se.py` for SE/V2; `tables_8300i_se.py` for 8300i).
The 7600i v1 uses its own leaf and session (`device/model_7600i_v1.py`,
`scan/session_7600i_v1.py`). The 7600i v2 is `MODEL_7600I_V2` in
`device/select.py`, an instance of the GL845 8200i model class with its own
overrides, on the shared `asic/gl845.py` / `scan/session.py` path. The 8200i is
`MODEL_8200I` in `device/model_8200i.py`, the same class with its own overrides;
the class defaults are shared with the 7600i v2, so 8200i changes go on the
instance. The 8100 is `MODEL_8100` in `device/model_8100.py`, a class of its
own (`Model8100`) with its own tables in `device/tables_8100.py`; it shares the
`asic/gl845.py` / `scan/session.py` path but no model class. A change
that is correct for one model is not automatically correct for the others.

Adding a model or an ASIC? See
[docs/adding-models-and-asics.md](docs/adding-models-and-asics.md) for the file
layout, registration points and tests, using the GL128 siblings as the template.

## Specialize, do not retarget

- Put model-specific constants and flags on **that model's** class
  (`device/model_8200i_se.py`, `device/model_8100_v2.py`,
  `device/model_8300i_se.py`, `device/model_7600i_v1.py`, the
  `MODEL_7600I_V2` overrides in `device/select.py`, the `MODEL_8200I`
  overrides in `device/model_8200i.py`, or `device/model_8100.py`). Do not change a sibling's
  defaults to make a fix work.
- The 8100 V2 does **not** subclass the SE tables. Shared identical tables live
  in `device/gl128_common.py`. Capture-proven differences are listed in
  `GL128_DIVERGENT_FIELDS`. Adding a GL128 field requires updating that catalog
  (and both leaf classes when it is a divergent knob).
- Do not introduce `getattr(model, "new_knob", se_default)` in shared GL128
  code. Add a required field on `Gl128Model` / both leaves instead.

## Model-lock tests vs invariants

- **Oracles** live under `tests/model_lock/<model>/`. They freeze driver-path
  numbers for one hardware-validated model. Do not parametrize them across
  models, copy them into `tests/` with weaker asserts, or edit them to green
  another model's change. See [tests/model_lock/README.md](tests/model_lock/README.md).
- **Invariants** (even USB widths, IR refused when unsupported) may be
  parametrized over every GL128 model in ordinary tests.

Run lock tests with `uv run pytest -m model_lock`.

Add a lock folder only when a model is hardware-validated and the maintainer
asks. Every `scan_ready` model must have a lock folder.

## Hardware sign-off

CI has no scanner. Protocol goldens and lock tests do not prove motors, AFE, or
USB races. Before flipping `scan_ready` or changing a model's lock oracles,
confirm on that hardware: park; full-frame scans at representative low, middle,
and maximum supported resolutions; a crop; multi-exposure if implemented for
that model; and IR if the model supports it. See
[docs/scanner-validation.md](docs/scanner-validation.md).

## Development

```bash
uv sync --all-groups
uv run ruff check .
uv run pytest -q
```
