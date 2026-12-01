"""IV design imports must not read data or run artifact-producing analyses."""

import runpy
from pathlib import Path

import duckdb
import pytest

EXPLORATIONS = Path(__file__).resolve().parents[1] / "explorations"


@pytest.mark.parametrize("name", ["iv_migration", "wild_ar_bust"])
def test_entrypoint_import_does_not_open_marts_or_write_artifacts(name, monkeypatch):
    def unexpected_io(*args, **kwargs):
        pytest.fail(f"{name} tried to read or write analysis data during import")

    monkeypatch.syspath_prepend(str(EXPLORATIONS))
    monkeypatch.setattr(duckdb, "connect", unexpected_io)
    monkeypatch.setattr(Path, "read_text", unexpected_io)
    monkeypatch.setattr(Path, "write_text", unexpected_io)
    runpy.run_path(str(EXPLORATIONS / f"{name}.py"))
