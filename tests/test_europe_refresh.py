"""Staged Europe refresh: failures leave live files untouched, publication rolls back."""

import hashlib
import json
import os
import sys
import urllib.request
from datetime import date
from itertools import product
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import scripts.build_europe as be  # noqa: E402

import fetch_mivau_terminadas as fmt  # noqa: E402
from spanish_housing import manifest  # noqa: E402
from spanish_housing.europe import COUNTRIES, FIRST_YEAR, LAST_YEAR, SERIES  # noqa: E402
from spanish_housing.europe_completions import SOURCES, YEARS  # noqa: E402
from spanish_housing.europe_mortgages import KEY_TAIL  # noqa: E402
from spanish_housing.europe_mortgages import URL as MORTGAGE_URL  # noqa: E402

TENURE_VALUES = {"OWN": 70.0, "OWN_L": 35.0, "OWN_NL": 35.0, "RENT_MKT": 20.0, "RENT_FR": 10.0}


def eurostat_payload(spec, value_fn):
    dims = {"freq": ["A"]}
    for key, val in spec.filters.items():
        dims[key] = [val] if isinstance(val, str) else list(val)
    dims["geo"] = sorted(COUNTRIES)
    dims["time"] = [str(y) for y in range(FIRST_YEAR, LAST_YEAR + 1)]
    ids = list(dims)
    sizes = [len(dims[d]) for d in ids]
    strides, acc = {}, 1
    for d, n in zip(reversed(ids), reversed(sizes), strict=True):
        strides[d] = acc
        acc *= n
    values = {}
    for combo in product(*(dims[d] for d in ids)):
        coords = dict(zip(ids, combo, strict=True))
        offset = sum(strides[d] * dims[d].index(c) for d, c in coords.items())
        values[str(offset)] = value_fn(coords)
    return json.dumps(
        {
            "id": ids,
            "size": sizes,
            "dimension": {d: {"category": {"index": list(codes)}} for d, codes in dims.items()},
            "value": values,
        }
    ).encode()


def series_value(spec):
    if spec.dataset == "ilc_lvho02":
        return lambda coords: TENURE_VALUES[coords["tenure"]]
    return lambda coords: 50.0


def germany_payload():
    header = "".join(f"<th>{y}</th>" for y in YEARS)
    cells = "".join("<td>100000</td>" for _ in YEARS)
    return (
        "<table>"
        "<tr><td>Construction work completed in Germany</td></tr>"
        f"<tr><th>Specification</th><th>Unit</th>{header}</tr>"
        "<tr><td>Construction of new buildings</td></tr>"
        f"<tr><td>Dwellings</td><td>Number</td>{cells}</tr>"
        "<tr><td>Total</td></tr>"
        "</table>"
    ).encode()


def ireland_payload():
    quarters = [f"{y}{q}" for y in YEARS for q in range(1, 5)]
    return json.dumps(
        {
            "id": ["STATISTIC", "TLIST(Q1)", "C02342V02816"],
            "size": [1, len(quarters), 1],
            "dimension": {
                "STATISTIC": {
                    "category": {
                        "index": ["NDQ01"],
                        "label": {"NDQ01": "New Dwelling Completions"},
                    }
                },
                "TLIST(Q1)": {"category": {"index": quarters, "label": {}}},
                "C02342V02816": {"category": {"index": ["-"], "label": {"-": "All house types"}}},
            },
            "value": [100] * len(quarters),
        }
    ).encode()


def portugal_payload():
    dados = {str(y): [{"geocod": "PT", "dim_3": "T", "valor": 5000}] for y in YEARS}
    return json.dumps(
        [{"IndicadorCod": "0000076", "IndicadorDsg": "Dwellings - Anual", "Dados": dados}]
    ).encode()


def mortgage_payload():
    key = f"MIR.M.ES.{KEY_TAIL}"
    lines = [
        "REF_AREA,KEY,UNIT,UNIT_MULT,OBS_CONF,BREAKS,OBS_PRE_BREAK,TIME_PERIOD,OBS_STATUS,OBS_VALUE"
    ]
    lines += [f"ES,{key},PCPA,0,F,,,2015-{m:02d},A,3.5" for m in range(1, 13)]
    return ("\n".join(lines) + "\n").encode()


