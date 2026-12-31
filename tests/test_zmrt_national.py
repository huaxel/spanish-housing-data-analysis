"""Offline tests for the national ZMRT register, Eurostat fetch, and capitals fetch."""

from __future__ import annotations

import json
import math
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
    assert "cpa2_1=CPA_F41001_X_410014" in eurostat.DATASETS["sts_cobp_a"]["query"]
    assert "unit=THS" in eurostat.DATASETS["sts_cobp_a"]["query"]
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


def _codes(start: int, n: int) -> list[str]:
    """Catalonia-prefixed market codes.

    The cohort grain is (year, CCAA), so a synthetic unit needs a province: bare
    labels like "A0" would each become a region of their own.
    """
    return [f"08{start + i:03d}" for i in range(n)]


def _synthetic_panel():
    """Two cohorts + never-treated, no noise: exact ATT arithmetic is known."""
    obs = []
    a, b, c = _codes(0, 4), _codes(4, 4), _codes(8, 12)
    for y in range(2020, 2025):
        for code in a:  # cohort 2023: +0.10 from 2023
            obs.append((code, y, 0.10 if y >= 2023 else 0.0))
        for code in b:  # cohort 2024: +0.20 in 2024
            obs.append((code, y, 0.20 if y >= 2024 else 0.0))
        for code in c:  # never treated: flat
            obs.append((code, y, 0.0))
    treated = {code: 2023 for code in a} | {code: 2024 for code in b}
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


def test_between_cell_variance_is_withheld_below_four_cells():
    # With two cells the cluster-robust form is their half-difference, which
    # reads as a variance and is not one: on the annual outcomes it would have
    # turned SERPAVI's pooled placebo t of -1.37 into -4.14.
    cells = [
        {"att": 0.10, "se": 0.01, "n_treated": 4},
        {"att": 0.14, "se": 0.01, "n_treated": 4},
    ]
    two = did._weighted(cells)
    assert two["se_between_cells"] is None
    four = did._weighted(cells * 2)
    assert four["se_between_cells"] is not None
    assert four["t_between_cells"] is not None
    # It is the dispersion of the cells around the weighted mean, so collapsing
    # the dispersion leaves nothing to report rather than a zero-width interval.
    tight = did._weighted([{**c, "att": 0.12} for c in cells * 2])
    assert tight["se_between_cells"] is None


def test_shared_arm_variance_prices_the_error_a_cohorts_cells_have_in_common():
    # Every cell of a cohort reuses the same treated markets and the same base
    # period, so their treated means move together. The independence form
    # (sum w^2 se^2) prices that as if it were noise that averages down; the
    # shared form squares the group's total weight instead. Both are reported:
    # the calibration measured this one at +18.8% to +57.7% of the true SD and
    # coverage 94-100% against `se`'s -8.7% to -29.3% and 84-91%, so the truth
    # is bracketed rather than known.
    cells = [
        {"att": 0.10, "se": 0.02, "n_treated": 4, "g": 2023, "control_scope": "ccaa:A"},
        {"att": 0.12, "se": 0.02, "n_treated": 4, "g": 2023, "control_scope": "ccaa:A"},
        {"att": 0.14, "se": 0.02, "n_treated": 4, "g": 2023, "control_scope": "ccaa:A"},
        {"att": 0.16, "se": 0.02, "n_treated": 4, "g": 2023, "control_scope": "ccaa:A"},
    ]
    agg = did._weighted(cells)
    # Four cells of equal weight, se = 0.02. Independence sums the squared
    # weights: sqrt(4 * 1/16 * se^2) = se/2. Halving the twelve cross terms adds
    # 6 * 1/16 * se^2, giving sqrt(2.5) * se / 4 = 0.0158; the rho = 1 limit sums
    # to (4 * 1/4 * se)^2 = se.
    assert agg["se"] == pytest.approx(0.01)
    assert agg["se_shared_arm"] == pytest.approx(0.0158, abs=1e-4)
    assert agg["se_shared_arm_upper"] == pytest.approx(0.02)
    assert agg["t_shared_arm"] == pytest.approx(agg["att"] / agg["se_shared_arm"])
    # Separate groups are separate arms, so they add like independent cells.
    split = did._weighted([{**c, "control_scope": f"ccaa:{i}"} for i, c in enumerate(cells)])
    assert split["se_shared_arm"] < agg["se_shared_arm"]
    # Reported, not used: the verdict still prices with the block SE or refuses.
    assert (
        did.verdict(
            {
                "serpavi": {
                    "n_treated_ccaas": 1,
                    "att_gt": {
                        "overall": {"att": -0.07, "se": 0.005, "se_shared_arm": 0.02},
                        "pretrend": {"t_stat": 0.1},
                        "placebos": [],
                    },
                }
            }
        )["verdict"]
        == "DIRECTIONAL_ONLY"
    )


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
    cohort_2023 = set(_codes(0, 4))
    trending = []
    for c, y, v in obs:
        add = 0.05 * (y - 2020) if c in cohort_2023 and y < 2023 else 0.0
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


# One province per CCAA is enough to define a cluster; the count is the point.
# One province per CCAA, in CCAA order: the block bootstrap counts clusters, so
# mapping four Catalan provinces would yield nine regions, not twelve.
REGIONS = ["04", "22", "33", "07", "35", "39", "05", "02", "08", "28", "31", "30"]


def _two_ccaa_panel(regions: int = 12):
    """Treated markets across many CCAAs, so the block bootstrap can engage."""
    obs = []
    treated: dict[str, int] = {}
    codes = [f"{r}{i:03d}" for r in REGIONS[:regions] for i in range(6)]
    controls = [f"{r}{i:03d}" for r in REGIONS[:regions] for i in range(6, 12)]
    for y in range(2020, 2025):
        for code in codes:
            obs.append((code, y, 0.10 if y >= 2023 else 0.0))
        for code in controls:
            obs.append((code, y, 0.0))
    for code in codes:
        treated[code] = 2023
    return obs, treated


def test_block_bootstrap_is_seeded_and_reported():
    obs, treated = _two_ccaa_panel()
    a = did.att_gt(obs, treated, min_treated=4, min_controls=4, boot_reps=60, seed=42)
    b = did.att_gt(obs, treated, min_treated=4, min_controls=4, boot_reps=60, seed=42)
    assert a["overall"]["block_se"] == b["overall"]["block_se"]
    assert a["overall"]["block_reps"] >= 20
    assert a["overall"]["block_se"] is not None


