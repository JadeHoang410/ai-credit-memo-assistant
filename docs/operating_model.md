# Operating model and pilot design

## Who does what

The AI drafts and the code checks. People decide.

| Step | Done by | Output | Control |
|---|---|---|---|
| 1. Read the financial statements into the data sheet | Haiku 5.5 (every filing) | 11 numbers, each with the line it came from | Automatic checks: number appears in the filing; line label fits the definition |
| 2. Re-read filings that fail a check | Sonnet 5.5 (about 60% of filings) | Replacement data sheet | Same checks again |
| 3. Calculate ratios and flags | Python code, not AI | Leverage, interest cover, free cash flow, rule-based flags | Unit tests; a value still failing a check blocks the ratios that use it |
| 4. Draft risks, liquidity and questions for management | Sonnet 5.5 | 3-5 risks, each with a quote from the 10-K | Every quote is matched against the filing; quotes not found are marked |
| 5. Check every marked value and quote | Credit analyst | Corrected memo | Sign-off box in each memo |
| 6. Rating and recommendation | Credit analyst | Internal rating, lending recommendation | The AI is told not to rate or recommend |
| 7. Approve | Credit officer / committee | Credit decision | Existing credit policy |
| 8. Monitor the assistant | Model risk team, quarterly | Accuracy on a sample of memos against the analyst's final numbers; check-failure rate; new error types | Escalate if wrong numbers reaching the memo rise above zero, or check failures change by more than half |

**Decision rights stay where they are today.** The assistant changes who prepares the memo, not who decides.

## What the analyst's job becomes

| Before | After |
|---|---|
| Type numbers from the 10-K into a spreadsheet | Check 0-1 marked values per memo (0.4 on average in the holdout) |
| Read 100+ pages of risk factors to find what matters | Check 3-5 drafted risks against their quotes |
| Write the memo from a blank page | Edit a draft, then write the rating and recommendation |

## Pilot: measuring the time saved properly

The business case depends on one number: the share of analyst time saved per memo. Vendor and consultancy figures (up to 50%) come from proofs of concept. A bank should measure its own number before scaling, with a control group.

| | |
|---|---|
| **Question** | Does the assistant cut analyst hours per memo, without more errors reaching the credit committee? |
| **Design** | Randomised: each new memo request is assigned to *with assistant* or *business as usual* by a coin flip, within each team, for 8-10 weeks. Randomising memos rather than teams stops a strong team making the tool look good |
| **Sample** | 63 memos per arm, enough to detect a 25% cut in hours with 80% power, if hours per memo vary by about ±50% |
| **Main measure** | Analyst hours per memo, from time logged against the memo |
| **Guardrails** | Errors found by second-line review per memo; memos sent back by the committee; time to decision |
| **Go / no-go** | Scale if hours fall by at least 18% (break-even in the base case) and guardrails do not worsen |
| **Watch for** | Analysts in the control arm using other AI tools; the first 2 weeks as a learning period (report with and without) |
