from __future__ import annotations

import sys

import pytest

from app.ui.map_widget import MapWidget


def map_without_webengine(monkeypatch, qtbot) -> MapWidget:
    monkeypatch.setitem(sys.modules, "PySide6.QtWebEngineWidgets", None)
    widget = MapWidget()
    qtbot.addWidget(widget)
    return widget


def test_map_has_independent_variant_sources_markers_and_visibility() -> None:
    html = MapWidget._html()
    for token in (
        "flight-with_canards",
        "flight-without_canards",
        "dispersion-with_canards",
        "dispersion-without_canards",
        "window.setVariantFlight",
        "window.setVariantVisible",
    ):
        assert token in html
    assert "#e87924" in html
    assert "#2684ff" in html


def test_python_map_state_keeps_both_flights_when_one_is_hidden(
    monkeypatch, qtbot
) -> None:
    widget = map_without_webengine(monkeypatch, qtbot)
    widget.set_variant_flight(
        "with_canards",
        [[-100.0, 25.0], [-100.1, 25.1]],
        None,
        "Con canards",
    )
    widget.set_variant_flight(
        "without_canards",
        [[-100.0, 25.0], [-99.9, 25.2]],
        None,
        "Sin canards",
    )
    widget.set_variant_visible("without_canards", False)

    assert set(widget._flights) == {"with_canards", "without_canards"}
    assert widget._visible["without_canards"] is False
    assert len(widget._flights["without_canards"][0]) == 2


def test_map_wrappers_and_key_validation(monkeypatch, qtbot) -> None:
    widget = map_without_webengine(monkeypatch, qtbot)
    widget.set_flight_path([[-100.0, 25.0], [-100.1, 25.1]], None)

    assert "with_canards" in widget._flights
    with pytest.raises(ValueError, match="Variante desconocida"):
        widget.set_variant_visible("third_rocket", True)


def test_variant_dispersion_can_clear_one_without_erasing_other(
    monkeypatch, qtbot
) -> None:
    widget = map_without_webengine(monkeypatch, qtbot)
    for key in ("with_canards", "without_canards"):
        widget.set_variant_dispersion(
            key,
            25.681,
            -100.311,
            (20.0, 30.0),
            (50.0, 25.0, 10.0),
            key,
        )
    widget.clear_variant_dispersion("without_canards")

    assert set(widget._dispersions) == {"with_canards"}
