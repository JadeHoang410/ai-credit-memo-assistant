# AI credit-memo assistant: tested before it is trusted

Banks are spending on AI but few see the value. McKinsey's [CEO guide to closing banking's AI value gap](https://www.mckinsey.com/industries/financial-services/our-insights/closing-bankings-ai-value-gap-a-ceo-guide) puts this down to pilots that are never measured, models picked by habit rather than by cost, and no redesign of who does what. This project builds a credit-memo assistant the other way round: **measure accuracy against an answer key, pick the cheapest setup that is good enough, prove it on companies it has not seen, and show the business case and operating model a bank would need to approve it.**

**Headline results**

- **Every number the AI reported was printed in the filing.** That is 1,370 numbers from 45 companies' 10-Ks, with none invented.
- **Small model first, larger model only when a check fails:** 98.7% of numbers correct on 15 new companies, the same as Sonnet alone, for **35% less** AI cost.
- **After an analyst checks the flagged values, no wrong numbers reach the memo.** That means checking about 0.4 values per memo.
- **320 of 321 quotes in 45 memo drafts match the 10-K word for word.** The other one had a single word moved, and the quote check flagged it automatically.
- **The AI is the cheap part.** AI usage costs about 10 cents a memo, or $200 a year for 2,000 memos. The business case turns on analyst hours saved: break-even needs an 18% time saving, and the base case releases 4 analysts' time with an 11-month payback.

![Model routing](outputs/model_routing.png)

## What it does

1. **Reads the financial statements** of a 10-K into an 11-line data sheet: revenue, operating income, interest, D&A, net income, operating cash flow, capex, cash, assets, equity and long-term debt. Each number comes with the exact line it was taken from.
2. **Checks every number without an answer key**, so the checks work in production:
   - the number must appear in the filing;
   - the line label must fit the definition (for example, "interest expense, net" fails when gross interest is asked for).
3. **Routes:** Haiku 5.5 reads every filing; Sonnet 5.5 re-reads only the filings that fail a check.
4. **Calculates ratios in code, not with AI:** net debt / EBITDA, interest cover, free cash flow, equity / assets, plus rule-based flags.
5. **Drafts the risk section** with Sonnet 5.5. Every risk needs a word-for-word quote from the 10-K, and every quote is matched against the filing.
6. **Leaves the rating and the recommendation to the analyst.** Each memo ends with a sign-off box.

## How it was tested

**Answer key.** Each company tags its own numbers in XBRL, so the SEC's company facts give the true value for each line. I compared 458 values across 45 companies and 11 fields.

**Development and holdout.**
- **Development set:** 30 leveraged US borrowers (airlines, cruise lines, food, packaging, hospitals, retail, telecoms). I built and fixed the checks on these.
- **Holdout:** 15 different companies (DAL, LUV, ALK, HLT, MAR, WYNN, MGM, PENN, SIRI, BBWI, AAP, ACI, DLTR, URI, KR), downloaded after the checks were frozen.

**What evaluation caught before any model comparison was fair:**

| Problem found | Effect | Fix |
|---|---|---|
| The schema asked for one unit per company, but Lumen prints its statements in different units | Lumen's balance sheet came out a million times too small on every model | Ask for units per number |
| My filter dropped income statements combined with comprehensive income | Newell and Royal Caribbean had no income statement, so every model left revenue blank | Keep the combined statement |
| 24 answer-key values did not match what the statements print (e.g. XBRL D&A from the income statement, not the cash flow) | Correct AI answers were graded wrong | Each corrected with a written reason in [`data/answer_key_review.csv`](data/answer_key_review.csv); 3 ambiguous cases not graded |

## Results

### Numbers correct, 30 development companies (304 graded values each)

| Setup | Correct | Wrong numbers | Sent to analyst | AI cost per 100 memos |
|---|---|---|---|---|
| Haiku 5.5 only | 97.0% | 9 | 19 | $0.12 |
| Sonnet 5.5 only | 99.3% | 2 | 8 | $2.58 |
| Opus 5.5 only | 100% | 0 | 1 | $5.28 |
| **Haiku → Sonnet if a check fails** | **99.3%** | 2 | 8 | **$1.60** |
| Haiku → Opus if a check fails | 100% | 0 | 1 | $3.15 |

### Holdout: 15 new companies, checks frozen (154 graded values each)

| Setup | Correct | Wrong numbers | Wrong numbers after analyst checks flags | AI cost per 100 memos |
|---|---|---|---|---|
| Haiku 5.5 only | 98.1% | 3 | **1** | $0.12 |
| Sonnet 5.5 only | 98.7% | 2 | 0 | $2.53 |
| **Haiku → Sonnet if a check fails** | **98.7%** | 2 | **0** | **$1.65** |

Opus ran on 10 of the 15 holdout companies before the API credit ran out. It got all 102 of its graded values right.

**How the AI goes wrong.** Every wrong number was a near-miss line, not an invented one:
- "interest expense, net" used when gross interest is not shown;
- "depreciation" used when D&A is split across two lines;
- debt combined with other liabilities.

Larger models more often leave these blank, which is the correct answer under the rules. **The one error the frozen checks missed** was Delta's capex: Haiku reported flight equipment ($3.5bn) as total capex, because Delta splits capex across two lines. That is a new error type, so it becomes a new check. This is what quarterly monitoring is for.

### Memo drafts

Sonnet 5.5 drafted the risk section of 45 memos, at 8.4 cents each. Every memo has the same six parts:
1. the 11 numbers, each with its source line and check result;
2. ratios calculated in code;
3. rule-based flags;
4. 3 to 5 credit risks, each with a quote from the 10-K;
5. liquidity and refinancing points, and 3 questions for management;
6. a sign-off box for the analyst's rating and recommendation.

**Example:** [Whirlpool](outputs/memos/WHR.md). Net debt is 4.2x EBITDA (flagged). The top risk the AI found: Lowe's is 15% of sales and 44% of receivables, quoted from the filing.

| Check | Result |
|---|---|
| Quotes found word for word in the 10-K | **320 of 321** |
| Quote not found | 1 (Dollar Tree: one word moved, "delays, in opening" against "delays in, opening"), flagged for the analyst |
| Memos with a value for the analyst to check | 14 of 45 (one value each) |
| Memos flagged above 4x net debt / EBITDA | 9 |
| Memos flagged for negative shareholders' equity | 8 (includes profitable companies such as Hilton and Marriott, where years of buybacks rather than losses explain it: the analyst's call) |
| Memos where EBITDA could not be calculated | 10: D&A is split across lines and the AI is not allowed to add them. A production version would let code add the two cited lines |

