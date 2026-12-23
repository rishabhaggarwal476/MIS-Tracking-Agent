# Financial methodology

Definitions live in `config/metric_definitions.yaml`; this file explains the choices.

**Reported and calculated figures are stored separately.** A reported subtotal is never overwritten. Where both exist, the calculated figure feeds the metrics and the difference goes to Data Quality.

| Measure | Method | Limit |
|---|---|---|
| Net cash burn | Opening cash less closing cash | Includes financing. Use burn before financing for runway |
| Burn before financing | Net burn plus equity and net debt received | Only as good as the disclosure of inflows. A large unexplained inflow is flagged |
| Gross profit | Revenue less COGS; otherwise revenue times reported gross margin | With no COGS the margin cannot be checked |
| EBITDA | Gross profit less opex excluding COGS | Equals EBITDA only if opex excludes depreciation, interest and tax |
| Collections | Opening receivables plus credit sales less closing receivables | Revenue stands in for credit sales when they are not reported. Write-offs and advances distort it |
| Receivable days | Closing receivables / period sales x days in the month | Fast growth flatters it. A three-month sales basis is shown beside it |
| Runway | Available cash / average burn of up to three months | Blank when the company is generating cash |
| Per-site measures | Month-end sites | A proxy for average active sites |
| Burn multiple | Three-month burn / annualised revenue added | Revenue is a proxy for net new ARR |

**Percentages.** Changes in a percentage are in percentage points (pp) or basis points (1 pp = 100 bps), never "per cent of a per cent". Growth from a zero or negative base is left blank. Achievement is left blank for zero or negative targets and lower-is-better measures.

**Quarters.** Flows are summed, balances take the closing position, ratios are revenue-weighted, and margins are recomputed from quarterly totals.

**Thresholds** compare to six decimals, so exactly 55% does not breach "below 55%".

## Runway scenarios

Base case: latest revenue, gross margin and opex held flat, collections at the three-month rate. If those inputs are missing, average burn is held flat. A persistent unexplained cash movement above 5% of burn is carried forward. If management supplies a credible forecast, enter its growth and cost assumptions in Scenario Inputs.

Downside: when the largest customer is 30% or more of revenue, two cases are built.
- **Late payment** moves that customer's receipts by two months. Total collections do not change.
- **Loss** removes the revenue for good. Half its COGS is avoided and opex stays.

Both assume the customer pays at the company's average rate. If it is the slow payer, the late-payment case is understated and the loss case is overstated. Money already owed by a departing customer is not modelled. Otherwise the downside is lower revenue and margin.

**Dates.** Recommended start = cash-out less fundraising time less the liquidity buffer. Latest sensible start = cash-out less fundraising time less one contingency month. Capital for 18 or 24 months = projected burn plus buffer less cash.

Runway (from average past burn) and the base case (from the latest month's cost level) differ when costs are rising. Both are shown on purpose.