def test_block_bootstrap_reports_the_estimand_it_actually_prices():
    """A resample that loses a cohort renormalises onto the cohorts it kept.

    Cells are keyed (year, CCAA) and clusters are CCAAs, so a draw that never
    picks a region loses that region's cohort outright and `_weighted` spreads
    the weight over the rest. The bootstrap then prices a slightly different
    estimand from the reported one, and this says by how much.
    """
    obs, treated = _two_ccaa_panel()
    overall = did.att_gt(obs, treated, min_treated=4, min_controls=4, boot_reps=60, seed=7)[
        "overall"
    ]
    # Twelve clusters carrying a twelfth of the weight each: no draw keeps them
    # all, so the drift is the rule here rather than an edge case.
    assert overall["block_weight_min"] < 1.0
    assert 0.4 < overall["block_weight_mean"] < 1.0
    assert overall["block_cohort_drops"] == overall["block_reps"]
    # An SE on the untruncated estimand is only offered when enough draws kept
    # every cohort, which never happens at this cluster count: absent, not zero.
    assert overall.get("block_se_full_cohort") is None


def test_target_weight_covered_counts_cohorts_once_and_ignores_multiplicity():
    target = {(2023, ("04",)): 6, (2023, ("22",)): 2}
    keep_both = [{"g": 2023, "group_ccaas": ["04"]}, {"g": 2023, "group_ccaas": ["22"]}]
    assert did._target_weight_covered(target, keep_both) == 1.0
    # A cohort drawn twice carries double weight in the replicate, which is what
    # the bootstrap is for; it does not make the absent cohort less absent.
    doubled = keep_both + [{"g": 2023, "group_ccaas": ["04"]}]
    assert did._target_weight_covered(target, doubled) == 1.0
    only_small = [{"g": 2023, "group_ccaas": ["22"]}]
    assert did._target_weight_covered(target, only_small) == 0.25
    assert did._target_weight_covered({}, keep_both) is None


def test_pregrowth_split_recovers_stronger_effect_in_fast_half():
    # Slow half: no pre-growth, effect -0.05. Fast half: +0.15 pre-growth,
    # effect -0.15. A cap binding on new-contract rents should bite harder in
    # the fast half, and the arithmetic must be exact.
    obs = []
    slow, fast, ctrl = _codes(0, 4), _codes(4, 4), _codes(8, 12)
    for y in range(2019, 2025):
        for code in slow:
            obs.append((code, y, -0.05 if y >= 2024 else 0.0))
        for code in fast:
            # Pre-growth ramps to +0.15 and holds; the post effect is -0.15 on
            # top of that level, so the 2024 change is exactly -0.15.
            obs.append((code, y, 0.0 if y >= 2024 else min(0.05 * (y - 2019), 0.15)))
        for code in ctrl:
            obs.append((code, y, 0.0))
    treated = {code: 2024 for code in slow} | {code: 2024 for code in fast}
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
    assert all(set(s["scope_used"]) <= {"all", "ccaa:Cataluña"} for s in res["specs"])


def test_spec_curve_reports_error_when_no_spec_is_estimable():
    obs, treated = _synthetic_panel()
    res = did.spec_curve(obs, treated, min_controls_grid=(10**6,), min_treated=4)
    assert res.get("error") == "no estimable specification"


def _verdict_block(
    pre_t=None, treated_ccaas=3, block_t=None, block_se=None, t_stat=None, coverage=0.98
):
    overall = {"att": -0.01}
    if block_t is not None:
        overall["block_t"] = block_t
    if block_se is not None:
        overall["block_se"] = block_se
    if t_stat is not None:
        overall["t_stat"] = t_stat
    if coverage is not None:
        # Amendment A1: a block SE without recorded coverage is not a price.
        overall["block_weight_mean"] = coverage
        overall["block_weight_min"] = coverage - 0.05
        overall["block_cohort_drops"] = 0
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
    # No block bootstrap: the cell t is NOT a substitute. A cell-level t
    # labelled as cluster inference would be the exact overclaim the
    # pre-registered rule exists to stop, so this is directional only.
    v = did.verdict({"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=3, t_stat=2.5)})
    assert v["verdict"] == "DIRECTIONAL_ONLY"
    assert "no usable CCAA block SE" in v["reasons"][0]
    # A pre-trend that cannot be tested is a failure, not a pass with a
    # reassuring reason string.
    v = did.verdict(
        {"serpavi": _verdict_block(pre_t=None, treated_ccaas=3, block_t=2.5, block_se=0.01)}
    )
    assert v["verdict"] == "NOT_IDENTIFIABLE_PRETREND"
    assert "not estimable" in v["reasons"][0]
    # An att_gt block with no cells must land on NO_DATA, not raise KeyError.
    v = did.verdict(
        {"serpavi": {"n_obs": 10, "att_gt": {"error": "no estimable group-time cells"}}}
    )
    assert v["verdict"] == "NO_DATA"
    # The gate is priced like the estimate it gates: a cluster bootstrap t when
    # the design can afford one, and which one was used is reported.
    block = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01)
    block["att_gt"]["overall"]["pretrend_block_t"] = 2.4
    v = did.verdict({"serpavi": block})
    assert v["verdict"] == "NOT_IDENTIFIABLE_PRETREND"
    assert v["pretrend_test"] == "block (CCAA)"
    assert "2.40" in v["reasons"][0]
    # ...and it is the block t that governs, not the cell t underneath it.
    block = _verdict_block(pre_t=3.0, treated_ccaas=3, block_t=2.5, block_se=0.01)
    block["att_gt"]["overall"]["pretrend_block_t"] = 1.1
    v = did.verdict({"serpavi": block})
    assert v["verdict"] == "ESTIMATE_DETECTED"
    assert v["pretrend_test"] == "block (CCAA)"
    # A significant placebo cell is disclosed even when the pooled test passes.
    block = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01)
    block["att_gt"]["placebos"] = [{"g": 2024, "k": -4, "att": -0.05, "se": 0.02}]
    v = did.verdict({"serpavi": block})
    assert v["verdict"] == "ESTIMATE_DETECTED"
    assert v["pretrend_cells"] == [{"g": 2024, "k": -4, "pct": -4.88, "t": -2.5}]


