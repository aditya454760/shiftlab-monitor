# Report and review format — schema version 1

The browser and CLI produce JSON with the same summary fields. All rates are fractions, not percentages. Counts are integers. This is the initial versioned schema; additive fields may appear.

| Field | Definition |
|---|---|
| `schemaVersion` | String `"1"` |
| `floor` | Accuracy target, 0–1 |
| `columns` | Mapping of prediction, actual, group and id; unused optional columns are null |
| `datasetSha256` | Hex digest of decoded CSV text with any leading BOM removed; present in exported reports, not bare `assess()` output |
| `overall` | Batch metrics (below) |
| `groups` | Same metrics by group with a `group` string; empty if no group mapped |
| `perClass` | Array with label, actual, predicted, hits, recall and precision, counting only labelled rows |
| `majority`, `balanced` | Labelled-row majority baseline and mean recall over actual classes; null with no labels |

Each batch or group object contains `total`, `known`, `correct`, `pending`, `coverage` (known/total), `accuracy` (correct/known or null), `lower`, `upper`, and `status` ("Meets target", "Below target", "Unresolved"). Decision fields:

- `targetCorrect`: minimum total correct count that passes the target.
- `additionalCorrectNeeded`: number of additional confirmed correct outcomes sufficient to guarantee the target; zero if already guaranteed; null if impossible.
- `additionalIncorrectNeeded`: number of additional confirmed incorrect outcomes sufficient to prove a below-target decision; zero if already below; null if impossible.
- `pendingAccuracyRequired`: additionalCorrectNeeded/pending when possible and pending > 0; otherwise null.

## Review export

Browser `review-ids.json` contains `schemaVersion`, `metadata` and `records`. The CLI with a positive sample size places the records under `review` and the same metadata under `reviewMetadata` in the summary. The old CLI `review` array remains an array; the old browser review export was an array and is now a provenance-bearing object.

```json
{
  "schemaVersion": "1",
  "metadata": {
    "algorithm": "mulberry32-fisher-yates-rejection-v1",
    "seed": 42,
    "datasetSha256": "<64 lowercase hexadecimal characters>",
    "columns": {"prediction":"prediction","actual":"actual","group":"group","id":"id"},
    "requested": 1,
    "selected": 1,
    "pending": 2
  },
  "records": [{"record": 7, "sourceLine": 8, "id": "a07"}]
}
```

Record objects carry `record` (1-based data index), `sourceLine` (physical line where the logical data record begins, or null for manually constructed API data without line provenance), and `id` (string or null). Verify the input fingerprint and column mapping before replaying a sampled review. SHA-256 fingerprints are not anonymization or proof of source identity.

The legacy million-row report was intentionally preserved unchanged; it predates schema 1.
