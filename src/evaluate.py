"""Grade every AI-extracted number against the XBRL answer key, and test checks that need no answer key.

A number is correct if it is within 0.1% (or 0.5m) of what the company reported.
'Traceable' means the number, as the model says it was printed, really appears in the statements:
a check a bank can run on every memo in production, where there is no answer key.
"""
import json
import re
from pathlib import Path

import pandas as pd

from extract import DICTIONARY, OUT as EXT, RAW, ROOT

SCALE = {"thousands": 1e-3, "millions": 1, "billions": 1e3, "units": 1e-6}
ALWAYS_POSITIVE = {"interest_expense", "capex", "depreciation_amortization"}
RES = ROOT / "outputs" / "evaluation"
RES.mkdir(parents=True, exist_ok=True)


def to_number(printed):
    if printed is None:
        return None
    s = printed.replace("$", "").replace(",", "").replace(" ", "").replace("—", "").replace("–", "-")
    neg = s.startswith("(") or s.startswith("-")
    s = s.strip("()-")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def norm_text(t):
    return re.sub(r"[\s$]", "", t)


def load_key():
    """XBRL answer key with reviewed corrections (data/answer_key_review.csv, one reason per change)."""
    key = pd.read_csv(ROOT / "data" / "answer_key.csv").set_index("ticker")
    key = key.astype({f: object for f in DICTIONARY})
    for r in pd.read_csv(ROOT / "data" / "answer_key_review.csv").itertuples():
        key.at[r.ticker, r.field] = r.expected if r.expected in ("blank", "exclude") else float(r.expected)
        key.at[r.ticker, r.field + "_tag"] = "reviewed"
    return key


def main(ext_dir=EXT, tag=""):
    key = load_key()
    rows, calls = [], []
    for f in sorted(Path(ext_dir).glob("*.json")):
        rec = json.loads(f.read_text())
        d, t = rec["data"], rec["ticker"]
        text = norm_text((RAW / t / "statements.txt").read_text())
        calls.append(dict(model=rec["model"], ticker=t, cost_usd=rec["cost_usd"], latency_s=rec["latency_s"],
                          input_tokens=rec["input_tokens"], output_tokens=rec["output_tokens"]))
        for field in DICTIONARY:
            item = d.get(field) or {}
            printed = item.get("value_as_printed")
            v = to_number(printed)
            ai = None if v is None else v * SCALE.get(item.get("units") or d.get("units"), 1)
            truth = key.at[t, field]
            if field in ALWAYS_POSITIVE and ai is not None:
                ai = abs(ai)
            traceable = printed is not None and norm_text(printed.strip("()-")) in text
            graded = truth != "exclude" and not (isinstance(truth, float) and pd.isna(truth))
            if not graded:
                outcome = "not graded"
            elif truth == "blank":
                outcome = "correct" if ai is None else "wrong number"
            elif ai is None:
                outcome = "left blank"
            else:
                truth = abs(truth) if field in ALWAYS_POSITIVE else truth
                outcome = "correct" if abs(ai - truth) <= max(0.5, 0.001 * abs(truth)) else "wrong number"
            correct = outcome == "correct"
            rows.append(dict(model=rec["model"], ticker=t, field=field, printed=printed, ai_musd=ai, truth_musd=truth,
                             source_line=item.get("source_line"), graded=graded, correct=correct, outcome=outcome,
                             traceable=traceable, xbrl_tag=key.at[t, field + "_tag"]))
    res = pd.DataFrame(rows)
    res.to_csv(RES / f"field_results{tag}.csv", index=False)
    pd.DataFrame(calls).to_csv(RES / f"calls{tag}.csv", index=False)

    g = res[res.graded]
    acc = g.groupby("model").agg(graded=("correct", "size"), correct=("correct", "sum"))
    acc["accuracy"] = acc.correct / acc.graded
    acc["wrong_numbers"] = g[g.outcome == "wrong number"].groupby("model").size()
    acc["left_blank"] = g[g.outcome == "left blank"].groupby("model").size()
    acc = acc.fillna(0)
    acc["untraceable_numbers"] = res.groupby("model").apply(lambda x: (~x.traceable & x.printed.notna()).sum())
    acc["companies_all_correct"] = g.groupby(["model", "ticker"]).correct.all().groupby("model").sum()
    cost = pd.DataFrame(calls).groupby("model").agg(cost_per_company=("cost_usd", "mean"), latency_s=("latency_s", "mean"))
    summary = acc.join(cost)
    summary.to_csv(RES / f"model_comparison{tag}.csv")
    print(summary.round(4).to_string())
    print(g.groupby(["field", "model"]).correct.mean().unstack().round(2).to_string())
    wrong = g[~g.correct].sort_values(["ticker", "field", "model"])
    wrong.to_csv(RES / f"errors_for_review{tag}.csv", index=False)
    return res, summary
    print(len(wrong), "wrong values to review")


if __name__ == "__main__":
    import sys
    main(*(sys.argv[1:3] if len(sys.argv) > 2 else []))
