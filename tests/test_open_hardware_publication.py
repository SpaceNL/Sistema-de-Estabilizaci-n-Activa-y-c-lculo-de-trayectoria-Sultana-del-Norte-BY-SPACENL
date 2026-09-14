# SPDX-FileCopyrightText: 2026 Sultana del Norte contributors (Space NL)
# SPDX-License-Identifier: GPL-3.0-or-later
"""Regression checks for the September 2026 open-hardware publication.

These verify publication integrity, not CAD regeneration or flight readiness.
"""
from __future__ import annotations

import csv
import hashlib
import json
import re
import zipfile
from pathlib import Path
from urllib.parse import unquote, urlsplit

import pytest

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {
    "01-diseno-cad/fuentes/ensamble-validacion.f3d":
        "DE3089901CEF8B2C4487CB4CB4BF6BE6D1B48962C54A7A9861CF90D8A7CB0906",
    "02-electronica/fuentes/altium/Board1/PCB1.pcbdoc":
        "E44C5C9FF9AA62640C40BEDA635C1236024536E6240049AAC49B244FD41F289A",
    "02-electronica/fuentes/altium/Board1/Schematic1/P1.schdoc":
        "9FE9EDD77DB9DB341D842181AA3901C92582D0FDE1006EC43B733F7B8F51349B",
    "02-electronica/fuentes/easyeda/sultana-del-norte-2026-09-13.epro2":
        "92453023A0A9918C7BE0B406F2D2AF8A7E1FBB335C80D85EBA7338AD9963BDBA",
}


@pytest.mark.parametrize("relative,expected", SOURCES.items())
def test_hardware_payload_and_inventory(relative: str, expected: str) -> None:
    source = ROOT / relative
    assert hashlib.sha256(source.read_bytes()).hexdigest().upper() == expected
    inventory = ROOT / relative.split("/")[0] / "INVENTARIO.csv"
    with inventory.open(encoding="utf-8-sig", newline="") as handle:
        matches = [
            row for row in csv.DictReader(handle)
            if row["destination_path"].replace(chr(92), "/") == relative
        ]
    assert len(matches) == 1
    assert matches[0]["sha256"] == expected
    assert int(matches[0]["bytes"]) == source.stat().st_size
    notice = source.with_name(source.name + ".license").read_text(encoding="utf-8")
    assert "SPDX-License-Identifier: CERN-OHL-W-2.0" in notice


def test_easyeda_native_archive_contains_designs() -> None:
    source = ROOT / "02-electronica/fuentes/easyeda/sultana-del-norte-2026-09-13.epro2"
    with zipfile.ZipFile(source) as archive:
        assert archive.testzip() is None
        project = json.loads(archive.read("project2.json"))
        assert project["editorVersion"] == "3.2.148"
        documents = [name for name in archive.namelist() if name.endswith(".epru")]
        assert len(documents) == 1
        payload = archive.read(documents[0]).decode("utf-8")
        heads = []
        for line in payload.splitlines():
            first, separator, second = line.partition("||")
            if separator and json.loads(first).get("type") == "DOCHEAD":
                # EPRU terminates each document record with a single pipe.
                heads.append(json.loads(second.removesuffix("|")))
        types = {head.get("docType", "") for head in heads}
        assert "PCB" in types, types
        assert any("SCH" in name for name in types), types
        assert "PCB1" in payload and "Schematic1" in payload


def test_fusion_directory_is_present_without_claiming_regeneration() -> None:
    with zipfile.ZipFile(ROOT / "01-diseno-cad/fuentes/ensamble-validacion.f3d") as archive:
        assert len(archive.infolist()) == 53
        assert any("Manifest" in name for name in archive.namelist())
        assert all(not info.flag_bits & 1 for info in archive.infolist())


@pytest.mark.parametrize(
    "relative,heading,minimum",
    [
        ("LICENSES/CERN-OHL-W-2.0.txt", "CERN Open Hardware Licence", 14000),
        ("LICENSES/GPL-3.0-or-later.txt", "GNU GENERAL PUBLIC LICENSE", 35000),
        ("LICENSES/CC-BY-SA-4.0.txt", "Attribution-ShareAlike 4.0", 20000),
    ],
)
def test_full_license_texts_are_present(relative: str, heading: str, minimum: int) -> None:
    content = (ROOT / relative).read_text(encoding="utf-8")
    assert heading in content
    assert len(content) >= minimum


def test_software_license_copies_match_and_third_party_is_preserved() -> None:
    expected = (ROOT / "LICENSES/GPL-3.0-or-later.txt").read_text(encoding="utf-8")
    for area in ("03-firmware-esp32", "04-app-sultana"):
        assert (ROOT / area / "LICENSE").read_text(encoding="utf-8") == expected
    notice = (ROOT / "LICENSES/Kutta-MIT.txt").read_text(encoding="utf-8")
    assert "Cesar Gimenes" in notice
    assert "Permission is hereby granted" in notice


@pytest.mark.parametrize(
    "relative",
    [
        "README.md", "README.es.md", "OSHWA.md", "OSHWA.es.md",
        "01-diseno-cad/fuentes/README.md", "01-diseno-cad/fuentes/README.es.md",
        "02-electronica/fuentes/README.md", "02-electronica/fuentes/README.es.md",
    ],
)
def test_source_guide_local_links_resolve(relative: str) -> None:
    document = ROOT / relative
    content = document.read_text(encoding="utf-8")
    references = re.findall(r'\]\(([^)]+)\)|href="([^"]+)"', content)
    for markdown_target, html_target in references:
        target = urlsplit(markdown_target or html_target)
        if target.scheme or target.netloc or not target.path:
            continue
        assert (document.parent / unquote(target.path)).exists(), (relative, target.path)
