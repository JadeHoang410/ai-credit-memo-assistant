"""Small-model-first routing: is it as accurate as the large model, at a fraction of the cost?

Production has no answer key, so routing uses checks a bank can run on every memo:
1. Traceable: the number, as the model says it was printed, appears in the statements.
2. Label fits the definition: the line the model cites does not contradict the data dictionary
   (e.g. 'interest expense, net' when gross is asked for; 'depreciation' alone when D&A is asked for).
If any check fails, the company is re-run on a larger model. Anything still failing goes to an analyst.
"""
import json
import re
from pathlib import Path

import pandas as pd

from evaluate import RES

ROOT = Path(__file__).resolve().parent.parent

LABEL_RULES = {  # field: (pattern the label must NOT match, pattern it MUST match)
    "interest_expense": (r"\bnet\b(?! of (interest )?capitali[sz]ed)(?! of capitali[sz]ed)|income", r"interest|debt expense"),
    "depreciation_amortization": (None, r"depreciation.*amortization|amortization.*depreciation|d&a"),
    "long_term_debt": (r"operating lease", r"debt|borrowings|notes"),
    "net_income": (r"including noncontrolling|before", None),
    "total_equity": (r"including noncontrolling", None),
}


def label_ok(field, label):
    if label is None or field not in LABEL_RULES:
        return True
    bad, must = LABEL_RULES[field]
    label = label.lower()
    return not (bad and re.search(bad, label)) and not (must and not re.search(must, label))


def main(tickers_subset=None, tag="", models=("claude-sonnet-5-5", "claude-opus-5-5")):
    res = pd.read_csv(RES / "field_results_all.csv")
    if tickers_subset:
        res = res[res.ticker.isin(tickers_subset)]
    res = res[res.model.isin(["claude-haiku-5-5", *models])]
    calls = pd.read_csv(RES / "calls_all.csv")
    if tickers_subset:
        calls = calls[calls.ticker.isin(tickers_subset)]
    calls = calls.set_index(["model", "ticker"]).cost_usd
    res["check_failed"] = (~res.traceable & res.printed.notna()) | ~res.apply(
        lambda r: label_ok(r.field, r.source_line if isinstance(r.source_line, str) else None), axis=1)
    flags = res.groupby(["model", "ticker"]).check_failed.any()

    small, mids = "claude-haiku-5-5", list(models)
    tickers = sorted(res.ticker.unique())
    rows = []

    def score(pick, label):
        """pick: ticker -> model whose answers are used. Values still failing checks go to an analyst."""
        sel = pd.concat([res[(res.ticker == t) & (res.model == m)] for t, m in pick.items()])
        g = sel[sel.graded]
        # an analyst reviews every value that still fails a check, so those are not errors reaching the memo
        reaching = g[~g.check_failed]
        rows.append(dict(
            setup=label,
            accuracy_before_review=g.correct.mean(),
            wrong_numbers_before_review=int((g.outcome == "wrong number").sum()),
            values_sent_to_analyst=int(sel.check_failed.sum()),
            wrong_numbers_reaching_memo=int((reaching.outcome == "wrong number").sum()),
            cost_per_100_memos=100 * cost[label] / len(tickers),
        ))

    cost = {}
    for m in [small, *mids]:
        lbl = f"{m.split('-')[1].title()} only"
        cost[lbl] = calls.xs(m).sum()
        score({t: m for t in tickers}, lbl)
    for big in mids:
        lbl = f"Haiku first, {big.split('-')[1].title()} if a check fails"
        esc = [t for t in tickers if flags[(small, t)]]
        cost[lbl] = calls.xs(small).sum() + sum(calls[(big, t)] for t in esc)
        score({t: (big if t in esc else small) for t in tickers}, lbl)
        n_esc = len(esc)

    out = pd.DataFrame(rows)
    out.insert(0, "companies", len(tickers))
    out.to_csv(RES / f"routing{tag}.csv", index=False)
    print(out.round(4).to_string(index=False))
    # Do the checks catch Haiku's wrong numbers?
    h = res[(res.model == small) & res.graded]
    caught = h[(h.outcome == "wrong number")].check_failed
    false_alarms = h[(h.outcome == "correct")].check_failed.sum()
    summary = dict(companies_escalated=n_esc, companies=len(tickers),
                   haiku_wrong_numbers=int(len(caught)), caught_by_checks=int(caught.sum()),
                   correct_values_flagged=int(false_alarms))
    (RES / f"routing_summary{tag}.json").write_text(json.dumps(summary, indent=2))
    print(summary)
    return out, summary


if __name__ == "__main__":
    import sys
    sys.path.insert(0, str(ROOT / "src"))
    from download import HOLDOUT, TICKERS
    print("== Development set (checks written on these) ==")
    main(TICKERS, "_development")
    print("== Holdout (checks frozen) ==")
    main(HOLDOUT, "_holdout", ("claude-sonnet-5-5",))
