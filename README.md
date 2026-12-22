# Claimable: find the benefits a household is missing

Describe a household in plain words. Claimable checks eight U.S. programs (SNAP food benefits, Medicaid, CHIP,
WIC, free school meals, Lifeline, the Earned Income Tax Credit and the Child Tax Credit) and shows, for each one,
the rule it applied, the numbers it used, the regulation or agency table the rule comes from, where to apply and
what to bring.

**[▶ Try the live demo](https://mn3hwv5nncxk3dhl7n5lf3zfrq0btoyv.lambda-url.us-east-1.on.aws/)** · runs free on AWS Lambda · no sign-up · descriptions are never stored

![Claimable results for a single mother of two in Ohio](docs/screenshot.png)

## Why

About one in five workers who qualify for the Earned Income Tax Credit never claim it
([IRS](https://www.irs.gov/tax-professionals/eitc-central/eitc-participation-rate-by-state)), and families
eligible for SNAP, WIC and Medicaid miss out in the same way. The rules are scattered across federal regulations,
50 state manuals and yearly tables, and every program counts income, household size and costs differently. A
caseworker or a navigator at a food bank knows them; most families don't.

Claimable does the first pass in under a second: what a household is likely to get, how much, and why. It is an
estimate, not a decision. The agency decides.

## What it does

- **Reads a plain description.** "I'm a single mom in Ohio with two kids, 3 and 7. I make about $1,800 a month.
  Rent is $950 and I pay for heat. Daycare is $400." A rule-based reader turns that into a household (state,
  people and ages, earnings, Social Security, other income, rent, utilities, child care, medical costs, child
  support, savings), keeping the words each fact came from. Hourly pay, weekly and every-two-weeks amounts, babies
  given in months, "my share" of rent, a spouse's pay versus an unmarried partner's, and "no kids" are handled.
- **Asks only what changes the answer.** If the state, who lives there, their ages, income or rent is missing, it
  asks those questions and nothing else.
- **Decides with rules, not a model.** A rules engine applies the published figures: SNAP fiscal year 2027
  allotments, deductions and each state's broad-based categorical eligibility limits and utility allowances;
  2026 poverty guidelines; each state's Medicaid and CHIP income limits by group; 2026 tax law for the EITC, the
  Child Tax Credit and the $500 credit for other dependents. Every step that passes or fails a household cites
  its source.
- **Optional model help, verified.** With a free model configured, a LangGraph agent asks it to fill only the
  fields the rules couldn't read, and only accepts a value if it comes with a quote that appears in the user's
  words and whose numbers produce the value (for example "$18 an hour, 30 hours a week" → $2,340 a month). The model
  never decides eligibility or amounts.
- **Web app, REST API (`/api/docs`) and a command line.**

## Results

### Rules engine against PolicyEngine US

The engine was checked against [PolicyEngine US](https://github.com/PolicyEngine/policyengine-us) (v2.239.23), an
independent open-source microsimulation model of U.S. taxes and benefits, on 600 generated households: every state
and DC, 1 to 6 people, incomes from zero to well above the limits, rent, utilities, child care, medical costs,
pregnancy and disability. Households 1-200 were used to find and fix disagreements; households 201-600 were set
aside and run once at the end.

Held-out households (201-600), first and only run:

| Program | Compared | Agree | Claimable says yes, reference no | Claimable says no, reference yes | Amount within $10 |
|---|---|---|---|---|---|
| SNAP | 400 households | **100.0%** | 0 | 0 | 97.8% |
| Earned Income Tax Credit | 400 households | **100.0%** | 0 | 0 | 99.4% |
| Child Tax Credit | 400 households | **100.0%** | 0 | 0 | 100.0% |
| Medicaid | 932 people | 99.7% | 2 | 1 | |
| CHIP | 1,044 people | 99.8% | 1 | 1 | |
| WIC | 1,044 people | 99.9% | 1 | 0 | |
| Lifeline | 400 households | 98.3% | 0 | 7 | |
| School meals (free / reduced / paid) | 186 households | 97.3% | 0 | 5 | |
| **Every program for the household** | 400 households | **94.8%** | | | |

Development households (1-200), after fixing what they showed: 98.5% of households agree on every program; SNAP,
the two credits, Medicaid, CHIP, WIC and school meals 100%, Lifeline 99.0%.

Why the held-out households still differ:

- **Lifeline (7).** All seven get Social Security. The Lifeline rule counts Social Security payments as income
  ([47 CFR 54.400(f)](https://www.ecfr.gov/current/title-47/section-54.400)); PolicyEngine measures Lifeline
  income as federally taxable income, which leaves untaxed Social Security out. Claimable follows the regulation.
- **School meals (5).** Mostly PolicyEngine certifying children for free meals through Medicaid (USDA's direct
  certification with Medicaid, which many states use). Claimable only applies the income tiers and SNAP.
- **Medicaid, Georgia adults.** Georgia Pathways covers adults to 100% of poverty only with 80 hours a month of
  work or training; Claimable shows the income limit but doesn't test the hours.
- **SNAP amounts.** New Jersey tops the minimum benefit up to $95 with state money, which Claimable misses; Alaska
  amounts are approximate (one figure for the whole state instead of three areas).
- A few edge cases: a pregnant woman's household size for other members (a state option), an 18-year-old spouse
  and CHIP, and Alaska's Permanent Fund Dividend, which PolicyEngine adds to income.

These are left as they are: the held-out set measures, it doesn't tune.

Eligibility is compared per household (SNAP, the tax credits, Lifeline), per person (Medicaid, CHIP, WIC) or by
tier (school meals: free, reduced or paid). Amounts count as agreeing within $10 a month for SNAP and $10 a year for
the credits. Medicaid is compared for people under 65 without a disability: for them eligibility depends only on
income (MAGI); for older and disabled people it also depends on assets and other rules Claimable doesn't model.

What the comparison found and fixed (dev households only):

Agreement on every program for the household went from 47.0% to 98.5% on the development households. Each step
was a real error, mine or a difference in what the reference assumed:

- **EITC phase-out starts were one bracket off** ($31,160 typed where the law says $23,890). The build script now
  checks every EITC figure against PolicyEngine's parameter file and prints any difference.
- **The EITC formula was wrong.** The credit is the smaller of the phase-in amount and the maximum less the
  phase-out ([26 U.S.C. 32(a)(2)](https://www.law.cornell.edu/uscode/text/26/32)); Claimable subtracted the
  phase-out from the phase-in amount, which underpaid people with unemployment or other unearned income.
- **The $500 credit for other dependents was missing** (17- and 18-year-olds, dependents with a disability).
- **"Disabled" for SNAP means receiving disability benefits** ([7 CFR 271.2](https://www.ecfr.gov/current/title-7/section-271.2)),
  not having a disability. Claimable now says so and applies the special rules only then.
- **Oregon covers children up to 305% of poverty** through Medicaid-expansion CHIP; the table had 138%.
- **The reference had to be told to use only what the household reported.** PolicyEngine adds TANF cash and SSI it
  calculates a family is owed, subtracts child care subsidies it expects the family to receive, and adds the
  Medicare Part B premium as a medical cost. Each was switched off in the reference run, and Claimable now tells
  people 60 and over that Medicare premiums count as a medical cost.

### Reading descriptions

60 descriptions were written by hand, with the correct household for each, before the reader existed: plain and
messy ones, with hourly pay, weekly unemployment, a roommate's share of rent, a partner who isn't a spouse, a baby
"8 months" old, and questions it must ask because something is missing. 1-20 were used for development; 21-60 were
read once at the end.

Held-out descriptions (21-60), first and only run:

| Reader | Every field right | Field accuracy | Asked the right questions |
|---|---|---|---|
| Rules only (the live demo) | 75.0% | 96.8% | 85.0% |
| **Rules + free model, quotes verified** | **77.5%** | **97.8%** | **92.5%** |

On the development descriptions both read 100% of fields right, so the reader is fitted to the way those 20 were
written; the held-out numbers are the honest ones. Most misses are an amount filed under the wrong heading: "I make
$4,100 a month as a medical assistant" was read as a medical cost, and "I work at a daycare making $1,950 a month"
as child care. Run-on text without punctuation ("i make 1600 a month at the chicken plant rent is 750") also
trips it. The model only fills gaps the rules
left (state, income, rent, children's ages), so it fixes missing facts but can't fix a misfiled one.

The first held-out run stopped on one description: a couple described only as "Retired couple in Arizona, 69 and 70"
had no spouse word to quote. That crash was fixed (cite the age instead) and the run repeated; nothing else was changed.

Reports: [`eval/reports/`](eval/reports/).

## How it works

```
description ──► read ──► (ask) ──► evaluate ──► explain
                 rules,     only what     SNAP, Medicaid, CHIP,     steps, sources,
                 quotes     is missing    WIC, meals, Lifeline,     where to apply,
                 (+ model,                EITC, CTC                 what to bring
                 verified)
```

- [`scripts/build_rules.py`](scripts/build_rules.py) builds [`rules.json`](src/claimable/data/rules.json), the one
  parameter file the engine reads. Federal figures are typed in from the official tables, and the main ones are checked against
  PolicyEngine's parameter files at build time; state tables (Medicaid limits, SNAP state options and utility
  allowances, universal school meals) are read from PolicyEngine's parameter files, which cite each state's manual.
- [`programs/`](src/claimable/programs/) holds one module per program family. Each returns a result with every
  step, its source and whether it passed.
- [`agent.py`](src/claimable/agent.py) is a LangGraph graph: read → ask or evaluate → explain.

The public demo runs on AWS Lambda's always-free tier with the rule reader only (no model, no key in the function).
Requests are rate-limited per client, POSTs need a custom header (a cross-site form can't send one), and pages are
served with a strict Content-Security-Policy. Descriptions are processed in memory and never written to logs or
storage.

## Run it

```bash
python -m venv .venv && . .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
uvicorn claimable.api:create_app --factory --port 8765   # http://127.0.0.1:8765
claimable "I'm a single dad in Iowa with a 4 year old, I make \$2,100 a month, rent \$800"
pytest
```

Optional model help (free models only; a paid model name is refused):

```bash
pip install -e ".[model]"
export OPENROUTER_API_KEY=...       # or CLAIMABLE_LLM_BASE_URL + CLAIMABLE_LLM_MODEL for a local Ollama
```

Structured input skips the reader:

```bash
curl -X POST localhost:8765/api/evaluate -H "X-Claimable: 1" -H "Content-Type: application/json" \
  -d '{"state":"TX","people":[{"age":30,"earned_monthly":1000},{"age":5,"relationship":"child"}],"rent_monthly":700}'
```

Benchmarks:

```bash
python eval/agreement.py dev -v     # engine vs the committed PolicyEngine answers
python eval/extraction.py dev       # reader vs the hand-written households
```

Re-running PolicyEngine itself (`eval/reference.py`) needs `pip install policyengine-us` in a separate
environment; loading it takes 20-30 minutes on a laptop.

## Deploy (free)

```bash
bash scripts/build_lambda.sh                       # Linux wheels, no Docker needed
FUNCTION=claimable-demo ALERT_TOPIC=arn:aws:sns:... bash scripts/deploy_lambda.sh
```

Creates the function, a public function URL, 7-day log retention and a CloudWatch alarm if a day's requests pass
20,000 (the free tier allows about 33,000 a day).

## Limitations

- **Federal programs and their state options only.** State tax credits, TANF cash assistance, SSI, housing
  vouchers, LIHEAP energy help and ACA marketplace subsidies are not checked.
- **SNAP work rules are not applied.** Adults 18-64 who don't live with a child under 14 can be limited to three
  months of SNAP in three years unless they work 20 hours a week; Claimable says so but doesn't test it. Students, immigration status and
  vehicles aren't asked about.
- **Medicaid for people 65 and over or with a disability** depends on assets and state programs that aren't
  modeled; Claimable tells them to ask the state. States that publish their own dollar tables can differ slightly
  from the percentage-of-poverty limits used here.
- **Utility allowances are fiscal year 2026 values** in most states (FY2027 tables weren't all published when the
  parameters were built). Alaska and Hawaii SNAP amounts are approximate.
- **The reference is a model too.** Agreement with PolicyEngine shows the two implementations read the rules the
  same way; it isn't a check against real case decisions.
- **The benchmark households are generated**, and the descriptions were written by the author; real people
  describe their lives in more ways than 60 descriptions cover.

## Sources and licence

Rules: 7 CFR 273 (SNAP), USDA FNS cost-of-living adjustments for fiscal year 2027, HHS 2026 poverty guidelines,
26 U.S.C. 24 and 32 with IRS Rev. Proc. 2025-32, 42 CFR 435 (Medicaid), 7 CFR 246 (WIC), 7 CFR 245 (school meals),
47 CFR 54.409 (Lifeline). Each answer links the specific source. State tables come from PolicyEngine US
(AGPL-3.0), used offline as data; no PolicyEngine code is included. Code: MIT.

This is a portfolio project. It is not legal or financial advice and not an eligibility decision.
