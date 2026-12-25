# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and this project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Analysis reports open in dedicated table and plot windows for DC operating point, AC magnitude/phase, FFT, measurements, and parasitics, with CSV, PNG, SVG, and PDF export.
- Image export for layouts, DRC markers, and process cross-sections in PNG, SVG, and PDF; new `siliconcanvas render` CLI command.
- DRC fix hints and sidecar waiver persistence (`<layout>.drc-waivers.json`), included in text and JSON report exports.
- Dynamic undo/redo labels and a dockable `QUndoView` History panel with selection reconciliation after history jumps.
- Stable action registry with namespaced IDs under `siliconcanvas/gui/actions.py` and a document session layer for derived results.

### Changed

- Canvas and cross-section painting share the renderer in `siliconcanvas/gui/render.py`; analysis text report windows were replaced by table and plot windows.
- `LayoutDocument` is the single source of truth for layout, technology, and path, with `MainWindow` compatibility properties.

## [0.4.0] - 2026-12-25

### Added

- Project foundation: modern packaging metadata, Python 3.11+, CI, lint and type checks, self-authored fixtures, and community files.
- Command-based undo and redo, save/discard/cancel prompts, autosave and recovery, persistent settings and recent files.
- Background jobs with progress and cancellation for simulation, DRC, extraction, and analysis.
- DRC browser with filtering, keyboard navigation, waiver state, and report export.
- Netlist table with selection focus and interactive waveform viewer.
- Editing convenience: resize handles, property editing, clipboard actions, marquee selection, and shortcut overlay.
- First-run welcome flow, bundled examples, documentation site, and release packaging.

### Changed

- The CLI reports structured JSON envelopes and documented exit codes (0 success, 1 findings, 2 usage/IO, 3 internal).
- The GUI package is split into modules while keeping `siliconcanvas.gui` imports compatible.
- Python 3.11 is the minimum supported version. The project uses PEP 639 license metadata and a single-source version.

### Fixed

- Unsaved edits are no longer lost on close, New, Open, or file drop.
- Hidden and locked layer behavior is consistent for drawing, selection, and editing.
- Unknown layer codes can be shown and locked from the Layers panel.
- Ruler release, wheel zoom hints, and programmatic zoom status stay in sync.

## [0.3.0] - 2026-12-24

- Initial public release of the clean-room layout editor, DRC, extraction, simulator, analysis commands, cross-section view, and format converters.
