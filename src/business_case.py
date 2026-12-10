"""Business case: is an AI credit-memo assistant worth building for a corporate credit team?

Measured in this project: AI cost per memo, values and quotes sent to the analyst for checking.
Assumed (sourced where possible, all varied in the sensitivity): volume, hours per memo, share of time saved,
analyst cost, build and running cost. Also sizes a pilot with a control group to measure the real time saved.
"""
import json
from math import ceil
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "outputs" / "evaluation"
OUT = ROOT / "outputs" / "business_case"
OUT.mkdir(parents=True, exist_ok=True)

# Measured
routing = pd.read_csv(RES / "routing_holdout.csv").set_index("setup")
ai_extract_cost = routing.at["Haiku first, Sonnet if a check fails", "cost_per_100_memos"] / 100
values_flagged = routing.at["Haiku first, Sonnet if a check fails", "values_sent_to_analyst"] / routing.iloc[0]["companies"]
memo_checks = RES / "memo_checks.csv"
if memo_checks.exists():
    m = pd.read_csv(memo_checks)
    ai_memo_cost, quotes_flagged = m.memo_cost_usd.mean(), (m.quotes - m.quotes_found).mean()
else:  # placeholder until the memo step has run
    ai_memo_cost, quotes_flagged = 0.10, 1.0

# Assumptions: (low, base, high)
A = {
    "memos_per_year": (1000, 2000, 4000),           # team of ~20 analysts, ~2 memos a week each (base)
    "hours_per_memo": (5, 10, 20),                  # 5-hour credit review (Besmartee); 25-40h underwriting for 19% of lenders (Abrigo)
    "time_saved_share": (0.20, 0.35, 0.50),         # 'up to 50%' (S&P Global PoCs); 50% at Deutsche Bank (McKinsey); 40-60% time to decision (BCG)
    "analyst_cost_per_hour": (50, 64, 90),          # $86,170 salary (O*NET) x 1.3 on-costs / 1,750 hours = $64
    "build_cost": (450_000, 300_000, 200_000),      # one-off: ~2 engineers + 1 credit expert for 6 months (worst case first)
    "run_cost_per_year": (200_000, 120_000, 80_000),  # maintenance, monitoring, model-risk validation (worst case first)
    "ai_cost_multiplier": (10, 1, 1),                 # AI usage cost per memo vs measured (10x: longer filings, more models)
}
MIN_PER_CHECK = 5  # analyst minutes to check one flagged value or quote


def case(p):
    hours_saved = p["memos_per_year"] * p["hours_per_memo"] * p["time_saved_share"]
    check_hours = p["memos_per_year"] * (values_flagged + quotes_flagged) * MIN_PER_CHECK / 60
    gross = (hours_saved - check_hours) * p["analyst_cost_per_hour"]
    ai = p["memos_per_year"] * (ai_extract_cost + ai_memo_cost) * p["ai_cost_multiplier"]
    net = gross - ai - p["run_cost_per_year"]
    return dict(hours_saved=hours_saved, check_hours=check_hours, analyst_value=gross, ai_usage_cost=ai,
                run_cost=p["run_cost_per_year"], net_benefit_per_year=net,
                fte_released=(hours_saved - check_hours) / 1750,
                payback_months=12 * p["build_cost"] / net if net > 0 else None,
                three_year_value=3 * net - p["build_cost"])


def main():
    base = {k: v[1] for k, v in A.items()}
    scen = pd.DataFrame({name: case({k: v[i] for k, v in A.items()}) for i, name in enumerate(["low", "base", "high"])})
    scen.to_csv(OUT / "scenarios.csv")

    # Sensitivity: move one assumption at a time to its low / high value
    sens = []
    for k, (lo, _, hi) in A.items():
        sens.append(dict(assumption=k, low=case({**base, k: lo})["three_year_value"],
                         high=case({**base, k: hi})["three_year_value"]))
    sens = pd.DataFrame(sens)
    sens["range"] = (sens.high - sens.low).abs()
    sens = sens.sort_values("range")
    sens.to_csv(OUT / "sensitivity.csv", index=False)

    names = {"memos_per_year": "Memos a year (1k / 4k)", "hours_per_memo": "Analyst hours per memo (5 / 20)",
             "time_saved_share": "Share of time saved (20% / 50%)", "analyst_cost_per_hour": "Analyst cost per hour (\\$50 / \\$90)",
             "build_cost": "Build cost (\\$450k / \\$200k)", "run_cost_per_year": "Running cost a year (\\$200k / \\$80k)",
             "ai_cost_multiplier": "AI usage cost (10x measured / measured)"}
    b = case(base)["three_year_value"] / 1e6
    fig, ax = plt.subplots(figsize=(8, 3.8))
    for i, r in enumerate(sens.itertuples()):
        lo, hi = sorted([r.low / 1e6, r.high / 1e6])
        ax.barh(i, hi - lo, left=lo, color="#4C72B0")
    ax.axvline(b, color="black", lw=1)
    ax.axvline(0, color="#C44E52", lw=1, ls="--")
    ax.set_yticks(range(len(sens)), [names[a] for a in sens.assumption], fontsize=8)
    ax.set_xlabel("3-year net value, \\$ millions (black line = base case; red = break-even)")
    ax.set_title("What decides the business case: time saved per memo, not AI usage cost", fontsize=10)
    fig.tight_layout()
    fig.savefig(OUT / "sensitivity.png", dpi=160)
    plt.close(fig)

    # Pilot sizing: memos per arm to detect a 25% cut in hours per memo (two-sided 5%, power 80%)
    cv, effect = 0.5, 0.25  # hours per memo vary by about +/-50% across deals (assumption)
    n_per_arm = ceil(2 * (1.96 + 0.8416) ** 2 * (cv / effect) ** 2)

    s = dict(measured=dict(ai_cost_per_memo=round(ai_extract_cost + ai_memo_cost, 4), values_flagged_per_memo=round(values_flagged, 2),
                           quotes_flagged_per_memo=round(quotes_flagged, 2), memo_step_measured=memo_checks.exists()),
             base_case={k: (round(v, 1) if isinstance(v, float) else v) for k, v in case(base).items()},
             breakeven_time_saved_share=None, pilot_memos_per_arm=n_per_arm)
    # time saved share needed to break even over 3 years (other assumptions at base)
    for share in [x / 1000 for x in range(1, 500)]:
        if case({**base, "time_saved_share": share})["three_year_value"] >= 0:
            s["breakeven_time_saved_share"] = share
            break
    (OUT / "summary.json").write_text(json.dumps(s, indent=2, default=float))
    print(scen.round(1).to_string())
    print(json.dumps(s, indent=2, default=float))


if __name__ == "__main__":
    main()
