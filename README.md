# SiliconCanvas

SiliconCanvas is a modern, clean-room, open-source CMOS layout editor and circuit simulator for legacy `.MSK` layouts and `.rul` technology files. It was built from the behavior and file formats of the 2001 freeware reference release, not from its source code.

The original legacy executable is not part of this package. The local `mw2/` folder is an untracked reference corpus used for compatibility tests and is not covered by this project's MIT license.

## Quick start

Requirements: Python 3.10+ with `PySide6`, `numpy`, and `scipy` (see `pyproject.toml`).

Linux:

```bash
./bin/siliconcanvas gui mw2/Inverter.MSK
./bin/siliconcanvas mw2/Inverter.MSK
```

Windows:

```powershell
bin\siliconcanvas.cmd gui mw2\Inverter.MSK
# or, directly with Python
py -m siliconcanvas gui mw2\Inverter.MSK
```

Install as a package and use the cross-platform console command:

```bash
python3 -m pip install .
siliconcanvas gui mw2/Inverter.MSK
```

Headless commands:

```bash
./bin/siliconcanvas info mw2/Inverter.MSK
./bin/siliconcanvas drc mw2/Inverter.MSK --rules mw2/default.rul
./bin/siliconcanvas extract mw2/Inverter.MSK --rules mw2/default.rul
./bin/siliconcanvas simulate mw2/Inverter.MSK --rules mw2/default.rul --out inverter.dat
./bin/siliconcanvas simulate mw2/Inverter.MSK --rules mw2/default.rul --out inverter.csv
./bin/siliconcanvas convert mw2/SimpleMos.MSK /tmp/SimpleMos.cif --rules mw2/default.rul
./bin/siliconcanvas compile-verilog mw2/Inverter.txt -o /tmp/CompiledInv.MSK --rules mw2/default.rul
```

Optional Linux desktop entry:

```bash
./scripts/install-desktop.sh
./scripts/uninstall-desktop.sh
```

## Features

### Modern desktop editor

- Three-pane workspace modeled on current layout editors: **Navigator** on the left, canvas in the center, **Layers** and **Inspector** on the right.
- **Navigator** minimap shows the full layout and current viewport; click or drag it to pan.
- **Layers** palette with search filter, color swatches, active-layer selection, show/hide checkboxes, and lock checkboxes that block editing on that layer.
- Canvas with light theme, empty-state guidance, hover highlight, selection handles, dimension preview while drawing, zoom around the cursor, middle-mouse pan, fit view, and grid toggle.
- Draw, select, move, nudge, and delete layer rectangles on a lambda grid; drag and drop `.MSK` or `.CIF` files to open them.
- Inspector tabs for layout info, DRC summary plus navigable violation list, and extracted netlist.
- Waveform window with `.dat` and `.csv` export; simulation plots include named output labels.
- Analysis menu: DC operating point, AC analysis, waveform measurements, FFT spectrum, parasitics estimate, SPICE deck export, and a live process cross-section view sourced from `.rul` thickness/elevation data.
- Ruler tool (`M`) measures lambda and micrometre distances directly on the canvas.
- Layer palette covers `NW`, `DN`, `DP`, `PO`, `P2`, `LI`, `CO`, `ME`, `VI`, `M2` through `M6`, all vias, `PA`, and `OP`.

### Formats

- Reads and writes every command used by the 82 `.MSK` layouts in the reference corpus: `VERSION`, `FIG`, `FFIG`, `BB`, `SIMU`, `REC`, `TITLE`, `$` source directives, `HELP`, `RST`, `CAPA`, `SELF`, and the optional `OP` option layer.
- Parses all 14 `.rul` files in the corpus, including legacy string CIF mappings and modern multi-section NMOS/PMOS model tables.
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
- Option constants are defined in `siliconcanvas/data/default.rul`; legacy `.rul` files supply their own values.

### Extraction

