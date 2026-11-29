"""Offline tests for the national ZMRT register, Eurostat fetch, and capitals fetch."""

from __future__ import annotations

import math

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "explorations"))

import zmrt_national as did  # noqa: E402

import fetch_cadastre_all_capitals as capitals  # noqa: E402
import fetch_eurostat_nuts2 as eurostat  # noqa: E402
import fetch_zmrt_national as zmrt  # noqa: E402


def _serpavi_available() -> bool:
    return (zmrt.RAW / "parquet" / "serpavi_municipal.parquet").is_file()


def test_parse_pinned_catalonia_resolutions():
    w1 = zmrt.RAW / "boe_zmrt_cat_wave1.xml"
    w2 = zmrt.RAW / "boe_zmrt_cat_wave2.xml"
    if not (w1.is_file() and w2.is_file()):
        return
    q1, names1 = zmrt.parse_resolution(w1)
    q2, names2 = zmrt.parse_resolution(w2)
    assert q1 == "2024Q1"
    assert q2 == "2024Q4"
    assert len(names1) == 140
    assert len(names2) == 131
    assert "Barcelona" in names1
    assert "Castell d'Aro, Platja d'Aro i S'Agaró" in names2
    assert set(names1) & set(names2) == set()


def test_name_matching_assigns_catalan_provinces_only():
    if not _serpavi_available():
        return
    _, names = zmrt.parse_resolution(zmrt.RAW / "boe_zmrt_cat_wave1.xml")
    ref = zmrt.load_muni_reference()
    matched = zmrt.match_names(names, ref, "wave1")
    assert len({code for code, _, _ in matched}) == 140
    # Every ZMRT wave-1 municipality must be in a Catalan province.
    assert {code[:2] for code, _, _ in matched} <= {"08", "17", "25", "43"}
    assert {ccaa for _, _, ccaa in matched} == {"Cataluña"}


def test_first_treated_year_quarter_convention():
    assert did.first_treated_year("2024Q1") == 2024
    assert did.first_treated_year("2024Q4") == 2025
    assert did.first_treated_year("2025Q3") == 2025


def test_ccaa_map_covers_every_province_with_catalonia_correct():
    assert len(did.CPRO_TO_CCAA) == 52
    for cc in ("08", "17", "25", "43"):
        assert did.CPRO_TO_CCAA[cc] == "Cataluña"
    assert did.CPRO_TO_CCAA["28"] == "Madrid"
    assert did.CPRO_TO_CCAA["29"] == "Andalucía"


def test_capital_crosswalk_resolves_all_52():
    if not _serpavi_available():
        return
    codes = capitals.capital_ine_codes()
    assert len(codes) == 52
    assert codes["08"] == "08019"  # Barcelona
    assert codes["28"] == "28079"  # Madrid
    assert codes["41"] == "41091"  # Sevilla
    assert codes["15"] == "15030"  # A Coruña
    assert codes["03"] == "03014"  # Alicante/Alacant
    # INE codes vary (01059 Vitoria, 02003 Albacete); Catastro is the xx900 side.
    assert all(code.startswith(cc) for cc, code in codes.items())


def test_cadastre_feed_entry_reads_pinned_malaga_feed():
    feed = capitals.RAW / "cadastre_malaga_feed.xml"
    if not feed.is_file():
        return
    snapshot, zip_url, cat = capitals.feed_entry(feed, "29900")
    assert len(snapshot) == 10 and snapshot[4] == "-"
    assert cat == "29900"
    assert zip_url.endswith("A.ES.SDGC.BU.29900.zip")
    assert "/29/" in zip_url


def _jsonstat(payload_dims, sizes, value, dim_labels):
    return {
        "id": payload_dims,
        "size": sizes,
        "value": value,
        "dimension": {
            d: {"category": {"index": labels}}
            for d, labels in zip(payload_dims, dim_labels, strict=True)
        },
    }