def all_payloads():
    payloads = {spec.url: eurostat_payload(spec, series_value(spec)) for spec in SERIES}
    payloads[SOURCES["DE"][1]] = germany_payload()
    payloads[SOURCES["IE"][1]] = ireland_payload()
    payloads[SOURCES["PT"][1]] = portugal_payload()
    payloads[MORTGAGE_URL] = mortgage_payload()
    return payloads


def fake_pinned_rows():
    rows = []
    for year in YEARS:
        for tipo in ("Libre", "Protegida"):
            rows += [{"anyo": year, "estado": "Terminadas", "tipo": tipo, "viviendas": 1}] * (
                52 * 12
            )
    return rows


class _Response:
    def __init__(self, payload):
        self._payload = payload

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def install_network(monkeypatch, payloads):
    def _urlopen(request, timeout=None):
        if request.full_url not in payloads:
            raise AssertionError(f"unexpected fetch: {request.full_url}")
        return _Response(payloads[request.full_url])

    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    root = tmp_path
    raw_europe = root / "data" / "raw" / "europe"
    processed = root / "data" / "processed"
    raw_europe.mkdir(parents=True)
    processed.mkdir(parents=True)
    manifest_path = root / "data" / "input_manifest.json"
    seed = {
        "snapshot_date": "2026-01-01",
        "sha256": {"data/raw/other/keep.csv": "deadbeef"},
        "sources": {
            "data/raw/other/keep.csv": {
                "url": "https://example.invalid/x",
                "publisher": "Other",
                "accessed": "2026-01-01",
            }
        },
    }
    manifest_path.write_text(json.dumps(seed, indent=2, sort_keys=True) + "\n")
    monkeypatch.setattr(be, "ROOT", root)
    monkeypatch.setattr(
        be, "INPUTS", {spec.file_stem: raw_europe / f"{spec.file_stem}.json" for spec in SERIES}
    )
    monkeypatch.setattr(
        be,
        "COMPLETIONS",
        {geo: raw_europe / f"completions_{geo.lower()}.{SOURCES[geo][2]}" for geo in SOURCES},
    )
    monkeypatch.setattr(be, "MORTGAGES", raw_europe / "ecb_mir_mortgages.csv")
    monkeypatch.setattr(be, "OUT", processed / "europe.duckdb")
    monkeypatch.setattr(manifest, "MANIFEST", manifest_path)
    return SimpleNamespace(
        root=root,
        raw_europe=raw_europe,
        manifest=manifest_path,
        inputs=be.INPUTS,
        completions=be.COMPLETIONS,
        mortgages=be.MORTGAGES,
        out=be.OUT,
    )


def snapshot_tree(tree):
    return {
        p.relative_to(tree.root).as_posix(): p.read_bytes()
        for p in sorted(tree.root.rglob("*"))
        if p.is_file()
    }


def install_happy_network(monkeypatch):
    payloads = all_payloads()
    install_network(monkeypatch, payloads)
    monkeypatch.setattr(fmt, "pinned_rows", fake_pinned_rows)
    return payloads


def test_successful_refresh_publishes_inputs_manifest_and_mart(tree, monkeypatch):
    payloads = install_happy_network(monkeypatch)
    # Pre-existing series and mart exercise the backup-then-cleanup path.
    tree.inputs[SERIES[0].file_stem].write_bytes(b"stale series bytes")
    tree.out.write_bytes(b"stale mart bytes")
    rows, completions = be.refresh_all()
    for spec in SERIES:
        assert tree.inputs[spec.file_stem].read_bytes() == payloads[spec.url]
    for geo, (_, url, _) in SOURCES.items():
        assert tree.completions[geo].read_bytes() == payloads[url]
    assert tree.mortgages.read_bytes() == payloads[MORTGAGE_URL]

    man = json.loads(tree.manifest.read_text())
    assert man["sha256"]["data/raw/other/keep.csv"] == "deadbeef"
    assert man["sources"]["data/raw/other/keep.csv"]["publisher"] == "Other"
    assert man["snapshot_date"] == date.today().isoformat()
    for spec in SERIES:
        rel = tree.inputs[spec.file_stem].relative_to(tree.root).as_posix()
        assert man["sha256"][rel] == hashlib.sha256(payloads[spec.url]).hexdigest()
        assert man["sources"][rel] == {
            "url": spec.url,
            "publisher": "Eurostat",
            "accessed": date.today().isoformat(),
        }
    mortgage_rel = tree.mortgages.relative_to(tree.root).as_posix()
    assert man["sha256"][mortgage_rel] == hashlib.sha256(payloads[MORTGAGE_URL]).hexdigest()

    assert len(rows) == 27 * (LAST_YEAR - FIRST_YEAR + 1)
    assert len(completions) == 20
    be.check_mart(rows, tree.out, completions)
    expected_paths = {tree.manifest.relative_to(tree.root).as_posix()}
    expected_paths.add(tree.out.relative_to(tree.root).as_posix())
    expected_paths.update(p.relative_to(tree.root).as_posix() for p in tree.inputs.values())
    expected_paths.update(p.relative_to(tree.root).as_posix() for p in tree.completions.values())
    expected_paths.add(tree.mortgages.relative_to(tree.root).as_posix())
    snapshot = snapshot_tree(tree)
    assert set(snapshot) == expected_paths
    assert not any(name.endswith((".bak", ".stage")) for name in snapshot)