- Exact rectilinear connectivity using coordinate-compressed cells, so large sparse layouts do not allocate a full lambda grid.
- Contacts join metal1 to poly, poly2, local interconnect, or diffusion; vias join adjacent metal layers.
- Local interconnect (`LI`) straps short poly and diffusion they overlap, as used by `LilExplain.MSK`.
- N+ well taps inside N-wells and P+ substrate taps outside N-wells.
- CMOS transistor discovery from poly/diffusion crossings, including long-channel devices where poly is wider than the diffusion strip.
- Shared label names are treated as one electrical net, matching the legacy node-label flow.
- Floating N-well detection with the same warning intent as the legacy "Well Polarization Warning".

### Simulation

- Symmetric Shichman-Hodges MOSFET model with body effect, channel-length modulation, Level 3 mobility degradation (`l3theta`), and dynamic source/drain orientation.
- Per-device MOS option families from the `OP` option layer (`MOS1`-`MOS4`, mapping to the four `l3*` parameter blocks in `.rul`).
- Modified nodal analysis transient solver with a DC operating-point initial guess, residual-decreasing line search, per-node voltage limiting, and adaptive sub-stepping. All 76 transistor-bearing layouts in the reference corpus converge.
- DC supply, clock, sine, and pulse directives from `.MSK` files: `$1`, `$0`, `$2`, `$c`, `$C`, `$s`, `$w`, `$W`.
- Virtual resistors and capacitors from `RST` and `CAPA` as ground-referenced elements; `SELF` inductors are retained in the model but not simulated.
- Floating N-well tie option for simulation without modifying the layout.
- Text `.dat` and `.csv` waveform output.
- DC operating point, small-signal AC analysis around the operating point, waveform measurements (min/max/pp/rms, rise/fall, transition delays), FFT spectrum, and per-layer parasitic RC estimates.
- Cross-validation against `ngspice` on exported SPICE decks (see Verification).

### Cell compiler

- One-line forms with arbitrary nesting: `out=/in`, `out=in`, `out=/(a.b)`, `out=/(a+b)`, `out=a.b`, `out=a+b`, `out=(a.b)+(c.d)`, `out=(a+b)'`, `out=/a.b`.
- Netlist forms: `inv`/`not`, `buf`, 2- to 4-input `nand`, `nor`, `and`, `or`, 2-input `xor`/`xnor`, `dreg` (master-slave DFF with reset), and `nmos`/`pmos` primitives. DSCH's optional cell-type token (`not not1 not11(...)`) is accepted.
- Generated cells use DRC-clean geometry for NAND/NOR 2-4 inputs, single-transistor cells, and the inverter, with supply rails and an N+ well tap.
- Multi-gate layouts place cells on a padded grid and connect nets by shared labels. Automatic channel routing is not implemented yet.
- 18 of the 22 corpus `.txt` netlists compile DRC-clean; the other four are malformed or empty (`Mul44.txt`, `Mux2Kbd.txt`, `7Seg.txt`, `Nd20x0,8.txt`).

## Verification

Run the full local verification:

```bash
python3 -m unittest discover -s tests      # 56 tests
python3 scripts/verify.py                  # unit tests + corpus audit + integrity check
python3 scripts/docs-check.py              # local links, required paths, AGENTS.md budget
```

Current results with the reference corpus present:

- 82/82 `.MSK` files parse and round-trip without semantic loss.
- 26,768 rectangles, 791 labels, 48 passive markers.
- 82/82 CIF export/import geometry round-trips.
- 82/82 GDSII exports contain exactly one boundary per layout rectangle.
- 14/14 `.rul` files parse.
- 1,104 transistors extracted across the corpus with no extraction exceptions.
- 6 layouts are passive or annotation-only and correctly yield zero transistors.
- 76/76 transistor-bearing layouts converge in the transient simulator.
- All 18 valid DSCH Verilog netlists in the corpus compile DRC-clean.
- Compiled inverter, NAND and NOR (2-4 inputs) layouts have 0 DRC violations under the packaged default rules and under the original `default.rul`.
- ngspice cross-validation: DC operating point agrees within 1 mV on `Inverter.MSK` (worst 1.6e-9 V), the input waveform correlates at 0.999999, and output logic transitions agree. Small edge-delay differences remain because SiliconCanvas includes a lumped 20 fF node capacitance.
- The legacy 2001 application, run under Wine in an isolated X display, opened and simulated a layout compiled by SiliconCanvas with no well-polarization warning.

