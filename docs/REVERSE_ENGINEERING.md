# Reverse-engineering ledger

This document records how the behavior and formats of the legacy 2001 reference application were established and separates observations from inferences. The legacy product and executable names appear only to identify the reverse-engineering target; SiliconCanvas is the independent project name.

## Target identity

- File: `mw2/Microwind2.exe` (copied unchanged from `/home/farhan/Downloads/mw2`)
- SHA-256: `e04edd02fce000e63d00fda9bf93f876439c09f36d3783dca291fa4da7298369`
- Format: PE32, Intel i386, Windows GUI subsystem 4.0, 2001 Delphi/VCL build
- Image base: `0x400000`
- Static overview: 9 segments, 4,057 procedures, 2,299 analyzed strings

### REA evidence

| Evidence ID | Operation | Key observation |
| --- | --- | --- |
| `ev_57ed4839d9817e9d4840c6a5df2cc045c2211bf4bcd0ffe0b1177c6d8dcbc438` | `binary_overview` | PE32 x86 overview, image base and inventory counts |
| `ev_e9175cb2b2ee0b6926c749bc00f031c2914aa2ced9d2e04e43dca3aa23a567a1` | `trace_feature` for literal `VERSION ` | String at `0x4d0254`; xrefs from `0x4cf9d8` in `FUN_004cf8d8`, and from `FUN_004d5bb0` (CIF conversion) |
| `ev_cb266d793fee6b7315d1d5b666a4d081eda9821d9ff84831821f45c31999751d` | `procedure_pseudo_code` | Ghidra 12.1.4 pseudocode for `FUN_004cf8d8`, which assembles header strings including `VERSION `, `FIG #`, `SIMU #` and the frame fields |
| `ev_9910d33702a5e6286d79ced1f076b5c25d76ae3d09ec23408c99c9f60b48f4e2` | `procedure_pseudo_code` | `FUN_004e2cac` is the `.rul` rule-file reader; it tests `MOS1`-`MOS4`, `NMOS`, `PMOS`, `R101`..`RP06`, `L3VT`/`L3KP`/`L3TH` and the remaining parameter names listed in the binary's shortstring table |
| `ev_f6c2a92bc610464c1bf873ee69d010e1018b43be69241e027d8f2294c605d2ac` | `procedure_pseudo_code` | `FUN_004df560` is the geometry DRC routine; its messages include `width`, `horiz. width`, `vert. width`, `spacing between`, `surface`, `extra`, `surrounding`, `alone here`, `(r205) ... lambda between ... and ...`, `Scan lonely contact`, and `Check MOS gates` with `(r303)` |

Reproduction commands, with Ghidra at `/home/farhan/tools/ghidra_12.1.4_PUBLIC`:

```bash
export GHIDRA_INSTALL_DIR=/home/farhan/tools/ghidra_12.1.4_PUBLIC
rea analyze mw2/Microwind2.exe --provider ghidra --format json
rea trace mw2/Microwind2.exe 'VERSION ' --snapshot reports/rea/microwind2.snapshot --format json
rea decompile mw2/Microwind2.exe 0x4cf8d8 --snapshot reports/rea/microwind2.snapshot --format json
```

The analysis artifacts are stored in `reports/rea/`. The trace and decompile outputs are retained as JSON evidence records.

## Static resource inspection

The executable embeds Delphi VCL form descriptions as `RCDATA` resources. A small PE resource reader and binary DFM parser were used to inspect them without executing the binary:

- `TMDIFRAME`: main menu and toolbar actions. Decoded shortcuts include Open at virtual key `0x72` (`F3`), Save at `0x71` (`F2`), Simulate at `Ctrl+S` (`0x4053`), and DRC at `Ctrl+D` (`0x4044`).
- `TFORMPALETTE`: 12 layer buttons and hints for N Well, N+ Diffusion, P+ Diffusion, Polysilicon, Polysilicon 2, Contact, and Metal 1 through Metal 6, plus generator buttons for MOS, contacts, capacitance, resistance, inductor, Vdd, ground, clock, pulse, sine, and visible nodes.
- `TFORMADDTEXT`: tabs for DC Supply, Clock, Pulse, Sinus, Variable, and Ground. Clock labels expose low/high level and the four timing fields; Pulse exposes two levels and a time/state table; Sinus exposes amplitude, offset, frequency, and phase; Variable confirms that visible labels are waveform probes.
- `TFORMVERILOG`: Verilog compiler options including MOS sizes, label placement, clock generation, routing layers, vertical bus, pads, row-width limit, and a compile status block.
- `TCOMPILERFRAME`: one-line equation compiler with example equations such as `inv=/in`, `nand2=/(a.b)`, `and2=A.B`, `nor2=/(a+b)`, and `or2=(A+B)`.
- `TFORMWELL`: caption `Well Polarization Warning`, message `Floating n-well can damage either the chip and the software`, and buttons `Simulate as it (Risk of damage)`, `Polarize Nwell to VDD (Safe)`, and `Cancel simulation`.