# The four sensitivity tests read the evaluation artifact rather than the
# register; artifacts/ is git-ignored, so they skip on a fresh checkout.
needs_evaluation = pytest.mark.skipif(
    not (ROOT / "artifacts" / "zmrt_national.json").exists(),
    reason="evaluation artifact not built (make analysis)",
)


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


def test_verdict_refuses_a_block_se_whose_estimand_moved():
    """Amendment A1: an SE for an estimand that moves is not a price.

    At the twelve-cluster shape of the national design the block bootstrap's
    replicates carried 62.6% of the reported weight on average and every draw
    lost a cohort, so its SE prices draws of a slightly different estimand. The
    rule now refuses that SE rather than acting on it, and refuses it before any
    national data exists to see the answer first.
    """
    moved = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01, coverage=0.626)
    moved["att_gt"]["overall"]["block_weight_min"] = 0.417
    moved["att_gt"]["overall"]["block_cohort_drops"] = 58
    v = did.verdict({"serpavi": moved})
    assert v["verdict"] == "DIRECTIONAL_ONLY"
    assert "prices a different estimand" in v["reasons"][0]
    assert v["block_coverage"] == {"mean": 0.626, "min": 0.417, "cohort_drops": 58, "floor": 0.90}
    # No precision block: there is no priced SE to make a bound from.
    assert "precision" not in v

    # Unrecorded coverage is refused for the same reason a missing placebo is:
    # a fact nobody measured is not a fact that passed.
    silent = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01, coverage=None)
    assert did.verdict({"serpavi": silent})["verdict"] == "DIRECTIONAL_ONLY"
    assert "unrecorded" in did.verdict({"serpavi": silent})["reasons"][0]

    # A design whose clusters are not its cohorts keeps its verdict, and carries
    # the coverage beside the bound it qualifies.
    clean = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=2.5, block_se=0.01, coverage=0.97)
    v2 = did.verdict({"serpavi": clean})
    assert v2["verdict"] == "ESTIMATE_DETECTED"
    assert v2["precision"]["block_weight_mean"] == 0.97
    assert "0.97" in v2["precision"]["block_se_estimand"]
    # No field, no claim: an artifact without the measurement reports nothing.
    assert "block_weight_mean" not in did.verdict(
        {"serpavi": _verdict_block(pre_t=1.0, treated_ccaas=3, t_stat=0.5)}
    ).get("precision", {})


def test_verdict_reports_exclusion_bounds_so_nulls_are_bounded():
    # A null must carry its precision: 95% half-width and 80% power MDE.
    block = _verdict_block(pre_t=1.0, treated_ccaas=3, block_t=0.5, block_se=0.01)
    v = did.verdict({"serpavi": block})
    assert v["verdict"] == "ESTIMATE_NULL"
    assert v["precision"]["ci95_half_width"] == pytest.approx(0.0196)
    assert v["precision"]["mde_80pct_power"] == pytest.approx(0.02802)
    assert v["precision"]["se_kind"] == "block (CCAA)"
    # Without a block SE there is no precision claim to make: the cell SE is
    # not a substitute, because it understates the aggregate by about half.
    block2 = _verdict_block(pre_t=1.0, treated_ccaas=3, t_stat=0.5)
    block2["att_gt"]["overall"]["se"] = 0.02
    v2 = did.verdict({"serpavi": block2})
    assert v2["verdict"] == "DIRECTIONAL_ONLY"
    assert "precision" not in v2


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


def _step_panel(jump_year: int = 2023, jump_from: int = 2023):
    """One cohort with a permanent step, flat pre-period: exact arithmetic.

    `jump_from` < `jump_year` builds the anticipation case: the treated markets
    move in the quarter before designation and stay flat afterwards.
    """
    obs = []
    treated_codes, ctrl = _codes(0, 4), _codes(4, 12)
    for y in range(2019, 2025):
        for code in treated_codes:
            obs.append((code, y, 0.10 if y >= jump_from else 0.0))
        for code in ctrl:
            obs.append((code, y, 0.0))
    treated = {code: jump_year for code in treated_codes}
    return obs, treated


def _battery(obs, treated, lag, pre_periods=3):
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    cohorts = sorted({g for g in treated.values() if g in years})
    return did._att_and_placebo(
        units,
        cohorts,
        years,
        ymap,
        treated,
        base_lag=lag,
        min_treated=4,
        pre_periods=pre_periods,
    )


def test_base_period_leaves_a_permanent_step_unchanged():
    obs, treated = _step_panel()
    one, two = _battery(obs, treated, 1), _battery(obs, treated, 2)
    # A permanent step is invisible to the choice of base period, so any
    # movement in the real estimate is the data speaking, not the estimator.
    assert one["att"] == pytest.approx(0.10)
    assert two["att"] == pytest.approx(0.10)
    assert one["pct"] == 10.52  # log points converted, not copied
    assert one["cells"] == two["cells"] == 2


def test_base_period_exposes_a_jump_in_the_base_quarter():
    # Treated markets move in g-1 and stay flat afterwards: no post effect.
    obs, treated = _step_panel(jump_from=2022)
    one, two = _battery(obs, treated, 1), _battery(obs, treated, 2)
    # Base g-1 sits on top of the jump, so the step is priced as zero...
    assert one["att"] == pytest.approx(0.0)
    # ...but the jump does not vanish: it lands in the pre-period placebo, at
    # the same size, so a design blinded by its own base period is caught by
    # the placebo rather than reported as a null.
    assert one["placebo"]["att"] == pytest.approx(0.10)
    # Moving the base back two years surfaces the same jump as a positive ATT.
    assert two["att"] == pytest.approx(0.10)
    assert two["placebo"]["att"] == pytest.approx(0.0)


def test_base_period_reports_a_missing_base_instead_of_dropping_the_cohort():
    obs, treated = _step_panel()
    res = _battery([(c, y, v) for c, y, v in obs if y != 2022], treated, 1)
    assert "error" in res and "no estimable cells" in res["error"]


