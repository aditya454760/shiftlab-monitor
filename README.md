# ShiftLab Monitor

**Know whether a fixed batch of classification predictions meets its accuracy target, even when ground truth is incomplete.**

ShiftLab Monitor is a dependency-free browser tool, Node CLI, and JavaScript library. It computes deterministic performance bounds, distinguishes settled from unresolved decisions, and produces reproducible samples for manual label review.

## Quick start

### Browser — no installation

Download/open **ShiftLab-Monitor.html** in a modern desktop browser. Click **Try sample data** or select a UTF-8 CSV. Map prediction, actual class, optional group, and optional unique ID, then enter a target percentage. Data stays local; the app does not make network requests.

```csv
id,prediction,actual,group
a01,billing,billing,week-1
a02,refund,,week-1
a03,support,billing,week-2
```

One row represents one fixed prediction. Blank actual means pending; labels are case-sensitive, trimmed strings. Text such as `NA` is a class, not missing. Quoted fields support commas, escaped quotes, line breaks, and surrounding horizontal whitespace. Blank physical lines are ignored. Unique IDs, when mapped, must be nonempty and unique. Stable IDs are recommended.

The accuracy target defaults to 80% in every interface. It is illustrative; choose a requirement that is appropriate for your use case. The report shows label coverage, possible full-batch accuracy, decision status, and the number of additional correct or incorrect outcomes needed to settle the target.

Click **Export review IDs** to draw a sample from pending rows. Leave the seed blank for an automatically generated seed, or enter a uint32 seed (0–4294967295) to repeat a draw. Download **Save JSON report** for machine-readable results. Export uses the browser's built-in Web Crypto API; a modern browser with Web Crypto enabled is required. Review files and reports contain data-derived identifiers and labels; treat them as private.

### Command line

Requires Node.js 20 or newer. Use standard CSV headers `prediction` and `actual`; `id` and `group` are optional.

```sh
node cli.js examples/tickets.csv 80 2 42 > report.json
```

Arguments: CSV path, target percentage (default 80), optional pending sample size (default 0), optional integer seed. Explicit seed zero is valid. A missing seed generates one; a sample size greater than the pending pool returns all pending rows. Blank, nonnumeric, or out-of-range thresholds are invalid. The CLI emits JSON on stdout and errors on stderr.

| Exit code | Meaning |
|---:|---|
| 0 | Meets target |
| 1 | Invalid input or runtime error |
| 2 | Below target |
| 3 | Unresolved |

The demo exits 3 by design, so do not treat all nonzero codes as crashes. Here is a simple shell integration:

```sh
status=0
node cli.js predictions.csv 80 25 42 > report.json || status=$?
case "$status" in
  0) echo "Target guaranteed for this batch" ;;
  2) echo "Target cannot be met; investigate" ;;
  3) echo "Unresolved; request or wait for labels" ;;
  *) echo "Monitor failed" >&2; exit 1 ;;
esac
```

### JavaScript library

```js
const { parseCSV, assess, seededSample } = require('./core');
const data = parseCSV('prediction,actual\na,a\na,');
const { summary, pending } = assess(data, {}, 0.8);
const review = seededSample(pending, 1, 42);
console.log(summary.overall, review);
```

Pass column mapping as the second argument of `assess(data, {prediction: 'pred', actual: 'truth', group: 'team', id: 'ticket'}, 0.8)`. Set optional group or ID to an empty string to disable automatic mapping. The target is a fraction in the API, but a percentage in the browser and CLI.

## What the monitor measures

For a fixed batch with N predictions, C confirmed correct and P pending:

```
lower = C / N
upper = (C + P) / N
```

- **Meets target:** lower ≥ target.
- **Below target:** upper < target.
- **Unresolved:** the remaining outcomes can still change the decision.

These are exact worst/best-case bounds for the current batch, not statistical confidence intervals, forecasts, or estimates of a future batch. The bound width is P/N. Labelled-row accuracy, majority baseline, balanced accuracy and per-class precision/recall are descriptive of labelled rows only. Early labels may be highly selective; never treat observed accuracy as final.

The additional-correct/incorrect counts show how many pending outcomes of the indicated kind suffice to settle the decision, without assumptions about other pending outcomes. Zero means already settled in that direction; null means that outcome is impossible. They are not expected labeling costs, nor guaranteed sample sizes. The pending accuracy required is the minimum correct share among all pending outcomes needed to meet the target (null if no pending outcomes or meeting is impossible).

## Review provenance

Review sampling uses versioned Mulberry32 with rejection-based integer selection and a partial Fisher–Yates shuffle. It is a deterministic pseudorandom draw, not cryptographic randomness. Identical input text, mapping, seed, algorithm version and sample size reproduce the selection. Automatic seeds are drawn using platform cryptographic randomness. Draws are without replacement within a single sample; different draws can overlap.

