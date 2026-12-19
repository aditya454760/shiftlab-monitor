# Local-browser release gate

Status: manual smoke test passed in Windows Chrome 159.0.8154.60 on 19 December 2026. Automated Playwright checks passed in Chromium on GitHub Actions for the v0.1.2 release commit ([run](https://github.com/aditya454760/shiftlab-monitor/actions/runs/50509046058)). The tests use the local `file://` application intentionally, not a server-hosted page.

## Automated test (recommended)

From a terminal with Node.js 20+ and Python installed:

```sh
python -m pip install playwright==1.62.0
python -m playwright install chromium
python tests/browser_test.py
```

The suite opens the actual generated HTML from disk, operates the native file input through Chromium's file chooser, verifies both JSON downloads and exact SHA-256/report/sample parity with the Node CLI, and checks target changes, text escaping, invalid data and mobile layout. The GitHub browser workflow executes the same suite. Do not mark it passed merely because the simulation tests pass.

## Manual fallback (Chrome or Edge on your computer)

1. Clone or download this repository and double-click `ShiftLab-Monitor.html`. Confirm the address starts with `file:///`.
2. Use the actual file picker to choose `examples/delayed-early.csv`. Keep the default target of 80%.
3. Verify **96 pending**, **20.00% – 100.00%**, and **Unresolved** (24/120 labels received).
4. Enter sample size **9** and seed **42**. Click **Export review IDs**, then **Save JSON report**. Save both downloads. Export the review again with the same seed and verify the two review files are identical.
5. Run the independent checker, substituting the actual download paths:

   ```sh
   node examples/verify-browser-exports.js examples/delayed-early.csv shiftlab-report.json review-ids.json
   ```

   Expected: `PASS: report, SHA-256 fingerprint, column mapping, and seeded review IDs match.`
6. Open `examples/delayed-late.csv` through the file picker. Expect 0 pending, 75.00% – 75.00%, Below target, and disabled review export.
7. Record browser name/version, OS, date, and whether file picking, downloads, checker and late-snapshot checks passed. Check the browser console for errors. These results are needed before public release.

The manual checker verifies content, not the fact that the browser actually performed the download; only record PASS after performing the UI steps.


## Manual validation results (19 December 2026)

- Browser: Google Chrome 159.0.8154.60 on Windows, using the exact v0.1.2 HTML via `file://`.
- Early CSV: 24/120 labels, 96 pending, 20.00%–100.00% bounds and Unresolved at 80%.
- Seeded review export: nine pending records with seed 42. Both downloaded JSON files were byte-identical.
- Report and review: the independent Node verifier passed on both browser exports, including SHA-256, column mapping, and deterministic sample replay.
- Late CSV: 120/120 labels, 0 pending, 75.00%–75.00% bounds and Below target. Review export disabled.
- Chrome DevTools console: no errors or issues visible at inspection after the late CSV.
- HTML SHA-256: `4b3f0800498652d095c7d3892bcddf23672f174a67b821efc74a0f067a915227`.

This is a manual smoke test of one browser. Automated Playwright coverage runs in Chromium only; other browsers remain untested.