def test_cluster_bootstrap_refuses_one_cluster_and_is_seeded():
    obs, treated = _step_panel()
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    cohorts = [2023]
    one = did._cluster_boot(units, cohorts, years, ymap, treated, lambda c: "single", min_treated=4)
    assert one["clusters"] == 1 and "not priced" in one["note"]
    # Between 2 and 9 clusters the resampling distribution is too lumpy to price
    # variance, so it refuses rather than reporting a number that reads as
    # precision. Four province blocks once returned half the market SE.
    few = did._cluster_boot(units, cohorts, years, ymap, treated, lambda c: c[:2], min_treated=4)
    assert few["clusters"] < did.MIN_BOOT_CLUSTERS
    assert "not priced" in few["note"] and "se" not in few
    # Market-level resampling of a noiseless step adds no variance: a
    # bootstrap SE above zero here would be manufactured by the resampling.
    flat = did._cluster_boot(
        units, cohorts, years, ymap, treated, lambda c: c, min_treated=2, min_controls=3
    )
    assert flat["clusters"] == 16 and flat["se"] == 0.0
    # Deterministic draw sequence: the same seed must give the same SE.
    noise = {c: 0.01 * (i % 5) for i, c in enumerate(units)}
    noisy = [(c, y, v + noise[c] * (y - 2019)) for c, y, v in obs]
    ymap_n = {(c, y): v for c, y, v in noisy}
    a = did._cluster_boot(
        units, cohorts, years, ymap_n, treated, lambda c: c, min_treated=2, min_controls=3
    )
    b = did._cluster_boot(
        units, cohorts, years, ymap_n, treated, lambda c: c, min_treated=2, min_controls=3
    )
    assert a == b and a["reps"] >= 20 and a["se"] > 0


def _matched_panel():
    """Treated and half the controls share one pre-growth path; the rest do not."""
    obs = []
    tr, fast, slow = _codes(0, 4), _codes(4, 6), _codes(10, 6)
    pre = {2019: 0.0, 2020: 0.0, 2021: 0.10, 2022: 0.20}
    for y in (2019, 2020, 2021, 2022, 2023, 2024):
        for code in tr:  # treated: pre-growth 0.20, then a permanent +0.10 step
            obs.append((code, y, pre[y] if y <= 2022 else pre[2022] + 0.10))
        for code in fast:  # fast controls: same pre-growth, no step
            obs.append((code, y, pre.get(y, pre[2022])))
        for code in slow:  # slow controls: flat, then a small common trend
            obs.append((code, y, 0.05 if y >= 2023 else 0.0))
    treated = {code: 2023 for code in tr}
    return obs, treated


def test_matching_on_pre_growth_removes_the_selection_bias():
    obs, treated = _matched_panel()
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    unmatched = did._att_and_placebo(
        units, [2023], years, ymap, treated, base_lag=1, min_treated=4, prefer_same_ccaa=False
    )
    matched = did._matched_att(
        units, [2023], years, ymap, treated, band=0.05, pre_span=2, min_controls=5, min_treated=4
    )
    # Unmatched, the diluted control group carries the slow markets' trend.
    assert unmatched["att"] == pytest.approx(0.075)
    # Matched, only the fast controls survive and the step is exact.
    assert matched["att"] == pytest.approx(0.10)
    assert matched["mean_controls"] == 6.0
    assert matched["cells"] == 2


def test_matching_reports_when_the_control_pool_cannot_clear_the_floor():
    obs, treated = _matched_panel()
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    res = did._matched_att(
        units, [2023], years, ymap, treated, band=0.05, pre_span=2, min_controls=99, min_treated=4
    )
    assert res["error"] == "no estimable matched cells"
    assert res["band"] == 0.05


def test_register_sensitivity_answers_the_brief_and_agrees_with_the_headline():
    artifact = ROOT / "artifacts/zmrt_national.json"
    if not artifact.is_file():
        return
    data = json.loads(artifact.read_text())
    block = data["register_quarterly"]
    sens = block["sensitivity"]
    assert set(sens["full"]["base_period"]) == {"1", "2", "3", "4"}
    assert set(sens["full"]["cluster"]) == {"market", "provincia", "ccaa"}
    assert set(sens["full"]["matching"]) == {"0.1", "0.2", "0.4"}
    # The pre-registered base period must reproduce the headline estimate: the
    # battery prices the same sample, not a re-derived one.
    assert sens["full"]["base_period"]["1"]["att"] == pytest.approx(
        block["att_overall"]["att"], abs=1e-6
    )
    assert sens["full"]["base_period"]["1"]["pct"] == pytest.approx(block["att_pct"], abs=0.01)
    for sample in ("full", "balanced"):
        assert sens[sample]["n_units"] <= block["n_active"]
        for spec in sens[sample]["base_period"].values():
            if "error" in spec:
                continue
            # Percentages are converted from log points everywhere, never copied.
            assert spec["pct"] == pytest.approx(100 * (math.exp(spec["att"]) - 1), abs=0.01)
            assert spec["t"] is None or spec["t"] < 0, "every base period must keep the sign"
        # A single-CCAA sample cannot be resampled by CCAA, and four province
        # blocks are below the floor: both refuse rather than report an SE that
        # shrinks as clusters are destroyed.
        assert sens[sample]["cluster"]["ccaa"]["clusters"] == 1
        assert "not priced" in sens[sample]["cluster"]["ccaa"]["note"]
        assert "se" not in sens[sample]["cluster"]["ccaa"]
        assert sens[sample]["cluster"]["provincia"]["clusters"] == 4
        assert "not priced" in sens[sample]["cluster"]["provincia"]["note"]
        assert sens[sample]["cluster"]["market"]["reps"] >= 20
        # The matching spec is the one introduced to fix selection, so it must
        # carry the same kill criterion as the headline.
        for spec in sens[sample]["matching"].values():
            if "error" in spec:
                continue
            assert spec["placebo"] is not None
        for spec in sens[sample]["matching_marketwise"].values():
            if "error" in spec:
                continue
            assert spec["placebo"] is not None
        # Both aggregates carry a market-bootstrap SE, so no published t rests
        # on the cell variance alone.
        for spec in sens[sample]["base_period"].values():
            if "error" in spec:
                continue
            assert spec["se_boot"] and spec["t_boot"] is not None
            assert spec["se_boot"] >= spec["se"], "bootstrap must not undercut the cells"
            assert spec["placebo_se_boot"] and spec["placebo_t_boot"] is not None


