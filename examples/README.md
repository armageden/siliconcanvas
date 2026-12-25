# SiliconCanvas examples

These files are self-authored examples for learning and tests. They do not come from the legacy reference corpus.

- `Inverter.MSK`: a two-transistor CMOS inverter with VDD/GND rails and input/output labels. It is DRC-clean under the packaged default rules and simulates successfully.
- `NAND2.MSK`: a two-input NAND cell with eight transistors, DRC-clean.
- `DRC-Violations.MSK`: a deliberately broken layout with a too-narrow poly shape so you can try the DRC browser.
- `Inverter.txt`: a DSCH-style flat Verilog netlist for the Compile Verilog flow.

## First inverter walkthrough

1. Open `Inverter.MSK` with **File > Open** or drag it onto the canvas.
2. Press **Ctrl+D** to run the design rule checker. The DRC tab shows "No violations found."
3. Press **Ctrl+E** to extract the netlist. The Netlist tab lists M1 (NMOS) and M2 (PMOS), and the SPICE sub-tab shows the extracted deck.
4. Press **Ctrl+R** to open the simulation options, accept the default 2 ns end time, and run. The waveform window plots `in`, `inv`, `vdd`, and `vss`.
5. Use the pointer over the waveform to read values, toggle signals in the left list, and try **Export CSV** or **Export PNG**.
6. Press **Ctrl+S** to save, or use **Export CIF/GDSII** from the File menu.
7. Open `DRC-Violations.MSK` to try DRC filtering, F8/Shift+F8 navigation, waiving, markers, and report export.

Keyboard shortcuts are listed under **Help > Keyboard Shortcuts** (F1).
