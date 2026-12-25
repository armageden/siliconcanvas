#!/usr/bin/env python3
"""Reproducible verification run for SiliconCanvas."""

from __future__ import annotations

import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from siliconcanvas.analysis import cross_validate_ngspice  # noqa: E402
from siliconcanvas.cif import export_cif, import_cif  # noqa: E402
from siliconcanvas.cross_section import cross_section  # noqa: E402
from siliconcanvas.drc import check_drc  # noqa: E402
from siliconcanvas.extract import extract_netlist  # noqa: E402
from siliconcanvas.gdsii import export_gds, read_gds_layers  # noqa: E402
from siliconcanvas.msk import dumps_msk, load_msk, parse_msk  # noqa: E402
from siliconcanvas.rules import load_rul  # noqa: E402
from siliconcanvas.simulate import export_spice, simulate  # noqa: E402
from siliconcanvas.verilog import compile_boolean, compile_verilog, parse_verilog  # noqa: E402

CORPUS = ROOT / "mw2"
DOWNLOAD = Path("/home/farhan/Downloads/mw2")


def dir_manifest(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def manifest_file(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text().splitlines():
        digest, name = line.split(None, 1)
        out[name.strip()] = digest
    return out


def check_integrity() -> dict:
    result: dict = {"download": None, "copy": None}
    if DOWNLOAD.is_dir() and (ROOT / "reports/download-manifest.before.sha256").is_file():
        result["download"] = dir_manifest(DOWNLOAD) == manifest_file(ROOT / "reports/download-manifest.before.sha256")
    if CORPUS.is_dir() and (ROOT / "reports/copy-manifest.initial.sha256").is_file():
        result["copy"] = dir_manifest(CORPUS) == manifest_file(ROOT / "reports/copy-manifest.initial.sha256")
    return result


def run_unit_tests() -> dict:
    if importlib.util.find_spec("pytest") is not None:
        command = [sys.executable, "-m", "pytest", "-q"]
    else:
        command = [sys.executable, "-m", "unittest", "discover", "-s", "tests"]
    proc = subprocess.run(
        command,
        cwd=ROOT,
        text=True,
        capture_output=True,
    )
    output = (proc.stdout + proc.stderr).strip().splitlines()
    return {
        "ok": proc.returncode == 0,
        "returncode": proc.returncode,
        "command": command,
        "tail": output[-8:],
    }


def audit_corpus() -> dict:
    if not CORPUS.is_dir():
        return {"available": False}
    t0 = time.time()
    tech = load_rul(CORPUS / "default.rul")
    msk_files = sorted(CORPUS.glob("*.MSK")) + sorted(CORPUS.glob("*.msk"))
    rul_files = sorted(CORPUS.glob("*.rul"))
    failures: list[str] = []
    totals = {
        "files": 0,
        "rects": 0,
        "labels": 0,
        "components": 0,
        "transistors": 0,
        "nets": 0,
        "drc_violations": 0,
        "cif_roundtrip_ok": 0,
        "gds_roundtrip_ok": 0,
        "floating_nwell_layouts": 0,
    }
    zero_transistor: list[str] = []
    for path in msk_files:
        try:
            layout = load_msk(path)
            totals["files"] += 1
            totals["rects"] += len(layout.rects)
            totals["labels"] += len(layout.labels)
            totals["components"] += len(layout.components)
            again = parse_msk(dumps_msk(layout), path)
            if not (
                layout.rects == again.rects
                and layout.labels == again.labels
                and layout.components == again.components
                and layout.bbox == again.bbox
                and layout.extras == again.extras
            ):
                failures.append(f"roundtrip:{path.name}")
            nl = extract_netlist(layout, tech.lambda_um)
            totals["transistors"] += len(nl.transistors)
            totals["nets"] += len(nl.nets)
            if not nl.transistors:
                zero_transistor.append(path.name)
            if nl.floating_nwells:
                totals["floating_nwell_layouts"] += 1
            totals["drc_violations"] += len(check_drc(layout, tech))
            cif_again = import_cif(export_cif(layout, tech), tech)
            before = sorted((r.x, r.y, r.w, r.h, r.layer) for r in layout.rects)
            after = sorted((r.x, r.y, r.w, r.h, r.layer) for r in cif_again.rects)
            if before == after:
                totals["cif_roundtrip_ok"] += 1
            else:
                failures.append(f"cif:{path.name}")
            gds_items = read_gds_layers(export_gds(layout, tech))
            gds_boundaries = sum(1 for item in gds_items if item["type"] == "boundary")
            if gds_boundaries == len(layout.rects):
                totals["gds_roundtrip_ok"] += 1
            else:
                failures.append(f"gds:{path.name}")
        except Exception as exc:
            failures.append(f"exception:{path.name}:{type(exc).__name__}:{exc}")
    rules_ok = 0
    for path in rul_files:
        try:
            t = load_rul(path)
            if t.name and t.lambda_um > 0 and len(t.sections) >= 2 and len(t.cif_layers) >= 10:
                rules_ok += 1
            else:
                failures.append(f"rules:{path.name}")
        except Exception as exc:
            failures.append(f"rules_exception:{path.name}:{type(exc).__name__}:{exc}")
    # DSCH-style Verilog netlists that parse cleanly must compile DRC-clean.
    verilog = {"valid": 0, "compiled": 0, "drc_clean": 0, "rejected": []}
    for path in sorted(CORPUS.glob("*.txt")):
        try:
            module, errs = parse_verilog(path.read_text(encoding="latin-1"))
        except Exception as exc:
            verilog["rejected"].append(f"{path.name}:{type(exc).__name__}")
            continue
        if errs or not module.instances:
            verilog["rejected"].append(path.name)
            continue
        verilog["valid"] += 1
        try:
            vlayout = compile_verilog(module, tech)
            verilog["compiled"] += 1
            if not check_drc(vlayout, tech):
                verilog["drc_clean"] += 1
            else:
                failures.append(f"verilog_drc:{path.name}")
        except Exception as exc:
            failures.append(f"verilog:{path.name}:{type(exc).__name__}:{exc}")
    return {
        "available": True,
        "elapsed_s": round(time.time() - t0, 2),
        "msk_files": len(msk_files),
        "rul_files": len(rul_files),
        "rules_parsed": rules_ok,
        "totals": totals,
        "zero_transistor_layouts": zero_transistor,
        "verilog": verilog,
        "failures": failures,
    }


def check_generated() -> dict:
    tech = load_rul(CORPUS / "default.rul") if CORPUS.is_dir() else load_rul(ROOT / "siliconcanvas/data/default.rul")
    layout = compile_boolean("out=/in", tech)
    inv_drc = len(check_drc(layout, tech))
    inv_nl = extract_netlist(layout, tech.lambda_um)
    timing_out = {}
    if CORPUS.is_dir():
        inv = load_msk(CORPUS / "Inverter.MSK")
        inv_tech = load_rul(CORPUS / "default.rul")
        t0 = time.time()
        res = simulate(inv, inv_tech, max_steps=600)
        timing_out = {
            "layout": "Inverter.MSK",
            "converged": res.converged,
            "steps": len(res.time_ns) - 1,
            "elapsed_s": round(time.time() - t0, 3),
            "nets": res.plot_nets,
            "warnings": len(res.warnings),
        }
    module, errors = parse_verilog("module n(a,b,y); input a,b; output y; nand n1(y,a,b); endmodule")
    nand_layout = compile_verilog(module, tech)
    nand_nl = extract_netlist(nand_layout, tech.lambda_um)
    gds_items = read_gds_layers(export_gds(layout, tech, name="inv"))
    spice_deck = (
        export_spice(load_msk(CORPUS / "Inverter.MSK"), load_rul(CORPUS / "default.rul")) if CORPUS.is_dir() else ""
    )
    ngspice_out = {}
    section_out = {}
    if CORPUS.is_dir():
        inv_layout = load_msk(CORPUS / "Inverter.MSK")
        inv_tech = load_rul(CORPUS / "default.rul")
        ngspice_out = cross_validate_ngspice(inv_layout, inv_tech, max_steps=600)
        section = cross_section(inv_layout, inv_tech, axis="y", position=140)
        section_out = {"segments": len(section.segments), "height_um": round(section.height_um, 3)}
    return {
        "inverter_drc_violations": inv_drc,
        "inverter_transistors": len(inv_nl.transistors),
        "inverter_floating_nwells": len(inv_nl.floating_nwells),
        "inverter_gds_boundaries": sum(1 for item in gds_items if item["type"] == "boundary"),
        "inverter_gds_expected": len(layout.rects),
        "spice_deck_lines": len(spice_deck.splitlines()),
        "cross_section": section_out,
        "ngspice_cross_validation": ngspice_out,
        "nand_parse_errors": errors,
        "nand_drc_violations": len(check_drc(nand_layout, tech)),
        "nand_transistors": len(nand_nl.transistors),
        "simulation": timing_out,
    }


def audit_simulation_convergence() -> dict:
    """Simulate every corpus layout that contains transistors with default steps."""
    if not CORPUS.is_dir():
        return {"available": False}
    tech = load_rul(CORPUS / "default.rul")
    layouts = sorted(CORPUS.glob("*.MSK")) + sorted(CORPUS.glob("*.msk"))
    total = 0
    converged = 0
    failures: list[str] = []
    t0 = time.time()
    for path in layouts:
        layout = load_msk(path)
        nl = extract_netlist(layout, tech.lambda_um)
        if not nl.transistors:
            continue
        total += 1
        try:
            res = simulate(layout, tech, nl)
            if res.converged:
                converged += 1
            else:
                failures.append(path.name)
        except Exception as exc:
            failures.append(f"{path.name}:{type(exc).__name__}:{exc}")
    return {
        "available": True,
        "circuits": total,
        "converged": converged,
        "failures": failures,
        "elapsed_s": round(time.time() - t0, 1),
    }


def main() -> int:
    report: dict = {"integrity": check_integrity()}
    print("integrity:", report["integrity"])
    report["unit_tests"] = run_unit_tests()
    print("unit tests ok:", report["unit_tests"]["ok"])
    report["corpus"] = audit_corpus()
    if report["corpus"].get("available"):
        c = report["corpus"]
        print(
            f"corpus: {c['msk_files']} msk, {c['rul_files']} rul, "
            f"{c['totals']['rects']} rects, {c['totals']['transistors']} transistors, "
            f"{c['totals']['cif_roundtrip_ok']} cif roundtrips, "
            f"{len(c['failures'])} failures, {c['elapsed_s']}s"
        )
    report["generated"] = check_generated()
    print("generated:", json.dumps(report["generated"]))
    report["convergence"] = audit_simulation_convergence()
    if report["convergence"].get("available"):
        cv = report["convergence"]
        print(f"simulation convergence: {cv['converged']}/{cv['circuits']} in {cv['elapsed_s']}s")
        if cv["failures"]:
            print("  failed:", cv["failures"][:10])

    failures = []
    if False in report["integrity"].values():
        failures.append("integrity mismatch")
    if not report["unit_tests"]["ok"]:
        failures.append("unit tests failed")
    failures.extend(report["corpus"].get("failures", []))
    if report["generated"]["inverter_drc_violations"]:
        failures.append("compiled inverter has DRC violations")
    if report["generated"]["nand_drc_violations"]:
        failures.append("compiled nand has DRC violations")
    if report["generated"]["inverter_gds_boundaries"] != report["generated"]["inverter_gds_expected"]:
        failures.append("GDSII export boundary count mismatch")
    ng = report["generated"].get("ngspice_cross_validation", {})
    if ng.get("available") and not ng.get("ok"):
        failures.append("ngspice cross-validation failed")
    if ng.get("available") and ng.get("ok"):
        for net, metrics in ng.get("nets", {}).items():
            if metrics.get("dc_abs_error_v") is not None and metrics["dc_abs_error_v"] > 1e-3:
                failures.append(f"ngspice DC mismatch on {net}")
    cv = report.get("convergence", {})
    if cv.get("available") and cv.get("failures"):
        failures.append(f"simulation convergence failures: {len(cv['failures'])}")
    report["failures"] = failures
    report["ok"] = not failures
    out = ROOT / "reports/verification.json"
    out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("wrote", out)
    print("RESULT:", "PASS" if report["ok"] else f"FAIL ({'; '.join(failures[:5])})")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