def test_pregrowth_difference_se_drops_the_shared_control_arm():
    # Both halves price the same controls over the same (b, t), so the control
    # mean cancels in the difference. Adding the two SEs counts it twice and
    # makes a noisy mechanism test look conservative.
    obs = []
    codes = _codes(0, 4)
    steps = dict(zip(codes, [0.0, 0.1, 0.2, 0.3], strict=True))
    post = dict(zip(codes, [0.10, 0.12, 0.10, 0.16], strict=True))
    for code, g in steps.items():
        for y in range(2019, 2024):
            level = g * (y - 2019) / 3 if y <= 2022 else g + post[code]
            obs.append((code, y, level))
    for code, noise in zip(_codes(10, 6), [0.0, 0.02, -0.02, 0.01, -0.01, 0.0], strict=True):
        for y in range(2019, 2024):
            obs.append((code, y, noise if y == 2023 else 0.0))
    treated = {c: 2023 for c in steps}
    res = did.att_by_pregrowth(obs, treated, min_treated=2, min_controls=6)
    fast_dy = [0.10, 0.16]
    slow_dy = [0.10, 0.12]
    expected = math.sqrt(did._var(fast_dy) / 2 + did._var(slow_dy) / 2)
    assert res["diff_se"] == pytest.approx(expected)
    assert res["diff_se"] < math.sqrt(res["fast"]["se"] ** 2 + res["slow"]["se"] ** 2)


def test_two_ccaa_designating_in_one_year_get_their_own_cells():
    # A cohort keyed by year alone spans both regions, so every cell falls back
    # to the national control pool — the specification this design rejects on
    # placebo grounds. Keyed by (year, CCAA) each region keeps its own controls.
    obs = []
    for y in range(2019, 2024):
        for i in range(5):
            obs.append((f"08{i:03d}", y, 0.10 if y >= 2023 else 0.0))
        for i in range(5):
            obs.append((f"28{i:03d}", y, 0.20 if y >= 2023 else 0.0))
        for i in range(6):  # untreated Catalan markets
            obs.append((f"088{i:02d}", y, 0.0))
        for i in range(6):  # untreated Madrid markets
            obs.append((f"288{i:02d}", y, 0.0))
        for i in range(12):  # pool neither region needs
            obs.append((f"41{i:03d}", y, 0.0))
    treated = {f"08{i:03d}": 2023 for i in range(5)} | {f"28{i:03d}": 2023 for i in range(5)}
    res = did.att_gt(obs, treated, min_treated=5, min_controls=5)
    assert len(res["cohort_ccaas"][2023]) == 2
    # Two cells, one per region, each priced against its own untreated markets
    # and each recovering its own region's effect.
    assert len(res["cells"]) == 2
    by_scope = {c["control_scope"]: c for c in res["cells"]}
    assert set(by_scope) == {"ccaa:Cataluña", "ccaa:Madrid"}
    assert by_scope["ccaa:Cataluña"]["att"] == pytest.approx(0.10)
    assert by_scope["ccaa:Madrid"]["att"] == pytest.approx(0.20)
    assert by_scope["ccaa:Cataluña"]["n_controls"] == 6
    assert "national_pool_cells" not in res
    # One CCAA: unchanged behaviour, no fallback noted.
    single = {f"08{i:03d}": 2023 for i in range(5)}
    res2 = did.att_gt(obs, single, min_treated=5, min_controls=5)
    assert len(res2["cells"]) == 1
    assert res2["cells"][0]["control_scope"] == "ccaa:Cataluña"
    assert "national_pool_cells" not in res2


def test_aggregate_bootstrap_reports_both_aggregates_and_is_weaker_than_cells():
    # The cell SEs assume independent cells; resampling whole markets does not.
    obs, treated = _step_panel()
    units = sorted({c for c, _, _ in obs})
    noise = {c: 0.01 * (i % 5) for i, c in enumerate(units)}
    noisy = [(c, y, v + noise[c] * (y - 2019)) for c, y, v in obs]
    ymap = {(c, y): v for c, y, v in noisy}
    years = sorted({y for _, y, _ in noisy})
    res = did._att_and_placebo(
        units,
        [2023],
        years,
        ymap,
        treated,
        base_lag=1,
        min_treated=2,
        min_controls=3,
        boot_reps=60,
    )
    assert res["boot_reps"] >= 20
    assert res["se_boot"] and res["t_boot"] is not None
    assert res["se_boot"] >= res["se"] * 0.99, "the bootstrap must not be tighter than the cells"
    # The placebo aggregate is priced by the same machinery, so it must carry
    # its own bootstrap SE rather than inherit the cell one.
    assert res["placebo"] is not None
    assert "placebo_se_boot" in res and "placebo_t_boot" in res


def test_matching_carries_its_own_placebo():
    # The matching spec exists to fix selection on pre-growth, so the design's
    # kill criterion has to apply to it: same matched controls, same reverse
    # long difference as the headline placebos.
    obs, treated = _matched_panel()
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    res = did._matched_att(
        units, [2023], years, ymap, treated, band=0.05, pre_span=2, min_controls=5, min_treated=4
    )
    assert res["placebo"] is not None
    # Flat pre-period by construction: the matched placebo must be zero, and a
    # non-zero one here would be the estimator manufacturing a pre-trend.
    assert res["placebo"]["att"] == pytest.approx(0.0)
    assert res["placebo"]["cells"] >= 1


@needs_evaluation
def test_marketwise_matching_prices_each_market_against_its_own_stratum():
    """The brief asked for the caliper market by market, not at the cohort median.

    Cohort-median matching gives every control one band around the cohort's
    middle, so a market at the edge of its cohort's pre-growth distribution is
    priced against a counterfactual from the centre. Doing it market by market —
    bins of width `band`, controls only from the treated market's own bin — moves
    the register's estimate by less than a point at every band and passes all
    three placebos, which is the answer the open item was waiting for.
    """
    import json

    data = json.loads((ROOT / "artifacts" / "zmrt_national.json").read_text())
    sens = data["register_quarterly"]["sensitivity"]
    market = sens["full"]["matching_marketwise"]

    assert set(market) == {"0.1", "0.2", "0.4"}
    assert market["0.2"]["pct"] == -7.04
    assert market["0.2"]["t"] == -14.08
    # Narrowing the bins costs treated markets rather than making them
    # comparable, and the count says how many: at a tenth of a log point 115
    # treated markets have no stratum with three controls in it.
    assert market["0.1"]["treated_dropped"] == 115
    assert market["0.1"]["treated_dropped"] > market["0.2"]["treated_dropped"]
    assert market["0.2"]["treated_dropped"] > market["0.4"]["treated_dropped"]
    # A bin floor of three is the thinnest a comparison gets, and it is reported.
    assert {m["min_controls"] for m in market.values()} == {3}

    # Every band passes its own pre-trend placebo, and the estimate stays within
    # a point of the cohort-median version at the same band.
    for band, row in market.items():
        assert abs(row["placebo"]["t"]) < 1.96
        assert row["pct"] < 0
        median = sens["full"]["matching"][band]
        if "error" not in median:
            assert abs(row["pct"] - median["pct"]) < 1.0

    # Balanced sample: same conclusion, thinner strata.
    bal = sens["balanced"]["matching_marketwise"]
    assert bal["0.2"]["pct"] == -7.74
    for row in bal.values():
        assert abs(row["placebo"]["t"]) < 1.96