@pytest.mark.parametrize(
    "break_stage",
    ["series", "completions", "mortgages", "spain", "assembly"],
)
def test_source_or_assembly_failure_leaves_live_state_untouched(tree, monkeypatch, break_stage):
    payloads = all_payloads()
    if break_stage == "series":
        payloads[SERIES[0].url] = b"not json"
    elif break_stage == "completions":
        payloads[SOURCES["DE"][1]] = b"<table></table>"
    elif break_stage == "mortgages":
        payloads[MORTGAGE_URL] = b"REF_AREA\nXX\n"
    elif break_stage == "assembly":
        spec = next(s for s in SERIES if s.dataset == "ilc_lvho02")
        payloads[spec.url] = eurostat_payload(spec, lambda coords: 90.0)
    install_network(monkeypatch, payloads)
    if break_stage == "spain":

        def _boom():
            raise ValueError("terminadas pins unreadable")

        monkeypatch.setattr(fmt, "pinned_rows", _boom)
    else:
        monkeypatch.setattr(fmt, "pinned_rows", fake_pinned_rows)

    sentinel = b"previous bytes"
    tree.inputs[SERIES[0].file_stem].write_bytes(sentinel)
    tree.out.write_bytes(b"previous mart")
    before = snapshot_tree(tree)
    with pytest.raises(ValueError):
        be.refresh_all()
    assert snapshot_tree(tree) == before
    assert tree.inputs[SERIES[0].file_stem].read_bytes() == sentinel


def test_staging_failure_leaves_live_state_untouched(tree, monkeypatch):
    install_happy_network(monkeypatch)

    def _boom(*args, **kwargs):
        raise ValueError("staged mart rejected")

    monkeypatch.setattr(be, "check_mart", _boom)
    before = snapshot_tree(tree)
    with pytest.raises(ValueError, match="staged mart rejected"):
        be.refresh_all()
    assert snapshot_tree(tree) == before


def test_publication_failure_rolls_back_to_original_bytes_and_absence(tree, monkeypatch):
    install_happy_network(monkeypatch)
    sentinel = b"previous bytes"
    tree.inputs[SERIES[0].file_stem].write_bytes(sentinel)
    before = snapshot_tree(tree)

    real_replace = os.replace
    calls = {"n": 0}

    def flaky(src, dst):
        # Backups are staged copies, so every os.replace here is staged -> dest;
        # fail on the third replacement, after two destinations (one preexisting
        # input, one previously absent file) have already changed.
        calls["n"] += 1
        if calls["n"] == 3:
            raise OSError("simulated disk failure")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(OSError, match="simulated disk failure"):
        be.refresh_all()
    assert snapshot_tree(tree) == before
    assert tree.inputs[SERIES[0].file_stem].read_bytes() == sentinel
    assert not tree.out.exists()
    assert not any(path.exists() for path in tree.completions.values())
    assert not list(tree.root.rglob(".*.stage"))
    assert not list(tree.root.rglob(".*.bak"))


