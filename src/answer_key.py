"""Answer key: the numbers each company reported in XBRL for the same 10-K, in USD millions.

Only facts from the same filing (accession number) and the fiscal year end are used.
Where a company does not use a standard tag for a line, that field is left blank and not graded.
"""
import json
from datetime import date
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"

FIELDS = {  # field: (XBRL tags in order of preference, period type)
    "revenue": (["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                 "RevenueFromContractWithCustomerIncludingAssessedTax"], "duration"),
    "operating_income": (["OperatingIncomeLoss"], "duration"),
    "interest_expense": (["InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt"], "duration"),
    "net_income": (["NetIncomeLoss"], "duration"),
    "depreciation_amortization": (["DepreciationDepletionAndAmortization", "DepreciationAndAmortization",
                                   "DepreciationAmortizationAndAccretionNet"], "duration"),
    "operating_cash_flow": (["NetCashProvidedByUsedInOperatingActivities"], "duration"),
    "capex": (["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"], "duration"),
    "cash": (["CashAndCashEquivalentsAtCarryingValue"], "instant"),
    "total_assets": (["Assets"], "instant"),
    "total_equity": (["StockholdersEquity"], "instant"),
    "long_term_debt": (["LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"], "instant"),
}


def key_for(ticker):
    meta = json.loads((RAW / ticker / "meta.json").read_text())
    facts = json.loads((RAW / ticker / "companyfacts.json").read_text())["facts"].get("us-gaap", {})
    end = meta["period_end"]
    row = dict(ticker=ticker)
    for field, (tags, kind) in FIELDS.items():
        row[field], row[field + "_tag"] = None, None
        for tag in tags:
            for f in facts.get(tag, {}).get("units", {}).get("USD", []):
                if f.get("accn") != meta["accession"] or f["end"] != end:
                    continue
                if kind == "duration":
                    if "start" not in f:
                        continue
                    days = (date.fromisoformat(f["end"]) - date.fromisoformat(f["start"])).days
                    if not 350 <= days <= 380:
                        continue
                elif "start" in f:
                    continue
                if "segment" in f:  # company facts API only carries whole-company facts, but be safe
                    continue
                row[field], row[field + "_tag"] = f["val"] / 1e6, tag
                break
            if row[field] is not None:
                break
    return row


def main():
    tickers = sorted(p.name for p in RAW.iterdir() if (p / "meta.json").exists())
    key = pd.DataFrame([key_for(t) for t in tickers])
    key.to_csv(ROOT / "data" / "answer_key.csv", index=False)
    print(key[list(FIELDS)].notna().sum().to_string())


if __name__ == "__main__":
    main()
