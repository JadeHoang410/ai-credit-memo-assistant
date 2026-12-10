"""Step 1 of the memo: AI reads the financial statements and fills the credit team's data sheet.

Each model gets the same statements and the same data dictionary, and must return each number
exactly as printed with the line it came from, so every number can be traced and checked.
Run for three model sizes; results are graded in evaluate.py.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
# v1 asked for one unit per company; evaluation found Lumen prints statements in different units, so v2 asks per number
OUT = ROOT / "outputs" / "extractions_v2"
OUT.mkdir(parents=True, exist_ok=True)

PRICES = {  # USD per million tokens (input, output), Claude API list prices, Dec 2026
    "claude-haiku-5-5": (0.10, 0.50),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-opus-5-5": (4.00, 20.00),
}

DICTIONARY = {
    "revenue": "Total revenues or net sales for the latest fiscal year (the top line)",
    "operating_income": "Operating income (loss) / operating profit as presented in the income statement; null if the statement has no such line",
    "interest_expense": "Interest expense (gross, not net of interest income), positive number",
    "net_income": "Net income (loss) attributable to the company, excluding noncontrolling interests",
    "depreciation_amortization": "Total depreciation and amortization from the cash flow statement, positive number",
    "operating_cash_flow": "Net cash provided by (used in) operating activities",
    "capex": "Capital expenditures: purchases of property, plant and equipment, positive number",
    "cash": "Cash and cash equivalents on the balance sheet (exclude restricted cash and short-term investments)",
    "total_assets": "Total assets",
    "total_equity": "Total shareholders' equity attributable to the company, excluding noncontrolling interests",
    "long_term_debt": "Long-term debt on the balance sheet excluding the current portion (exclude operating lease liabilities)",
}

SYSTEM = ("You are a credit analyst's assistant. You fill a data sheet from a company's financial statements. "
          "Use only the statements provided. Report each number exactly as printed in the statements, for the latest "
          "fiscal year, and name the line it came from. If a line is not presented, return null; never estimate or "
          "add up lines yourself.")

FIELD_SCHEMA = {
    "type": "object",
    "properties": {
        "value_as_printed": {"type": ["string", "null"], "description": "The number exactly as printed, e.g. '(1,234)' or '15,524'"},
        "units": {"type": "string", "enum": ["thousands", "millions", "billions", "units"],
                  "description": "Units of THIS statement's header (statements in one filing can differ)"},
        "sign": {"type": "string", "enum": ["positive", "negative"], "description": "Economic sign: negative for losses or outflows reported as such"},
        "source_line": {"type": ["string", "null"], "description": "Line label as printed"},
        "statement": {"type": ["string", "null"], "enum": ["income statement", "balance sheet", "cash flow statement", None]},
    },
    "required": ["value_as_printed", "units", "sign", "source_line", "statement"],
}
TOOL = {
    "name": "record_financials",
    "description": "Record the data sheet for this company.",
    "input_schema": {
        "type": "object",
        "properties": {
            "fiscal_year_end": {"type": "string", "description": "YYYY-MM-DD"},
            **{f: {**FIELD_SCHEMA, "description": d} for f, d in DICTIONARY.items()},
        },
        "required": ["fiscal_year_end", *DICTIONARY],
    },
}


def client():
    env = ROOT / ".env"
    if env.exists() and "ANTHROPIC_API_KEY" not in os.environ:
        for line in env.read_text().splitlines():
            k, _, v = line.partition("=")
            os.environ[k.strip()] = v.strip()
    return anthropic.Anthropic(max_retries=5)


def extract(c, model, ticker):
    path = OUT / f"{model}__{ticker}.json"
    if path.exists():
        return json.loads(path.read_text())
    statements = (RAW / ticker / "statements.txt").read_text()
    t0 = time.time()
    kw = dict(model=model, max_tokens=8000, system=SYSTEM, tools=[TOOL],
              messages=[{"role": "user", "content": f"<financial_statements>\n{statements}\n</financial_statements>\n\n"
                                                    "Fill the data sheet by calling record_financials."}])
    try:  # force the tool where the model allows it; larger models choose it themselves
        r = c.messages.create(**kw, tool_choice={"type": "tool", "name": "record_financials"})
    except anthropic.BadRequestError as e:
        if "tool_choice" not in str(e):
            raise
        r = c.messages.create(**kw)
    latency = time.time() - t0
    data = next(b.input for b in r.content if b.type == "tool_use")
    pin, pout = PRICES[model]
    rec = dict(model=model, ticker=ticker, data=data, input_tokens=r.usage.input_tokens,
               output_tokens=r.usage.output_tokens, latency_s=round(latency, 2),
               cost_usd=(r.usage.input_tokens * pin + r.usage.output_tokens * pout) / 1e6)
    path.write_text(json.dumps(rec, indent=2))
    return rec


def main(models=tuple(PRICES)):
    c = client()
    tickers = sorted(p.name for p in RAW.iterdir() if (p / "meta.json").exists())
    for m in models:
        with ThreadPoolExecutor(6) as ex:
            recs = list(ex.map(lambda t: extract(c, m, t), tickers))
        print(m, f"${sum(r['cost_usd'] for r in recs):.3f}", f"{sum(r['latency_s'] for r in recs) / len(recs):.1f}s avg")


if __name__ == "__main__":
    main(tuple(sys.argv[1:]) or tuple(PRICES))