def test_eurostat_parse_melts_cells_with_dimension_codes():
    payload = _jsonstat(
        ["freq", "unit", "geo", "time"],
        [1, 1, 2, 2],
        {"0": 100.0, "3": 110.0},
        [{"A": 0}, {"NR": 0}, {"ES": 0, "PT": 1}, {"2020": 0, "2021": 1}],
    )
    # Monkey-patch the expected dims to the synthetic shape.
    eurostat.DATASETS["_test"] = {"query": "", "extra_dims": {"unit"}}
    try:
        rows = eurostat.parse(payload, "_test")
    finally:
        del eurostat.DATASETS["_test"]
    assert {(r["geo"], r["time"]) for r in rows} == {("ES", "2020"), ("PT", "2021")}
    assert all(r["unit"] == "NR" for r in rows)
    assert {r["value"] for r in rows} == {100.0, 110.0}


def test_eurostat_parse_rejects_unexpected_dimensions():
    payload = _jsonstat(
        ["freq", "geo", "time", "bogus"],
        [1, 1, 1, 1],
        {"0": 1.0},
        [{"A": 0}, {"ES": 0}, {"2020": 0}, {"X": 0}],
    )
    eurostat.DATASETS["_ok"] = {"query": "", "extra_dims": set()}
    try:
        try:
            eurostat.parse(payload, "_ok")
        except ValueError as exc:
            assert "unexpected dimensions" in str(exc)
        else:
            raise AssertionError("expected ValueError")
    finally:
        del eurostat.DATASETS["_ok"]


def test_eurostat_real_dimension_specs_are_consistent():
    # Verified against the live API 2026-11.
    assert eurostat.COUNTRIES == ("ES", "PT", "IE", "EL")
    assert eurostat.DATASETS["sts_cobp_a"]["extra_dims"] == {
        "indic_bt",
        "cpa2_1",
        "s_adj",
        "unit",
    }
    assert "CPA_F41001" in eurostat.DATASETS["sts_cobp_a"]["query"]
    assert "purchase=TOTAL" in eurostat.DATASETS["prc_hpi_a"]["query"]
    assert "I15_A_AVG" in eurostat.DATASETS["prc_hpi_a"]["query"]


def test_zmrt_artifact_structure_if_present():
    artifact = ROOT / "artifacts/zmrt_national.json"
    if not artifact.is_file():
        return
    data = json.loads(artifact.read_text())
    assert data["n_treated_register"] >= 271
    outcome_keys = [k for k in data if k.startswith("serpavi") or k == "ipva"]
    assert set(outcome_keys) == {"serpavi_p25", "serpavi", "serpavi_p75", "ipva"}
    for key in outcome_keys:
        block = data[key]
        if "error" in block:
            continue
        assert block["n_obs"] > 1000
        assert block["did"]["wild_p"] is not None
        assert 0.0 <= block["did"]["wild_p"] <= 1.0
        # Event-study pre-leads must be reported, not silently dropped.
        assert "-2" in block["event_study"]
        # Every outcome carries the group-time ATT, its placebos and the curve.
        assert block["att_gt"]["overall"]["att"] is not None
        assert "pretrend" in block["att_gt"]
        assert block["spec_curve"]["n_specs"] >= 2


def _synthetic_panel():
    """Two cohorts + never-treated, no noise: exact ATT arithmetic is known."""
    obs = []
    for y in range(2020, 2025):
        for i in range(4):  # cohort 2023: +0.10 from 2023
            obs.append((f"A{i}", y, 0.10 if y >= 2023 else 0.0))
        for i in range(4):  # cohort 2024: +0.20 in 2024
            obs.append((f"B{i}", y, 0.20 if y >= 2024 else 0.0))
        for i in range(12):  # never treated: flat
            obs.append((f"C{i}", y, 0.0))
    treated = {f"A{i}": 2023 for i in range(4)} | {f"B{i}": 2024 for i in range(4)}
    return obs, treated


def test_att_gt_recovers_exact_cell_and_aggregate_values(monkeypatch):
    obs, treated = _synthetic_panel()
    res = did.att_gt(obs, treated, min_treated=4)
    cells = {(c["g"], c["t"]): c for c in res["cells"]}
    assert set(cells) == {(2023, 2023), (2023, 2024), (2024, 2024)}
    assert cells[(2023, 2023)]["att"] == 0.10
    assert cells[(2023, 2024)]["att"] == 0.10
    assert cells[(2024, 2024)]["att"] == 0.20
    # ATT(2024,2024) may only use never-treated controls (A is already treated).
    assert cells[(2024, 2024)]["n_controls"] == 12
    assert cells[(2023, 2023)]["n_controls"] == 16  # C12 + future cohort B4
    # Cohort-size-weighted overall ATT and event-time aggregation.
    assert res["overall"]["att"] == pytest.approx(0.4 / 3)
    assert res["event_time"]["0"]["att"] == pytest.approx(0.15)
    assert res["event_time"]["1"]["att"] == pytest.approx(0.10)
    assert res["cohorts"] == [2023, 2024]


