# Bucket lifecycle rules

`geophysics-landing-zone` and `geophysics-processed-zone` are created and owned
outside CDK, so `stacks/sip_etl_pipeline.py` imports them with
`Bucket.from_bucket_name`. An imported bucket exposes no lifecycle API, which is
why these rules live here as JSON and are applied with the CLI rather than being
declared in the stack.

Apply (or re-apply after any change):

    AWS_PROFILE=geophysics-admin aws s3api put-bucket-lifecycle-configuration \
      --bucket geophysics-processed-zone \
      --lifecycle-configuration file://processed-zone-lifecycle.json

    AWS_PROFILE=geophysics-admin aws s3api put-bucket-lifecycle-configuration \
      --bucket geophysics-landing-zone \
      --lifecycle-configuration file://landing-zone-lifecycle.json

`put-bucket-lifecycle-configuration` **replaces** the whole configuration, so
edit the file and re-apply rather than issuing a second call — a second call
silently drops the rules from the first.

## Versioning

`geophysics-landing-zone` has versioning **enabled**. Raw uploads are the
provenance behind every `raw_uri` in the runs table, and without versioning a
second upload reusing a filename silently replaces the bytes an existing run
points at — ingest itself is safe (it keys on the content hash) but the link
back to the source would then resolve to the wrong file.

`geophysics-processed-zone` is deliberately left unversioned: its keys embed the
content hash, so a re-ingest rewrites a key with byte-identical content, and
everything in it can be rebuilt from the raw uploads.

## What the rules do, and what they deliberately do not

- **expire-athena-query-results** — Athena writes a CSV plus a metadata file per
  query into `_athena-results/`. They are disposable once read, and they sit
  inside the bucket the Glue tables point at, so they are worth expiring rather
  than letting them accumulate under the same prefix tree as the data. Seven
  days leaves room to re-open a recent result in the console.

- **abort-incomplete-multipart-uploads** — a failed large upload leaves parts
  that are billed but invisible to `ls`. This cannot touch completed objects.

- **expire-superseded-raw-uploads** — once a raw upload has been overwritten,
  the previous version is kept for 90 days. Long enough to notice and recover
  from an accidental overwrite, short enough that superseded copies do not
  accumulate forever. The *current* version of every upload is kept
  indefinitely; this only touches versions something has already replaced.

- **clean-up-expired-delete-markers** — housekeeping that versioning makes
  necessary: deleting an object in a versioned bucket leaves a marker behind,
  and this removes markers with nothing left under them.

Neither bucket expires live data. The current version of every raw upload in
`landing-zone/uploads/`, and every clean Parquet object in `sip_sweeps/` and
`sip_runs/`, is kept indefinitely.