## Additional static findings (refinement pass)

- **SPICE export (`FUN_004b3b80`)**: emits `.MODEL N1`-`N4` and `.MODEL P1`-`P4` for NMOS/PMOS, with Level 3 parameters `VTO`, `KP`, `THETA`, `GAMMA`, `PHI`, `KAPPA`, `VMAX`, `LD`, `CGSO`, `CGDO`, followed by `.TEMP`, `.TRAN`, `.PROBE`, and `.END`. It also emits `LEVEL=11` `HSN`/`HSP` SOI models. This confirms four model families per polarity and the Level 3 parameter names.
- **SPICE sources (`FUN_004b2e64`)**: writes `CIRCUIT <name>`, `* IC Technology: <name>`, `VDD 1 0 DC <vdd>`, and per-source `V<net> <node> 0 PULSE(...)` or `V<net> <node> 0 DC ...` lines. It treats source kinds 0 (DC supply) and 1 (ground) separately and skips sources equal to VDD.
- **MOS option combo**: the `TFORMGENERATOR` embedded strings list `High speed MOS`, `Low leakage MOS`, `High voltage MOS`, `Regular` as the MOS option choices. The rule reader tests `MOS1`, `MOS2`, `MOS3`, `MOS4` in that order and loads the `l3*` parameter families (`l3kp`, `l3vto`, `l3theta`, ...). `inv3LL.MSK` (a low-leakage oscillator) carries `REC(...,OP,1)`, and `Salicide.MSK`/`allMosDevices.MSK` carry `OP,0`. The exact option-to-family assignment is inferred from the combo order and the `l3*` values (`l3v2to = 0.3`, `l3k2p = 420e-6` is the fastest family; `l3v3to = 0.7`, `l3k3p = 200e-6` is the high-voltage family). This is documented as an inference in `docs/FORMATS.md`.
- **Rule keys in the reader**: the shortstring table at `0x4e5700` onward lists `MOS1`-`MOS4`, `NMOS`, `PMOS`, `CIF`, `LAMB`, `RISE`, `MAXD`, `HIGH`, `LOWK`, `LK*`, `R101`..`RP06`, `CM*` capacitances, `CDNP`, `CDPN`, `CNWE`, `CPWE`, `CLDN`, `CLDP`, `CGSN`, `CGSP`, `VDD`, `HVDD`, `LDD`, `SALI`, `NISO`, `TEMP`, `DELT`, `TOX`, `HVTO`, `REPO`..`REV5`, `THPO`..`THNI`, `HEEP`..`HENI`, `META`, `VTOR`, `V2TO`, `SLVT`, `SWVT`, `LAP`, `WOT`, `PHIB`, `KOR`, `SLKO`, `SWKO`, `LER`, `WER`, `BETSQ`, `ZET1`, `MOR`, `GAMO`, ..., `VSBTR`, `VSBXR`, and `L3VT`, `L3V2`, `L3V3`, `L3V4`, `L3KP`, `L3K2`, `L3K3`, `L3K4`, `L3LD`, `L3TH`, `L3GA`, `L3PH`, `L3KA`, `L3VM`, `L3NS`, `L3CG`.
- **SPICE model reference**: ngspice's manual (installed at `/usr/share/doc/ngspice/ngspice-46-manual.pdf`) documents the MOS Level 3 model and its `VTO`, `KP`, `GAMMA`, `PHI`, `THETA`, `KAPPA`, `LD`, `VMAX` parameters. Our simulator uses the Level 1 current law with Level 3 `THETA` mobility degradation and per-device `l3v*to`/`l3k*p` families; `KAPPA`, `LD`, `VMAX` are exported but not used in our transient current law.

## Runtime observations

The original executable was run under Garuda Linux with Wine 11.23 Staging inside a nested Xephyr display, using a separate Wine prefix. No file in the download directory was executed directly; runtime tests used a scratch copy under `/tmp`.

Observations:

