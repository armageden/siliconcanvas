# SiliconCanvas

SiliconCanvas is a clean-room, open-source CMOS layout editor and circuit simulator for legacy `.MSK` layouts and `.rul` technology files. It is built from the observable behavior and file formats of the 2001 freeware reference release, not from its source code.

![SiliconCanvas editor](docs/assets/editor.png)

The original legacy executable is not part of this package. The local `mw2/` folder is an untracked reference corpus used for compatibility tests and is not covered by this project's MIT license.

## Quick start

Requirements: Python 3.11+ with `PySide6`, `numpy`, `scipy`, and `pyqtgraph` (see `pyproject.toml`).

From a source checkout:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
./bin/siliconcanvas gui examples/Inverter.MSK
```

Or install the package and use the console command:

```bash
python -m pip install .
siliconcanvas gui examples/Inverter.MSK
```

On Windows:

```powershell
bin\siliconcanvas.cmd gui examples\Inverter.MSK
# or directly with Python
py -m siliconcanvas gui examples\Inverter.MSK
```

When a release is available on PyPI, `uv tool install siliconcanvas` or `pipx install siliconcanvas` gives the same commands without activating a virtual environment.

Useful headless commands:

```bash
./bin/siliconcanvas info examples/Inverter.MSK
./bin/siliconcanvas drc examples/Inverter.MSK
./bin/siliconcanvas extract examples/Inverter.MSK
./bin/siliconcanvas simulate examples/Inverter.MSK -o inverter.csv
./bin/siliconcanvas op --json examples/Inverter.MSK
./bin/siliconcanvas ac examples/Inverter.MSK -o ac.csv
./bin/siliconcanvas convert examples/Inverter.MSK /tmp/Inverter.cif
./bin/siliconcanvas gds examples/Inverter.MSK -o /tmp/Inverter.gds
./bin/siliconcanvas render examples/Inverter.MSK -o /tmp/Inverter.svg --drc
./bin/siliconcanvas compile-verilog examples/Inverter.txt -o /tmp/CompiledInv.MSK
```

Optional Linux desktop entry:

```bash
./scripts/install-desktop.sh
./scripts/uninstall-desktop.sh
```

## Features

### Modern desktop editor

- Three-pane workspace modeled on current layout editors: **Navigator** on the left, canvas in the center, **Layers** and **Inspector** on the right. Panels are dockable and restore their layout across sessions.
- **Navigator** minimap shows the full layout and current viewport; click or drag it to pan.
- **Layers** palette with search filter, color swatches, active-layer selection, show/hide checkboxes, and lock checkboxes. Hidden layers are not interactive; locked layers can be inspected but not edited. Unknown layer codes appear under an extra entry so they can still be managed.
- Canvas with light, dark, or system theme, hover feedback, selection handles, resize handles, marquee selection, dimension preview while drawing, zoom around the cursor, middle-mouse pan, fit view, fit selection, and grid toggle.
- Editing actions: draw, select, move, nudge, resize, delete, copy, cut, paste, duplicate, select all, and an editable **Properties** tab with layer and lambda/um geometry fields. Every edit is a QUndo command with one undo step per gesture. Undo and redo labels name the command, and a dockable **History** panel jumps through the undo stack.
- Draw, select, move, nudge, and delete layer rectangles on a lambda grid; drag and drop `.MSK` or `.CIF` files onto the window to open them.
- Image export for layouts, DRC markers, and the process cross-section to PNG, SVG, or PDF with region, background, width, label, and overlay options.
- Save safety: atomic `.MSK` writes, Save/Discard/Cancel prompts on close, New, Open, and drop, periodic autosave with recovery on next launch, and recent-file history.
- Error handling: uncaught GUI exceptions and file/job failures go to a log file and a dialog with copyable details instead of a traceback.
- Ruler tool (`M`) measures lambda and micrometre distances directly on the canvas.
- Keyboard shortcut table under **Help > Keyboard Shortcuts** (`F1`), and a first-run welcome dialog with bundled samples.

### Background analysis

- Simulation, DRC, extraction, DC/AC, measurements, FFT, and parasitics run in a child worker process with a progress bar and Cancel button so the editor stays responsive.
- Simulation options dialog for end time, time step, max steps, and floating n-well tie behavior, remembered between launches.
- Results are marked stale when the layout changes after a job starts.
- **Inspector** tabs:
  - **Info**: layout summary and key hints.
  - **DRC**: sortable/filterable violation table with rule, layer, hint, and text filters, next/previous navigation on `F8`/`Shift+F8`, click-to-zoom, and visited/waived status. Violation hints suggest concrete fixes such as increasing a width or enclosure by a lambda count. Waivers persist in a sidecar file beside the layout and appear in text/JSON report export.
  - **Netlist**: transistor/passive table with focus-on-device, net highlight on the canvas, and the extracted SPICE text.
  - **Properties**: editable layer and geometry for the current selection.
- **Waveform window** built on pyqtgraph: signal list with show/hide checkboxes for every plotted net, zoom/pan, cursor readout, and export to CSV, `.dat`, PNG, and SVG.
- Analysis menu: DC operating point, AC analysis, waveform measurements, FFT spectrum, and parasitics estimate open in table and plot windows with CSV, PNG, SVG, and PDF export. It also provides SPICE deck export and a live process cross-section view sourced from `.rul` thickness/elevation data.
- **Verification of corpus layouts**: 82 layouts, 26,768 rectangles, 14 rule files, and 76/76 transistor-bearing layouts converge in the transient simulator. See [README verification notes](docs/index.md) and the local `scripts/verify.py` output.

### Formats

- Reads and writes the command set used by the corpus `.MSK` layouts: `VERSION`, `FIG`, `FFIG`, `BB`, `SIMU`, `REC`, `TITLE`, `$` source directives, `HELP`, `RST`, `CAPA`, `SELF`, and the optional `OP` option layer.
- Parses legacy `.rul` files, including CIF mappings and multi-section NMOS/PMOS model tables.
- Imports and exports CIF with round-trip geometry checks.
- Exports GDSII streams (boundary and text elements, layer numbers from the `.rul` `cif` table).
- Exports SPICE decks (LEVEL=3 N1-N4/P1-P4 models, sources, devices, `.TRAN` and `.PROBE`) that run in ngspice.
- Parses DSCH-style flat Verilog netlists and compiles 1- to 4-input primitives, `dreg`, `nmos`, `pmos`, and `not1` aliases into layout blocks.

### DRC

The checker implements the rectangle-evaluable rules:

- Minimum width for wells, diffusion, poly, contacts, vias, metals, and pads.
- Same-layer spacing for wells, diffusion, poly, contacts, vias, metals, and pads, including width-dependent metal spacing such as `r502 = 4,10 6,15 10,100`.
- Mixed N+/P+ diffusion spacing (`r205`) as well as same-type diffusion spacing.
- N-well enclosure of P+ diffusion (`r203`) and N-well to N+ diffusion spacing (`r204`).
- Poly to unrelated diffusion spacing (`r305`), extra gate poly (`r307`), and high-voltage gate length (`r303`) inside high-voltage option regions.
- Contact enclosure by metal, poly, or diffusion (`r403`-`r405`) and contact-to-gate spacing (`r406`).
- Via enclosure by the two adjacent metals (`r604`, `r804`, `ra04`, `rc04`, `re04`) and via-to-contact/via-to-poly spacing (`r603`, `r803`, `r605`).
- Pad border rules (`rp03`, `rp04`) and pad-to-active spacing (`rp05`).

Option constants are defined in `siliconcanvas/data/default.rul`; legacy `.rul` files supply their own values.

### Extraction

- Exact rectilinear connectivity using coordinate-compressed cells, so large sparse layouts do not allocate a full lambda grid.
- Contacts join metal1 to poly, poly2, local interconnect, or diffusion; vias join adjacent metal layers.
- Local interconnect (`LI`) straps short poly and diffusion they overlap.
- N+ well taps inside N-wells and P+ substrate taps outside N-wells.
- CMOS transistor discovery from poly/diffusion crossings, including long-channel devices where poly is wider than the diffusion strip.
- Shared label names are treated as one electrical net; floating N-well detection matches the legacy warning intent.

### Simulation and analysis

- Symmetric Shichman-Hodges MOSFET model with body effect, channel-length modulation, Level 3 mobility degradation (`l3theta`), per-device MOS option families from `OP`, and dynamic source/drain orientation.
- Modified nodal analysis transient solver with an operating-point initial guess, residual-decreasing line search, per-node voltage limiting, and adaptive sub-stepping.
- DC supply, clock, sine, and pulse directives from `.MSK` files: `$1`, `$0`, `$2`, `$c`, `$C`, `$s`, `$w`, `$W`.
- Virtual resistors and capacitors from `RST` and `CAPA` as ground-referenced elements; `SELF` inductors are retained in the model but not simulated.
- Text `.dat` and `.csv` waveform output.
- DC operating point, small-signal AC around the operating point, waveform measurements, FFT spectrum, and per-layer parasitic RC estimates.
- Cross-validation against `ngspice` on exported SPICE decks.

### Cell compiler

- One-line forms with arbitrary nesting: `out=/in`, `out=in`, `out=/(a.b)`, `out=/(a+b)`, `out=a.b`, `out=a+b`, `out=(a.b)+(c.d)`, `out=(a+b)'`, `out=/a.b`.
- Netlist forms: `inv`/`not`, `buf`, 2- to 4-input `nand`, `nor`, `and`, `or`, 2-input `xor`/`xnor`, `dreg`, `nmos`/`pmos`.
- Generated cells use DRC-clean geometry for NAND/NOR 2-4 inputs, single-transistor cells, and the inverter, with supply rails and an N+ well tap.
- Multi-gate layouts place cells on a padded grid and connect nets by shared labels. Automatic channel routing is not implemented.

