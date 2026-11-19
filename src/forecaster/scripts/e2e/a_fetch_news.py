"""Stage A: historical GDELT GKG rows for the demo, from BigQuery (dry-run first, refused above the cap).

Two kinds of article, so linking has something to get wrong:
  - the case: URL or title mentions pressure washers;
  - distractors: AD/CVD news about China or Vietnam in the same window (other cases, other products).
Rows come out in the collector's clean schema (what layer 1 reads).
"""
import sys
from pathlib import Path

import pandas as pd
from google.cloud import bigquery

START, END = "2022-11-01", "2023-10-31"
CAP_USD, USD_PER_TIB = 3.0, 6.25
OUT = Path("data/e2e/a_gkg.parquet")
TEXT = ("CONCAT(REGEXP_REPLACE(LOWER(DocumentIdentifier), r'[-_/+.%=?&]+', ' '), ' ', "
        "IFNULL(LOWER(REGEXP_EXTRACT(Extras, r'<PAGE_TITLE>(.*?)</PAGE_TITLE>')), ''))")
SQL = f"""
SELECT GKGRECORDID, CAST(DATE AS STRING) AS DATE, SourceCommonName, DocumentIdentifier, Themes, Locations,
       Organizations, Extras,
       REGEXP_EXTRACT(Extras, r'<PAGE_TITLE>(.*?)</PAGE_TITLE>') AS title,
       REGEXP_CONTAINS({TEXT}, r'pressure ?washer') AS is_case
FROM `gdelt-bq.gdeltv2.gkg_partitioned`
WHERE _PARTITIONTIME BETWEEN TIMESTAMP('{START}') AND TIMESTAMP('{END}')
  AND (REGEXP_CONTAINS({TEXT}, r'pressure ?washer')
       OR (REGEXP_CONTAINS({TEXT}, r'anti ?dumping|countervailing') AND REGEXP_CONTAINS({TEXT}, r'vietnam|china|chinese')))
"""

c = bigquery.Client()
dry = c.query(SQL, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))
gib = dry.total_bytes_processed / 2**30
usd = dry.total_bytes_processed / 2**40 * USD_PER_TIB
print(f"dry run: {gib:.1f} GiB, about ${usd:.2f} (cap ${CAP_USD})")
if usd > CAP_USD or "--dry" in sys.argv:
    sys.exit(0 if "--dry" in sys.argv else 1)
job = c.query(SQL, job_config=bigquery.QueryJobConfig(maximum_bytes_billed=int(dry.total_bytes_processed * 1.2)))
df = job.result().to_dataframe()
df["crawl_time"] = pd.to_datetime(df["DATE"], format="%Y%m%d%H%M%S", utc=True)
OUT.parent.mkdir(parents=True, exist_ok=True)
df.to_parquet(OUT, index=False)
print(f"billed ${job.total_bytes_billed / 2**40 * USD_PER_TIB:.2f}; {len(df)} rows, {int(df['is_case'].sum())} about the case")
