# Scheduled model-only collection and bounded checkpoint generations

The scheduled model-only workflow is configured eight times per day, at minute
17 of 00, 03, 06, 09, 12, 15, 18 and 21 UTC (08:17, 11:17, 14:17,
17:17, 20:17, 23:17, 02:17 and 05:17 WITA). A collection
may start late on GitHub Actions; it does not change the six-hour absolute
expiry policy. During gaps or provider outages the dashboard may be
unavailable, rather than showing an expired forecast. Manual refresh and
separate read-only publication remain available. The legacy TAF/QM pipeline
remains gated OFF. No forecast weights or correction calculations change.

Every successful cycle archives exact raw source responses in `source-responses/`,
appends native forecasts without changing any previous rows, preserves a
compressed rolling database in Drive `checkpoints/rolling/` and GitHub
`latest-db`, reads both back and independently restores the new checkpoint.
The publisher accepts only the gated model-only preview with TAF withheld.

## Retention boundary

- Keep the newest **three registered managed generations** on both GitHub
  and Drive, plus all pre-policy backups. The two original raw releases,
  the verified storage cutover and first model-only checkpoint, original
  backups, historical delta segments, validation runs, and raw source
  responses are never retirement targets.
- Only new checkpoints in the dedicated `checkpoints/rolling/` folder
  with an immutable registration of the exact GitHub asset metadata are
  eligible. Incomplete/unregistered uploads and name collisions require
  manual review, not automatic deletion.
- Before retirement, independently download and restore the selected
  newest and proposed old Drive checkpoint. Verify both release payload
  and manifest identities. Compare all prior table row hashes and native
  record IDs with the new candidate, including old collection receipts,
  schema and non-decreasing SQLite sequences. A changed old value stops
  retirement. The current release selection and registered asset IDs are
  checked again before deleting the old GitHub manifest and payload.
- Only after confirming those exact redundant GitHub assets are gone is
  the compressed old Drive payload moved to Trash. Keep its manifest and
  a retirement proof identifying the newer checkpoint and row hashes.
  No permanent Drive deletion or whole-trash emptying is performed.
  Drive Trash may still consume quota until its normal expiry. Do not
  clear unrelated user files. If free space is limited, review the actual
  managed retired files and account quota separately.
- If retention cannot be verified, keep the candidate and report a warning;
  the currently valid model preview may still publish. Six active
  managed payloads trigger backpressure and require review before any
  further acquisition. The Drive capacity preflight also requires at least
  1 GiB reported free space where a quota is provided. No source-response or historical-table row is
  discarded in order to bound checkpoint copies.

At the initial 74 MB checkpoint size the active managed generations occupy
roughly 222 MB per backend, plus pinned pre-policy assets. The full database
can still grow as forecast history grows; this avoids multiplying identical
historical data in every checkpoint without deleting scientific history.
At eight new ~80 MB checkpoints/day, a 30-day Trash window could temporarily hold
roughly 19.2 GB of superseded payloads (theoretical estimate, not measured use). Do not
empty all Trash; review targeted managed files and quota as needed.
Native-archive partitioning and longer-term quota tuning remain separate work.

## Recurring retention repair (experimental)
Following the approved one-time retirement in run 45736679913, the candidate implementation uses direct Drive object IDs for reads, stable release identities (not download counters), verified retained rollback copies, and an immutable `.retiring.json` journal written and read back before any retirement mutation. The pre-acquisition step reconciles pending retirement against the already verified latest GitHub checkpoint; it does not collect or publish when reconciliation fails. Only same-newest-checkpoint journals with matching exact object IDs and proof can resume. A missing active payload requires confirmation of the exact trashed object and absent release pair. Unknown/unregistered payloads, changed latest identity or ambiguous partial state block acquisition for review. Receipts remain immutable; no permanent Drive deletion. A local-only fixture transport simulates Trash in a separate test directory. The existing six-payload backpressure, three-generation retention, pinned backups, freshness gates and TAF withholding remain. Live Drive integration and first production refresh require separate validation; the test workflow has no credentials and no remote writes.

The new rolling checkpoint publication uses the same ID-based readback for the payload and manifest, with the manifest uploaded only after the payload matches. Other archival transports are unchanged.

An interrupted upload can leave a payload without its manifest or immutable registration. Inventory reads now retry transient subprocess timeouts up to three attempts; persistent failures and unregistered names still block acquisition. Review the failed-run logs, exact rolling object identity, registered generations and GitHub release pair before moving an incomplete payload to a separate `checkpoints/recovery-quarantine/` folder. Preserve its exact bytes and archived source responses; do not fabricate a manifest or delete the unknown payload. Rerun only after confirming the verified rolling inventory is complete.

## Reliability monitoring

Drive ID readback logs `DRIVE_READBACK_DIAGNOSTIC` with operation (metadata/media),
HTTP status, allowlisted reason, attempt and elapsed time. A 403 retries only
when the response identifies rate limiting explicitly. Unknown or permission
403 responses stop and require review; never broaden permissions automatically.
HTTP 429 and transient service errors retain bounded read retries. No raw
response bodies, object IDs or credentials are included in these diagnostics.
Retirement reports distinguish latest, registration, inventory and rollback
readback failures. The preflight remains fail-closed and post-collection failure
never invalidates an independently verified checkpoint or weakens retention guards.

An attempt-specific counts-only health artifact and job summary distinguish
passed, failed, unknown and no-new-checkpoint retention. The hourly read-only
TITAN reliability audit monitor (minute 43 UTC) checks the deployed manifest's
absolute expiry and latest completed refresh/retention evidence. It warns within
120 minutes of expiry and marks expired/unavailable/invalid guidance, explicit
refresh failures and failed retention as errors. No artifact means unknown, not
proof of health. GitHub scheduling can itself be late; the separate Cloudflare
watchdog remains the independent fallback. GitHub error notifications depend on
the operator's notification settings. No external alert channel is configured.