The source download and the local `mw2/` copy are hash-checked against baselines in `reports/` by `scripts/verify.py`.

## CLI reference

```text
siliconcanvas [gui] [file]              open the desktop editor
siliconcanvas info FILE                 layout statistics
siliconcanvas drc FILE [--rules RUL]    design rule check
siliconcanvas extract FILE [--rules]    print extracted transistor netlist
siliconcanvas simulate FILE [--rules] [--out DAT|CSV] [--max-steps N] [--dt-ps N]
siliconcanvas convert IN OUT [--rules]  MSK -> CIF/MSK, CIF -> MSK
siliconcanvas gds FILE [--rules] [-o OUT]       export GDSII
siliconcanvas spice FILE [--rules] [-o OUT]     export SPICE deck
siliconcanvas op FILE [--rules] [--time-ns T]   DC operating point
siliconcanvas ac FILE [--rules] [--input NET] [--time-ns T] [--f-start HZ] [--f-stop HZ] [--points N] [--out CSV]
siliconcanvas measure FILE [--rules] [--signal NET] [--threshold R] [--max-steps N]
siliconcanvas fft FILE [--rules] [--signal NET] [--top N] [--max-steps N]
siliconcanvas parasitics FILE [--rules]
siliconcanvas compile-verilog IN -o OUT [--rules]
siliconcanvas version
```

`--rules` is optional. Without it, the CLI looks for `default.rul` beside the layout, then falls back to the packaged `siliconcanvas/data/default.rul`.

## Project layout

```text
siliconcanvas/
  model.py       layer definitions, Rect, Label, Stimulus, Layout
  msk.py         .MSK parser and writer
  rules.py       .rul parser and technology model
  drc.py         rectangle-based DRC
  extract.py     connectivity extraction
  simulate.py    transient MNA simulator, SPICE export
  analysis.py    DC operating point, AC, measurements, FFT, parasitics, ngspice cross-check
  cross_section.py  process cross-section from .rul thickness/elevation
  cif.py         CIF import/export
  gdsii.py      GDSII stream export/reader
  verilog.py     DSCH Verilog parser and cell compiler
  cli.py         headless command line
  gui.py         PySide6 desktop editor
  data/          packaged default rules and icon
tests/           unittest suite
scripts/         verification, docs-check, and desktop install helpers
docs/            format notes and reverse-engineering ledger
reports/         local verification evidence (untracked)
```

## Known limitations

- The simulator is a compact educational MOS model (Level 1-3 style), not a foundry-calibrated BSIM model. Numerical waveforms are not bit-identical to the legacy simulator, and ngspice edge timings differ slightly because of the lumped 20 fF node capacitance.
- `$s` sine, `$w`/`$W` pulse-table interpolation, and virtual `SELF` inductor behavior are approximated; `RST` and `CAPA` are treated as ground-referenced elements.
- DRC implements the width, spacing, enclosure, cross-layer and pad rules listed above; rule codes without a published geometric meaning in the legacy corpus (`r110`, `r210`, `r310`, `r320`, `r510`, `r710`, `r910`, `rb10`, `rd10`, `rf*`) are parsed but not checked as separate rules.
- The Verilog compiler relies on net labels instead of a channel router, and compiles `xor`/`xnor` to 2-input only.
- The exact `OP` option-to-model family assignment is inferred from the legacy combo order and `l3*` parameter values; it is documented as an inference in `docs/FORMATS.md`.
- The `OP` option layer only affects per-device MOS model selection during simulation; it does not alter extraction.
- Legacy `WinHelp` `.HLP` files are not present in the original download; the HTML help pages are reference-only inputs.

See [docs/FORMATS.md](docs/FORMATS.md) for the file format notes, [docs/REVERSE_ENGINEERING.md](docs/REVERSE_ENGINEERING.md) for the evidence ledger, and [docs/DESIGN_RESEARCH.md](docs/DESIGN_RESEARCH.md) for the vendor research and redesign decisions.

## License

Project code and original documentation are MIT licensed. The legacy application is a separate freeware product by its original authors; no original binary, icon, or proprietary asset is redistributed here. SiliconCanvas is an independent project and is not affiliated with the original authors.
