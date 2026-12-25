# CLI reference

Run `siliconcanvas` with no arguments to open the desktop editor, or run it with a file path to open that layout in the editor.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success, or a check completed with no findings |
| 1 | A check completed with findings (DRC violations, non-converged simulation, analysis not converged) |
| 2 | Usage, input, parse, or IO error |
| 3 | Unexpected internal error |

## JSON output

Commands that produce data accept `--json` and print one envelope on stdout:

```json
{
  "tool": "siliconcanvas",
  "version": "0.4.0",
  "command": "drc",
  "ok": true,
  "data": {}
}
```

For `drc`, `data` contains `clean`, `count`, and `violations`; each violation includes its `hint`. For a single input, `info`, `drc`, and `extract` return an object; with multiple inputs they return a list. `fft --json` includes complete spectra (`frequencies_hz`, `magnitudes`, `dominant`).

## Shared flags

- `--rules RUL`: technology rule file. Defaults to a sibling `default.rul` or the packaged default.
- `-o/--out PATH`: output path for `simulate`, `gds`, `spice`, `render`, `ac`, and `compile-verilog`.
- `--json`: machine-readable envelope.
- `--quiet` / `--verbose`: logging level.
- `--dt-ps`, `--max-steps`, `--tstop-ns`: simulation options for `simulate`, `measure`, and `fft`.

## Commands

```text
siliconcanvas [gui] [file]              open the desktop editor
siliconcanvas info FILE... [--rules] [--json]
siliconcanvas drc FILE... [--rules] [--json] [--limit N]
siliconcanvas extract FILE... [--rules] [--json]
siliconcanvas simulate FILE [--rules] [-o PATH] [--dt-ps N] [--max-steps N] [--tstop-ns T] [--json]
siliconcanvas convert INPUT OUTPUT [--rules] [--json]
siliconcanvas gds FILE [--rules] [-o PATH] [--json]
siliconcanvas spice FILE [--rules] [-o PATH] [--json]
siliconcanvas render FILE -o OUT [--rules] [--drc] [--theme light|dark] [--transparent] [--width PX] [--no-labels] [--json]
siliconcanvas op FILE [--rules] [--time-ns T] [--json]
siliconcanvas ac FILE [--rules] [--input NET] [--time-ns T] [--f-start HZ] [--f-stop HZ] [--points N] [-o CSV] [--json]
siliconcanvas measure FILE [--rules] [--signal NET] [--threshold R] [--dt-ps N] [--max-steps N] [--tstop-ns T] [--json]
siliconcanvas fft FILE [--rules] [--signal NET] [--top N] [--dt-ps N] [--max-steps N] [--tstop-ns T] [--json]
siliconcanvas parasitics FILE [--rules] [--json]
siliconcanvas compile-verilog INPUT -o OUT [--rules] [--json]
siliconcanvas version [--json]
```

## Image rendering

`render` writes a layout image and chooses the format from the output suffix: `.png`, `.svg`, or `.pdf`. The default width is 1600 pixels; height follows the layout aspect ratio. `--drc` draws current DRC violation markers on top of the geometry. `--theme light|dark`, `--transparent` (PNG/SVG), and `--no-labels` control appearance.

The JSON payload contains `input`, `output`, `format`, `width`, `height`, and `overlays` (marker count). Unsupported suffixes and write failures return exit code 2.

## Batch mode

`info`, `drc`, and `extract` accept multiple input files:

```bash
siliconcanvas drc --json examples/Inverter.MSK examples/NAND2.MSK
```

## Background worker

The GUI launches `siliconcanvas _worker SPEC.json` in a child process for DRC, extraction, simulation, and analysis. The worker is an internal interface that emits JSON lines (`progress`, `result`, `error`) and is hidden from top-level help.
