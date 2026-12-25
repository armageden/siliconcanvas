# Work with legacy files

## Layout formats

The reader and writer handle `.MSK` layouts, `.CIF` layouts, and `.rul` technology files. See [FORMATS.md](../FORMATS.md) for the command-level format notes and [REVERSE_ENGINEERING.md](../REVERSE_ENGINEERING.md) for the evidence ledger.

`.MSK` coordinates are integer lambda units. The parser and writer preserve headers, labels, stimulus directives, passive markers, and unknown lines for semantic round trips.

## Rule file precedence

When a layout is opened without an explicit rule file, SiliconCanvas looks for `default.rul` beside the layout, then falls back to the packaged `siliconcanvas/data/default.rul`.

From the CLI you can pass `--rules path/to/file.rul` explicitly. The GUI can load rules from **File > Load Rule File**.

Repeated keys in `.rul` files keep the later value. Rule codes without a geometric definition in the legacy corpus are parsed but not checked.

## Reference corpus boundary

`mw2/` is an optional local compatibility corpus copied from the legacy freeware release. It is untracked and excluded from the MIT license. Do not add it, the legacy binary, or original assets to the repository.

Tests use the self-authored fixtures in `tests/fixtures/` so CI runs without the corpus. When `mw2/` is present locally, run:

```bash
python3 scripts/verify.py
```

## Conversion

```bash
./bin/siliconcanvas convert examples/Inverter.MSK /tmp/Inverter.cif
./bin/siliconcanvas convert /tmp/Inverter.cif /tmp/Inverter-roundtrip.MSK
./bin/siliconcanvas gds examples/Inverter.MSK -o /tmp/Inverter.gds
./bin/siliconcanvas spice examples/Inverter.MSK -o /tmp/Inverter.cir
```
