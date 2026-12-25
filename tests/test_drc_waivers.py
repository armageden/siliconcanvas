"""DRC hint text and sidecar waiver store behavior."""

from __future__ import annotations

import json
from pathlib import Path

from siliconcanvas.drc import Violation, check_drc
from siliconcanvas.drc_waivers import WaiverStore, sidecar_path, violation_fingerprint
from siliconcanvas.model import Layout, Rect
from siliconcanvas.rules import default_rules_path, load_rul, rules_for_layout
from siliconcanvas.serialization import violations_from_wire


def _by_rule(layout: Layout, rule: str, tech=None) -> list[Violation]:
    if tech is None:
        tech = load_rul(default_rules_path())
    return [v for v in check_drc(layout, tech) if v.rule == rule]


def test_hints_cover_width_spacing_enclosure_and_gate_rules():
    tech = load_rul(default_rules_path())

    width = _by_rule(Layout(rects=[Rect(0, 0, 1, 10, "ME")]), "r501", tech)
    assert width and width[0].hint == "Increase ME width by 2 lambda (minimum 3 lambda)"

    spacing = _by_rule(
        Layout(rects=[Rect(0, 0, 1, 10, "ME"), Rect(3, 0, 10, 10, "ME")]),
        "r502",
        tech,
    )
    assert spacing and "Increase metal 1 spacing by 4 lambda (minimum 6 lambda)" in spacing[0].hint

    contact = _by_rule(
        Layout(rects=[Rect(0, 0, 2, 2, "CO"), Rect(2, 0, 3, 3, "ME"), Rect(2, 2, 3, 3, "DN")]),
        "r403",
        tech,
    )
    assert contact and "Enlarge ME enclosure of contact to at least 2 lambda" in contact[0].hint

    high_voltage = _by_rule(
        Layout(rects=[Rect(0, 0, 10, 10, "DN"), Rect(4, 0, 2, 12, "PO", option=2), Rect(0, 0, 10, 10, "OP", option=2)]),
        "r303",
        tech,
    )
    assert high_voltage and "Increase high-voltage gate length by 2 lambda (minimum 4 lambda)" in high_voltage[0].hint

    extra_poly = _by_rule(
        Layout(rects=[Rect(0, 0, 20, 10, "DN"), Rect(5, -1, 2, 12, "PO")]),
        "r307",
        tech,
    )
    assert extra_poly and "Extend gate poly by 1 lambda beyond diffusion" in extra_poly[0].hint

    pad = _by_rule(
        Layout(rects=[Rect(0, 0, 800, 800, "PA"), Rect(10, 10, 10, 10, "ME")]),
        "rp04",
        tech,
    )
    assert pad and "Move metal at least 40 lambda inside pad border" in pad[0].hint


def test_fixture_violations_all_have_hints():
    path = Path(__file__).resolve().parent / "fixtures" / "violations.MSK"
    from siliconcanvas.msk import load_msk

    violations = check_drc(load_msk(path), rules_for_layout(path))
    assert violations
    assert all(v.hint for v in violations)


def test_violation_hint_serialization_roundtrip_and_legacy_payload():
    original = Violation(
        "r301", "Polysilicon width 1 < 2 lambda", "PO", 0, 0, 1, 10, 1.0, 2.0, "Increase PO width by 1 lambda"
    )
    assert violations_from_wire([original.to_dict()]) == [original]

    legacy = original.to_dict()
    del legacy["hint"]
    restored = violations_from_wire([legacy])[0]
    assert restored.hint == ""


def test_waiver_fingerprint_status_and_stale_retention(tmp_path):
    first = Violation("r301", "Polysilicon width 1 < 2 lambda", "PO", 0, 0, 1, 10, 1.0, 2.0, "Increase PO width")
    second = Violation("r301", "Polysilicon width 1 < 2 lambda", "PO", 10, 0, 1, 10, 1.0, 2.0, "Increase PO width")
    assert violation_fingerprint(first) == violation_fingerprint(first)
    assert violation_fingerprint(first) != violation_fingerprint(second)

    store = WaiverStore()
    waiver = store.set_waiver(first, "approved by reviewer")
    assert waiver.reason == "approved by reviewer"
    assert store.statuses([first, second]) == ["waived", "open"]
    assert store.reasons([first, second]) == ["approved by reviewer", ""]
    assert [item.fingerprint for item in store.stale([second])] == [waiver.fingerprint]
    assert [item.fingerprint for item in store.stale([])] == [waiver.fingerprint]

    target = sidecar_path(tmp_path / "layout.MSK")
    assert target == tmp_path / "layout.MSK.drc-waivers.json"
    store.save_atomic(target)
    loaded = WaiverStore.load(target)
    assert loaded.statuses([first, second]) == ["waived", "open"]
    assert loaded.reasons([first]) == ["approved by reviewer"]
    assert loaded.remove_waiver(first)
    assert not loaded.remove_waiver(first)
    assert loaded.statuses([first]) == ["open"]


def test_waiver_load_is_tolerant_of_missing_corrupt_and_bad_schema(tmp_path):
    missing = WaiverStore.load(tmp_path / "missing.json")
    assert len(missing) == 0

    corrupt = tmp_path / "corrupt.json"
    corrupt.write_text("{not json", encoding="utf-8")
    assert len(WaiverStore.load(corrupt)) == 0

    bad_schema = tmp_path / "schema.json"
    bad_schema.write_text(json.dumps({"schema": 99, "waivers": []}), encoding="utf-8")
    assert len(WaiverStore.load(bad_schema)) == 0

    malformed = tmp_path / "malformed.json"
    malformed.write_text(
        json.dumps({"schema": 1, "waivers": [{"rule": "r301"}, {"fingerprint": "abc", "bbox": [0, 0, 1, 1]}]}),
        encoding="utf-8",
    )
    loaded = WaiverStore.load(malformed)
    assert [item.fingerprint for item in loaded.waivers] == ["abc"]