def test_matching_placebo_detects_a_diverging_control_group():
    # Treated rise faster than the *matched* controls before treatment. The
    # matched estimate stays negative, so only the placebo can catch it.
    obs = []
    tr, ctrl = _codes(0, 4), _codes(10, 6)
    for y in (2019, 2020, 2021, 2022, 2023, 2024):
        for code in tr:
            obs.append((code, y, min(0.05 * (y - 2019), 0.20) + (0.10 if y >= 2023 else 0.0)))
        for code in ctrl:
            obs.append((code, y, min(0.03 * (y - 2019), 0.12)))
    treated = {code: 2023 for code in tr}
    ymap = {(c, y): v for c, y, v in obs}
    years = sorted({y for _, y, _ in obs})
    units = sorted({c for c, _, _ in obs})
    res = did._matched_att(
        units, [2023], years, ymap, treated, band=0.40, pre_span=2, min_controls=5, min_treated=4
    )
    assert res["placebo"] is not None
    assert res["placebo"]["att"] > 0, "treated were rising faster: the placebo must say so"


@needs_evaluation
def test_register_persistence_is_estimated_not_assumed():
    """The last assumed parameter in the variance chain, measured from the data.

    The calibration needs to know how persistent a market's rent is. The estimate
    takes log rents, removes market and quarter effects by alternating demeaning,
    and looks at consecutive-quarter pairs in the window the cap does not touch
    (2019Q1-2024Q1). The residual autocorrelation is -0.006 with a clustered SE of
    0.02 over 6 056 pairs and 484 markets: white noise, so the register sits in the
    iid regime where both the derived SE and the market bootstrap are calibrated.

    Two-way demeaning biases lag-one autocorrelation downwards by roughly 1/T, so
    the estimate should be read as "indistinguishable from zero" rather than
    negative. The pin below is on the measurement, not on an interpretation.
    """
    artifact = ROOT / "artifacts" / "zmrt_national.json"
    data = json.loads(artifact.read_text())
    block = data["persistence"]
    assert block["rho_quarterly"] == -0.006
    assert block["se"] == 0.02
    assert block["pairs"] == 6056
    assert block["markets"] == 484
    assert block["quarters"] == 21
    # Near zero is the point: a fixed-effects panel is persistent in levels and
    # not in its residual, and only the residual is what the covariance argument
    # is about.
    assert abs(block["rho_quarterly"]) < 0.05
    assert abs(block["rho_quarterly"]) <= 2 * block["se"]


@needs_evaluation
def test_spillover_sensitivity_brackets_the_threat_it_names():
    """Neighbouring markets absorbing displaced demand would bias the ATT to zero.

    The design note's fifth threat is that non-ZMRT markets beside a capped one
    take its demand, so a next-door control is contaminated and the comparison
    shrinks. That is testable in the direction it predicts: if controls are
    contaminated, the *same-comarca* comparison comes out smaller in magnitude
    than the baseline and the clean (outside-comarca) one comes out larger.

    Measured on the register, it points the other way. The same-comarca ATT is
    -7.23% against the baseline's -6.83%, and the outside-comarca ATT is -7.17%,
    so the next-door comparison is the *largest* of the three and contamination
    is not inflating the controls. The outside-comarca row is the weakest
    evidence of the three — its thinnest cell has 10 controls against the
    baseline's 42 — which is why the whole point of reporting the pair is that
    neither alone would settle it.

    The within-comarca fixed-effects version (the Catalan Design D specification)
    agrees: absorbing comarca-by-quarter shocks moves the TWFE coefficient from
    -5.79% to -5.73%, on 26 comarcas that contain both treated and untreated
    markets.
    """
    import json

    artifact = ROOT / "artifacts" / "zmrt_national.json"
    data = json.loads(artifact.read_text())
    block = data["register_quarterly"]

    spill = block["sensitivity"]["full"]["spillover"]
    assert spill["baseline"]["pct"] == -6.83
    assert spill["same"]["pct"] == -7.23
    assert spill["outside"]["pct"] == -7.17
    # The threat predicts the same-comarca comparison is the *smallest* in
    # magnitude. It is the largest, which is the whole finding.
    assert abs(spill["same"]["att"]) > abs(spill["baseline"]["att"])
    assert spill["same"]["scopes"] == ["comarca:same"]
    # The clean comparison rests on a much thinner pool, and says so.
    assert spill["baseline"]["min_controls"] == 42
    assert spill["outside"]["min_controls"] == 10

    # In the balanced sample the outside-comarca pool cannot clear the floor at
    # all, so that row falls back to all controls and equals the baseline: it is
    # a disclosure that the check could not run there, not a result.
    balanced = block["sensitivity"]["balanced"]["spillover"]
    assert balanced["outside"]["scopes"] == ["all"]
    assert balanced["outside"]["pct"] == balanced["baseline"]["pct"]

    comarca = block["twfe_comarca"]
    assert comarca["pct"] == -5.73
    assert comarca["t"] == -8.01
    assert comarca["mixed_comarcas"] == 26
    assert comarca["treated_in_mixed"] == 193


