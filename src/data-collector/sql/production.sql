-- Production database only, after schema.sql. Development databases track local paths, so never apply it there.
-- Batches may only reference the production bucket, and a complete batch must name its Parquet. Safe to run again.
ALTER TABLE ops.collector_batches DROP CONSTRAINT IF EXISTS collector_batches_production_uris;
ALTER TABLE ops.collector_batches ADD CONSTRAINT collector_batches_production_uris CHECK (
    (raw_uri IS NULL OR raw_uri LIKE 'gs://trade-risk-data/raw/gkg/%')
    AND (clean_uri IS NULL OR clean_uri LIKE 'gs://trade-risk-data/clean/gkg/%')
    AND (status <> 'complete' OR clean_uri IS NOT NULL)
);