1. The application creates three visible windows at startup: `Microwind2`, `Microwind 2 - example`, and `Palette`.
2. Pressing `F3` opens the common file dialog. Entering a relative `.MSK` filename opens the layout and updates the title to the resolved path.
3. Pressing `Ctrl+S` on `Inverter.MSK` opens `Well Polarization Warning`. The layout has a P+ active region inside an N-well but no N+ well tap, so the original detects the floating well.
4. Raising the modal dialog and clicking at the `Polarize Nwell to VDD (Safe)` client coordinates (`24,95`, size `209x33`) opens a `Simulation of ...` window.
5. The layout generated by `bin/siliconcanvas compile-verilog mw2/Inverter.txt` was copied into the scratch app directory, opened in the original binary with `F3`, and simulated with `Ctrl+S`. The original opened it and showed `Simulation of Z:\tmp\mw2-ref\app\CompiledInv.MSK` without a well-polarization warning, confirming that the generated N+ well tap and MSK syntax are accepted.

Evidence images:

- `reports/rea/ref-open-dialog.png`: original file dialog in the nested display.
- `reports/reference-compiled-simulation.png`: original simulation window for the SiliconCanvas compiled inverter.
- `reports/gui-editor.png`: SiliconCanvas editor viewing `Inverter.MSK`.

## Corpus-derived format facts

The 82 `.MSK` files in the reference corpus were parsed and inventoried:

- 26,768 `REC` rectangles
- 791 `TITLE` labels
- 48 passive markers: 31 `RST`, 13 `CAPA`, 4 `SELF`
- 64 `HELP` lines
- Source directive kinds observed: `$-`, `$0`, `$1`, `$2` (2 times in `VReg.MSK`), `$C` (6), `$c` (79), `$s` (10), `$v` (137), `$W` (1), `$w` (5)
- Layer rectangles: `ME` 7855, `CO` 4424, `PO` 3467, `M2` 3350, `VI` 2275, `DP` 2216, `DN` 1990, `M3` 415, `V2` 376, `NW` 175, `PA` 35, `M4` 13, `V3` 11, `OP` 8, `M5` 6, `LI` 5, `V4` 4, `V5` 4, `M6` 4, `P2` 2
- Layer codes observed: `ME`, `CO`, `PO`, `M2`, `VI`, `DP`, `DN`, `M3`, `V2`, `NW`, `PA`, `M4`, `V3`, `OP`, `M5`, `LI`, `V4`, `V5`, `M6`, `P2`
- Command prefixes observed: `VERSION`, `FIG`, `FFIG`, `BB`, `SIMU`, `REC`, `TITLE`, `HELP`, `RST`, `CAPA`, `SELF`, and `$` directives with kinds `1`, `0`, `v`, `c`, `C`, `s`, `w`, `W`, `-`

Fourteen `.rul` files were parsed. Modern files contain two `NMOS` and two `PMOS` parameter blocks, with Level 3 `l3*` parameters first and MM9 parameters later. Legacy files use symbolic CIF layer names and a single pair of model blocks.

The three HTML files are the surviving HTML help pages (`index.html`, `compiler.html`, `verilog.html`). The bundled PDF is a 2006 Joomla user manual and is unrelated to Microwind.

## Inferences and confidence

High confidence, supported by decompilation, resources, and runtime behavior:

- MSK header/footer command structure and `TITLE`/`$` pairing.
- Layer codes and UI layer names.
- Clock/source two-level argument meaning and cumulative clock timing fields.
- Floating N-well detection and the safe polarize workflow.
- File dialog and simulation shortcuts.

Moderate confidence, supported by corpus patterns and simulation plausibility:

- Exact units for passive values (`RST` ohms, `CAPA` femtofarads).
- `$s` sinus argument order and phase unit. The sample values fit amplitude/offset/frequency/phase, but the original solver was not decompiled line by line.
- `$w` state interpolation as an ideal step rather than a finite ramp.

Not decoded in this release:

- Full MM9/BSIM equations and temperature scaling used by the original analog simulator.
- The exact `OP` option-to-model assignment in the original binary (inferred from combo order and parameter values; see above).
- Every legacy DRC rule code, including codes with no published geometric meaning in the corpus (`r110`, `r210`, `r310`, `r320`, `r510`, `r710`, `r910`, `rb10`, `rd10`, `rf*`).
- Exact series/shunt placement behavior of virtual RLC markers.
- Original CIF box centering conventions in every legacy export path.
- The missing `Microwind2.HLP` help file.

The reimplementation focuses on format compatibility, clean-room geometry extraction, DRC, transient/DC/AC simulation, and layout compilation. Limitations are listed in the README and are not hidden behind claims of bit-exact equivalence.
