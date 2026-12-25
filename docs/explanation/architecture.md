# Architecture notes

## Engine modules

The layout, parser, DRC, extraction, simulation, analysis, CIF, GDSII, cross-section, and Verilog modules live directly under `siliconcanvas/`. They do not import PySide6 and are covered by tests and the local corpus verification script.

- `model.py` owns the layer set, palette order, z-order, and rectangle/label/component dataclasses.
- `msk.py` and `rules.py` parse and write the legacy formats.
- `drc.py` is rectangle-based; `extract.py` uses coordinate-compressed rectilinear cells.
- `simulate.py` is a compact transient MNA solver; `analysis.py` wraps DC, AC, measurements, FFT, parasitics, and ngspice cross-checks.
- `serialization.py` converts result types to and from JSON-compatible payloads for background jobs.
- `jobs.py` implements the worker side of the job protocol.

## Desktop package

`siliconcanvas/gui/` is the PySide6 layer. `gui/__init__.py` re-exports the public names so existing imports keep working.

- `document.py` owns the layout, technology, path, revision, and `QUndoStack`. `commands.py` holds minimal commands for add, delete, move, resize, and layer changes.
- `canvas.py` renders the layout and handles selection, drawing, moving, resize handles, marquee selection, rulers, and clipboard operations.
- `main_window.py` wires menus, actions, shortcut discovery, file lifecycle, recent files, and job submission.
- `inspector.py` holds the DRC table model/proxy/browser, netlist model/view, and properties panel.
- `jobs_ui.py` starts and cancels the child worker process and parses progress and result lines.
- `settings.py`, `recovery.py`, `paths.py`, and `errors.py` handle QSettings persistence, autosave snapshots, app-data paths, logging, and user-facing error dialogs.
- `theme.py` provides light and dark tokens plus system-theme resolution; canvas and plot colors read from the active theme.

## Background job flow

Long operations do not run on the GUI thread. The main window snapshots the current layout with `dumps_msk` and the active technology text into a temporary directory, writes a spec JSON, and starts a QProcess. The worker loads the snapshot, runs the engine function, and emits JSON-line progress, result, or error events. The GUI displays a progress bar and Cancel button. If the document revision changes while a job runs, the result is shown with a stale marker.

## Undo and invalidation

Edits go through `LayoutDocument.apply()` and QUndo commands. Selection stores rectangle references by identity so undo and redo do not depend on list indices. Any document change emits `results_invalidated`, which clears DRC overlays, marks the netlist stale, clears waveform state, and refreshes the cross-section.

## Data and recovery

QSettings stores window geometry, dock state, recent files, last directories, layer visibility and locks, simulation options, theme mode, and the welcome flag. A schema version resets layout-related keys when it changes. Autosave writes an `.MSK` snapshot and metadata under the application data directory while the document is dirty; startup offers to restore it.

## Clean-room boundary

The original legacy executable and assets are not part of this package. `mw2/` is an untracked reference corpus used only for local compatibility tests and is excluded from the MIT license.
