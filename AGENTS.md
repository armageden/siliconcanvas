# AGENTS.md

Nearest source of truth for agents working in this repository.

## Project snapshot

- **Stack / tooling:** Python 3.11+ package `siliconcanvas`, PySide6 desktop UI, numpy/scipy simulation and extraction, setuptools metadata in `pyproject.toml`.
- **Entry points:** `bin/siliconcanvas` wrapper, `bin/siliconcanvas.cmd` on Windows, `python3 -m siliconcanvas`, and the `siliconcanvas` console script from `pyproject.toml`.
- **Run:** `./bin/siliconcanvas gui mw2/Inverter.MSK` (reference corpus present), or `./bin/siliconcanvas info tests/fixtures/inverter.MSK`.
- **Verify:** `pytest`, `ruff check .`, `ruff format --check .`, `mypy`, `python3 scripts/docs-check.py`; `python3 scripts/verify.py` when `mw2/` is present.

## Knowledge base index

| Doc | Covers | Read when (skip otherwise) |
|---|---|---|
| `README.md` | User-facing features, commands, architecture, limitations | First contact or changing user workflows |
| `docs/FORMATS.md` | `.MSK`, `.rul`, CIF, `.dat`, and Verilog format notes | Changing parsers, writers, layer mapping, or rule interpretation |
| `docs/REVERSE_ENGINEERING.md` | Evidence ledger, original runtime observations, inferred vs observed behavior | Questioning behavior of the legacy reference application or decoding new features |
| `docs/DESIGN_RESEARCH.md` | Current Microwind 3.9 feature research, KLayout workspace patterns, and redesign mapping | Changing the editor workspace, layer palette, navigator, or DRC/waveform UX |
| `docs/index.md` and `docs/reference/cli.md` | Docs site entry, tutorial/how-to/reference/explanation split, current CLI contract | Changing user workflows, CLI flags, or documentation structure |

## Code invariants worth knowing

- `mw2/` is a local reference corpus copied from the original freeware download. It is untracked and excluded from the project license. Never modify it or redistribute the original binary or assets. Tests skip corpus checks when it is absent.
- The layer code set, palette order, colors, and z-order live in `siliconcanvas/model.py` and are shared by the editor, DRC, extraction, and CIF mapping. Canvas visibility, active layer, and per-layer locks are UI state only; locking never writes format data.
- `.MSK` coordinates are integer lambda units. Parser and writer preserve header, label, stimulus, passive, and unknown-line fields for semantic round-trips.
- Extraction uses coordinate-compressed rectilinear cells. Labels with the same text map to one electrical net, except `$-` annotations. Transistors are detected from poly/diffusion crossings, including long-channel devices wider than the diffusion strip.
- The DRC engine is rectangle-based and covers the rule codes listed in `docs/FORMATS.md`; it is not a full implementation of every legacy rule code. Repeated keys in `.rul` files keep the later value.
- Simulation is a compact transient MNA solver with a Shichman-Hodges MOS model, not a calibrated BSIM replacement. Virtual `SELF` inductors are retained but not simulated.
- The Verilog compiler emits padded primitive blocks and resolves connectivity through shared net-name labels. It does not perform channel routing.
- `siliconcanvas/data/default.rul` is the project's self-authored default technology. When a layout lives beside `default.rul`, that sibling file takes precedence.
- Simulator correctness baseline: `_mos_current` must match ngspice Level 1 reference points (see `tests/test_expanded.py`). PMOS body bias uses `sqrt(phi + vbs)`, NMOS uses `sqrt(phi - vbs)`; derivatives are finite-difference-checked in tests. `node_cap_f=20` fF and the DC operating-point initial guess are what keep the corpus converging; do not lower them without re-running the convergence sweep.
- The DRC rule coverage table lives in `docs/FORMATS.md`. Rule codes without a geometric definition in the corpus are parsed but not checked, and that is listed in README limitations.
- `OP` option values select MOS model families during simulation only (`MOS_OPTION_FAMILY` in `simulate.py`); extraction ignores `OP`.
- `LI` straps join overlapping poly/diffusion; `P2` joins through contacts. Both are part of the extraction invariants.
- Analysis (DC, AC, measurements, FFT, parasitics, ngspice cross-check) lives in `siliconcanvas/analysis.py`; cross-section lives in `siliconcanvas/cross_section.py`; GDSII export lives in `siliconcanvas/gdsii.py`.
- Documentation uses the Micro tier: `README.md`, `docs/` guide and reference pages, and this router. CI lives in `.github/workflows/ci.yml` and runs ruff, mypy, pytest, and `scripts/docs-check.py`; docs deploy from `.github/workflows/docs.yml` and releases from `.github/workflows/release.yml`.
- GUI edits go through `LayoutDocument` and `QUndoCommand` classes in `siliconcanvas/gui/commands.py`. Selection stores rectangle references by identity, not list indices. Any layout change invalidates DRC, netlist, and waveform state.
- `LayoutDocument` is the single source of truth for layout, technology, and path; `DocumentSession` in `gui/session.py` owns derived results, waiver state, and analysis windows. Keep `MainWindow` compatibility properties working, and reconcile identity-based selection after undo/redo or History jumps.
- Action IDs and default labels live in `gui/actions.py`; keep IDs stable and static labels available for shortcut help. Undo/redo action text is dynamic and follows `QUndoStack`.
- DRC waivers are sidecar files (`<layout>.drc-waivers.json`) handled by `drc_waivers.py`; never write them into `.MSK` or fixtures/corpus. Hints are derived from rule metadata. Shared painting and PNG/SVG/PDF export live in `gui/render.py`; analysis reports use `gui/analysis_views.py`.
- Long GUI work runs in a child worker process (`siliconcanvas _worker`, protocol in `siliconcanvas/jobs.py`, runner in `siliconcanvas/gui/jobs_ui.py`) with JSON-line progress, result, and error events. Do not block the GUI thread with solver calls.
- Self-authored examples live in `examples/`; tests use `tests/fixtures/`. Never source fixtures or examples from `mw2/`. QSettings, recovery data, and logs use the app-data path with env overrides for tests.

## Working rules

1. **Read before writing.** Verify paths, symbols, CLI flags, and commands against the files or commands run in the current session. Omit or mark anything unverified.
2. **Do not edit reference data.** Treat `/home/farhan/Downloads/mw2` and `mw2/` as read-only. Tests and verification scripts hash-check them when manifests are present.
3. **Keep docs single-homed.** Update `README.md`, `docs/FORMATS.md`, or `docs/REVERSE_ENGINEERING.md` in place instead of creating parallel copies.
4. **Document only what code cannot say.** Record invariants, compatibility boundaries, and limitations; leave directory tours and dependency dumps out.
5. **Mandatory docs sync.** After any code, config, or script change, run `python3 scripts/docs-check.py`, run the relevant tests, update affected docs, and end the final reply with:
   `Docs checked/updated: <comma-separated files> | none required (<reason>)`
