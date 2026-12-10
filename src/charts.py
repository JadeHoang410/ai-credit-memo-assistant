"""Chart: accuracy against cost for each setup, development set and holdout."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / "outputs" / "evaluation"


SHORT = {"Haiku only": "Haiku", "Sonnet only": "Sonnet", "Opus only": "Opus",
         "Haiku first, Sonnet if a check fails": "Haiku → Sonnet", "Haiku first, Opus if a check fails": "Haiku → Opus"}
OFFSET = {"Haiku only": (8, -3), "Sonnet only": (8, 6), "Opus only": (-20, 9),
          "Haiku first, Sonnet if a check fails": (-30, -15), "Haiku first, Opus if a check fails": (-40, -16)}


def main():
    fig, axes = plt.subplots(1, 2, figsize=(10, 4), sharey=True)
    colors = {"Haiku only": "#DD8452", "Sonnet only": "#4C72B0", "Opus only": "#8172B3",
              "Haiku first, Sonnet if a check fails": "#55A868", "Haiku first, Opus if a check fails": "#2F7D4A"}
    for ax, tag, title in [(axes[0], "_development", "30 companies (checks written here)"),
                           (axes[1], "_holdout", "15 new companies (checks frozen)")]:
        d = pd.read_csv(RES / f"routing{tag}.csv")
        for r in d.itertuples():
            ax.scatter(r.cost_per_100_memos, 100 * r.accuracy_before_review, s=90, color=colors[r.setup], zorder=3)
            ax.annotate(f"{SHORT[r.setup]}: {r.wrong_numbers_before_review} wrong",
                        (r.cost_per_100_memos, 100 * r.accuracy_before_review), fontsize=8,
                        xytext=OFFSET[r.setup], textcoords="offset points")
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("AI cost per 100 memos (\\$)")
        ax.set_xlim(-0.3, 8.5)
        ax.grid(alpha=0.3)
    axes[0].set_ylabel("Numbers correct (%)")
    axes[0].set_ylim(96.5, 100.7)
    fig.text(0.5, -0.02, "'Wrong' = wrong numbers before the analyst checks flagged values. "
             "Haiku → Sonnet: Haiku reads every filing; Sonnet re-reads only filings where a check fails.",
             ha="center", fontsize=8)
    fig.suptitle("Small model first, larger model only when a check fails: same accuracy, lower cost", fontsize=11)
    fig.tight_layout()
    fig.savefig(ROOT / "outputs" / "model_routing.png", dpi=160, bbox_inches="tight")


if __name__ == "__main__":
    main()
