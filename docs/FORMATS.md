# File formats

This note records the legacy formats supported by SiliconCanvas and implemented in this repository. Arguments marked "inferred" come from corpus analysis and runtime behavior rather than a written specification.

## .MSK layout format

MSK files are Latin-1/CP1252 text with CRLF line endings in the original distribution. Coordinates are integers in lambda units. The bounding box `BB(x,y,w,h)` uses width and height, not upper-right coordinates.

### Core commands

| Command | Meaning |
| --- | --- |
| `VERSION dd/mm/yy hh:mm:ss` | File save timestamp |
| `FIG #path` | Source figure path |
| `FFIG path` | Footer figure path |
| `BB(x,y,w,h)` | Bounding box |
| `SIMU #5.00` | Simulation duration in nanoseconds |
| `REC(x,y,w,h,LAYER)` | Layer rectangle; `OP` may have a sixth integer field |
| `TITLE x y  #name` | Text label and net/probe name |
| `HELP text` | Free-form help or frame annotation |
| `$kind args...` | Source or probe directive attached to the preceding `TITLE` |
| `RST x y #spec` | Virtual resistor marker |
| `CAPA x y #spec` | Virtual capacitor marker |
| `SELF x y #spec` | Virtual inductor marker |

A writer in the original binary emits the order `VERSION`, `FIG`, `BB`, `SIMU`, records, help, labels with `$` directives, and `FFIG`. SiliconCanvas writes the same fields in a compatible canonical order.

### Layer codes

| Code | Meaning | Code | Meaning |
| --- | --- | --- | --- |
| `NW` | N-well | `ME` | Metal 1 |
| `DN` | N+ diffusion | `VI` | Via Metal1/Metal2 |
| `DP` | P+ diffusion | `M2` | Metal 2 |
| `PO` | Polysilicon | `V2` | Via Metal2/Metal3 |
| `P2` | Polysilicon 2 | `M3` | Metal 3 |
| `CO` | Contact | `V3` | Via Metal3/Metal4 |
| `LI` | Local interconnect | `M4` | Metal 4 |
| `PA` | Pad / passivation opening | `V4` | Via Metal4/Metal5 |
| `OP` | Option layer, followed by an integer option | `M5` | Metal 5 |
| | | `V5` | Via Metal5/Metal6 |
| | | `M6` | Metal 6 |

`OP` records in the corpus use option values 0, 1, and 2. The original UI describes options such as low-leakage, high-speed, high-voltage, regular, and salicide choices; the exact option-to-parameter mapping is not decoded in this release.

### Source and probe directives

The first two numeric arguments are saved in millivolts. Timing values are nanoseconds. The semantics below are inferred from the UI form resources, the corpus, and simulation behavior.

| Kind | Arguments | Meaning |
| --- | --- | --- |
| `$1` | `high_mV low_mV` | Constant logic-high supply, driven at `high_mV` |
| `$0` | `high_mV low_mV` | Ground, driven at 0 V |
| `$2` | `high_mV low_mV` | Arbitrary DC supply, driven at the first argument in mV (used by `VReg.MSK` for `vddh`/`VRef`) |
| `$c`, `$C` | `high_mV low_mV t_low t_rise t_high t_fall` | Periodic trapezoidal clock. `t_low`, `t_rise`, `t_high`, `t_fall` are cumulative phase boundaries and `t_fall` is the period |
| `$s` | `amplitude_mV offset_mV frequency_MHz phase_deg ...` | Sinusoidal source; remaining fields are zero in the corpus |
| `$w`, `$W` | `high_mV low_mV count time_ns state ...` | Piecewise source, where state 0 selects `low_mV` and state 1 selects `high_mV` |
| `$v` | `scale_mV offset_mV` | Visible/probe node; not a source |
| `$-` | `scale_mV offset_mV` | Annotation only; no electrical element |

`TITLE` labels sharing the same text are treated as one net during extraction. Labels with `$-` are annotations and do not define electrical names.

### Passive markers

Values follow `#` and may include prefixes such as `R=20` or `R(poly)=289`. SiliconCanvas extracts the final number as the component value. In simulation, `RST` is treated as a resistance to ground in ohms, `CAPA` as a capacitance to ground in femtofarads, and `SELF` is retained but not simulated.