## CLI contract

The CLI returns documented exit codes and supports a JSON envelope on every data command:

- `0`: success or clean check.
- `1`: findings or non-convergence (DRC violations, failed simulation/analysis).
- `2`: usage, input, parse, or IO error.
- `3`: unexpected internal error.

Use `--json` for machine-readable output. `info`, `drc`, and `extract` accept multiple files. Simulation options include `--dt-ps`, `--max-steps`, and `--tstop-ns`. See [docs/reference/cli.md](docs/reference/cli.md) for the full command reference and [docs/FORMATS.md](docs/FORMATS.md) for file formats.

## Verification

```bash
pytest                                              # unit and GUI tests (fixtures only)
ruff check .
ruff format --check .
mypy
python3 scripts/docs-check.py
python3 scripts/verify.py                           # unit tests + corpus audit + integrity check (needs mw2/)
```

The self-authored fixtures in `tests/fixtures/` and examples in `examples/` let CI run without the legacy corpus. When `mw2/` is present, `scripts/verify.py` also checks:

- 82/82 `.MSK` files parse and round-trip without semantic loss.
- 26,768 rectangles, 791 labels, 48 passive markers.
- 82/82 CIF export/import geometry round-trips.
- 82/82 GDSII exports contain exactly one boundary per layout rectangle.
- 14/14 `.rul` files parse.
- 1,104 transistors extracted across the corpus with no exceptions.
- 76/76 transistor-bearing layouts converge in the transient simulator.
- All 18 valid DSCH Verilog netlists in the corpus compile DRC-clean.
- ngspice cross-validation agrees within 1 mV on `Inverter.MSK` at the DC operating point.

