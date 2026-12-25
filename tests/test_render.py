"""Shared renderer transform and image export tests."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtGui import QImage

from siliconcanvas.drc import check_drc
from siliconcanvas.gui.render import (
    RenderOptions,
    ViewTransform,
    save_cross_section_image,
    save_layout_image,
)
from siliconcanvas.msk import load_msk
from siliconcanvas.rules import rules_for_layout

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def test_view_transform_maps_bounds_into_target():
    transform = ViewTransform.from_bounds((0, 0, 100, 50), 400, 200, padding=0.0)
    assert transform.scale == 4.0
    assert transform.to_screen(0, 0) == (0.0, 0.0)
    assert transform.to_screen(100, 50) == (400.0, 200.0)
    assert transform.to_world(200, 100) == (50.0, 25.0)


def test_save_layout_image_png_svg_pdf_and_overlays(tmp_path):
    path = FIXTURES / "violations.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    violations = check_drc(layout, tech)
    overlays = [(v.x, v.y, v.w, v.h, v.rule) for v in violations]

    png = tmp_path / "layout.png"
    width, height = save_layout_image(
        png,
        layout,
        tech,
        RenderOptions(width=320, overlays=overlays),
    )
    assert width == 320 and height > 0
    image = QImage(str(png))
    assert not image.isNull()
    assert image.width() == 320
    assert image.height() == height
    colors = {image.pixelColor(x, y).rgba() for x in range(0, image.width(), 8) for y in range(0, image.height(), 8)}
    assert len(colors) > 2

    transparent = tmp_path / "transparent.png"
    save_layout_image(transparent, layout, tech, RenderOptions(width=320, transparent=True))
    transparent_image = QImage(str(transparent))
    assert transparent_image.pixelColor(0, 0).alpha() == 0

    svg = tmp_path / "layout.svg"
    save_layout_image(svg, layout, tech, RenderOptions(width=640, overlays=overlays))
    svg_text = svg.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "#45a049" in svg_text
    assert "#dc2626" in svg_text

    pdf = tmp_path / "layout.pdf"
    save_layout_image(pdf, layout, tech, RenderOptions(width=640, theme="dark", overlays=overlays))
    assert pdf.stat().st_size > 0
    assert pdf.read_bytes().startswith(b"%PDF-")


def test_save_layout_image_bounds_and_labels(tmp_path):
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    svg = tmp_path / "cropped.svg"
    width, height = save_layout_image(
        svg,
        layout,
        tech,
        RenderOptions(bounds=(0, 0, 20, 10), width=200, padding=0.0, show_labels=False),
    )
    assert width == 200 and height == 100
    assert "<svg" in svg.read_text(encoding="utf-8")


def test_save_cross_section_image_formats(tmp_path):
    path = FIXTURES / "inverter.MSK"
    layout = load_msk(path)
    tech = rules_for_layout(path)
    for extension in ("png", "svg", "pdf"):
        target = tmp_path / f"section.{extension}"
        width, height = save_cross_section_image(target, layout, tech, width=600, height=400)
        assert (width, height) == (600, 400)
        assert target.stat().st_size > 0
        if extension == "png":
            image = QImage(str(target))
            assert not image.isNull()
            colors = {
                image.pixelColor(x, y).rgba() for x in range(0, image.width(), 12) for y in range(0, image.height(), 12)
            }
            assert len(colors) > 2
        elif extension == "svg":
            text = target.read_text(encoding="utf-8")
            assert "<svg" in text
            assert "Cross-section" in text
        else:
            assert target.read_bytes().startswith(b"%PDF-")
