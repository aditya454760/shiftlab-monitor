# Data attribution and terms

The MIT software license applies to the software and its original documentation. It does not relicense third-party source datasets or derivative data.

The historical `examples/million-report.json`, the replay fixture `examples/replay/pairs.bin.gz`, its metadata, generated CSV snapshots and their two reports contain results derived from the **Individual Household Electric Power Consumption** dataset by Georges Hebrail and Alice Berard (2006), UCI Machine Learning Repository.

- Source: https://doi.org/10.24432/C58K54
- Dataset terms: [Creative Commons Attribution 4.0 International (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/).
- Changes: the source time series was converted to a binary outcome (power > 1 kW one hour ahead); archived model predictions and binary outcomes were aligned in chronological test order; monthly prediction groups were restored from the archived evaluation counts; sequential IDs were added. The pending snapshot deliberately blanks every fifth actual label. The resolved snapshot retains all outcomes.
- The replay fixture uses the archived fullLinear seed-0 model, a different model from the historical HGB seed-0 report. The simulated mask is not an observed label-arrival process.

No original raw meter measurements or personal IDs are included in the replay. The replay is a software correctness demonstration, not new research evidence.