def test_failed_rollback_keeps_backups_and_reports_recovery_path(tree, monkeypatch):
    install_happy_network(monkeypatch)
    sentinel = b"previous bytes"
    tree.inputs[SERIES[0].file_stem].write_bytes(sentinel)

    real_replace = os.replace

    def flaky(src, dst):
        src, dst = str(src), str(dst)
        if dst.endswith("europe.duckdb"):
            raise OSError("simulated disk failure")
        if src.endswith(".bak"):
            raise OSError("rollback blocked")
        return real_replace(src, dst)

    monkeypatch.setattr(os, "replace", flaky)
    with pytest.raises(OSError, match="backups for recovery at: .*\\.bak"):
        be.refresh_all()
    backups = list(tree.raw_europe.glob(".*.bak"))
    assert backups and backups[0].read_bytes() == sentinel
    # The previously absent mart rolled back to absence: no backup retained for it.
    assert not list(tree.out.parent.glob(".*.bak"))


def test_staged_write_failure_after_previous_candidate_leaks_nothing(tree, monkeypatch):
    install_happy_network(monkeypatch)
    before = snapshot_tree(tree)

    real_stage = be._stage_bytes
    calls = {"n": 0}

    def flaky(dest, data, suffix=".stage"):
        calls["n"] += 1
        if calls["n"] == 2:
            raise OSError("simulated write failure")
        return real_stage(dest, data, suffix=suffix)

    monkeypatch.setattr(be, "_stage_bytes", flaky)
    with pytest.raises(OSError, match="simulated write failure"):
        be.refresh_all()
    assert snapshot_tree(tree) == before
    assert not list(tree.root.rglob(".*.stage"))
    assert not list(tree.root.rglob(".*.bak"))


def test_concurrent_manifest_change_blocks_publication(tree, monkeypatch):
    install_happy_network(monkeypatch)
    real_load = manifest.load
    calls = {"n": 0}

    def load():
        calls["n"] += 1
        man = real_load()
        if calls["n"] >= 2:
            man = dict(man, snapshot_date="2099-01-01")
        return man

    monkeypatch.setattr(manifest, "load", load)
    before = snapshot_tree(tree)
    with pytest.raises(ValueError, match="changed during refresh"):
        be.refresh_all()
    assert snapshot_tree(tree) == before


def test_post_success_cleanup_failure_warns_and_keeps_complete_snapshot(tree, monkeypatch, capsys):
    install_happy_network(monkeypatch)
    sentinel = b"previous bytes"
    tree.inputs[SERIES[0].file_stem].write_bytes(sentinel)

    real_unlink = os.unlink

    def flaky(path, *args, **kwargs):
        if str(path).endswith(".bak"):
            raise OSError("simulated cleanup failure")
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(os, "unlink", flaky)
    rows, completions = be.refresh_all()
    assert len(rows) == 27 * (LAST_YEAR - FIRST_YEAR + 1)
    assert tree.inputs[SERIES[0].file_stem].read_bytes() != sentinel
    be.check_mart(rows, tree.out, completions)
    leftovers = list(tree.root.rglob(".*.bak"))
    assert len(leftovers) == 2  # pre-existing series input and the seeded manifest
    series_bak = next(p for p in leftovers if p.parent == tree.raw_europe)
    assert series_bak.read_bytes() == sentinel
    assert not list(tree.root.rglob(".*.stage"))
    stderr = capsys.readouterr().err
    assert "post-success cleanup failed" in stderr
    assert all(str(path) in stderr for path in leftovers)


def test_write_failure_inside_later_staged_temp_leaves_no_leftovers(tree, monkeypatch):
    install_happy_network(monkeypatch)
    before = snapshot_tree(tree)

    real_fdopen = os.fdopen
    calls = {"n": 0}

    class _FailingHandle:
        def __init__(self, handle):
            self._handle = handle

        def write(self, data):
            self._handle.close()
            raise OSError("simulated write failure")

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    def flaky(fd, mode, *args, **kwargs):
        handle = real_fdopen(fd, mode, *args, **kwargs)
        calls["n"] += 1
        if calls["n"] == 2:
            return _FailingHandle(handle)
        return handle

    monkeypatch.setattr(os, "fdopen", flaky)
    with pytest.raises(OSError, match="simulated write failure"):
        be.refresh_all()
    assert snapshot_tree(tree) == before
    assert not list(tree.root.rglob(".*.stage"))
    assert not list(tree.root.rglob(".*.bak"))
