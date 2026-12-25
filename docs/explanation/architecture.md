# Architecture notes

## Engine modules

The layout, parser, DRC, extraction, simulation, analysis, CIF, GDSII, cross-section, and Verilog modules live directly under `siliconcanvas/`. They do not import PySide6 and are covered by tests and the local corpus verification script.

- `model.py` owns the layer set, palette order, z-order, and rectangle/label/component dataclasses.
- `msk.py` and `rules.py` parse and write the legacy formats.
- `drc.py` is rectangle-based; `extract.py` uses coordinate-compressed rectilinear cells.
- `simulate.py` is a compact transient MNA solver; `analysis.py` wraps DC, AC, measurements, FFT, parasitics, and ngspice cross-checks.
- `drc.py` attaches fix hints to violations; `drc_waivers.py` handles sidecar fingerprints and atomic waiver storage.
- `serialization.py` converts result types to and from JSON-compatible payloads for background jobs.
- `jobs.py` implements the worker side of the job protocol.

## Desktop package

`siliconcanvas/gui/` is the PySide6 layer. `gui/__init__.py` re-exports the public names so existing imports keep working.

- `document.py` owns the layout, technology, path, revision, and `QUndoStack`. `commands.py` holds minimal commands for add, delete, move, resize, and layer changes.
- `canvas.py` handles selection, drawing, moving, resize handles, marquee selection, rulers, and clipboard operations; its shared content painting and the cross-section painter live in `render.py`, which also writes PNG, SVG, and PDF files. The CLI `render` command imports this Qt renderer lazily and uses an offscreen application when no display is available.
- `session.py` holds one `DocumentSession`: the `LayoutDocument` plus derived results (`violations`, netlist, simulation, AC data, stale flag), waiver store, and open analysis windows. `main_window.py` keeps compatibility properties for existing callers while `LayoutDocument` remains the single source of truth for layout, technology, and path.
- `main_window.py` wires menus, actions, shortcut discovery, file lifecycle, recent files, and job submission.
- `actions.py` is the action registry: stable namespaced IDs, static labels, categories, and default shortcuts. Menus, shortcut help, and future palette or rebinding features read from it, while undo/redo action text follows the active `QUndoStack`.
- `drc_waivers.py` stores waivers; `inspector.py` holds the DRC table model/proxy/browser with hint and status columns, netlist model/view, and properties panel.
- `analysis_views.py` renders DC, AC, FFT, measurement, and parasitic results as tables and plots with CSV and PNG/SVG/PDF export.
- `jobs_ui.py` starts and cancels the child worker process and parses progress and result lines.
- `settings.py`, `recovery.py`, `paths.py`, and `errors.py` handle QSettings persistence, autosave snapshots, app-data paths, logging, and user-facing error dialogs.
- `theme.py` provides light and dark tokens plus system-theme resolution; canvas and plot colors read from the active theme.

## Background job flow

Long operations do not run on the GUI thread. The main window snapshots the current layout with `dumps_msk` and the active technology text into a temporary directory, writes a spec JSON, and starts a QProcess. The worker loads the snapshot, runs the engine function, and emits JSON-line progress, result, or error events. The GUI displays a progress bar and Cancel button. If the document revision changes while a job runs, the result is shown with a stale marker.

## Undo and invalidation

Edits go through `LayoutDocument.apply()` and QUndo commands. Selection stores rectangle references by identity so undo and redo do not depend on list indices, and `LayoutCanvas.reconcile_selection()` prunes references after undo, redo, or a History dock jump. Any document change emits `results_invalidated`, which clears DRC overlays, marks the netlist stale, clears waveform state, and refreshes the cross-section.

## Results and waivers

Analysis results arrive through the worker as JSON payloads and open in `gui/analysis_views.py` windows with a stale suffix when the document revision changed. DRC results carry fix hints; user waivers emit a panel signal, update the session `WaiverStore`, and are written atomically to `<layout>.drc-waivers.json` when the layout has a path. Reloading or re-running DRC reapplies stored fingerprints to matching violations.

## Data and recovery

QSettings stores window geometry, dock state, recent files, last directories, layer visibility and locks, simulation options, theme mode, and the welcome flag. A schema version resets layout-related keys when it changes. Autosave writes an `.MSK` snapshot and metadata under the application data directory while the document is dirty; startup offers to restore it.

## Clean-room boundary

The original legacy executable and assets are not part of this package. `mw2/` is an untracked reference corpus used only for local compatibility tests and is excluded from the MIT license.