def test_att_gt_skips_undersized_cells_explicitly():
    obs, treated = _synthetic_panel()
    res = did.att_gt(obs, treated, min_treated=5)
    assert res.get("error") == "no estimable group-time cells"
    assert res["skipped"], "skips must be reported, not dropped"


def test_att_gt_reports_missing_base_year():
    obs = [(c, y, v) for c, y, v in _synthetic_panel()[0] if y != 2022]
    treated = _synthetic_panel()[1]
    res = did.att_gt(obs, treated, min_treated=4)
    assert any("base year 2022 absent" in s["reason"] for s in res["skipped"])
    # Cohort 2023 is not estimable; cohort 2024 (base 2023) still is.
    assert {c["g"] for c in res["cells"]} == {2024}


def test_pretrend_placebo_cells_use_the_same_machinery():
    # Flat pre-period: placebo cells must be exactly zero.
    obs, treated = _synthetic_panel()
    res = did.att_gt(obs, treated, min_treated=4)
    assert res["pretrend"]["att"] == pytest.approx(0.0)
    # Cohort A now trends +0.05 per year before treatment. Placebo cells for
    # g=2023 are 0.10 (2020) and 0.05 (2021); for g=2024 both are 0 (B is
    # flat), so the cohort-size-weighted aggregate is 0.6/16.
    trending = []
    for c, y, v in obs:
        add = 0.05 * (y - 2020) if c.startswith("A") and y < 2023 else 0.0
        trending.append((c, y, v + add))
    res2 = did.att_gt(trending, treated, min_treated=4)
    assert res2["pretrend"]["att"] == pytest.approx(0.6 / 16)


def test_block_bootstrap_refuses_single_treated_cluster():
    # Every treated market shares one pseudo-CCAA: the bootstrap must not
    # pretend to price treatment variance.
    obs = [(f"08A{i}", y, 0.10 if y >= 2023 else 0.0) for y in range(2020, 2025) for i in range(4)]
    obs += [(f"41C{i}", y, 0.0) for y in range(2020, 2025) for i in range(12)]
    treated = {f"08A{i}": 2023 for i in range(4)}
    res = did.att_gt(obs, treated, min_treated=4)
    assert res["overall"].get("block_se") is None
    assert "single treated CCAA" in res["overall"]["block_note"]


def test_block_bootstrap_is_seeded_and_reported():
    obs, treated = _synthetic_panel()
    a = did.att_gt(obs, treated, min_treated=4, boot_reps=60, seed=42)
    b = did.att_gt(obs, treated, min_treated=4, boot_reps=60, seed=42)
    assert a["overall"]["block_se"] == b["overall"]["block_se"]
    assert a["overall"]["block_reps"] >= 20
    assert a["overall"]["block_se"] is not None


def test_pregrowth_split_recovers_stronger_effect_in_fast_half():
    # Slow half: no pre-growth, effect -0.05. Fast half: +0.15 pre-growth,
    # effect -0.15. A cap binding on new-contract rents should bite harder in
    # the fast half, and the arithmetic must be exact.
    obs = []
    for y in range(2019, 2025):
        for i in range(4):
            obs.append((f"S{i}", y, -0.05 if y >= 2024 else 0.0))
        for i in range(4):
            # Pre-growth ramps to +0.15 and holds; the post effect is -0.15 on
            # top of that level, so the 2024 change is exactly -0.15.
            obs.append((f"F{i}", y, 0.0 if y >= 2024 else min(0.05 * (y - 2019), 0.15)))
        for i in range(12):
            obs.append((f"C{i}", y, 0.0))
    treated = {f"S{i}": 2024 for i in range(4)} | {f"F{i}": 2024 for i in range(4)}
    res = did.att_by_pregrowth(obs, treated, min_treated=4)
    assert res["slow"]["att"] == pytest.approx(-0.05)
    assert res["fast"]["att"] == pytest.approx(-0.15)
    assert res["diff_fast_minus_slow"] == pytest.approx(-0.10)
    assert res["n_slow"] == res["n_fast"] == 4
    # The split must use pre-period growth, not post outcomes.
    assert res["slow"]["threshold"] <= res["fast"]["threshold"]


