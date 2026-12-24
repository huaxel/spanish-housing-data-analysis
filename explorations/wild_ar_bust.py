"""Wild-bootstrap-calibrated AR set for the bust-spec IV (one-off calibration).

Answers whether the bust-era tau (+0.46) survives AR inference once the
critical value is bootstrapped instead of the F<10 placeholder (covers
zero) or the optimistic F(1,G-1) approximation (excludes zero).
Writes artifacts/wild_ar_bust.json.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from iv_migration import build  # noqa: E402

from spanish_housing import ols  # noqa: E402
from spanish_housing.data_paths import ROOT  # noqa: E402
from spanish_housing.wild_fast import wild_ar_ci_fast  # noqa: E402


def main() -> None:
    y, d, w, z, cl, _rows = build(None, 2002, 2013)
    out = wild_ar_ci_fast(y, d, w, z, cl, lo=-2.0, hi=5.0, steps=29, reps=299, seed=20261007)
    out["spec"] = "bust_2002_2013"
    out["_meta"] = ols.model_meta(
        __file__,
        [
            "data/processed/marts.duckdb",
            "artifacts/bartik_predicted.json",
            "explorations/iv_migration.py",
        ],
    )
    out["_meta"]["wild_fast_sha"] = ols.sha_file(
        str(ROOT / "src" / "spanish_housing" / "wild_fast.py")
    )
    (ROOT / "artifacts" / "wild_ar_bust.json").write_text(
        json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(json.dumps({k: out[k] for k in ("spec", "set", "reps", "seed")}, indent=1))


if __name__ == "__main__":
    main()