## .rul technology format

The first line is a version marker such as `MICROWIND 2.0` in legacy files or `SILICONCANVAS 1.0` in the packaged default. Comments start with `*` or appear in parentheses at the end of a line. `NAME` sets the technology name.

Global parameters use `key = value`:

- Geometry and stack: `lambda` (micrometers), `metalLayers`, `tox`, `hvtox`.
- DRC lambda rules: `r101` through `re05` plus `rp01` through `rp05`.
- Process and parasitic data: `th*`, `he*`, `re*`, `c*`, `vdd`, `hvdd`, `temperature`, `riseTime`, `deltaT`.
- RF device options and crosstalk parameters.

`NMOS` and `PMOS` begin parameter blocks. Files may contain two blocks per polarity: a Level 3 block with `l3*` keys and a later MM9 block with keys such as `vtor`, `betsq`, `gamo`, and `the1`. Repeated keys inside one block keep the later value, matching normal assignment order.

CIF mapping lines use:

```text
cif <semantic-name> <cif-layer> <gds-layer> <overetch>
```

Modern files use numeric CIF layers. Legacy files use symbolic names such as `DIFFUSION` and `METAL1`.

The DRC implementation maps rule codes to layers:

| Layer | Width | Spacing | Enclosure / other |
| --- | --- | --- | --- |
| `NW` | `r101` | `r102` | `r203` encloses `DP`, `r204` spacing to `DN` |
| `DN`, `DP` | `r201` | `r202` | `r205` N+ to P+ cross-diffusion spacing |
| `PO` | `r301` | `r304` | `r305` spacing to unrelated diffusion, `r307` extra gate poly, `r303` high-voltage gate length inside `OP` option 2 |
| `P2` | `r311` | `r312` | |
| `CO` | `r401` | `r402` | `r403` metal, `r404` poly, `r405` diffusion, `r406` spacing to channel gate poly |
| `ME` | `r501` | `r502` | width-dependent spacing `4,10 6,15 10,100` |
| `VI` | `r601` | `r602` | `r604` ME/M2, `r603` spacing to unrelated `CO`, `r605` spacing to `PO` |
| `M2` | `r701` | `r702` | `r703` spacing to `CO` |
| `V2` | `r801` | `r802` | `r804` M2/M3, `r803` spacing to unrelated `CO`, `r605` spacing to `PO` |
| `M3` | `r901` | `r902` | |
| `V3` | `ra01` | `ra02` | `ra04` M3/M4, `ra03` spacing to `CO` |
| `M4` | `rb01` | `rb02` | |
| `V4` | `rc01` | `rc02` | `rc04` M4/M5, `rc03` spacing to `CO` |
| `M5` | `rd01` | `rd02` | |
| `V5` | `re01` | `re02` | `re04` M5/M6, `re03` spacing to `CO` |
| `M6` | `rd01` | `rd02` | shared keys with `M5` in legacy rule files |
| `PA` | `rp01` | `rp02` | `rp03` pad border to via, `rp04` pad border to metal, `rp05` pad to active spacing, `rp06` probe pad |

Width-dependent rules are written as ``spacing,limit`` pairs: the first pair whose limit exceeds the wider shape's width supplies the spacing, otherwise the last pair applies. The legacy rule reader in the reference application defines the same family of keys (`R101`..`RP06`) and the binary's strings name the rule messages as `width`, `horiz. width`, `vert. width`, `spacing between`, `surface`, `extra`, `surrounding`, `(r205) ... lambda between ... and ...`, and `Scan lonely contact`.

### MOS model families

`.rul` files define four NMOS and four PMOS parameter families, selected by the `OP` option layer on a device. The legacy MOS option combo lists `High speed MOS`, `Low leakage MOS`, `High voltage MOS`, `Regular` (option values 0-3), corresponding to `l3k2p`/`l3v2to` (family 2), `l3kp`/`l3vto` (family 1), `l3k3p`/`l3v3to` (family 3), and `l3k4p`/`l3v4to` (family 4). The reference binary exports those families as SPICE `.MODEL N1`-`N4` / `P1`-`P4` and exports Level 3 parameters `VTO`, `KP`, `GAMMA`, `PHI`, `THETA`, `KAPPA`, `LD`, `VMAX`. SiliconCanvas applies the model selection and `THETA`; the other Level 3 parameters are preserved in the SPICE export.