@needs_evaluation
def test_within_comarca_placebo_checks_the_pre_trend_the_pooled_one_cannot_see():
    """The local pre-trend, priced by the same FE structure as the estimate.

    Design D carries a within-comarca placebo; this harness used to report the
    pooled one only, so a pre-trend running through the comarca rather than the
    market was invisible to it. The placebo now runs the identical fit on
    pre-treatment quarters with the cap dated four quarters early and only the
    first wave flagged.

    It passes at 5% and, more usefully, fails in the safe direction: the fake
    coefficient is *positive* (+1.12%, t 1.77), so the local pre-trend would
    attenuate a negative ATT rather than manufacture one. t 1.77 is close to the
    threshold and is the weakest residual in the register block — reported, not
    rounded into a pass.

    The independent check is the group-time placebo cell that dates the same
    cohort four quarters early: it lands on +2.65% with SE 1.49%, i.e. t 1.77.
    Two different estimators, same t, which is what makes this a measurement
    rather than a reassuring number.
    """
    import json

    data = json.loads((ROOT / "artifacts" / "zmrt_national.json").read_text())
    block = data["register_quarterly"]
    placebo = block["twfe_comarca_placebo"]

    assert placebo["pct"] == 1.12
    assert placebo["t"] == 1.77
    # The fake date is four quarters before the real first wave, and the sample
    # stops at the real one.
    assert placebo["true_first_wave"] - placebo["placebo_date"] == 4
    assert placebo["n_obs"] < block["twfe_comarca"]["n_obs"]

    # A pre-trend in the safe direction cannot produce the headline.
    assert placebo["beta"] > 0 > block["twfe_comarca"]["beta"]
    assert abs(placebo["t"]) < 1.96

    # The group-time placebo cell at the same fake date agrees on the t.
    cell = next(
        c for c in block["placebos"] if c["g"] == placebo["true_first_wave"] and c["k"] == -4
    )
    assert round(cell["att"] / cell["se"], 2) == placebo["t"]

    # Balanced sample: same conclusion, thinner.
    bal = block["balanced"]["twfe_comarca_placebo"]
    assert bal["pct"] == 1.09
    assert abs(bal["t"]) < 1.96


@pytest.mark.parametrize(
    "boe, effective, entries, partial",
    [
        ("2025-1721", "2025-01-31", 1, 0),
        ("2025-8636", "2025-05-01", 4, 0),
        ("2025-15728", "2025-07-30", 24, 1),
        ("2025-21901", "2025-10-31", 4, 1),
        ("2026-2448", "2026-02-03", 3, 0),
        ("2026-9175", "2026-04-28", 3, 0),
        ("2026-16532", "2026-07-30", 8, 6),
        ("2026-23088", "2026-11-04", 3, 0),
    ],
)
def test_parse_official_boe_table_excerpts(boe, effective, entries, partial):
    date, municipalities = zmrt._resolution(ROOT / "tests/fixtures/zmrt_boe" / f"BOE-A-{boe}.xml")
    assert date.isoformat() == effective
    assert len(municipalities) == entries
    assert sum(scope is not None for _, _, scope in municipalities) == partial
    if boe == "2026-16532":
        assert [scope for _, name, scope in municipalities if name == "Llanes"] == [
            "núcleo urbano de Llanes y núcleo de Posada de Llanes",
            "núcleos de Nueva, Poo, Barro y Celorio",
        ]


def test_link_only_erratum_is_not_a_new_designation():
    assert all(bid != "BOE-A-2025-20246" for bid, _ in zmrt.ALL_RESOLUTIONS)
    correction = ROOT / "tests/fixtures/zmrt_boe/BOE-A-2025-20246.xml"
    with pytest.raises(ValueError, match="effective-date clause"):
        zmrt.parse_resolution(correction)


def test_bilingual_name_matching_refuses_conflicting_candidates():
    ref = {"31088": ("Noáin (Valle de Elorz)/Noain (Elortzibar)", "Navarra")}
    assert zmrt.match_names(["Valle de Elorz/Elortzibar"], ref, "Navarra")[0][0] == "31088"
    ref = {"1": ("Ala", "X"), "2": ("Beta", "X")}
    with pytest.raises(ValueError, match="unresolved names"):
        zmrt.match_names(["Ala/Beta"], ref, "test")


def test_partial_scope_cannot_flow_into_the_estimator_register():
    table = zmrt.pa.table({"partial_scope": [[], ["District 2"]]})
    with pytest.raises(SystemExit, match="explicit estimator policy"):
        zmrt._require_whole_municipalities(table)


@pytest.fixture
def register_cli(tmp_path, monkeypatch):
    boe_dir = tmp_path / "boe"
    boe_dir.mkdir()
    sources = {}
    for boe, name, publication in (
        ("BOE-A-2024-5214", "Abrera", "20240315"),
        ("BOE-A-2024-20576", "Begues", "20241009"),
    ):
        src = boe_dir / f"{boe}.xml"
        src.write_text(
            f"<documento><fecha_publicacion>{publication}</fecha_publicacion><texto>"
            "<p>surtirá efectos desde el día siguiente</p><table>"
            "<tr><th>Comunidad autónoma</th><th>Municipios</th></tr>"
            f"<tr><td>Cataluña</td><td>{name}</td></tr></table></texto></documento>",
            encoding="utf-8",
        )
        sources[boe] = src
    extra = "BOE-A-2025-21901"
    (boe_dir / f"{extra}.xml").write_text(
        "<documento><fecha_publicacion>20251030</fecha_publicacion><texto>"
        "<p>surtirá efectos desde el día siguiente</p><table>"
        "<tr><th>Comunidad autónoma</th><th>Municipios</th></tr>"
        "<tr><td>País Vasco</td><td>Vitoria-Gasteiz, excepto la zona rural</td></tr>"
        "</table></texto></documento>",
        encoding="utf-8",
    )
    output = tmp_path / "zmrt_municipios.parquet"
    ref = {"08001": ("Abrera", "Cataluña"), "08020": ("Begues", "Cataluña")}
    ref["01059"] = ("Vitoria-Gasteiz", "País Vasco")
    zmrt.pq.write_table(
        zmrt.pa.table({"codi": ["08001", "08020"], "wave": [1, 2]}),
        tmp_path / "catalonia_rent_control.parquet",
    )
    monkeypatch.setattr(zmrt, "PINNED_CATALONIA", sources)
    monkeypatch.setattr(zmrt, "ALL_RESOLUTIONS", [(bid, "") for bid in (*sources, extra)])
    monkeypatch.setattr(zmrt, "PROCESSED", tmp_path)
    monkeypatch.setattr(zmrt, "OUT_PARQUET", output)
    monkeypatch.setattr(zmrt, "load_muni_reference", lambda: ref)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["fetch_zmrt_national.py", *map(str, args)])
        zmrt.main()

    return run, boe_dir, output


