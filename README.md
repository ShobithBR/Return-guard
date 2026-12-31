# returnguard: a return and RTO risk scorer, measured honestly

**Razorpay Buildathon, Track 02: AI Risk Manager.** The direction is a **return-risk scorer**, with an
**abuse-ring sentinel** built in.

![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3fd2bc?style=flat-square)
![No dependencies](https://img.shields.io/badge/dependencies-none-3fd2bc?style=flat-square)
![Tests](https://img.shields.io/badge/tests-19%20passing-3fd2bc?style=flat-square)
![Held-out precision](https://img.shields.io/badge/held--out%20precision-57.6%25-3fd2bc?style=flat-square)
![Held-out recall](https://img.shields.io/badge/held--out%20recall-55.9%25-3fd2bc?style=flat-square)
![Defence only](https://img.shields.io/badge/defence-only-8ab8ff?style=flat-square)
![Currency](https://img.shields.io/badge/currency-INR%20%E2%82%B9-8ab8ff?style=flat-square)

![returnguard examiner page: catches 51% of losses and is right 60% of the time it acts](docs/images/hero.jpg)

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

Every number below comes from a **sealed test fortnight**. The model learns on the oldest orders, the two
thresholds are tuned on the next block, and only then is the last fortnight scored, against outcomes that live in
a separate answer key.

### 40 unseen merchants (seeds 5001-5020 and 6001-6020, never used in development)

| | Steady (20 merchants, 62,983 test orders) | Drift (20 merchants, 79,760 test orders) |
|---|---:|---:|
| Loss rate in the test fortnight | 32.3% | 33.8% |
| **Precision**: share of flags that were really sent back | **57.6%** (52.3-65.9%) | **60.7%** (56.1-65.9%) |
| **Recall**: share of sent-back orders flagged | **55.9%** (48.0-64.5%) | **56.5%** (46.2-64.0%) |
| AUC | 0.752 (0.733-0.772) | 0.761 (0.738-0.781) |
| Orders flagged | 31.5% | 31.6% |
| False-alarm rate on orders that were kept | 19.8% | 18.8% |
| Losses prevented, per merchant | ₹71,092 | ₹94,827 |
| **Cost of false positives, per merchant** | **₹28,922** | **₹32,003** |
| **Net saved, per merchant** | **₹35,634** | **₹53,512** |
| Net saved per 1,000 orders | ₹11,299 | ₹13,429 |
| Beats the best simple rule on net saved | **20 of 20** | **20 of 20** |

Ranges are the worst and best merchant. "Drift" adds a courier outage in tier-3 pincodes during the test
fortnight, more abuse rings, some of which only appear in the test fortnight, and 25% more volume. The demo merchant
(seed 20261215) has its own 95% bootstrap intervals on the page: precision 60.1% (56.9-62.8%) and recall 50.6%
(47.7-53.3%).

### Against the rules a merchant would write

The same test orders and the same costs. Each rule uses the strong step on the orders it picks. These are
means over the 20 steady merchants.

| Who gets the step | Precision | Recall | Flags | Net saved |
|---|---:|---:|---:|---:|
| **returnguard** | **57.6%** | **55.9%** | 31.5% | **₹35,634** |
| First-time COD orders | 44.6% | 36.8% | 26.6% | ₹12,099 |
| Customers who sent an order back before | 42.8% | 28.7% | 21.6% | ₹6,797 |
| COD to the worst 15% of pincodes | 48.7% | 13.9% | 9.2% | ₹6,766 |
| Every COD order | 40.6% | 67.1% | 53.3% | ₹1,511 |
| COD orders over ₹1,500 | 45.5% | 29.0% | 20.6% | −₹11,426 |

Asking every COD customer to prepay catches more, but it drives away so many genuine customers that it barely
breaks even.

### Fairness

Pincode tier tracks income and region. A model that uses it asks honest tier-3 customers to do more:

| False-alarm rate on kept orders | Tier 3 | Metro | Precision | Recall | Net saved |
|---|---:|---:|---:|---:|---:|
| With region features | 28.3% | 15.5% | 57.6% | 55.9% | ₹35,634 |
| **Region-blind** (no tier, no pincode history) | **21.9%** | **20.4%** | 57.2% | 56.1% | ₹33,619 |

Dropping region nearly closes the gap, for 0.4 points of precision and about 6% of the savings. Which one to
ship is the merchant's policy choice. The page shows both side by side for any merchant.

### Abuse rings

Across the 40 merchants, 407 of 460 planted rings were caught (88%). 410 of 411 flagged groups were real rings.
Rings that first appear in the test fortnight are harder: 72 of 120 were caught, through shared devices and
addresses alone.

### Honest error list

- **Returns are harder than RTO.** On the demo merchant, the AUC against kept orders is 0.79 for RTO and 0.70
  for returns. Many returns are decided after delivery, and nothing at checkout predicts them.
- **About 44% of losses still get through.** returnguard reduces losses; it doesn't remove them.
- **About one in five kept orders gets a step.** Most of those steps are a call or a ₹3 prepayment request, but
  15% of COD customers asked to prepay walk away. That is why false positives cost about 40% of what the
  steps prevent.
- **Tier-3 customers see more false alarms** unless the region-blind model is used.
- **Rupee figures are expected values** under the step costs above. A merchant should measure those success
  rates and drop-off rates with an A/B test before trusting the savings.

## How it stays honest

| Guarantee | How it is enforced | Test |
|---|---|---|
| The scorer never sees test outcomes | Test outcomes are written only to `answer_key.json`. Only `score.py` reads it | `test_the_scorer_never_reads_the_key_or_the_generator`, `test_test_window_outcomes_are_not_handed_to_the_model` |
| Features are point-in-time | Orders are replayed in time order. An outcome counts only from the day the merchant would learn it | `test_features_only_use_outcomes_known_before_the_order` rewrites future outcomes and checks that past features don't move |
| Thresholds come from validation only | The test queue is never labelled, so tuning can't touch it | `test_the_queue_does_not_influence_the_model_or_thresholds` removes the queue entirely and gets the same model |
| False positives are paid for | Every flagged kept order is charged the step's cost plus lost margin | `test_false_positives_are_charged_their_lost_margin` |
| Beats simple baselines | Five rules, scored on the same orders and costs | `test_held_out_results_are_honest_and_beat_simple_rules` |
| Uncertainty is shown | 300-sample bootstrap 95% intervals for precision and recall, and a benchmark over 40 merchants | — |

## Architecture

GitHub doesn't run scripts in a README. So each block in the diagram is numbered, and **the panel with the same
number below it opens when you click it**. Each panel says what the block is, how it works, and what it hands on.

```mermaid
flowchart TD
    IN["① Inputs<br/>orders.csv · outcomes.csv"]:::data
    KEY[("⑧ answer_key.json<br/>sealed test outcomes")]:::sealed
    F["② features.py<br/>point-in-time replay"]:::step
    M["③ model.py<br/>logistic regression + reasons"]:::step
    R["④ rings.py<br/>abuse-ring sentinel"]:::step
    P["⑤ policy.py<br/>steps, costs, thresholds"]:::step
    PL["⑥ pipeline.py<br/>split by time, decide"]:::step
    Q["⑦ Decision queue<br/>step + 3 reasons per order"]:::data
    S["⑨ score.py<br/>held-out metrics in ₹"]:::judge
    B["⑩ bench.py<br/>40 unseen merchants"]:::judge
    W["⑪ server.py + web/<br/>examiner page"]:::ui

    IN --> F --> M --> PL
    IN --> R --> PL
    P --> PL
    PL --> Q --> S
    KEY -.->|"only the scorer reads it"| S
    S --> B
    S --> W
    Q --> W

    classDef data fill:#12302c,stroke:#3fd2bc,color:#e8f5f2
    classDef step fill:#14232a,stroke:#8ab8ff,color:#e8f0ff
    classDef judge fill:#2a1d18,stroke:#ff8f6b,color:#ffeae2
    classDef sealed fill:#2a1d18,stroke:#ff8f6b,color:#ffeae2,stroke-dasharray:5 4
    classDef ui fill:#1d1a2e,stroke:#b9a4ff,color:#efeaff
```

Teal blocks are data, blue blocks are the risk engine, coral blocks are the judge. The dashed line is the only
place test outcomes enter, and only the scorer is on the other end of it.

<details>
<summary><b>① Inputs</b>: what the merchant already has</summary>

<br>

**What it is.** There are two CSV files. `orders.csv` has one row per order, with the facts known at checkout:
when it was placed, payment method, category, value, items, sizes of the same item, discount, coupon, channel,
pincode and its tier, address length, landmark, whether the phone passed OTP, and when the account was created.
Phone, device and address are opaque hashed ids, used only to link accounts.

`outcomes.csv` holds what the merchant has learned so far: `kept`, `rto` or `return`, the **day it learned it**,
and the rupee loss.

**How it works.** An order with no outcome row is a new order still to be scored, and it goes to the queue.
`records.py` reads both files and rejects unknown values with a message that names the column and the value.
Money is kept in paise as integers, so no rupee figure gets a rounding error.

**Hands on.** Orders and known outcomes go to ② and ④.

</details>

<details>
<summary><b>② features.py</b>: 36 facts per order, using only the past</summary>

<br>

**What it is.** This block turns each order into 36 numbers the model can weigh.

| Group | Examples |
|---|---|
| The order itself | COD, tier-3 pincode, apparel, log of value, 3+ items, **several sizes of one item**, discount of 40%+, first-order coupon, placed midnight to 6 am, came from a social-media link |
| The checkout details | short address, no landmark, phone not verified by OTP, first order, account created that day or the day before |
| History | the customer's past send-back rate, the pincode's past send-back rate, how much pincode history there is |
| Links | linked to 3+ accounts, the linked accounts' send-back rate, device shared with another account, address used by several accounts in 30 days, repeat orders from one phone in 24 hours |
| Crosses | COD × tier 3, COD × first order, COD × unverified phone, apparel × several sizes |

**How it works.** Orders are replayed in time order. Before each order is scored, the block applies **only the
outcomes whose `known_day` is earlier than the order's day**. So a return that happens next week can't make
today's order look risky. Rates are smoothed towards the merchant's overall rate, so a customer with one return
in one order doesn't jump to 100%. A union-find structure joins accounts that share a device or address, and
tracks each linked group's size and losses.

**Hands on.** A feature row per order goes to ③, and readable facts per order go to the reason codes.

**Tested by** `test_features_only_use_outcomes_known_before_the_order`, which rewrites every future outcome and
checks that no past feature changes.

</details>

<details>
<summary><b>③ model.py</b>: a risk score and the reasons behind it</summary>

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

**Hands on.** A score and up to three reasons per order go to ⑥.

</details>

<details>
<summary><b>④ rings.py</b>: groups of accounts acting together</summary>

<br>

**What it is.** The abuse-ring sentinel. It finds groups of accounts linked by a shared device or address, and
flags the ones that look organised.

**How it works.** A union-find joins accounts that share a device or address. A group is flagged when all
three of these hold:

1. it has **4 or more accounts**, which families and offices that share a device rarely reach;
2. it is **tightly tied**: 3 or more accounts on one device, or all accounts created within 10 days;
3. it is **too new to judge** (fewer than 3 known outcomes) or **already sends back half its orders**.

Each flag carries its evidence in words, such as *"5 accounts on one device; 12 of 13 known orders sent back"*.
Before the merchant decides anything about a group, a person looks at it. Nothing is blocked automatically.

**Hands on.** Flagged groups go to ⑥. Their orders get the strong step whatever their score.

**Measured:** across 40 unseen merchants it caught 407 of 460 planted rings, and 410 of the 411 groups it
flagged were real rings.

</details>

<details>
<summary><b>⑤ policy.py</b>: what to do, and what it costs</summary>

<br>

**What it is.** The menu of steps, what each one costs, and the search for the two thresholds.

| Step | Cost | Stops RTO | Stops returns | Genuine customers who walk away |
|---|---:|---:|---:|---:|
| Ship as usual | — | — | — | — |
| Confirm by call or WhatsApp | ₹6 | 30% | 5% | 3% |
| Ask for prepayment (COD) | ₹3 | 80% | 10% | 15% |
| Check by hand (prepaid) | ₹40 | 30% | 35% | 3% |

**How it works.** Each order's value under a step is `rupees stopped − step cost` when it really comes back, and
`− step cost − 35% margin × the chance the customer walks away` when it would have been kept. That second line is
the **false-positive cost**, and it's charged on every false alarm.

Orders are sorted by risk. Two thresholds are then searched over 201 score percentiles. Orders above the higher
threshold get the strong step, and orders between the two get a confirmation call. Prefix sums make this search
of about 40,000 pairs take milliseconds. The pair with the highest net rupees **on the validation window** wins.

**Hands on.** Two thresholds and the step for any score go to ⑥.

</details>

<details>
<summary><b>⑥ pipeline.py</b>: the time split and the decisions</summary>

<br>

**What it is.** The block that ties the others together.

**How it works.**

```
labelled orders, oldest first  ──►  first 2/3: the model learns   (Oct 1 – Nov 19, 9,691 orders)
                                    last 1/3: thresholds tuned    (Nov 20 – Dec 14, 4,981 orders)
orders with no outcome yet     ──►  the queue: scored and decided (Dec 15 – Dec 29, 3,123 orders)
```

Nothing is shuffled, so the model is always judged on a later period than it learned from, the way it would be
used in a real store. If fewer than 300 orders have a known outcome, or they're all of one kind, it stops with a
message that says so instead of training a bad model.

**Hands on.** For every queue order, a step and up to three reasons go to ⑦.

**Tested by** `test_the_queue_does_not_influence_the_model_or_thresholds`, which deletes the queue and checks that
the model and thresholds come out identical.

</details>

<details>
<summary><b>⑦ Decision queue</b>: what the merchant acts on</summary>

<br>

**What it is.** The output a merchant uses: every new order with its risk, its step and its reasons, riskiest
first. The CLI writes it to `out/decisions.csv`. The web page lists it and lets you download it.

```
order,risk,action,what_to_do,reason_1,reason_2,reason_3
OD117155,0.978,prepay,Ask for UPI prepayment or a token advance,3 sizes of the same item in the cart,COD with an unverified phone,COD on a first order
```

On the demo merchant, 859 of 3,123 new orders get a step: 506 are asked to prepay, 187 get a confirmation call
and 166 get a manual check. The other 2,264 ship as usual.

</details>

<details>
<summary><b>⑧ answer_key.json</b>: the sealed truth</summary>

<br>

**What it is.** The real outcome of every queue order, plus the planted abuse rings. The generator writes it, and
**only the scorer reads it**.

**How it works.** The synthetic merchant (`generate.py`) has hidden customer types: honest customers, size
bracketers, serial returners, COD refusers and rings. It also has a Diwali spike, and optionally a courier outage.
Outcomes in the test fortnight are written only to this file, never to `outcomes.csv`. For your own data, you can
upload a key in the same shape, or leave it out and get the queue without a score.

**Tested by** `test_the_scorer_never_reads_the_key_or_the_generator`, which fails if any engine module mentions the
key or the generator, and `test_test_window_outcomes_are_not_handed_to_the_model`.

</details>

<details>
<summary><b>⑨ score.py</b>: the judge, in rupees</summary>

<br>

**What it is.** It compares the queue's decisions with the sealed key and reports everything a sceptical examiner
would ask for.

| Measure | On the demo merchant |
|---|---|
| Precision with a 95% bootstrap interval (300 resamples) | 60.1% (56.9–62.8%) |
| Recall with a 95% bootstrap interval | 50.6% (47.7–53.3%) |
| AUC, average precision, Brier score | 0.746, PR curve, 0.182 |
| Losses prevented, **false-positive cost** (step cost + lost margin), still lost, net | ₹62,598 · **₹21,047** · ₹2,34,068 · ₹35,388 |
| Five simple rules on the same orders and costs | best rule nets ₹12,807 |
| Fairness by tier and by payment | flag rate, false-alarm rate, precision, recall |
| Calibration in 10 bands | predicted against actual |
| Rings caught against rings planted | 8 of 9, all flags real |

**Hands on.** A report to ⑩ and ⑪.

</details>

<details>
<summary><b>⑩ bench.py</b>: is it luck?</summary>

<br>

**What it is.** It repeats the whole run on 40 merchants that were never used during development: 20 steady
(seeds 5001–5020) and 20 with drift (seeds 6001–6020: a tier-3 courier outage, more rings, new rings only in
the test fortnight, and 25% more volume). Each merchant is scored with and without region features.

**How it works.** Merchants run in parallel processes, and all 40 take about 100 seconds. It reports the mean,
the worst and best merchant, and how often the model beats the best rule. It beat the best rule on 40 of 40.
The result is saved to `out/benchmark.json`, which the page shows.

</details>

<details>
<summary><b>⑪ server.py + web/</b>: the examiner page</summary>

<br>

**What it is.** A local web server, written with the Python standard library only, and a single page with no
frameworks.

**How it works.** The page asks the server to generate or read a merchant, then draws the answer. Python does
the training, tuning and scoring. The page computes one thing itself: the live threshold slider. It replays the
held-out orders with the same cost rule as `policy.py`, and it matches the backend to the rupee.

The server answers only on `127.0.0.1`, refuses any other Host header, serves only files inside `web/`, and caps
uploads at 12 MB. See the [web app setup guide](docs/web-app-setup.md).

</details>

## Run it

```
python -m returnguard serve                  # the examiner web app
python -m returnguard demo                   # generate the demo merchant, score it, benchmark 40 merchants
python -m returnguard run data/input         # score any folder with orders.csv and outcomes.csv
python -m returnguard score data/input data/answer_key.json
python -m returnguard bench --merchants 20   # 20 steady + 20 drift merchants, about 100 seconds
python -m returnguard samples                # rewrite the sample sets in samples/
python -m pytest                             # 19 tests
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

`orders.csv`: `id, day, hour, customer, phone, device, address, pincode, tier, payment, category, value, items, sizes,
discount, coupon, channel, address_len, landmark, otp, account_day`. Phone, device and address are opaque
hashed ids. `value` is in rupees.

`outcomes.csv`: `order, outcome, known_day, loss`. The outcome is `kept`, `rto` or `return`. `known_day` is the day
the merchant learned it. Orders without an outcome form the queue to score.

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
tests/          19 tests
samples/        four sample sets, as folders and zips
data/, out/     the demo merchant, its decisions and the saved benchmark
docs/           the web app setup guide and screenshots
```
