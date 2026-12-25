# SiliconCanvas documentation

SiliconCanvas is a clean-room CMOS layout editor and circuit simulator for legacy `.MSK` layouts and `.rul` technology files.

![SiliconCanvas editor](assets/editor.png)

## Start here

- [First inverter tutorial](tutorials/first-inverter.md): open a sample layout, run DRC, extract, simulate, and export a waveform.
- [Working with legacy files](how-to/legacy-files.md): `.MSK` and `.rul` precedence, CIF/GDSII conversion, and corpus boundaries.
- [CLI reference](reference/cli.md): commands, JSON envelopes, exit codes, and batch mode.
- [Architecture notes](explanation/architecture.md): document undo, background jobs, settings, and recovery.

## Reference

- [File formats](FORMATS.md): `.MSK`, `.rul`, CIF, `.dat`, and DSCH Verilog notes.
- [Reverse-engineering ledger](REVERSE_ENGINEERING.md): observed legacy behavior and inferences.
- [Design research](DESIGN_RESEARCH.md): Microwind 3.9, KLayout, and redesign mapping.

## Screenshots

![DRC browser](assets/drc.png)

![Waveform viewer](assets/waveform.png)

## Project links

- [Repository README](https://github.com/armageden/siliconcanvas/blob/main/README.md)
- [Source code](https://github.com/armageden/siliconcanvas)
- [Issue tracker](https://github.com/armageden/siliconcanvas/issues)
- [Contributing guide](https://github.com/armageden/siliconcanvas/blob/main/CONTRIBUTING.md)
