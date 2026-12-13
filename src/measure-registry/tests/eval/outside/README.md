# The official record against two public trackers

The key `scripts/outside_check.py` compares a built record with. The method, the result and the limits are in
[docs/evaluation/README.md](../../../../../docs/evaluation/README.md), section 2.

| File | What |
|---|---|
| `pages.json` | The two pages: name, address, the dates they carry, and the day they were read (2026-12-13) |
| `key.jsonl` | 39 rows, one per US tariff action the pages list as in effect, decided or under investigation since January 2025. Each row: what the trackers say (`date`, `end`, `rates`), a short quote from each page that says it (`sources`), and the measure of the record it was matched to by hand (`measure_id`, `also`) |

A row is added or corrected only from the pages, never to fit a build. `part_of` marks a row the trackers date
separately that the record holds inside one measure; `alt_date` a day on which the two pages differ.

```
uv run python scripts/outside_check.py --record <repo>/data/official --markdown
```
