"""Exercise the replay pilots' CLI entry points with synthetic publisher bytes."""

import hashlib
import io
import json
import runpy
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import date
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from spanish_housing import manifest, ols, pipeline

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "data/input_manifest.json"
EUROSTAT = "scripts/fetch_eurostat_nuts2.py"
EUROSTAT_INPUTS = tuple(
    f"data/raw/eurostat/{code}.json" for code in ("prc_hpi_a", "sts_cobp_a", "demo_r_d2jan")
)
MIRROR = "data/raw/parquet/eurostat_nuts2.parquet"
SEVILLA = "scripts/inventory_province.py"
FEED = "data/raw/cadastre_sevilla_feed.xml"
CAPTURE = "data/raw/cadastre_sevilla_archive_sizes.json"
INVENTORY = "artifacts/province_inventory.json"
URL_A = "https://example.test/atlas.zip"
URL_B = "https://example.test/betis.zip"
FEED_XML = f"""<feed xmlns="http://www.w3.org/2005/Atom">
  <entry><title>  Atlas  </title><link href="{URL_A}"/>
    <updated>2024-04-17T15:12:07Z</updated></entry>
  <entry><title>Betis</title><link href="{URL_B}"/></entry>
</feed>""".encode()
SIZES = {URL_A: 113, URL_B: 2907}


def no_http(request, **kwargs):
    pytest.fail(f"unexpected HTTP request: {request}")


@pytest.fixture
def workspace(tmp_path, monkeypatch):
    # Run each script as __main__ with its own checkout root; keep the real
    # hash/check/record and freshness code, redirected to that same root.
    for rel in (EUROSTAT, SEVILLA, "src/spanish_housing/ols.py"):
        dest = tmp_path / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, dest)
    monkeypatch.setattr(manifest, "__file__", str(tmp_path / "src/spanish_housing/manifest.py"))
    monkeypatch.setattr(manifest, "MANIFEST", tmp_path / MANIFEST)
    monkeypatch.setattr(ols, "__file__", str(tmp_path / "src/spanish_housing/ols.py"))
    monkeypatch.setattr(urllib.request, "urlopen", no_http)
    monkeypatch.setattr(time, "sleep", lambda _: None)
    monkeypatch.syspath_prepend(str(tmp_path / "src"))

    def run(script, *args):
        monkeypatch.setattr(sys, "argv", [str(tmp_path / script), *args])
        runpy.run_path(sys.argv[0], run_name="__main__")

    return tmp_path, run


def write_bytes(root, rel, payload):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(payload)


def read_json(root, rel):
    return json.loads((root / rel).read_bytes())


def write_json(root, rel, data):
    write_bytes(root, rel, json.dumps(data).encode())


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def write_pins(root, *paths):
    write_json(root, MANIFEST, {"sha256": {p: sha256((root / p).read_bytes()) for p in paths}})


def file_state(root, *paths):
    """Track bytes and rewrites to the same bytes, plus paths that stay absent."""
    state = {}
    for rel in paths:
        path = root / rel
        state[rel] = (path.read_bytes(), path.stat().st_mtime_ns) if path.exists() else None
    return state


def json_stat(values, **dimensions):
    return json.dumps(
        {
            "id": list(dimensions),
            "size": [len(labels) for labels in dimensions.values()],
            "dimension": {
                dim: {"category": {"index": {label: i for i, label in enumerate(labels)}}}
                for dim, labels in dimensions.items()
            },
            "value": values,
        }
    ).encode()