def test_spec_curve_reports_every_combination_with_summary():
    obs, treated = _synthetic_panel()
    res = did.spec_curve(obs, treated, min_controls_grid=(4, 6), min_treated=4)
    # 2 control scopes x 2 minimum control counts.
    assert res["n_specs"] == 4
    # The synthetic panel's effects are positive, so no spec is negative.
    assert res["share_negative"] == 0.0
    assert res["min_att"] <= res["median_att"] <= res["max_att"]
    assert all(
        set(s["scope_used"]) <= {"all", "ccaa:A0", "ccaa:A1", "ccaa:A2"} for s in res["specs"]
    )


def test_spec_curve_reports_error_when_no_spec_is_estimable():
    obs, treated = _synthetic_panel()
    res = did.spec_curve(obs, treated, min_controls_grid=(10**6,), min_treated=4)
    assert res.get("error") == "no estimable specification"


def _verdict_block(pre_t=None, treated_ccaas=3, block_t=None, block_se=None, t_stat=None):
    overall = {"att": -0.01}
    if block_t is not None:
        overall["block_t"] = block_t
    if block_se is not None:
        overall["block_se"] = block_se
    if t_stat is not None:
        overall["t_stat"] = t_stat
    pre = {"t_stat": pre_t} if pre_t is not None else None
    return {
        "n_treated_ccaas": treated_ccaas,
        "att_gt": {"overall": overall, "pretrend": pre},
    }


