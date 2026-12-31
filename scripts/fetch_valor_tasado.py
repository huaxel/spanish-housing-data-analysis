"""Fetch MIVAU Valor Tasado de la Vivienda (VDP006_01, CSV open data).

Source: https://datos.mivau.gob.es/dataset/VDP006_01
Direct: https://cdn.mivau.gob.es/portal-web-mivau/Datos_MIVAU/CSV/VDP006_01.csv
Supported columns: Año;Trimestre;Valor;Régimen;CPRO;Provincia;
  Comunidad_Autónoma;CODAUTO. Quarterly, from 1995.
Empty Valor = unpublished (insufficient appraisals) — kept missing, never zero.
The live layout has moved to a different schema without the Régimen split,
national rows or a missing-value marker. The pinned release is frozen: an
unsupported live header keeps the pinned CSV/parquet only when both match their
manifest hashes; otherwise the fetch fails closed and asks for a backup restore.
Writes data/raw/valor_tasado.csv + data/raw/parquet/valor_tasado.parquet
"""

from __future__ import annotations

import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from spanish_housing import csvx, manifest  # noqa: E402
from spanish_housing.data_paths import RAW  # noqa: E402

URL = "https://cdn.mivau.gob.es/portal-web-mivau/Datos_MIVAU/CSV/VDP006_01.csv"
RAW_CSV = RAW / "valor_tasado.csv"
RAW_PARQUET = RAW / "parquet" / "valor_tasado.parquet"
CSV_REL = "data/raw/valor_tasado.csv"
PARQUET_REL = "data/raw/parquet/valor_tasado.parquet"
EXPECTED_HEADER = [
    "Año",
    "Trimestre",
    "Valor",
    "Régimen",
    "CPRO",
    "Provincia",
    "Comunidad_Autónoma",
    "CODAUTO",
]


def frozen_release_problems() -> list[str]:
    pins = manifest.load().get("sha256", {})
    problems = []
    for rel, path in ((CSV_REL, RAW_CSV), (PARQUET_REL, RAW_PARQUET)):
        pin = pins.get(rel)
        if pin is None:
            problems.append(f"{rel} is unpinned")
        elif not path.exists():
            problems.append(f"{rel} is missing")
        elif manifest.sha256(path) != pin:
            problems.append(f"{rel} does not match its pin")
    return problems


def handle_unsupported(header: list[str]) -> None:
    problems = frozen_release_problems()
    if problems:
        raise SystemExit(
            "valor tasado: unsupported live VDP006_01 layout "
            f"({header!r}) and the frozen release cannot be verified: "
            f"{'; '.join(problems)}. Nothing was changed. Restore "
            f"{CSV_REL} and {PARQUET_REL} from backup."
        )
    print(
        "valor tasado: unsupported live VDP006_01 layout "
        f"({header!r}); keeping the frozen pinned release because the live layout "
        "lacks the Régimen split and national rows and uses 0 for no data, while "
        "the pinned CSV and parquet match their manifest hashes"
    )


def write_bytes_atomic(path: Path, payload: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, suffix=path.suffix, dir=path.parent) as tmp:
        tmp.write(payload)
        tmp_path = Path(tmp.name)
    try:
        tmp_path.replace(path)
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def write_parquet_atomic(rows: list[dict], path: Path) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(delete=False, suffix=".parquet", dir=path.parent) as tmp:
        tmp_path = Path(tmp.name)
    try:
        n = csvx.write_parquet(rows, tmp_path)
        tmp_path.replace(path)
        return n
    except BaseException:
        tmp_path.unlink(missing_ok=True)
        raise


def main() -> None:
    with urllib.request.urlopen(URL, timeout=180) as resp:  # noqa: S310 (pinned host)
        payload = resp.read()
    with tempfile.TemporaryDirectory() as tmpdir:
        download = Path(tmpdir) / "VDP006_01.csv"
        download.write_bytes(payload)
        header, rows = csvx.read_csv_records(download, delimiter=";")
    if header != EXPECTED_HEADER:
        handle_unsupported(header)
        return
    write_bytes_atomic(RAW_CSV, payload)
    n = write_parquet_atomic(rows, RAW_PARQUET)
    manifest.record(
        CSV_REL,
        {
            "url": URL,
            "publisher": "MIVAU",
            "dataset": "VDP006_01",
            "accessed": date.today().isoformat(),
            "note": "(parsed copy in data/raw/parquet/)",
        },
    )
    manifest.record(
        PARQUET_REL,
        {
            "url": URL,
            "publisher": "MIVAU",
            "dataset": "VDP006_01",
            "accessed": date.today().isoformat(),
            "note": "raw quarterly rows; empty Valor = unpublished",
        },
        derived=True,
    )
    print(f"valor tasado: {n} rows -> {RAW_PARQUET}")


if __name__ == "__main__":
    main()
