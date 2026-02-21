# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Overview

`whs2utils` is a Python package for HS2 railway noise impact analysis at Wendover. The noise model was ported from JavaScript (noisemap.htm). It reads CSV input data, runs noise calculations per receptor/parameter-set combination, and outputs timestamped CSV results.

## Setup and Running

```bash
# Install in editable mode
pip install -e .

# Run the noise analysis (only meaningful command)
whs2utils todo
```

The run requires CSV input files to exist in `noisedata/` and a `noisedata/logs/` directory:
- `noisedata/WHS2 Noise Analysis 2025 - Receptors.csv`
- `noisedata/WHS2 Noise Analysis 2025 - Barriers.csv`
- `noisedata/WHS2 Noise Analysis 2025 - Sources.csv`
- `noisedata/WHS2 Noise Analysis 2025 - Params.csv`

Outputs are written to `noisedata/<timestamp>_results.csv`, `_impacts.csv`, `_sresults.csv`, and `_params.csv`.

## Architecture

All source files are in `src/whs2utils/`. Modules use bare imports (`from noisemodels import *`) rather than package-qualified imports.

### Module responsibilities

- **`noisemodels.py`** — Dataclasses: `Source`, `Receptor`, `Barrier`, `Param`, `Impact`, `Result`, `SensitivityResult`
- **`noisecore.py`** — Math primitives: `dB()`/`spl()` conversions, `log_sum()`, `getAngles()`, `roundTo()`
- **`noisecalc.py`** — Core noise computation: `getNoise()` (outer loop over train sectors), `getNoise2()` (per-sector noise from each source type), `barrier()` (attenuation for absorptive/reflective barriers)
- **`noiseio.py`** — CSV load/write: `load_receptors_csv()`, `load_barriers_csv()`, `load_sourcesets_csv()`, `load_params_csv()`, `write_list_to_csv()`
- **`noiserun.py`** — Orchestration: `run()` loads data, iterates all receptor×param combos, calls `runscenario()` and `runsensitivity()`, writes outputs
- **`noisesensitivity.py`** — Sensitivity variants registered via `@sensitivity` decorator; `sensitivity_funcs` list is iterated in `noiserun.run()`
- **`cli.py`** — Click CLI entry point; `whs2utils todo` calls `noiserun.run()`

### Noise model concepts

- The train route is divided into **sectors** (`slen` metres each). Each sector has a barrier height (`bht`) and position (`bpos`).
- Each `Param` has two barriers (`barrier1`, `barrier2`) and a dict of `Source` objects: `rolling`, `aero`, `startup`, `panto`, `pantowell`.
- Source noise equations differ by source type: rolling uses `30*log10(kph)`, aerodynamic and panto use `70*log10(kph)`.
- Attenuation components: geometric spreading (`attnd`), air absorption (`attna`), ground attenuation (`attng`), barrier attenuation (`attnb`).
- `Param.v` version flag gates behaviour: `v >= 2509` uses the NDR Appendix D formula; `v >= 2511` adds a mid-train pantograph.
- `dirn` is `"n"` (northbound/down line) or `"s"` (southbound/up line); `toffset` sign convention is validated on load.

### Adding sensitivity variants

Add a new function decorated with `@sensitivity` in `noisesensitivity.py`. The function receives a deep copy of `Param` and mutates it. The function name becomes the `key` in `SensitivityResult`.
