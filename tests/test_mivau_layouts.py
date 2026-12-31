"""Offline layout contracts for the two MIVAU fetchers."""

from __future__ import annotations

import hashlib
import io
import json
import sys
from datetime import date
from pathlib import Path

import pyarrow.parquet as pq
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import fetch_mivau_terminadas as ft  # noqa: E402
import fetch_valor_tasado as fv  # noqa: E402
from spanish_housing import manifest  # noqa: E402

OLD_VALOR_HEADER = "Año;Trimestre;Valor;Régimen;CPRO;Provincia;Comunidad_Autónoma;CODAUTO"
NEW_VALOR_HEADER = (
    "NIVEL_TERRITORIAL;COD_CCAA;NOM_CCAA;COD_PROV;NOM_PROV;ANIO;TRIMESTRE;VALOR_TASADO_EUR_M2"
)


def valor_csv(*rows: str, header: str = OLD_VALOR_HEADER) -> bytes:
    return ("\ufeff" + "\r\n".join([header, *rows]) + "\r\n").encode()


@pytest.fixture
def temp_manifest(tmp_path, monkeypatch):
    monkeypatch.setattr(manifest, "__file__", str(tmp_path / "src/spanish_housing/manifest.py"))
    path = tmp_path / "data/input_manifest.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(manifest, "MANIFEST", path)
    return tmp_path, path