@pytest.fixture
def eurostat_data():
    regions = [f"ES{i:02}" for i in range(1, 20)]
    payloads = {
        "prc_hpi_a": json_stat(
            # Time varies fastest: offset 1 is ES/2023; offset 3 starts PT.
            {"0": 71.25, "1": 124.75, "3": 93.5, "5": None},
            freq=["A"],
            geo=["ES", "PT"],
            time=["2010", "2023", "2025"],
            purchase=["TOTAL"],
            unit=["I15_A_AVG"],
        ),
        "sts_cobp_a": json_stat(
            {"0": 47},
            geo=["IE04"],
            time=["2021"],
            freq=["A"],
            indic_bt=["BPRM_DW"],
            cpa2_1=["CPA_F41001_X_410014"],
            s_adj=["NSA"],
            unit=["THS"],
        ),
        "demo_r_d2jan": json_stat(
            {str(i): 1973 + 11 * i for i in range(19)},
            time=["2014"],
            geo=regions,
            freq=["A"],
            unit=["NR"],
            age=["TOTAL"],
            sex=["T"],
        ),
    }
    schema = pa.schema(
        [
            ("dataset", pa.string()),
            ("geo", pa.string()),
            ("time", pa.string()),
            ("value", pa.float64()),
            ("purchase", pa.string()),
            ("unit", pa.string()),
        ]
    )
    rows = [
        ("prc_hpi_a", "ES", "2010", 71.25, "TOTAL", "I15_A_AVG"),
        ("prc_hpi_a", "ES", "2023", 124.75, "TOTAL", "I15_A_AVG"),
        ("prc_hpi_a", "PT", "2010", 93.5, "TOTAL", "I15_A_AVG"),
        ("sts_cobp_a", "IE04", "2021", 47.0, None, "THS"),
        *(
            ("demo_r_d2jan", geo, "2014", 1973 + i * 11, None, "NR")
            for i, geo in enumerate(regions)
        ),
    ]
    return payloads, pa.Table.from_arrays(list(zip(*rows, strict=True)), schema=schema)


def test_eurostat_live_offline_and_read_only_check(workspace, eurostat_data, monkeypatch):
    root, run = workspace
    payloads, expected = eurostat_data
    requests = {}

    def fetch(request, *, timeout):
        code = request.full_url.split("/data/")[1].split("?")[0]
        assert request.get_method() == "GET"
        assert code not in requests
        requests[code] = request.full_url
        return io.BytesIO(payloads[code])

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    run(EUROSTAT)
    pins = read_json(root, MANIFEST)
    assert set(pins["sha256"]) == set(EUROSTAT_INPUTS)
    assert set(requests) == set(payloads)
    for rel in EUROSTAT_INPUTS:
        code = Path(rel).stem
        assert (root / rel).read_bytes() == payloads[code]
        assert pins["sha256"][rel] == sha256(payloads[code])
        source = pins["sources"][rel]
        assert source["publisher"] == "Eurostat"
        assert source["url"] == requests[code]
        assert source["accessed"] == date.today().isoformat()
    assert pq.read_table(root / MIRROR).equals(expected)

    monkeypatch.setattr(urllib.request, "urlopen", no_http)
    (root / MIRROR).unlink()
    inputs = file_state(root, MANIFEST, *EUROSTAT_INPUTS)
    run(EUROSTAT, "--offline")
    assert pq.read_table(root / MIRROR).equals(expected)
    assert file_state(root, MANIFEST, *EUROSTAT_INPUTS) == inputs

    files = file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS)
    run(EUROSTAT, "--check")
    assert file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS) == files


def test_eurostat_live_validates_all_payloads_before_replacing_files(
    workspace, eurostat_data, monkeypatch
):
    root, run = workspace
    payloads, _expected = eurostat_data
    for rel in EUROSTAT_INPUTS:
        write_bytes(root, rel, f"old:{rel}".encode())
    write_pins(root, *EUROSTAT_INPUTS)
    bad = dict(payloads)
    bad["demo_r_d2jan"] = json_stat(
        {},
        time=["2014"],
        geo=[f"ES{i:02}" for i in range(1, 20)],
        freq=["A"],
        unit=["NR"],
        age=["TOTAL"],
        sex=["T"],
    )

    def fetch(request, *, timeout):
        code = request.full_url.split("/data/")[1].split("?")[0]
        return io.BytesIO(bad[code])

    monkeypatch.setattr(urllib.request, "urlopen", fetch)
    before = file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS)
    with pytest.raises((ValueError, SystemExit), match="demo_r_d2jan"):
        run(EUROSTAT)
    assert file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS) == before


@pytest.mark.parametrize("mode", ["--offline", "--check"])
@pytest.mark.parametrize("fault", ["missing", "unpinned", "changed"])
def test_eurostat_requires_all_source_pins_before_parsing(workspace, eurostat_data, mode, fault):
    root, run = workspace
    payloads, expected = eurostat_data
    for rel in EUROSTAT_INPUTS:
        write_bytes(root, rel, payloads[Path(rel).stem])
    # An earlier dataset has the right digest but is not parseable. A failure
    # about the last source proves validation ran before parsing the first.
    write_bytes(root, EUROSTAT_INPUTS[0], b"not JSON")
    bad = EUROSTAT_INPUTS[-1]
    write_pins(root, *(EUROSTAT_INPUTS[:-1] if fault == "unpinned" else EUROSTAT_INPUTS))
    if fault == "missing":
        (root / bad).unlink()
    elif fault == "changed":
        write_bytes(root, bad, b"[]")
    (root / MIRROR).parent.mkdir(parents=True)
    pq.write_table(expected, root / MIRROR)

    files = file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS)
    with pytest.raises(SystemExit, match=f"missing or changed pins:.*{bad}"):
        run(EUROSTAT, mode)
    assert file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS) == files


