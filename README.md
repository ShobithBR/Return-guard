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

```
orders.csv + outcomes.csv          answer_key.json (sealed)
        │                                   │
   features.py   point-in-time replay:      │
                 customer, pincode and      │
                 linked-account history     │
        │                                   │
   model.py      logistic regression,       │
                 reason codes per order     │
        │                                   │
   rings.py      union-find over shared     │
                 devices and addresses      │
        │                                   │
   policy.py     two thresholds tuned on    │
                 validation, by net rupees  │
        │                                   │
   pipeline.py ── decisions for the queue ── score.py ── precision, recall, CIs, ₹, rules,
                                                          fairness, calibration, rings
```

- **Features (36).** Payment, tier, category, value, items, several sizes of one item, discount, a first-order
  coupon, late night, social-media click, website, short address, no landmark, unverified phone, first order, account
  age. History terms: the customer's and the pincode's past send-back rates (smoothed), linked accounts and their
  rate, accounts on the device or address, and repeat orders from the phone. Plus COD crosses.
- **Model.** Logistic regression written from scratch, with Adam and L2 regularisation, on standardised features
  clipped to ±4. It trains in about a second on 10,000 orders. A reason code is a feature's push on the log-odds
  against the average order, and it is shown only when the feature is true of this order.
- **Policy.** Orders from flagged abuse groups go straight to the strong step. Every other order is confirmed when
  its risk passes one threshold, and gets the strong step when it passes a second. Both thresholds are chosen on
  the validation window to maximise net rupees.
- **Rings.** These are groups of four or more accounts linked by device or address. A group is flagged when it is
  tightly linked (three or more accounts on one device, or all created within ten days) and either has no history
  yet or sends back half its orders.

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
