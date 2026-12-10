"""Step 2: draft the credit memo. Numbers and ratios come from code; the AI writes only the risk narrative.

- Data sheet: routed extraction (Haiku first, Sonnet if a check fails), values that still fail a check marked for the analyst.
- Ratios: calculated in Python, never by the AI.
- Risks and liquidity: the AI must support every point with a verbatim quote from the 10-K.
  Every quote is checked against the filing text; a quote that is not found is marked for the analyst.
- The AI does not give a rating or a lending recommendation. That stays with the analyst.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
import pandas as pd

from extract import PRICES, RAW, client
from routing import label_ok

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "outputs" / "memos"
OUT.mkdir(parents=True, exist_ok=True)
RES = ROOT / "outputs" / "evaluation"
MODEL = "claude-sonnet-5-5"
LABELS = {
    "revenue": "Revenue", "operating_income": "Operating income", "depreciation_amortization": "Depreciation & amortization",
    "interest_expense": "Interest expense", "net_income": "Net income", "operating_cash_flow": "Operating cash flow",
    "capex": "Capital expenditure", "cash": "Cash", "total_assets": "Total assets", "total_equity": "Shareholders' equity",
    "long_term_debt": "Long-term debt (non-current)",
}

SYSTEM = ("You help a bank credit analyst draft the risk section of a credit memo on a corporate borrower. "
          "Write for a credit committee: plain, specific, no adjectives without evidence. Use only the 10-K extracts "
          "provided. Support every point with a short quote copied word for word from the extracts (one sentence or "
          "less). Do not give a credit rating or a lending recommendation: that is the analyst's decision.")

POINT = {"type": "object", "properties": {
    "point": {"type": "string", "description": "One sentence, specific to this company"},
    "why_it_matters_to_lenders": {"type": "string", "description": "One sentence on the effect on repayment capacity"},
    "quote": {"type": "string", "description": "Verbatim quote from the extracts that supports the point"},
    "source": {"type": "string", "enum": ["risk factors", "liquidity section"]}},
    "required": ["point", "why_it_matters_to_lenders", "quote", "source"]}
TOOL = {"name": "record_memo_section", "description": "Record the risk and liquidity section of the memo.",
        "input_schema": {"type": "object", "properties": {
            "business_in_one_line": {"type": "string"},
            "key_credit_risks": {"type": "array", "items": POINT, "minItems": 3, "maxItems": 5,
                                 "description": "The risks most likely to affect the ability to repay debt, most important first"},
            "liquidity_and_refinancing": {"type": "array", "items": POINT, "maxItems": 3,
                                          "description": "Debt maturities, credit facilities, covenants; empty if the extract has none"},
            "questions_for_management": {"type": "array", "items": {"type": "string"}, "minItems": 3, "maxItems": 3}},
            "required": ["business_in_one_line", "key_credit_risks", "liquidity_and_refinancing", "questions_for_management"]}}


def norm(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", "-").replace("–", "-")
    s = re.sub(r"[^a-z0-9%$.,'\"-]+", " ", s.lower())
    return re.sub(r" ([.,%])", r"\1", s).strip()  # HTML extraction leaves stray spaces before punctuation


def quote_found(quote, text_norm):
    q = norm(quote).strip(' ."')
    return len(q) > 15 and q in text_norm


def data_sheet(ticker):
    """Routed values: Haiku, or Sonnet if any Haiku value failed a check. Flag values still failing."""
    res = pd.read_csv(RES / "field_results_all.csv")
    res = res[res.ticker == ticker]
    fails = lambda r: (not r.traceable and isinstance(r.printed, str)) or not label_ok(r.field, r.source_line if isinstance(r.source_line, str) else None)
    h = res[res.model == "claude-haiku-5-5"]
    used = "claude-haiku-5-5" if not h.apply(fails, axis=1).any() else "claude-sonnet-5-5"
    rows = res[res.model == used].copy()
    rows["needs_analyst"] = rows.apply(fails, axis=1)
    return used, rows.set_index("field")


def ratios(d):
    v = lambda f: d.at[f, "ai_musd"] if f in d.index and pd.notna(d.at[f, "ai_musd"]) and not d.at[f, "needs_analyst"] else None
    ebitda = v("operating_income") + v("depreciation_amortization") if v("operating_income") is not None and v("depreciation_amortization") is not None else None
    debt, cash, intr = v("long_term_debt"), v("cash"), v("interest_expense")
    fcf = v("operating_cash_flow") - v("capex") if v("operating_cash_flow") is not None and v("capex") is not None else None
    out = {
        "EBITDA (operating income + D&A)": ebitda,
        "Net debt / EBITDA (x)": (debt - cash) / ebitda if None not in (debt, cash, ebitda) and ebitda > 0 else None,
        "EBITDA / interest (x)": ebitda / intr if None not in (ebitda, intr) and intr > 0 else None,
        "Free cash flow (operating cash flow - capex)": fcf,
        "Free cash flow / debt (%)": 100 * fcf / debt if None not in (fcf, debt) and debt > 0 else None,
        "Equity / assets (%)": 100 * v("total_equity") / v("total_assets") if None not in (v("total_equity"), v("total_assets")) else None,
    }
    flags = []
    if out["Net debt / EBITDA (x)"] is not None and out["Net debt / EBITDA (x)"] > 4:
        flags.append("Net debt above 4x EBITDA")
    if out["EBITDA / interest (x)"] is not None and out["EBITDA / interest (x)"] < 3:
        flags.append("EBITDA covers interest less than 3x")
    if fcf is not None and fcf < 0:
        flags.append("Negative free cash flow")
    if v("total_equity") is not None and v("total_equity") < 0:
        flags.append("Negative shareholders' equity")
    if ebitda is None:
        flags.append("EBITDA not calculated: an input needs the analyst")
    return out, flags


def draft(c, ticker):
    path = OUT / f"{ticker}.json"
    if path.exists():
        return json.loads(path.read_text())
    risks = (RAW / ticker / "risk_factors.txt").read_text()[:60000]
    liq = (RAW / ticker / "liquidity.txt").read_text()[:25000]
    msg = (f"<risk_factors>\n{risks}\n</risk_factors>\n<liquidity_section>\n{liq or '(not available)'}\n</liquidity_section>\n\n"
           "Draft the memo section by calling record_memo_section.")
    r = c.messages.create(model=MODEL, max_tokens=6000, system=SYSTEM, tools=[TOOL],
                          messages=[{"role": "user", "content": msg}])
    section = next(b.input for b in r.content if b.type == "tool_use")
    pin, pout = PRICES[MODEL]
    rec = dict(ticker=ticker, section=section, input_tokens=r.usage.input_tokens, output_tokens=r.usage.output_tokens,
               cost_usd=(r.usage.input_tokens * pin + r.usage.output_tokens * pout) / 1e6)
    path.write_text(json.dumps(rec, indent=2))
    return rec


def fmt(x, pct=False, mult=False):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "n/a"
    return f"{x:.1f}x" if mult else f"{x:.1f}%" if pct else f"{x:,.0f}"


def write_markdown(ticker, rec):
    meta = json.loads((RAW / ticker / "meta.json").read_text())
    used, d = data_sheet(ticker)
    rat, flags = ratios(d)
    src = norm((RAW / ticker / "risk_factors.txt").read_text() + " " + (RAW / ticker / "liquidity.txt").read_text())
    s = rec["section"]
    checks = []
    L = [f"# Credit memo draft: {meta['name']} ({ticker})",
         f"Fiscal year ended {meta['period_end']} · Source: [10-K]({meta['url']}) · Data sheet by {used} · Risk section by {MODEL}",
         "", "> **Draft for analyst review.** The AI does not rate the borrower or recommend a decision.", "",
         f"**Business:** {s['business_in_one_line']}", "", "## 1. Financials (USD millions, as reported)", "",
         "| Item | Value | Line in the statements | Check |", "|---|---|---|---|"]
    for f, lab in LABELS.items():
        if f not in d.index:
            continue
        r = d.loc[f]
        L.append(f"| {lab} | {fmt(r.ai_musd)} | {r.source_line if isinstance(r.source_line, str) else 'not presented'} | "
                 f"{'⚠ analyst to check' if r.needs_analyst else 'passed'} |")
    L += ["", "## 2. Ratios (calculated in code)", "", "| Ratio | Value |", "|---|---|"]
    for k, val in rat.items():
        L.append(f"| {k} | {fmt(val, pct='%' in k, mult='(x)' in k)} |")
    L += ["", "**Rule-based flags:** " + ("; ".join(flags) if flags else "none"), ""]

    def points(title, items):
        out = [f"## {title}", ""]
        for i, p in enumerate(items, 1):
            ok = quote_found(p["quote"], src)
            checks.append(ok)
            out += [f"{i}. **{p['point']}** {p['why_it_matters_to_lenders']}",
                    f"   > \"{p['quote']}\" ({p['source']}) {'✓ quote found in 10-K' if ok else '⚠ QUOTE NOT FOUND: analyst to check'}", ""]
        return out if items else out + ["Nothing found in the 10-K extract: analyst to check the debt note.", ""]
    L += points("3. Key credit risks", s["key_credit_risks"])
    L += points("4. Liquidity and refinancing", s["liquidity_and_refinancing"])
    L += ["## 5. Questions for management", ""] + [f"- {q}" for q in s["questions_for_management"]]
    L += ["", "## 6. Analyst sign-off", "", "| | |", "|---|---|",
          "| Values marked ⚠ checked and corrected | ☐ |", "| Quotes marked ⚠ checked | ☐ |",
          "| Internal rating (analyst) | |", "| Recommendation (analyst) | |", "| Analyst / date | |"]
    (OUT / f"{ticker}.md").write_text("\n".join(L))
    return dict(ticker=ticker, data_model=used, values_for_analyst=int(d.needs_analyst.sum()), flags="; ".join(flags),
                quotes=len(checks), quotes_found=int(sum(checks)), memo_cost_usd=rec["cost_usd"])


def main(tickers):
    c = client()
    with ThreadPoolExecutor(4) as ex:
        recs = list(ex.map(lambda t: draft(c, t), tickers))
    rows = pd.DataFrame([write_markdown(t, r) for t, r in zip(tickers, recs)])
    rows.to_csv(RES / "memo_checks.csv", index=False)
    print(rows.to_string(index=False))
    print(f"quotes found: {rows.quotes_found.sum()}/{rows.quotes.sum()}  cost ${rows.memo_cost_usd.sum():.2f}")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    from download import HOLDOUT, TICKERS
    main(sys.argv[1:] or TICKERS + HOLDOUT)