@pytest.mark.parametrize("fault", ["rows", "schema", "missing"])
def test_eurostat_check_rejects_wrong_mirror(workspace, eurostat_data, fault):
    root, run = workspace
    payloads, expected = eurostat_data
    for rel in EUROSTAT_INPUTS:
        write_bytes(root, rel, payloads[Path(rel).stem])
    write_pins(root, *EUROSTAT_INPUTS)
    (root / MIRROR).parent.mkdir(parents=True)
    if fault == "rows":
        wrong_values = pa.array([6.5, *expected["value"].to_pylist()[1:]])
        pq.write_table(expected.set_column(3, "value", wrong_values), root / MIRROR)
    elif fault == "schema":
        pq.write_table(expected.drop(["purchase"]), root / MIRROR)

    files = file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS)
    message = "missing mirror" if fault == "missing" else "schema or rows differ"
    with pytest.raises(SystemExit, match=message):
        run(EUROSTAT, "--check")
    assert file_state(root, MANIFEST, MIRROR, *EUROSTAT_INPUTS) == files


def test_eurostat_offline_and_check_are_mutually_exclusive(workspace, capsys):
    root, run = workspace
    with pytest.raises(SystemExit) as exc:
        run(EUROSTAT, "--check", "--offline")
    assert exc.value.code == 2
    assert "not allowed with argument" in capsys.readouterr().err
    assert not (root / "data").exists()


def test_sevilla_live_captures_head_sizes_and_offline_replays(workspace, monkeypatch):
    root, run = workspace
    write_bytes(root, FEED, FEED_XML)
    write_pins(root, FEED)
    seen = []

    def head(request, *, timeout):
        assert request.get_method() == "HEAD"
        seen.append(request.full_url)
        response = io.BytesIO()
        response.headers = {"Content-Length": str(SIZES[request.full_url])}
        return response

    monkeypatch.setattr(urllib.request, "urlopen", head)
    run(SEVILLA)
    assert seen == [URL_A, URL_B]
    assert read_json(root, CAPTURE) == {
        "schema_version": 1,
        "feed_sha256": sha256(FEED_XML),
        "archive_bytes": SIZES,
    }
    expected_pins = {FEED: sha256(FEED_XML), CAPTURE: sha256((root / CAPTURE).read_bytes())}
    assert read_json(root, MANIFEST)["sha256"] == expected_pins
    live = read_json(root, INVENTORY)
    assert live["_meta"]["data_sha"] == expected_pins
    assert set(live["_meta"]["data_sha"]) == set(pipeline.expected_inputs()[INVENTORY])
    assert {k: v for k, v in live.items() if k != "_meta"} == {
        "method": "ATOM feed titles plus one HEAD per archive; sizes only, no downloads",
        "n_municipalities": 2,
        "total_archive_bytes": 3020,
        "municipalities": [
            {"title": "Betis", "archive_url": URL_B, "feed_updated": None, "archive_bytes": 2907},
            {
                "title": "Atlas",
                "archive_url": URL_A,
                "feed_updated": "2024-04-17",
                "archive_bytes": 113,
            },
        ],
    }

    monkeypatch.setattr(urllib.request, "urlopen", no_http)
    (root / INVENTORY).unlink()
    files = file_state(root, MANIFEST, FEED, CAPTURE)
    run(SEVILLA, "--offline")
    assert read_json(root, INVENTORY) == live
    assert file_state(root, MANIFEST, FEED, CAPTURE) == files


@pytest.fixture
def sevilla_seed(workspace):
    root, run = workspace
    write_bytes(root, FEED, FEED_XML)
    write_json(
        root,
        CAPTURE,
        {"schema_version": 1, "feed_sha256": sha256(FEED_XML), "archive_bytes": SIZES},
    )
    write_pins(root, FEED, CAPTURE)
    run(SEVILLA, "--offline")
    return root, run


