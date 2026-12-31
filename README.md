# returnguard: a return and RTO risk scorer, measured honestly

**Razorpay Buildathon, Track 02: AI Risk Manager.** The direction is a **return-risk scorer**, with an
**abuse-ring sentinel** built in.

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3fd2bc?style=flat-square)
![No dependencies](https://img.shields.io/badge/dependencies-none-3fd2bc?style=flat-square)
![Tests](https://img.shields.io/badge/tests-28%20passing-3fd2bc?style=flat-square)
![Held-out precision](https://img.shields.io/badge/held--out%20precision-57.8%25-3fd2bc?style=flat-square)
![Held-out recall](https://img.shields.io/badge/held--out%20recall-55.1%25-3fd2bc?style=flat-square)
![Defence only](https://img.shields.io/badge/defence-only-8ab8ff?style=flat-square)
![Currency](https://img.shields.io/badge/currency-INR%20%E2%82%B9-8ab8ff?style=flat-square)

![returnguard examiner page: catches 55% of losses and is right 56% of the time it acts](docs/images/hero.jpg)

**Try it in 30 seconds.** There are no packages to install:

```
git clone https://github.com/ShobithBR/Return-guard.git
cd Return-guard
python -m returnguard serve
```

Your browser opens on the examiner page. It shows a live, held-out score of a synthetic Indian D2C merchant.
Drag the threshold, read the cost of every false alarm, compare against simple rules, check fairness by region,
open any flagged order to see why, or score an order of your own. The
[web app setup guide](docs/web-app-setup.md) walks through every section.

## The problem

An Indian D2C brand loses money on orders that come back:

- **RTO (return to origin).** The customer refuses a cash-on-delivery parcel, or it can't be delivered. The merchant
  pays shipping twice, plus handling and the COD fee, and earns nothing.
- **Returns.** The customer keeps the parcel for a while, then sends it back. This often happens with "bracketing",
  where they order the same garment in two sizes. The merchant pays two-way shipping, inspection and a refund fee,
  and sometimes writes the item off.
- **Abuse rings.** Groups of linked accounts share a device or an address, and order and return on purpose.

returnguard scores every new order at checkout. It recommends the **cheapest step that would stop the loss**:

| Step | Cost per order | Stops RTO | Stops returns | Genuine customers who walk away |
|---|---:|---:|---:|---:|
| Ship as usual | — | — | — | — |
| Confirm by call or WhatsApp | ₹6 | 30% | 5% | 3% |
| Ask for prepayment or a token advance (COD orders) | ₹3 | 80% | 10% | 15% |
| Check by hand (prepaid orders) | ₹40 | 30% | 35% | 3% |

It never cancels an order or blocks a person. Each genuine customer who walks away costs the merchant its
**margin, taken as 35% of the order value**. That cost is charged to every false positive, alongside the step's
own cost.

## Results on data the model never saw

Every number below comes from a **sealed test fortnight**, scored the way a real go-live works. The model goes
live on 15 December, knowing only the outcomes a merchant would have learned by then. It learns only from orders
old enough for their outcome to have settled, tunes its two thresholds on the next block, and is then judged on
the following fortnight, against outcomes kept in a separate answer key.

### 40 unseen merchants (seeds 5001-5020 and 6001-6020, never used in development)

| | Steady (20 merchants, 62,983 test orders) | Drift (20 merchants, 79,760 test orders) |
|---|---:|---:|
| Loss rate in the test fortnight | 32.3% | 33.8% |
| **Precision**: share of flags that were really sent back | **57.8%** (50.5-62.6%) | **61.2%** (53.5-67.8%) |
| **Recall**: share of sent-back orders flagged | **55.1%** (41.8-72.1%) | **54.1%** (33.5-67.1%) |
| AUC | 0.752 (0.732-0.771) | 0.753 (0.709-0.777) |
| Orders flagged | 31.1% | 30.3% |
| False-alarm rate on orders that were kept | 19.7% | 18.1% |
| Losses prevented, per merchant | ₹71,570 | ₹92,726 |
| **Cost of false positives, per merchant** | **₹29,960** | **₹31,945** |
| **Net saved, per merchant** | **₹34,870** | **₹51,434** |
| Net saved per 1,000 orders | ₹11,055 | ₹12,904 |
| Beats the best simple rule on net saved | **20 of 20** | **20 of 20** |

Ranges are the worst and best merchant. "Drift" adds a courier outage in tier-3 pincodes during the test
fortnight, more abuse rings, some of which only appear in the test fortnight, and 25% more volume. The demo merchant
(seed 20261215) has its own 95% bootstrap intervals on the page: precision 55.8% (52.5-58.5%) and recall 54.5%
(51.4-57.2%).

### Against the rules a merchant would write

The same test orders and the same costs. Each rule uses the strong step on the orders it picks. These are
means over the 20 steady merchants.

| Who gets the step | Precision | Recall | Flags | Net saved |
|---|---:|---:|---:|---:|
| **returnguard** | **57.8%** | **55.1%** | 31.1% | **₹34,870** |
| First-time COD orders | 44.6% | 36.8% | 26.6% | ₹12,099 |
| COD to the worst 15% of pincodes | 48.5% | 13.4% | 9.0% | ₹6,234 |
| Customers who sent an order back before | 42.5% | 26.0% | 19.7% | ₹5,743 |
| Every COD order | 40.6% | 67.1% | 53.3% | ₹1,511 |
| COD orders over ₹1,500 | 45.5% | 29.0% | 20.6% | −₹11,426 |

Asking every COD customer to prepay catches more, but it drives away so many genuine customers that it barely
breaks even.

### Fairness

Pincode tier tracks income and region. A model that uses it asks honest tier-3 customers to do more:

| False-alarm rate on kept orders | Tier 3 | Metro | Precision | Recall | Net saved |
|---|---:|---:|---:|---:|---:|
| With region features | 28.3% | 14.7% | 57.8% | 55.1% | ₹34,870 |
| **Region-blind** (no tier, no pincode history) | **22.0%** | **20.0%** | 57.2% | 55.6% | ₹33,010 |

Dropping region nearly closes the gap, for 0.6 points of precision and about 5% of the savings. Which one to
ship is the merchant's policy choice: run with `--blind`, or compare both on the page.

### Abuse rings

Across the 40 merchants, 407 of 460 planted rings were caught (88%). 410 of 411 flagged groups were real rings.
Rings that first appear in the test fortnight are harder: 72 of 120 were caught, through shared devices and
addresses alone.

### Honest error list

- **Returns are harder than RTO.** On the demo merchant, the AUC against kept orders is 0.77 for RTO and 0.71
  for returns. Many returns are decided after delivery, and nothing at checkout predicts them.
- **About 45% of losses still get through.** returnguard reduces losses; it doesn't remove them.
- **About one in five kept orders gets a step.** Most of those steps are a call or a ₹3 prepayment request, but
  15% of COD customers asked to prepay walk away. That is why false positives cost about 40% of what the
  steps prevent.
- **Tier-3 customers see more false alarms** unless the region-blind model is used.
- **Rupee figures are expected values** under the step costs above. A merchant should measure those success
  rates and drop-off rates with an A/B test before trusting the savings.

## Ready for a real store: problems found and fixed

Before calling it finished, I checked the project against what would happen on a real merchant's first day. These
are the problems that review found, and what changed.

| Real-life problem | What would have gone wrong | Fix | Test |
|---|---|---|---|
| **Outcomes the merchant didn't know yet** | The synthetic export held outcomes learned after go-live, such as a return on 26 December for an order from 5 December. A real export on 15 December can't contain them, so the earlier numbers were slightly optimistic | Every run now has a go-live day, by default the day after the last known outcome. An outcome dated on or after it is refused, with a message saying why | `test_the_export_holds_only_what_was_known_on_go_live` |
| **Recent orders look worse than they are** | RTOs come back in about a week, returns and confirmed deliveries later. Among recent orders with a known outcome, losses are over-represented, which pushes the base rate and the thresholds up | The model learns only from orders old enough for any outcome to have settled. That window is measured from the merchant's own data (99th percentile of the delay, 18 days here) | `test_unsettled_orders_are_not_learned_from` |
| **Slow checkout scoring** | Scoring one order replayed the whole history: about a second at 18,000 orders, and growing with every order | History is kept as running counts. A live order is scored against it without changing it, in about 0.15 ms | `test_a_live_checkout_is_scored_fast_and_changes_nothing` |
| **A real export doesn't look like the sample** | Real files have dates, raw phone numbers and addresses, "COD", "Tier 3", "Delivered", amounts like "1,499.00", and often no loss column | The readers accept common column names and spellings, parse dates, work out address length and landmark from the text, and estimate the loss when it's missing. Bad rows are reported by line number | `test_a_store_export_reads_back_to_the_same_orders`, `test_store_spellings_and_bad_values_are_explained` |
| **Personal data in the files** | Raw phone numbers and addresses would sit in memory and could reach the page | Each is replaced on reading by a salted 10-character hash (set `RETURNGUARD_SALT`), so only the link between orders survives | `test_no_raw_phone_or_address_is_kept` |
| **A decisions file that runs code** | An order id such as `=HYPERLINK(...)` in `decisions.csv` would run as a formula when opened in Excel | Every cell that starts with `=`, `+`, `-` or `@` is written as text | `test_decisions_csv_cannot_run_formulas_in_excel` |
| **A model nobody watches** | Traffic changes after a sale or a new marketing channel, and the old thresholds then flag too many or too few orders | Every run reports score drift (PSI) against validation and the flag rate now against then, and warns when either moves or the model is over three weeks old | `test_the_health_check_notices_shifted_traffic` |

A sample in the real export format is in [`samples/store-export-format.zip`](samples). The new mode for daily
use is:

```
python -m returnguard run history/ --new todays_orders.csv
```

`history/` holds the past orders and their known outcomes. `todays_orders.csv` holds the new orders to decide on.
`out/decisions.csv` gets a step and three reasons for each new order, and the terminal prints the health check.

## How it stays honest

| Guarantee | How it is enforced | Test |
|---|---|---|
| The scorer never sees test outcomes | Test outcomes are written only to `answer_key.json`. Only `score.py` reads it | `test_the_scorer_never_reads_the_key_or_the_generator`, `test_test_window_outcomes_are_not_handed_to_the_model` |
| Features are point-in-time | Orders are replayed in time order. An outcome counts only from the day the merchant would learn it | `test_features_only_use_outcomes_known_before_the_order` rewrites future outcomes and checks that past features don't move |
| Only what was known on go-live is used | Outcomes on or after the go-live day are refused, and unsettled orders aren't learned from | `test_the_export_holds_only_what_was_known_on_go_live`, `test_unsettled_orders_are_not_learned_from` |
| Thresholds come from validation only | The test queue is never labelled, so tuning can't touch it | `test_the_queue_does_not_influence_the_model_or_thresholds` removes the queue entirely and gets the same model |
| False positives are paid for | Every flagged kept order is charged the step's cost plus lost margin | `test_false_positives_are_charged_their_lost_margin` |
| Beats simple baselines | Five rules, scored on the same orders and costs | `test_held_out_results_are_honest_and_beat_simple_rules` |
| Uncertainty is shown | 300-sample bootstrap 95% intervals for precision and recall, and a benchmark over 40 merchants | — |

## Architecture

![How returnguard works: inputs feed the features, the model and the ring sentinel; the pipeline decides; the scorer alone reads the sealed key](docs/images/architecture-diagram.jpg)

**Tap or click a block's name below to open it.** Each panel says what the block is, how it works, and what it
hands on. The numbers match the diagram.

<details>
<summary><b>1 · Inputs</b>: what the merchant already has</summary>

<br>

**What it is.** There are two CSV files.

- `orders.csv` has one row per order, with the facts known at checkout: when it was placed, payment method,
  category, value, items, sizes of the same item, discount, coupon, channel, pincode and its tier, the address,
  whether the phone passed OTP, and when the account was created.
- `outcomes.csv` holds what the merchant has learned so far: `kept`, `rto` or `return`, the **day it learned it**,
  and the rupee loss.

**How it works.** A real store export works as it is. The reader accepts common column names (`order_id`,
`created_at`, `payment_method` and so on), dates, and spellings like "COD", "Tier 3" and "Delivered". It works
out address length and landmark from the address text, and estimates the loss if there is no loss column. Raw
phone numbers and addresses are replaced by salted hashes as they are read. Money is kept in paise as integers,
so no rupee figure gets a rounding error.

**Hands on.** Orders and known outcomes go to blocks 2 and 4.

</details>

<details>
<summary><b>2 · features.py</b>: 36 facts per order, using only the past</summary>

<br>

**What it is.** This block turns each order into 36 numbers the model can weigh.

- **The order itself:** COD, tier-3 pincode, apparel, log of value, 3 or more items, **several sizes of one
  item**, a discount of 40% or more, a first-order coupon, placed between midnight and 6 am, came from a
  social-media link.
- **The checkout details:** short address, no landmark, phone not verified by OTP, first order, account created
  that day or the day before.
- **History:** the customer's past send-back rate, the pincode's past send-back rate, and how much pincode
  history there is.
- **Links:** linked to 3 or more accounts, the linked accounts' send-back rate, a device shared with another
  account, an address used by several accounts in 30 days, repeat orders from one phone in 24 hours.
- **Crosses:** COD × tier 3, COD × first order, COD × unverified phone, apparel × several sizes.

**How it works.** The history is a set of running counts. Before each order is scored, the block applies **only
the outcomes whose learned day is earlier than the order's day**. So a return that happens next week can't make
today's order look risky. Rates are smoothed towards the merchant's overall rate, so a customer with one return
in one order doesn't jump to 100%. A union-find structure joins accounts that share a device or address.

At checkout, a new order is scored against the counts without changing them, in about 0.15 ms.

**Hands on.** A row of features per order goes to block 3. The facts behind each feature go to the reason codes.

**Tested by** `test_features_only_use_outcomes_known_before_the_order`, which rewrites every future outcome and
checks that no past feature changes.

</details>

<details>
<summary><b>3 · model.py</b>: a risk score and the reasons behind it</summary>

<br>

**What it is.** This is logistic regression written from scratch in about 100 lines, with no libraries. It gives
each order a probability that it will come back as RTO or a return.

**How it works.** Numeric features are standardised on the training rows and clipped to ±4, so an extreme value
can't swing the score. Training uses Adam for 6 passes with L2 regularisation, and takes about a second on
10,000 orders.

For each order, the **reason codes** are the features that pushed its score up the most against an average
order. A reason is kept only when it is true of this order. A COD order with an unverified phone and two sizes
of one kurta reads:

> 2 sizes of the same item in the cart · COD with an unverified phone · COD on a first order

The **region-blind** variant drops tier and pincode history, and the page compares the two.

**Hands on.** A score and up to three reasons per order go to block 6.

</details>

<details>
<summary><b>4 · rings.py</b>: groups of accounts acting together</summary>

<br>

**What it is.** The abuse-ring sentinel. It finds groups of accounts linked by a shared device or address, and
flags the ones that look organised.

**How it works.** A union-find joins accounts that share a device or address. A group is flagged when all
three of these hold:

1. it has **4 or more accounts**, which families and offices that share a device rarely reach;
2. it is **tightly tied**: 3 or more accounts on one device, or all accounts created within 10 days;
3. it is **too new to judge** (fewer than 3 known outcomes) or **already sends back half its orders**.

Each flag carries its evidence in words, such as *"5 accounts on one device; 12 of 13 known orders sent back"*.
A person looks at a group before the merchant decides anything about it. Nothing is blocked automatically.

**Hands on.** Flagged groups go to block 6. Their orders get the strong step whatever their score.

**Measured:** across 40 unseen merchants it caught 407 of 460 planted rings, and 410 of the 411 groups it
flagged were real rings.

</details>

<details>
<summary><b>5 · policy.py</b>: what to do, and what it costs</summary>

<br>

**What it is.** The menu of steps, what each one costs, and the search for the two thresholds. The steps and
their costs are in the table under "The problem" above.

**How it works.**

- If an order really comes back, a step is worth the rupees it stops minus its own cost.
- If the order would have been kept, the step costs its own price **plus 35% margin × the chance the customer
  walks away**. That second part is the **false-positive cost**, and it's charged on every false alarm.

Orders are sorted by risk, and two thresholds are searched over 201 score percentiles. Orders above the higher
threshold get the strong step, and orders between the two get a confirmation call. Prefix sums make this search
of about 40,000 pairs take milliseconds. The pair with the highest net rupees **on the validation block** wins.

**Hands on.** Two thresholds, and the step for any score, go to block 6.

</details>

<details>
<summary><b>6 · pipeline.py</b>: go-live, the time split and the decisions</summary>

<br>

**What it is.** The block that ties the others together, the way a merchant would on go-live day.

**How it works.** It splits the orders by time, never by shuffling. On the demo merchant:

| Window | Orders | Dates | Used for |
|---|---:|---|---|
| Learn | 7,291 | 1 Oct – 8 Nov | fitting the model |
| Tune | 3,797 | 9 Nov – 26 Nov | choosing the two thresholds |
| Not settled yet | 3,584 | 27 Nov – 14 Dec | nothing: outcomes still arriving |
| New orders | 3,123 | 15 Dec – 29 Dec | decided, then judged against the sealed key |

The go-live day is the day after the last outcome the merchant knew. "Settled" means older than the time
outcomes take to arrive, measured from the merchant's own data (18 days here). If fewer than 300 settled orders
have a known outcome, or they are all of one kind, it stops with a message instead of training a bad model.

It also runs a **health check**. It compares today's risk scores with the validation block (PSI) and the share of
orders flagged then and now, and it warns when traffic has shifted or the model is over three weeks old.

**Hands on.** For every new order, a step and up to three reasons go to block 7.

**Tested by** `test_the_queue_does_not_influence_the_model_or_thresholds`, which deletes the new orders and checks
that the model and thresholds come out identical, and `test_unsettled_orders_are_not_learned_from`.

</details>

<details>
<summary><b>7 · Decision queue</b>: what the merchant acts on</summary>

<br>

**What it is.** The output a merchant uses: every new order with its risk, its step and its reasons, riskiest
first. The command line writes it to `out/decisions.csv`. The web page lists it and lets you download it.

| order | risk | step | reason 1 | reason 2 | reason 3 |
|---|---:|---|---|---|---|
| OD117155 | 0.99 | Ask for prepayment | 3 sizes of the same item in the cart | COD with an unverified phone | COD to a tier-3 pincode |

On the demo merchant, 997 of 3,123 new orders get a step: 566 are asked to prepay, 248 get a confirmation call
and 183 get a manual check. The other 2,126 ship as usual.

</details>

<details>
<summary><b>8 · answer_key.json</b>: the sealed truth</summary>

<br>

**What it is.** The real outcome of every new order in the test fortnight, plus the planted abuse rings. The
generator writes it, and **only the scorer reads it**.

**How it works.** The synthetic merchant (`generate.py`) has hidden customer types: honest customers, size
bracketers, serial returners, COD refusers and rings. It also has a Diwali spike, and optionally a courier outage.
Its `outcomes.csv` holds only what a merchant would know on go-live day. Test outcomes, and outcomes that arrive
later, go only into this file. For your own data, you can upload a key in the same shape, or leave it out and get
the queue without a score.

**Tested by** `test_the_scorer_never_reads_the_key_or_the_generator`, which fails if any engine module mentions the
key or the generator, and `test_test_window_outcomes_are_not_handed_to_the_model`.

</details>

<details>
<summary><b>9 · score.py</b>: the judge, in rupees</summary>

<br>

**What it is.** It compares the decisions with the sealed key and reports everything a sceptical examiner would
ask for. On the demo merchant:

| Measure | Result |
|---|---|
| Precision, with a 95% bootstrap interval (300 resamples) | 55.8% (52.5–58.5%) |
| Recall, with a 95% bootstrap interval | 54.5% (51.4–57.2%) |
| AUC · Brier score | 0.734 · 0.186 |
| Losses prevented | ₹66,493 |
| **False-positive cost** (step cost + lost margin) | **₹22,033** |
| Still lost | ₹2,30,172 |
| Net saved | ₹37,803, against ₹12,807 for the best rule |
| Rings caught | 8 of 9, every flag a real ring |

It also reports fairness by tier and by payment (flag rate, false-alarm rate, precision and recall), and
calibration in 10 bands.

**Hands on.** A report to blocks 10 and 11.

</details>

<details>
<summary><b>10 · bench.py</b>: is it luck?</summary>

<br>

**What it is.** It repeats the whole run on 40 merchants that were never used during development: 20 steady
(seeds 5001–5020) and 20 with drift (seeds 6001–6020: a tier-3 courier outage, more rings, new rings only in
the test fortnight, and 25% more volume). Each merchant is scored with and without region features.

**How it works.** Merchants run in parallel processes, and all 40 take under 2 minutes. It reports the mean, the
worst and best merchant, and how often the model beats the best rule: 40 of 40. The result is saved to
`out/benchmark.json`, which the page shows.

</details>

<details>
<summary><b>11 · server.py + web/</b>: the examiner page</summary>

<br>

**What it is.** A local web server, written with the Python standard library only, and a single page with no
frameworks. It works on a phone too.

**How it works.** The page asks the server to generate or read a merchant, then draws the answer. Python does the
training, tuning and scoring. The page computes one thing itself: the live threshold slider. It replays the
held-out orders with the same cost rule as `policy.py`, and it matches the backend to the rupee.

The server answers only on `127.0.0.1`, refuses any other Host header, serves only files inside `web/`, and caps
uploads at 12 MB. See the [web app setup guide](docs/web-app-setup.md).

</details>

## Run it

```
python -m returnguard serve                  # the examiner web app
python -m returnguard demo                   # generate the demo merchant, score it, benchmark 40 merchants
python -m returnguard run data/input         # score any folder with orders.csv and outcomes.csv
python -m returnguard run history/ --new todays_orders.csv   # daily use: decide on new orders
python -m returnguard run data/input --blind  # the region-blind model
python -m returnguard score data/input data/answer_key.json
python -m returnguard bench --merchants 20   # 20 steady + 20 drift merchants, under 2 minutes
python -m returnguard samples                # rewrite the sample sets in samples/
python -m pytest                             # 28 tests
```

On Windows you can double-click `start-web.bat`. On macOS or Linux, run `./start-web.sh`.

### The examiner page

| | |
|---|---|
| ![Trade-off](docs/images/tradeoff.jpg) | ![Money](docs/images/money.jpg) |
| **Trade-off.** A live precision-recall curve over the test orders. Drag the threshold to update precision, recall, the confusion matrix and the rupees | **Money.** Where every rupee goes, including both halves of the false-positive cost, with the assumptions behind it |
| ![Rules](docs/images/rules.jpg) | ![Fairness](docs/images/fairness.jpg) |
| **Rules.** The same orders scored by five rules a merchant might write | **Fairness.** Flag rate, false-alarm rate and precision by tier and payment, a region-blind retrain, and calibration |
| ![Queue](docs/images/queue.jpg) | ![Rings](docs/images/rings.jpg) |
| **Queue.** Every flagged order with its reasons and, on a scored run, what really happened | **Rings.** Linked groups, why each was flagged, and whether it was a planted ring |
| ![Try an order](docs/images/try.jpg) | ![Robustness](docs/images/benchmark.jpg) |
| **Try an order.** Describe any order and the backend scores it against this merchant's history | **Robustness.** The benchmark over unseen merchants, steady and with drift |

The page also works on a phone, and it accepts your own files: a [sample zip](samples), or `orders.csv` and
`outcomes.csv`, with the answer key optional.

### Input format

`orders.csv` needs an order id, a date (`day` as a number, or `date` / `created_at` as a date or date-time), a
customer id, pincode, tier, payment method, category and value. Optional columns are hour, phone, device, address,
items, sizes, discount, coupon, channel, otp and the account's creation date. When a column is missing, a neutral
default is used.

Common names and spellings are accepted: `order_id`, `created_at`, `payment_method`, `amount`, "COD", "Cash on
Delivery", "Tier 1", "Tier 3", "Credit Card", and amounts like "1,499.00". Raw phone numbers and addresses are
hashed as they are read, and address length and landmark are worked out from the text.

`outcomes.csv` needs `order`, `outcome` (`kept` / `delivered`, `rto` / `returned to origin`, `return` /
`returned`) and the day or date the merchant learned it. `loss` is optional: without it the loss is estimated from
the shipping zone, the payment method and the value. Orders placed from the go-live day on, with no outcome, are the
new orders to decide on.

## Defence only

returnguard scores a merchant's own orders and recommends a friendly step. It never cancels an order, never
blocks or blacklists a person, shares nothing outside the machine, and explains every flag in plain words, so a
support agent can explain it to the customer. Nothing in it generates fraud, probes another system or describes
how to evade detection. The synthetic generator exists only to produce labelled data to measure the detector.

## Limits

- **The data is synthetic.** Real merchants are messier, and these numbers test the method, not a promise for a
  real store. The generator's hidden behaviour (honest customers, bracketers, serial returners, COD refusers and
  rings) is in `generate.py` for anyone to inspect.
- **The costs are assumptions.** They are listed in the table above and on the page. Change them in `policy.py`.
- **The health check can't see a change that only shows in outcomes**, such as a courier outage in one region,
  until those outcomes arrive. Retrain every week or two.
- **A ring that uses fresh devices and addresses** would not be linked, and would be scored like any other new
  customer.
- **The model is linear.** A tree ensemble might score higher, at the cost of simpler reason codes and no
  dependencies.

## Repository layout

```
returnguard/
  records.py    orders, outcomes, CSV in and out, rupee formatting
  generate.py   the synthetic merchant and its sealed answer key
  features.py   point-in-time features and plain-English reasons
  model.py      logistic regression and reason codes
  rings.py      the abuse-ring sentinel
  policy.py     steps, costs, threshold tuning
  pipeline.py   train, tune, decide
  score.py      held-out metrics, rupees, baselines, fairness, calibration
  bench.py      the multi-merchant benchmark
  server.py     the local web server (127.0.0.1 only)
  api.py        the JSON the page draws
  web/          the examiner page
tests/          28 tests
samples/        five sample sets, as folders and zips, one in a real store export format
data/, out/     the demo merchant, its decisions and the saved benchmark
docs/           the web app setup guide and screenshots
```
