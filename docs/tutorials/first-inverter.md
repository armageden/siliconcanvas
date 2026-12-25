# Build and simulate the first inverter

This walkthrough takes about five minutes and uses the bundled [Inverter.MSK](https://github.com/armageden/siliconcanvas/blob/main/examples/Inverter.MSK) sample.

## Open the layout

Start the editor from the repository root:

```bash
./bin/siliconcanvas gui examples/Inverter.MSK
```

Or launch the editor and use **File > Open** or drag `examples/Inverter.MSK` onto the canvas. The three-pane workspace shows the navigator on the left, the layout canvas in the center, and Layers plus Inspector on the right.

## Run DRC

Press **Ctrl+D** or choose **Tools > Design Rule Checker**. The DRC tab lists violations with rule, layer, location, message, and status. The sample is clean, so the summary reads "No violations found."

To try the browser, open `examples/DRC-Violations.MSK`, run DRC, filter by rule or layer, navigate with **F8** and **Shift+F8**, waive a marker, toggle markers, and export the filtered report.

## Extract the netlist

Press **Ctrl+E**. The Netlist tab lists M1 (NMOS) and M2 (PMOS) with their nets and sizes. Select a device to focus it on the canvas, or choose a net in the Net row to show its labels and connected device boxes.

## Simulate

Press **Ctrl+R**. The simulation options dialog defaults the end time to the layout `SIMU` value, time step to automatic, and max steps to 1500. Accept the defaults or set a smaller step count.

The simulation runs in the background with a progress bar and Cancel button. When it completes, a waveform window opens with:

- A signal list with show/hide checkboxes for every plotted net.
- Zoom and pan on the plot.
- Cursor readout showing time and voltage values.
- Export buttons for CSV, `.dat`, PNG, and SVG.

SiliconCanvas uses pyqtgraph for the interactive plot.

## Save and export

- **Ctrl+S** saves an `.MSK` layout atomically. Closing with unsaved edits asks Save, Discard, or Cancel.
- **File > Export CIF** writes CIF; **File > Export GDSII** writes a GDSII stream.
- **Tools > Export SPICE Deck** writes a Level 1-3 SPICE deck.
- **File > Compile Verilog** compiles a DSCH-style flat Verilog netlist.

## Shortcuts and themes

Press **F1** for the keyboard shortcut table. Use **View > Theme** to follow the system theme or force Light or Dark. Window layout, recent files, layer visibility and locks, and simulation options persist between launches.