@pytest.mark.parametrize("bad_length", [None, "not a length", "0"])
def test_sevilla_failed_head_preserves_outputs(sevilla_seed, monkeypatch, bad_length):
    root, run = sevilla_seed
    seen = []

    def head(request, *, timeout):
        seen.append(request.full_url)
        response = io.BytesIO()
        if request.full_url == URL_A:
            response.headers = {"Content-Length": "731"}
        elif bad_length is None:
            raise urllib.error.URLError("stub timeout")
        else:
            response.headers = {"Content-Length": bad_length}
        return response

    monkeypatch.setattr(urllib.request, "urlopen", head)
    files = file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY)
    with pytest.raises(SystemExit, match="HEAD failed for Betis|must be a positive integer"):
        run(SEVILLA)
    assert seen == [URL_A, URL_B]
    assert file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY) == files


@pytest.mark.parametrize("bad", [FEED, CAPTURE])
@pytest.mark.parametrize("fault", ["missing", "unpinned", "changed"])
def test_sevilla_offline_requires_both_pins(sevilla_seed, bad, fault):
    root, run = sevilla_seed
    if fault == "missing":
        (root / bad).unlink()
    elif fault == "unpinned":
        write_pins(root, *(p for p in (FEED, CAPTURE) if p != bad))
    else:
        write_bytes(root, bad, b"altered publisher input")
    files = file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY)
    with pytest.raises(SystemExit, match=f"missing or changed pins:.*{bad}"):
        run(SEVILLA, "--offline")
    assert file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY) == files


@pytest.mark.parametrize(
    ("fault", "message"),
    [
        ("replacement feed", "does not match the province feed SHA-256"),
        ("missing URL", "URL coverage differs"),
        ("extra URL", "URL coverage differs"),
        ("bool length", "must be a positive integer"),
        ("wrong schema", "unsupported archive size capture schema version"),
    ],
)
def test_sevilla_rejects_incompatible_pinned_capture(sevilla_seed, fault, message):
    root, run = sevilla_seed
    capture = read_json(root, CAPTURE)
    if fault == "replacement feed":
        write_bytes(root, FEED, FEED_XML.replace(b"Atlas", b"Arcadia"))
    elif fault == "missing URL":
        del capture["archive_bytes"][URL_B]
    elif fault == "extra URL":
        capture["archive_bytes"]["https://example.test/extra.zip"] = 911
    elif fault == "bool length":
        capture["archive_bytes"][URL_A] = True
    else:
        capture["schema_version"] = 2
    write_json(root, CAPTURE, capture)
    write_pins(root, FEED, CAPTURE)

    files = file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY)
    with pytest.raises(SystemExit, match=message):
        run(SEVILLA, "--offline")
    assert file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY) == files


@pytest.mark.parametrize("args", [(), ("--offline",)])
def test_sevilla_duplicate_feed_urls_fail_without_network(sevilla_seed, args):
    root, run = sevilla_seed
    feed = FEED_XML.replace(URL_B.encode(), URL_A.encode())
    write_bytes(root, FEED, feed)
    capture = read_json(root, CAPTURE)
    capture["feed_sha256"] = sha256(feed)
    write_json(root, CAPTURE, capture)
    write_pins(root, FEED, CAPTURE)

    files = file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY)
    with pytest.raises(SystemExit, match="duplicate archive URL"):
        run(SEVILLA, *args)
    assert file_state(root, MANIFEST, FEED, CAPTURE, INVENTORY) == files


def test_pipeline_routes_replay_and_live_commands_separately():
    def listed(phase):
        return subprocess.check_output(
            [sys.executable, "scripts/pipeline.py", "run", phase, "--list"], cwd=ROOT, text=True
        ).splitlines()

    assert listed("replay-inputs") == [
        f"uv run python {EUROSTAT} --offline",
        f"uv run python {SEVILLA} --offline",
    ]
    assert [line for line in listed("fetch") if EUROSTAT in line or SEVILLA in line] == [
        f"uv run python {SEVILLA}",
        f"uv run python {EUROSTAT}",
    ]
    owners = pipeline.producers()
    assert owners[MIRROR].phase == owners[INVENTORY].phase == "replay-inputs"
    assert owners[MIRROR].inputs == EUROSTAT_INPUTS
    assert owners[INVENTORY].inputs == (FEED, CAPTURE)
    analysis = {s.script: s for s in pipeline.steps("analysis")}
    comparison = analysis["explorations/eurostat_comparison.py"]
    assert comparison.inputs == (MIRROR,)
    assert comparison.analysis_stage == 1