def test_fetch_default_builds_only_the_existing_estimator_snapshot(register_cli):
    run, _, output = register_cli
    run()  # exact CLI used by make fetch
    table = zmrt.pq.read_table(output)
    assert table.column_names == ["codigo", "municipio", "ccaa", "trimestre", "boe_id"]
    assert table["codigo"].to_pylist() == ["08001", "08020"]
    assert table["trimestre"].to_pylist() == ["2024Q1", "2024Q4"]
    run("--check")
    zmrt.pq.write_table(table.slice(0, 1), output)
    before = output.read_bytes()
    with pytest.raises(SystemExit, match="snapshot differs"):
        run("--check")
    assert output.read_bytes() == before


def test_expanded_register_preserves_partial_scope_without_touching_pins(register_cli):
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    scratch = boe_dir / "candidate.parquet"
    scratch.hardlink_to(output)
    run("--boe-dir", boe_dir, "--output", scratch)
    assert output.read_bytes() == before
    result = zmrt.pq.read_table(scratch).to_pylist()
    assert [(r["codigo"], r["partial_scope"]) for r in result] == [
        ("08001", []),
        ("08020", []),
        ("01059", ["excepto la zona rural"]),
    ]
    assert result[-1]["effective_date"] == "2025-10-31"
    with pytest.raises(SystemExit) as exc:
        run("--boe-dir", boe_dir, "--output", output)
    assert exc.value.code == 2
    run("--boe-dir", boe_dir, "--check")
    assert output.read_bytes() == before


def _reference_path(boe_dir):
    return boe_dir.parent / "catalonia_rent_control.parquet"


@pytest.mark.parametrize("args", [[], ["--offline"], ["--check"]])
def test_wave_crosscheck_required_refuses_without_reference(register_cli, args):
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    _reference_path(boe_dir).unlink()
    with pytest.raises(SystemExit, match="catalonia_rent_control.parquet") as exc:
        run(*args)
    assert "fetch_catalonia_rent_control" in str(exc.value)
    assert output.read_bytes() == before


@pytest.mark.parametrize("args", [[], ["--offline"], ["--check"]])
def test_wave_crosscheck_required_creates_no_output_without_reference(register_cli, args):
    run, boe_dir, output = register_cli
    _reference_path(boe_dir).unlink()
    assert not output.exists()
    with pytest.raises(SystemExit, match="catalonia_rent_control.parquet"):
        run(*args)
    assert not output.exists()


def test_wave_crosscheck_scratch_reports_skip_without_reference(register_cli, capsys):
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    _reference_path(boe_dir).unlink()
    scratch = boe_dir / "candidate.parquet"
    run("--boe-dir", boe_dir, "--output", scratch)
    assert "crosscheck skipped" in capsys.readouterr().out
    # The partial scope stays in the scratch register; estimator bytes unchanged.
    result = zmrt.pq.read_table(scratch).to_pylist()
    assert [(r["codigo"], r["partial_scope"]) for r in result] == [
        ("08001", []),
        ("08020", []),
        ("01059", ["excepto la zona rural"]),
    ]
    assert output.read_bytes() == before
    run("--boe-dir", boe_dir, "--check")
    assert "crosscheck skipped" in capsys.readouterr().out
    assert output.read_bytes() == before


def test_wave_crosscheck_mismatched_reference_refuses_writes(register_cli):
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    scratch = boe_dir / "candidate.parquet"
    scratch.hardlink_to(output)
    scratch_before = scratch.read_bytes()
    # Same counts, swapped wave assignments.
    zmrt.pq.write_table(
        zmrt.pa.table({"codi": ["08001", "08020"], "wave": [2, 1]}),
        _reference_path(boe_dir),
    )
    with pytest.raises(SystemExit, match="wave codes differ"):
        run()
    assert output.read_bytes() == before
    with pytest.raises(SystemExit, match="wave codes differ"):
        run("--boe-dir", boe_dir, "--output", scratch)
    assert output.read_bytes() == before
    assert scratch.read_bytes() == scratch_before
    with pytest.raises(SystemExit, match="wave codes differ"):
        run("--boe-dir", boe_dir, "--check")
    assert output.read_bytes() == before


def test_wave_crosscheck_malformed_reference_is_not_ignored(register_cli):
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    _reference_path(boe_dir).write_bytes(b"not a parquet file")
    with pytest.raises(zmrt.pa.ArrowInvalid):
        run()
    assert output.read_bytes() == before
    # Scratch mode reads the same reference and must fail the same way.
    scratch = boe_dir / "candidate.parquet"
    with pytest.raises(zmrt.pa.ArrowInvalid):
        run("--boe-dir", boe_dir, "--output", scratch)
    assert not scratch.exists()
    with pytest.raises(zmrt.pa.ArrowInvalid):
        run("--boe-dir", boe_dir, "--check")
    assert output.read_bytes() == before


def test_wave_crosscheck_scratch_propagates_stat_errors(register_cli, monkeypatch):
    # A failed metadata lookup (permission/I/O) must not be treated as a
    # missing reference: stat is mocked to fail only for the reference path.
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    ref_path = _reference_path(boe_dir)
    real_stat = Path.stat

    def fake_stat(self, *args, **kwargs):
        if self == ref_path:
            raise PermissionError("mocked I/O error")
        return real_stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", fake_stat)
    scratch = boe_dir / "candidate.parquet"
    with pytest.raises(PermissionError, match="mocked I/O error"):
        run("--boe-dir", boe_dir, "--output", scratch)
    assert not scratch.exists()
    assert output.read_bytes() == before


def test_wave_crosscheck_scratch_refuses_dangling_reference_symlink(register_cli, capsys):
    # A dangling symlink fails stat with FileNotFoundError like a missing
    # file, but lexists sees it: refused, never reported as a skipped check.
    run, boe_dir, output = register_cli
    run()
    before = output.read_bytes()
    ref_path = _reference_path(boe_dir)
    ref_path.unlink()
    ref_path.symlink_to(boe_dir / "nonexistent.parquet")
    scratch = boe_dir / "candidate.parquet"
    with pytest.raises(SystemExit, match="dangling symlink"):
        run("--boe-dir", boe_dir, "--output", scratch)
    assert "crosscheck skipped" not in capsys.readouterr().out
    assert not scratch.exists()
    assert output.read_bytes() == before