## Project layout

```text
siliconcanvas/
  model.py       layer definitions, Rect, Label, Stimulus, Layout
  msk.py         .MSK parser and writer
  rules.py       .rul parser and technology model
  drc.py         rectangle-based DRC with fix hints
  drc_waivers.py sidecar waiver fingerprints and atomic persistence
  extract.py     connectivity extraction
  simulate.py    transient MNA simulator, SPICE export
  analysis.py    DC operating point, AC, measurements, FFT, parasitics, ngspice cross-check
  serialization.py  JSON transport for job results
  jobs.py        background worker protocol and dispatch
  cross_section.py  process cross-section from .rul thickness/elevation
  cif.py         CIF import/export
  gdsii.py       GDSII stream export/reader
  verilog.py     DSCH Verilog parser and cell compiler
  cli.py         headless command line and hidden worker command
  gui/
    actions.py, session.py, document.py, commands.py, canvas.py, render.py
    analysis_views.py, main_window.py, inspector.py
    jobs_ui.py, settings.py, recovery.py, errors.py, theme.py, waveform.py
  data/          packaged default rules, icon, examples metadata
examples/        self-authored sample layouts and first-inverter walkthrough
tests/           pytest/unittest suite and self-authored fixtures
scripts/         verification, docs-check, screenshot, and desktop helpers
docs/            Diátaxis guide, CLI reference, format notes, and research ledger
```

## Known limitations

- The simulator is a compact educational MOS model (Level 1-3 style), not a foundry-calibrated BSIM model. Numerical waveforms are not bit-identical to the legacy simulator, and ngspice edge timings differ slightly because of the lumped 20 fF node capacitance.
- `$s` sine, `$w`/`$W` pulse-table interpolation, and virtual `SELF` inductor behavior are approximated; `RST` and `CAPA` are treated as ground-referenced elements.
- DRC implements the width, spacing, enclosure, cross-layer and pad rules listed above; rule codes without a published geometric meaning in the legacy corpus are parsed but not checked.
- The Verilog compiler relies on net labels instead of a channel router, and compiles `xor`/`xnor` to 2-input only.
- The waveform viewer plots voltage signals. Cell hierarchy, LVS, and an automatic router are not implemented in this release.
- DRC waivers live in `<layout>.drc-waivers.json`; they are never written into `.MSK` files. A waiver fingerprint includes the violation box and measured/required values, so moving or resizing the offending geometry makes the existing waiver stale until the violation is waived again.
- The exact `OP` option-to-model family assignment is inferred from the legacy combo order and `l3*` parameter values.
- The `OP` option layer only affects per-device MOS model selection during simulation; it does not alter extraction.
- Native installers are built unsigned by the packaging workflow. Signing and notarization require platform accounts and certificates.

See [docs/FORMATS.md](docs/FORMATS.md) for the file format notes, [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md) for the evidence ledger, and [docs/DESIGN_RESEARCH.md](docs/DESIGN_RESEARCH.md) for the vendor research and redesign decisions. The docs site source is in [docs/index.md](docs/index.md).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). Report security issues through the process in [SECURITY.md](SECURITY.md). Release history is in [CHANGELOG.md](CHANGELOG.md).

## License

Project code and original documentation are MIT licensed. The legacy application is a separate freeware product by its original authors; no original binary, icon, or proprietary asset is redistributed here. SiliconCanvas is an independent project and is not affiliated with the original authors.
