# Web app setup guide

The returnguard examiner page runs the whole risk pipeline on your own computer and shows the result in your
browser. Python generates or reads the orders, trains the model, tunes the thresholds and scores the sealed test.
The page only sends a request and draws the answer, so the server has to be running for the page to work.

![returnguard examiner page](images/hero.jpg)

## 1. What you need

| | |
|---|---|
| Python | 3.10 or newer. Check with `python --version` (on Windows you can also try `py --version`) |
| A browser | Chrome, Edge, Firefox or Safari, any recent version |
| Packages | None. The app uses only the Python standard library |
| Internet | Not needed to run. The page loads its font from Google Fonts when online and falls back to the system font when offline |

No Python yet? Install it from [python.org/downloads](https://www.python.org/downloads/). On Windows, tick
**Add python.exe to PATH** on the installer's first screen.

## 2. Get the code

With git:

```
git clone https://github.com/ShobithBR/Return-guard.git
cd Return-guard
```

Without git: on the [repository page](https://github.com/ShobithBR/Return-guard), choose **Code → Download ZIP**,
unzip it, and open a terminal in the unzipped folder.

## 3. Start the app

```
python -m returnguard serve
```

The terminal prints `returnguard is running at http://127.0.0.1:8000/` and your browser opens on that address.
Keep the terminal open while you use the page. Press **Ctrl+C** in it to stop.

Other ways to start it:

| | |
|---|---|
| Windows, by double-click | `start-web.bat` |
| macOS or Linux | `./start-web.sh` |
| A different port | `python -m returnguard serve --port 9000` |
| Don't open a browser | `python -m returnguard serve --no-browser` |

If port 8000 is taken, the app tries the next 20 ports and prints the one it used.

The first score takes about 4 seconds. That covers 90 days of orders (about 17,800), training, tuning and
scoring the test.

## 4. A tour of the page

| Section | What it shows | What to try |
|---|---|---|
| **Hero** | Precision and recall with 95% intervals, net saved and the cost of false positives, all on the sealed test fortnight. Below it, how the 90 days were split by time (including the recent orders whose outcome hasn't settled, which are left out), the go-live day, and the model's health check | Change orders per day, the seed, or **Drift**, and press **Run merchant** |
| **Trade-off** | A precision-recall curve over the test orders, the confusion matrix, and the rupees at the chosen threshold. The ring marks the threshold chosen on validation | Drag the slider, or click the curve. **Back to the validated threshold** resets it |
| **Money** | Losses, what the steps prevented, both halves of the false-positive cost (the step itself, and customers who walked away), and what was still lost. The table lists every cost assumption | Compare RTO and returns: RTO is much easier to catch |
| **Rules** | Five simple rules scored on the same orders with the same costs | Notice that prepay-for-every-COD barely breaks even |
| **Fairness** | Flag rate, false-alarm rate and precision by pincode tier and by payment, plus calibration | Press **Compare a region-blind model** to retrain without tier and pincode features (about 5 seconds) |
| **Queue** | Every flagged order, riskiest first, with its reasons. On a scored run, each also shows what really happened | Filter to **False alarms** to see what the model got wrong and why. Use ↑ and ↓ to move through the list. **Download every decision as CSV** saves the queue |
| **Rings** | Linked groups of four or more accounts, why each was flagged, and whether it was a planted ring | Compare **New rings, seen only in the test fortnight** with the total |
| **Try an order** | Scores an order you describe with the model just trained, against this merchant's history | COD, an unverified phone, two sizes, 1 am, from a social-media link. Then switch to UPI with a repeat customer |
| **Robustness** | The saved benchmark over 40 unseen merchants. Each bar is one merchant | Switch between **Steady** and **Drift**. **Run 16 merchants** runs a fresh, smaller benchmark in about a minute |
| **Method** | Why the test is honest, the defence-only statement, and the limits | |

## 5. Upload files

Open the **Your files** tab in the hero panel.

![Upload tab](images/upload.jpg)

1. Download a sample set from the list in that tab, or use the zips in [`samples/`](../samples).
2. Drop the zip on the box, or choose it. You can also pick `orders.csv` and `outcomes.csv` separately.
3. Press **Score my files**.

| Sample | What it shows |
|---|---|
| `small-shop.zip` | 60 orders a day, steady: a quick first upload |
| `festive-quarter.zip` | the demo merchant: 160 orders a day with a Diwali spike |
| `outage-and-rings.zip` | the same merchant with a courier outage and new abuse rings in the test fortnight |
| `large-brand.zip` | 300 orders a day: a large upload |
| `store-export-format.zip` | `small-shop` written the way a real store export looks: dates, raw phone numbers and addresses, "COD", "Tier 3", "Delivered", and no loss column |

Each sample zip holds `orders.csv`, `outcomes.csv` and `answer_key.json`. With the key, the page scores the queue
exactly as for a synthetic run. Without the key, you get the queue, the reasons and the rings, but no precision or
recall, because nothing says what really happened.

To use your own data, export `orders.csv` and `outcomes.csv` from your store. The reader accepts common column
names, dates and spellings (see the README's input format), and hashes raw phone numbers and addresses as it
reads them. Orders placed from the go-live day on (the day after the last known outcome), with no outcome, are the
new orders to decide on. At least 300 settled orders need a known outcome to train on. The upload
limit is 12 MB, so zip larger files first.

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| "The returnguard server isn't running" | Start it with `python -m returnguard serve` and open the address it prints. The page doesn't work when opened as a file |
| `python` is not recognised | Try `py -m returnguard serve` on Windows, or `python3 -m returnguard serve` on macOS and Linux |
| `No module named returnguard` | Run the command from the repository's top folder, the one holding `README.md` |
| "Open the app at http://127.0.0.1" | The server answers only on `127.0.0.1` or `localhost`. Use that address |
| Port already in use | Pass `--port 9000`, or close the other program |
| An upload error | The message says what is wrong. Download a sample set to compare formats |
| `answer_key.json belongs to different files` | Upload the key from the same sample set, or leave it out |

## 7. For developers

```
python -m pytest            # 28 tests, about 20 seconds
python -m returnguard demo  # rewrite data/, out/decisions.csv and out/benchmark.json
```

| Endpoint | Method | What it does |
|---|---|---|
| `/api/run` | POST `{seed, per_day, drift}` | Generate a merchant, then train, tune and score it |
| `/api/upload` | POST `{orders, outcomes, answer_key?}` or `{zip}` (base64) | Score uploaded files |
| `/api/blind` | POST `{}` | Retrain the last merchant without region features and compare |
| `/api/score` | POST order fields | Score one hypothetical order |
| `/api/benchmark` | GET, or POST to start a 16-merchant run | Benchmark results |
| `/api/decisions.csv` | GET | The last queue with steps and reasons |
| `/api/samples`, `/api/samples/<name>.zip` | GET | List or download the sample sets |

The server listens only on `127.0.0.1` and answers only requests whose Host is `127.0.0.1` or `localhost`. It
serves only files inside `returnguard/web/`, and caps request bodies at 12 MB.