## DRC waiver sidecars

DRC waivers are stored beside the layout, never inside `.MSK` files. The sidecar name is `<layout path>.drc-waivers.json`, for example `Inverter.MSK.drc-waivers.json`:

```json
{
  "schema": 1,
  "waivers": [
    {
      "fingerprint": "sha256 hex string",
      "rule": "r301",
      "layer": "PO",
      "bbox": [10, 20, 1, 10],
      "measured": 1.0,
      "required": 2.0,
      "reason": "accepted spacing exception",
      "created": "2026-12-25T12:00:00+00:00"
    }
  ]
}
```

The fingerprint is the SHA-256 of canonical JSON containing `rule`, `layer`, `bbox`, and `measured`/`required` rounded to six decimals. Matching violations are shown as `waived`; moving or resizing the geometry changes the fingerprint and leaves the old waiver stale, so the new violation starts as `open`. Unmatched waivers are retained in the file. Writes are atomic; missing or malformed files load as an empty store. Unsaved layouts keep waivers in the session until saved, and removing the last waiver removes the sidecar.

## CIF export

SiliconCanvas exports polygons in lambda-derived units. It chooses a `DS digits unit` precision so one lambda is an integer number of database units. Geometry is grouped by CIF layer using the technology's `cif` mapping, and labels use the `text` layer when present.

The importer accepts polygons (`P`), boxes (`B`), text (`T`), layer changes (`L`), and `DS`. Unknown layer tokens that match a known MSK layer code are preserved rather than dropped.

## GDSII export

`siliconcanvas gds FILE -o OUT.gds` or `convert IN.MSK OUT.gds` writes a GDSII stream with:

- One `BGNLIB`/`LIBNAME`/`UNITS` header, with database units of 1000 per micrometre and coordinates scaled by `lambda_um`.
- One structure named after the output file, containing one `BOUNDARY` per layout rectangle and one `TEXT` per label.
- Layer numbers taken from the `gds` column of the matching `cif <semantic> <cif> <gds> <overetch>` line in the active `.rul` file, falling back to the standard 0.12 um mapping in `siliconcanvas/gdsii.py`.

## SPICE export

`siliconcanvas spice FILE [-o OUT]` writes an ngspice-compatible deck:

- `.MODEL N1`-`N4` / `P1`-`P4` `LEVEL=3` models built from the NMOS/PMOS parameter families, with `LD` converted to metres and clamped so `2*LD < L`.
- Independent sources for `$1`, `$0`, `$2`, `$c`/`$C` (as `PULSE`), `$s` (`SIN`), and `$w`/`$W` (`PWL`), rendered with `V<net>` names.
- One MOSFET line per extracted transistor (`M<n> drain gate source bulk model W=...u L=...u`); floating n-well bulks are tied to the highest supply and `VSUB` maps to node `0`.
- `RST` as a resistance and `CAPA` as a capacitance (fF converted to F) to ground.
- `.TEMP`, `.TRAN`, `.PROBE` and `.END`.

## .dat and .csv waveform output

SiliconCanvas writes a simple `.dat` text table:

```text
* SiliconCanvas simulation of Inverter
* time step: 0.00833333 ns
* Time(ns) V(vss) V(vdd) V(A) V(nA)
0 0 1 0 0.693...
```

The `.csv` export writes the plotted nets as a header row followed by one row per time point:

```csv
time_ns,in,out,vdd,vss
0,0,0.789,1,0
```

The formats are for inspection, plotting, and statistical scripts, not clones of the original `.DAT` dump.

## DSCH flat Verilog input

The parser accepts the flat netlists produced by DSCH 2.x:

```verilog
module Inverter( A,nA);
 input A;
 output nA;
  not inv1(nA,A);
endmodule
```

Recognized primitives are `inv`, `not`, `buf`, `and`, `nand`, `or`, `nor`, `xor`, `xnor`, `dreg`, `nmos`, and `pmos`. Pin order follows the manual text in `verilog.html`: output first for logic gates, then inputs. Empty pin fields are reported as errors.