Quotes are checked; the questions for management are not, because they are questions, not claims.

## Business case

Measured inputs (AI cost per memo, values and quotes to check) come from this project. The rest are assumptions, sourced where possible and all varied in the sensitivity analysis: [`src/business_case.py`](src/business_case.py).

| | Low | Base | High |
|---|---|---|---|
| Memos a year | 1,000 | 2,000 | 4,000 |
| Analyst hours per memo | 5 | 10 | 20 |
| Share of analyst time saved | 20% | 35% | 50% |
| **Analysts' time released (FTE)** | 0.6 | **4.0** | 22.8 |
| **Net benefit a year** | -$0.15m | **$0.32m** | $3.5m |
| **3-year value after build cost** | -$0.91m | **$0.67m** | $10.3m |

- **Break-even:** 18% of analyst time saved, with other assumptions at base.
- **AI usage is not the cost that matters.** At 10x the measured cost per memo, the 3-year value changes by $5.5k.

![Sensitivity](outputs/business_case/sensitivity.png)

The uncertain number is the share of time saved. Published figures come from proofs of concept: "up to 50%" in S&P Global's labs and 50% for financial-risk analysis at Deutsche Bank (McKinsey). So the next step is a **randomised pilot with a control group**: 63 memos per arm, scale only if hours fall by at least 18% and errors do not rise. See [`docs/operating_model.md`](docs/operating_model.md), which also sets out who does what, decision rights and monitoring.

## Run it

```bash
pip install -r requirements.txt
export SEC_CONTACT="Your Name your.email@example.com"   # the SEC asks every downloader to identify themselves
echo "ANTHROPIC_API_KEY=your-key" > .env                 # never committed (.gitignore)
./run_all.sh
```

Total API cost to reproduce: about $9.40 ($5.55 for the three-model extraction test, $3.80 for 45 memo drafts). Without the Opus comparison, about $5.

## Limits

- **Clean inputs.** The statements come from the SEC's XBRL viewer pages, which are cleaner than a scanned PDF or a private company's management accounts. Accuracy on those would be lower, and the checks would matter more.
- **Ratios use long-term debt excluding the current portion**, a simplification. A full memo would add current debt and leases from the notes.
- **The answer key needed review.** 24 values were corrected or excluded by hand, each with a reason. A second reviewer would make this stronger.
- **Business case assumptions are not measured here.** Hours per memo and the share of time saved come from published sources, so they need the pilot.
- **Not tested on banks or insurers.** Their statements are different.

## Files

| Step | Code | Output |
|---|---|---|
| Download filings and answer key | `src/download.py`, `src/answer_key.py` | `data/raw/` (not committed), `data/answer_key.csv` |
| AI data sheet | `src/extract.py` | `outputs/extractions_v2/` (v1: first schema, one unit per company, kept for the record) |
| Grade against answer key | `src/evaluate.py` | `outputs/evaluation/` |
| Checks and routing | `src/routing.py` | `outputs/evaluation/routing_*.csv` |
| Memo drafts | `src/memo.py` | `outputs/memos/` |
| Business case | `src/business_case.py` | `outputs/business_case/` |
| Operating model and pilot | | `docs/operating_model.md` |
