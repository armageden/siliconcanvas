# Design research and redesign notes

Research date: 2026-12-24. Sources were vendor product pages and public documentation; no vendor code or assets were copied.

## What the current commercial tool looks like

The active product site is `https://microwind.net/`. Its home page describes **MICROWIND 3.9** with FinFET and nsFET support. Key details from the official pages:

- **Microwind 3.9** (`https://microwind.net/microwind_3_9`):
  - Nanosheet FET (nsFET) with 3 nm technology, plus 7 nm and 5 nm rule files.
  - FinFET and nsFET layout structures, design rules, and transistor visualization.
  - Integrated third-party SPICE control and a more compact metal router.
  - Hide layers from the palette to inspect layout patterns.
  - Improved DRC lister for locating errors.
  - Screenshot export for simulations and 3D views.
  - CSV simulation result dumps for statistical analysis.
  - Improved cell compiler, navigation, drawing speed, multiple Verilog compilation, and Windows 11 support.
- **Nano Lambda layout editor** (`https://microwind.net/nanolambda`):
  - Technologies from 1.2 um down to 3 nm nsFET.
  - MOSFET, FinFET, and nsFET support; layout-to-schematic and Verilog-to-layout compilation.
  - Built-in SPICE extraction, parasitics, CIF import/export, up to 100,000 elementary boxes.
  - Lock and unlock layers, hide layers, and a DRC lister that navigates to error locations.
- **ProThumb simulation module** (`https://microwind.net/prothumb`):
  - Time-domain voltage and current waveforms, frequency and delay estimation.
  - Level 1, Level 3, and BSIM4 device models.
  - DC/AC analysis, eye diagrams, FFT, power estimation, Monte Carlo and parametric sweeps.
- **Design flow** (`https://microwind.net/designFlow`):
  - DSCH schematic entry and Verilog export feed layout compilation, manual layout editing, DRC, mixed-signal simulation, crosstalk/delay analysis, and 2D/3D visualization.

## What a modern layout editor workspace looks like

KLayout's manual (`https://klayout.org/downloads/master/doc-qt5/manual/main_window.html`) documents a three-part default workspace:

- Left: hierarchy browser, library view, and an optional navigator overview showing the whole layout with a box for the current viewport.
- Center: the layout canvas, with zoom, pan, selection, and rulers.
- Right: layer list and layer toolbox controlling visibility, styling, and drawing order.
- Panels are dockable, rearrangeable, and detachable.

Microwind 3.9's own additions point in the same direction: layer filtering/hiding, layer locking, DRC navigation, CSV output, and easier navigation through larger layouts.

## Redesign applied to SiliconCanvas

The redesign keeps the existing format, DRC, extraction, simulation, and compiler core while modernizing the desktop workspace:

1. **Three-pane workspace**
   - Left `Navigator` dock with a live minimap of the layout and a viewport rectangle. Clicking or dragging in the minimap pans the canvas. A compact layout summary sits below it.
   - Center canvas with modern light styling, empty-state guidance, hover highlighting, selection handles, dimension previews, zoom-to-cursor, and drag-and-drop file opening.
   - Right side split into a `Layers` palette and an `Inspector` dock.

2. **Layer palette with visibility, lock, and filtering**
   - Layer search box filters by code or name.
   - `Show` checkboxes hide layers without deleting geometry, matching the current tool's hide-from-palette workflow.
   - `Lock` checkboxes protect layers from selection, movement, deletion, and drawing.
   - Active layer selection is separate from visibility and lock state.

3. **DRC and simulation workflow**
   - DRC tab shows a one-line result summary above the violation list; clicking an item recenters the canvas and highlights the marker.
   - Waveform window exports both `.dat` text tables and `.csv` files, matching the current tool's move toward CSV result dumps.
   - Simulation plots include named output labels even when no explicit `$v` probe label is present.

4. **Cross-platform launcher and packaging**
   - Native Linux wrapper, Windows `.cmd` wrapper, and the cross-platform console entry point are kept in sync with the `siliconcanvas` package.

## Refinement pass (0.3.0)

After the initial redesign, a second pass closed the remaining functional gaps against the reference binary:

- Simulator MOSFET body-effect sign and derivative bugs were found by comparing against ngspice; the model now matches the ngspice Level 1 reference points and adds Level 3 `THETA` mobility degradation, per-device `OP` option families (`MOS1`-`MOS4`), and the `$2` DC supply. All 76 transistor-bearing corpus layouts converge.
- DRC now covers the width, spacing, enclosure, cross-layer, and pad rules listed in `docs/FORMATS.md`, including width-dependent metal spacing.
- The DSCH Verilog compiler supports 2-4 input gates, `dreg`, `nmos`/`pmos`, `not1` aliases, and arbitrary nested one-line boolean formulas. All 18 valid corpus netlists compile DRC-clean.
- New analysis module: DC operating point, small-signal AC, waveform measurements, FFT, parasitics, SPICE export, and ngspice cross-validation.
- New process cross-section viewer from `.rul` thickness/elevation, ruler tool, GDSII export, and LI local-interconnect extraction.

## Deliberate scope boundaries

The commercial release includes FinFET/nsFET device generation, 2D/3D process visualization, BSIM4, FFT, eye diagrams, Monte Carlo, and a compact router. SiliconCanvas does not claim those features yet. The redesign focuses on the workspace, layer control, navigation, DRC, and waveform ergonomics that directly improve the existing CMOS/MOSFET-compatible flow. Candidate additions for later are a process cross-section view, measurement ruler tool, hierarchy/library browser, and richer waveform analysis.