def pin_manifest(path: Path, snapshot: str, files: dict[str, bytes]) -> None:
    path.write_text(
        json.dumps(
            {
                "snapshot_date": snapshot,
                "sha256": {
                    rel: hashlib.sha256(payload).hexdigest() for rel, payload in files.items()
                },
                "sources": {rel: {"note": "pinned"} for rel in files},
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )


def configure_valor(tmp_path, monkeypatch, payload: bytes):
    raw = tmp_path / "data/raw"
    csv_path = raw / "valor_tasado.csv"
    parquet_path = raw / "parquet/valor_tasado.parquet"
    monkeypatch.setattr(fv, "RAW_CSV", csv_path)
    monkeypatch.setattr(fv, "RAW_PARQUET", parquet_path)
    monkeypatch.setattr(fv.urllib.request, "urlopen", lambda *args, **kwargs: io.BytesIO(payload))
    return csv_path, parquet_path


def test_valor_unsupported_layout_keeps_intact_frozen_release(
    tmp_path, monkeypatch, temp_manifest, capsys
):
    root, manifest_path = temp_manifest
    new_payload = valor_csv(
        "CCAA;09;Cataluña;08;Barcelona;Barcelona;2020;1;0", header=NEW_VALOR_HEADER
    )
    csv_path, parquet_path = configure_valor(tmp_path, monkeypatch, new_payload)
    csv_path.parent.mkdir(parents=True)
    parquet_path.parent.mkdir(parents=True)
    frozen_csv = b"frozen csv bytes"
    frozen_parquet = b"frozen parquet bytes"
    csv_path.write_bytes(frozen_csv)
    parquet_path.write_bytes(frozen_parquet)
    pin_manifest(
        manifest_path,
        "2020-01-01",
        {
            "data/raw/valor_tasado.csv": frozen_csv,
            "data/raw/parquet/valor_tasado.parquet": frozen_parquet,
        },
    )
    before = manifest_path.read_text(encoding="utf-8")

    fv.main()

    assert csv_path.read_bytes() == frozen_csv
    assert parquet_path.read_bytes() == frozen_parquet
    assert manifest_path.read_text(encoding="utf-8") == before
    out = capsys.readouterr().out.lower()
    assert "frozen" in out and "unsupported" in out
    files = {
        p.relative_to(root / "data/raw") for p in (root / "data/raw").rglob("*") if p.is_file()
    }
    assert files == {
        Path("valor_tasado.csv"),
        Path("parquet/valor_tasado.parquet"),
    }


@pytest.mark.parametrize("fault", ["missing", "changed"])
def test_valor_unsupported_layout_fails_closed_when_frozen_release_unverified(
    tmp_path, monkeypatch, temp_manifest, fault
):
    _, manifest_path = temp_manifest
    new_payload = valor_csv(
        "CCAA;09;Cataluña;08;Barcelona;Barcelona;2020;1;0", header=NEW_VALOR_HEADER
    )
    csv_path, parquet_path = configure_valor(tmp_path, monkeypatch, new_payload)
    csv_path.parent.mkdir(parents=True)
    parquet_path.parent.mkdir(parents=True)
    frozen_csv = b"frozen csv bytes"
    frozen_parquet = b"frozen parquet bytes"
    csv_path.write_bytes(frozen_csv)
    if fault == "changed":
        parquet_path.write_bytes(b"different parquet bytes")
    pin_manifest(
        manifest_path,
        "2020-01-01",
        {
            "data/raw/valor_tasado.csv": frozen_csv,
            "data/raw/parquet/valor_tasado.parquet": frozen_parquet,
        },
    )
    before = manifest_path.read_text(encoding="utf-8")

    with pytest.raises(SystemExit, match="Restore.*from backup"):
        fv.main()

    assert csv_path.read_bytes() == frozen_csv
    assert (
        (not parquet_path.exists())
        if fault == "missing"
        else (parquet_path.read_bytes() == b"different parquet bytes")
    )
    assert manifest_path.read_text(encoding="utf-8") == before


def test_valor_supported_layout_still_writes_and_pins(tmp_path, monkeypatch, temp_manifest, capsys):
    _, manifest_path = temp_manifest
    payload = valor_csv(
        "2020;1;1500,5;Libre;08;Barcelona;Cataluña;9",
        "2020;1;;Protegida;08;Barcelona;Cataluña;9",
    )
    csv_path, parquet_path = configure_valor(tmp_path, monkeypatch, payload)
    manifest_path.write_text(
        json.dumps({"snapshot_date": "2020-01-01", "sha256": {}, "sources": {}}),
        encoding="utf-8",
    )

    fv.main()

    assert csv_path.read_bytes() == payload
    assert pq.read_table(parquet_path).to_pylist() == [
        {
            "Año": "2020",
            "Trimestre": "1",
            "Valor": "1500,5",
            "Régimen": "Libre",
            "CPRO": "08",
            "Provincia": "Barcelona",
            "Comunidad_Autónoma": "Cataluña",
            "CODAUTO": "9",
        },
        {
            "Año": "2020",
            "Trimestre": "1",
            "Valor": "",
            "Régimen": "Protegida",
            "CPRO": "08",
            "Provincia": "Barcelona",
            "Comunidad_Autónoma": "Cataluña",
            "CODAUTO": "9",
        },
    ]
    man = manifest.load()
    assert man["snapshot_date"] == date.today().isoformat()
    assert man["sha256"]["data/raw/valor_tasado.csv"] == hashlib.sha256(payload).hexdigest()
    assert man["sha256"]["data/raw/parquet/valor_tasado.parquet"] == manifest.sha256(parquet_path)
    assert "valor tasado: 2 rows" in capsys.readouterr().out


def free_line(valor="10", regimen="Libre", estado="Terminada", mes=1):
    return f"09;Cataluña;08;Barcelona;2021;{mes};{regimen};{estado};{valor}"


def free_text(*rows: str) -> str:
    return "\n".join([";".join(ft.HEADER_FREE), *rows]) + "\n"


def test_terminadas_free_excludes_protegida_without_double_counting():
    rows = ft.parse_free(
        free_text(
            free_line(valor="10"),
            free_line(valor="99", regimen="Protegida"),
            free_line(valor="5", regimen="Libres", estado="Iniciada", mes=2),
        )
    )
    assert [(r["tipo"], r["estado"], r["viviendas"]) for r in rows] == [
        ("Libre", "Terminadas", 10),
        ("Libre", "Iniciadas", 5),
    ]


def test_terminadas_free_still_rejects_other_regimen():
    with pytest.raises(ValueError, match="unknown regimen 'Otra'"):
        ft.parse_free(free_text(free_line(regimen="Otra")))


PROTECTED_HEADER_OLD = (
    "COD_CCAA;NOM_CCAA;COD_PROV;NOM_PROV;ANIO;MES;TIPO_VIVIENDA;TIPO_TRAMITE;"
    "ESTADO_TRAMITACION;NUM_VIVIENDAS"
)
PROTECTED_HEADER_NEW = (
    "COD_CCAA;NOM_CCAA;COD_PROV;NOM_PROV;ANIO;MES;TIPOLOGIA_VIVIENDA;TIPO_TRAMITE;"
    "ESTADO_TRAMITACION;NUM_VIVIENDAS"
)


@pytest.mark.parametrize("header", [PROTECTED_HEADER_OLD, PROTECTED_HEADER_NEW])
def test_terminadas_protected_accepts_old_and_new_typology_header(header):
    row = "09;Cataluña;08;Barcelona;2021;1;Protegida;Calificación;Definitiva;7"
    source = "\n".join([header, row]) + "\n"
    rows = ft.parse_protected(source)
    assert [(r["tipo"], r["estado"], r["viviendas"]) for r in rows] == [
        ("Protegida", "Terminadas", 7)
    ]


def test_terminadas_protected_new_header_still_rejects_unknown_block():
    row = "09;Cataluña;08;Barcelona;2021;1;Otra;Calificación;Definitiva;7"
    source = "\n".join([PROTECTED_HEADER_NEW, row]) + "\n"
    with pytest.raises(ValueError, match="approval block"):
        ft.parse_protected(source)


def test_terminadas_protected_accepts_live_unused_blocks():
    rows = [
        "09;Cataluña;08;Barcelona;2021;1;Protegida;Solicitud;Provisional;1",
        "09;Cataluña;08;Barcelona;2021;1;Rehabilitación;Aprobación;Definitiva;2",
        "09;Cataluña;08;Barcelona;2021;1;Protegida;Calificación;Definitiva;7",
    ]
    source = "\n".join([PROTECTED_HEADER_NEW, *rows]) + "\n"
    assert [r["viviendas"] for r in ft.parse_protected(source)] == [7]
