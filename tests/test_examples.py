"""Self-authored examples and first-run onboarding tests."""

from __future__ import annotations

from pathlib import Path

from siliconcanvas.drc import check_drc
from siliconcanvas.extract import extract_netlist
from siliconcanvas.gui import MainWindow
from siliconcanvas.gui.dialogs import WelcomeDialog
from siliconcanvas.gui.paths import examples_dir
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import rules_for_layout
from siliconcanvas.simulate import simulate
from siliconcanvas.verilog import compile_verilog, parse_verilog

ROOT = Path(__file__).resolve().parents[1]
EXAMPLES = ROOT / "examples"


def test_examples_dir_and_files():
    found = examples_dir()
    assert found == EXAMPLES
    for name in ("Inverter.MSK", "NAND2.MSK", "DRC-Violations.MSK", "Inverter.txt", "README.md"):
        assert (EXAMPLES / name).is_file()


def test_inverter_example_is_drc_clean_and_simulates():
    path = EXAMPLES / "Inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    assert check_drc(layout, tech) == []
    netlist = extract_netlist(layout, tech.lambda_um)
    assert len(netlist.transistors) == 2
    result = simulate(layout, tech, netlist, max_steps=300)
    assert result.converged


def test_nand2_example_and_violations_example():
    nand = EXAMPLES / "NAND2.MSK"
    nand_layout = load_msk(nand)
    nand_tech = rules_for_layout(nand)
    assert check_drc(nand_layout, nand_tech) == []
    assert len(extract_netlist(nand_layout, nand_tech.lambda_um).transistors) == 8

    bad = EXAMPLES / "DRC-Violations.MSK"
    bad_layout = load_msk(bad)
    bad_tech = rules_for_layout(bad)
    assert len(check_drc(bad_layout, bad_tech)) == 3


def test_inverter_verilog_example_compiles():
    module, errors = parse_verilog((EXAMPLES / "Inverter.txt").read_text(encoding="utf-8"))
    assert errors == []
    layout = compile_verilog(module, rules_for_layout())
    assert len(layout.rects) == 20
    assert check_drc(layout, rules_for_layout()) == []


def test_welcome_dialog_emits_actions(qtbot, tmp_path):
    sample = tmp_path / "sample.MSK"
    sample.write_text("", encoding="utf-8")
    dialog = WelcomeDialog([("Sample", str(sample))])
    qtbot.addWidget(dialog)
    actions = []
    dialog.actionRequested.connect(actions.append)
    dialog.new_button.click()
    assert actions[-1] == "new"
    dialog = WelcomeDialog([("Sample", str(sample))])
    qtbot.addWidget(dialog)
    dialog.actionRequested.connect(actions.append)
    dialog.sample_combo.setCurrentIndex(0)
    dialog.sample_button.click()
    assert actions[-1] == f"sample:{sample}"


def test_main_window_welcome_opens_sample(qtbot):
    win = MainWindow()
    qtbot.addWidget(win)
    win.show_welcome()
    assert hasattr(win, "_welcome_dialog")
    assert win.settings.welcome_seen()
    samples = win._welcome_samples()
    assert any("Inverter.MSK" in path for _label, path in samples)
    win._handle_welcome_action(f"sample:{EXAMPLES / 'Inverter.MSK'}")
    assert len(win.layout.rects) == 20
    win.close()