Review metadata includes the uint32 seed, algorithm, SHA-256 fingerprint of UTF-8 decoded CSV text (with a leading BOM removed; all other characters and line endings preserved), column mapping, requested, selected and pending counts. `record` is the 1-based data-record index after the header, ignoring blank records; `sourceLine` is the 1-based physical starting line in the CSV text, including header and blank lines. Multiline records may span several physical lines. Prefer stable IDs to either numbering system when joining results.

See [REPORT-FORMAT.md](REPORT-FORMAT.md) for the JSON contract. A review sample is not a full-batch estimate. No review queue prioritization, label-cost optimization, or causal inference is implemented.

## Worked examples

- `examples/tickets.csv`: small illustrative support-ticket demo; 10 labels, 2 pending, 66.67–83.33% full-batch accuracy at the 80% target.
- `examples/delayed-early.csv` and `examples/delayed-late.csv`: **synthetic** snapshots of the same 120 tickets. Early: 24/120 labels, all initially correct, bounds 20–100%, unresolved; 72 further correct answers are needed to guarantee 80%. Late: all labels resolved, final 90/120 (75%), below target. This controlled example illustrates misleading early-label accuracy; it is not evidence from a real deployment.
- `examples/million-report.json`: preserved v0.1 retrospective report (legacy format) from 1,008,259 predictions of the earlier France household electricity pilot (histogram boosting, seed 0); earlier project review reported matching monthly accuracies and overall 79.40%. Raw records are not included. Source: https://doi.org/10.24432/C58K54 (Hebrail and Berard, CC BY 4.0). This is historical correctness evidence, not a fresh benchmark or a delayed-label evaluation.

### Million-row pending-label replay

The repository includes a compact lossless replay fixture from the archived **fullLinear seed 0** model (distinct from the HGB report above). It contains the original 1,008,259 prediction/outcome pairs in chronological order. No new predictions were trained or fabricated. Every fifth record's actual label is deliberately withheld in the pending snapshot; this is an artificial software exercise, not observed delays.

Generate the two CSVs locally (roughly 21 MB each; no network or external dependencies):

```sh
node examples/generate-million.js
node cli.js examples/generated/million-pending.csv 80 25 42 > pending-report.json
node cli.js examples/generated/million-resolved.csv 80 > resolved-report.json
```

The generator refuses to overwrite existing CSVs. Pass an unused directory as its optional argument to regenerate elsewhere. The pending CLI invocation intentionally exits 3; the resolved invocation exits 2. The versioned checked-in reports are `examples/million-pending-report.json` and `examples/million-resolved-report.json`.

| Metric | Pending replay | Resolved replay |
|---|---:|---:|
| Rows | 1,008,259 | 1,008,259 |
| Known | 806,608 | 1,008,259 |
| Pending | 201,651 | 0 |
| Confirmed correct | 619,220 | 773,980 |
| Full-batch bounds | 61.41–81.41% | 76.76–76.76% |
| 80% target | Unresolved | Below target |

The replay test regenerates files, runs the CLI, checks archived accuracy, verifies 24 cohort-specific bounds and seed 42 review IDs, and compares both reports byte-for-value. See [DATA-NOTICE.md](DATA-NOTICE.md) and `examples/replay/metadata.json` for provenance, source checksums, and distinct dataset terms.

## Development

```sh
node build.js --check
node --test
node build.js
```

Edit `core.js`, `template.html`, or the embedded demo CSV, then regenerate the HTML. CI checks the generated artifact before testing and detects a dirty generated file. No npm dependencies are required for the CLI, browser app or Node tests. Optional real-browser tests use Python and Playwright:

```sh
python -m pip install playwright==1.62.0
python -m playwright install chromium
python tests/browser_test.py
```

Set `CHROMIUM_EXECUTABLE` to a local Chromium executable if needed. The manual Chrome release checks passed on Windows, and the automated Playwright suite passed in Chromium in the GitHub Actions browser job ([run](https://github.com/aditya454760/shiftlab-monitor/actions/runs/50509046058)). Other browsers have not been tested automatically. See [BROWSER-SMOKE-TEST.md](BROWSER-SMOKE-TEST.md) for the local release gate and manual download verification, and [VALIDATION.md](VALIDATION.md) for the current validation record. Node tests can be invoked from outside the repository using absolute paths; CI tests both working directories.

## Limitations

Single-label classification only. No probability calibration, time alignment, multi-label classification, anomaly detection or automatic deployment decisions. CSV is processed in memory; split very large logs into meaningful cohorts or use the CLI. A production memory/performance benchmark and testing in browsers other than Chromium remain open. The tool does not establish fairness, a model's safety, a business threshold, or that delay is random. Review a model and the data before taking operational action.

This is an early software release (v0.1.2). The software is available under the [MIT License](LICENSE). Third-party derived replay data retain their separate terms in [DATA-NOTICE.md](DATA-NOTICE.md).