def test_verdict_rule_branches_are_mechanical():
    assert did.verdict({})["verdict"] == "NO_DATA"
    assert did.verdict({"serpavi": {"error": "x"}})["verdict"] == "NO_DATA"
    # Pre-trend failure outranks everything else.
    v = did.verdict(
        {"serpavi": _verdict_block(pre_t=3.5, treated_ccaas=5, block_t=4.0, block_se=0.1)}
    )
    assert v["verdict"] == "NOT_IDENTIFIABLE_PRETREND"
    assert "pre-trend placebo fails" in v["reasons"][0]
    # One treated CCAA: no cluster inference possible.
    v = did.verdict(
        {"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=1, block_t=4.0, block_se=0.1)}
    )
    assert v["verdict"] == "DIRECTIONAL_ONLY"
    # Multiple clusters, flat placebo, strong block t -> detected.
    v = did.verdict(
        {"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01)}
    )
    assert v["verdict"] == "ESTIMATE_DETECTED"
    # Same but the block t is small -> null.
    v = did.verdict(
        {"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=0.5, block_se=0.01)}
    )
    assert v["verdict"] == "ESTIMATE_NULL"
    # No block bootstrap: fall back to the cell t statistic.
    v = did.verdict({"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=3, t_stat=2.5)})
    assert v["verdict"] == "ESTIMATE_DETECTED"


REGISTER = (
    Path(__file__).resolve().parents[1] / "data" / "processed" / "catalonia_rent_control.parquet"
)


@pytest.mark.skipif(not REGISTER.exists(), reason="register not built (make fetch)")
def test_register_variant_reports_percent_not_log_points():
    # The ATT is in log points; publishing it as a percentage overstates it.
    # Every consumer reads att_pct / cells[].pct, and this pins the conversion.
    out = did.run_register_outcome()
    overall = out["att_overall"]
    assert out["att_pct"] == pytest.approx(round(100 * (math.exp(overall["att"]) - 1), 2))
    for cell in out["cells"]:
        assert cell["pct"] == pytest.approx(round(100 * (math.exp(cell["att"]) - 1), 2))


@pytest.mark.skipif(not REGISTER.exists(), reason="register not built (make fetch)")
def test_register_estimate_survives_the_balanced_panel():
    # Thinning controls could manufacture the trend; the balanced panel must
    # not shrink the effect, and both samples must stay negative.
    out = did.run_register_outcome()
    assert out["att_pct"] < 0
    bal = out["balanced"]
    assert bal["n_units"] < out["n_units"]
    assert bal["n_treated"] <= bal["n_units"]
    assert bal["att_pct"] < 0
    assert abs(bal["att_pct"]) >= abs(out["att_pct"]) - 1.0
    # Any balanced pre-period cell that clears 2 sigma must point *up*: a
    # significant negative pre-trend would manufacture the negative estimate,
    # while a positive one can only make it conservative.
    for placebo in bal["placebos"]:
        if abs(placebo["att"] / placebo["se"]) >= 1.96:
            assert placebo["att"] > 0
    # The unbalanced panel's significant negative cell is the composition
    # artefact the balanced panel must remove.
    wave2_pre = [p for p in out["placebos"] if p["k"] == -4 and p["n_controls"] < 60]
    assert wave2_pre and wave2_pre[0]["att"] / wave2_pre[0]["se"] < -1.96
    bal_pre = [p for p in bal["placebos"] if p["k"] == -4 and p["n_controls"] < 60]
    assert bal_pre and abs(bal_pre[0]["att"] / bal_pre[0]["se"]) < 1.96


def test_register_variant_stays_outside_the_preregistered_verdict():
    # The quarterly register is a grain check, not a third national outcome:
    # feeding it through verdict() must not change the label.
    outcomes = {"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=1)}
    before = did.verdict(outcomes)["verdict"]
    included = {**outcomes, "register_quarterly": {"att_overall": {"att": -0.09}}}
    assert did.verdict(included)["verdict"] == before == "DIRECTIONAL_ONLY"


def test_register_variant_reports_both_estimators_on_one_sample():
    # Shape contract only: without the register built, the variant must say so
    # rather than raise, so `make analysis` survives a fetch-less tree.
    out = did.run_register_outcome()
    assert out["label"] == "Incasòl register (quarterly)"
    assert "error" in out or {"att_overall", "twfe", "n_active"} <= set(out)


def test_verdict_reports_exclusion_bounds_so_nulls_are_bounded():
    # A null must carry its precision: 95% half-width and 80% power MDE.
    block = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=0.5, block_se=0.01)
    v = did.verdict({"serpavi": block})
    assert v["verdict"] == "ESTIMATE_NULL"
    assert v["precision"]["ci95_half_width"] == pytest.approx(0.0196)
    assert v["precision"]["mde_80pct_power"] == pytest.approx(0.02802)
    assert v["precision"]["se_kind"] == "block (CCAA)"
    # Cell-level SE falls back and is labelled as such.
    block2 = _verdict_block(pre_t=1.0, treated_ccaas=3, t_stat=0.5)
    block2["att_gt"]["overall"]["se"] = 0.02
    v2 = did.verdict({"serpavi": block2})
    assert v2["precision"]["se_kind"] == "cell (unit-level)"
    assert v2["precision"]["ci95_half_width"] == pytest.approx(0.0392)


def test_register_export_reduces_to_earliest_quarter():
    sys.path.insert(0, str(ROOT / "scripts"))
    import export_register as ex

    rows = [
        {
            "codigo": "08001",
            "municipio": "Abrera",
            "ccaa": "Cataluña",
            "trimestre": "2024Q4",
            "boe_id": "BOE-A-2024-20576",
        },
        {
            "codigo": "08001",
            "municipio": "Abrera",
            "ccaa": "Cataluña",
            "trimestre": "2024Q1",
            "boe_id": "BOE-A-2024-5214",
        },
        {
            "codigo": "08002",
            "municipio": "Alella",
            "ccaa": "Cataluña",
            "trimestre": "2025Q1",
            "boe_id": "BOE-A-2025-8636",
        },
    ]
    out = ex.reduce_rows(rows)
    assert [r["codigo"] for r in out] == ["08001", "08002"]
    assert out[0]["trimestre"] == "2024Q1"
    assert out[0]["boe_id"] == "BOE-A-2024-5214"


def test_register_export_refuses_without_license(monkeypatch):
    sys.path.insert(0, str(ROOT / "scripts"))
    import export_register as ex

    monkeypatch.setattr(sys, "argv", ["export_register.py"])
    with pytest.raises(SystemExit) as exc:
        ex.main()
    assert "refusing to publish" in str(exc.value)
