# ClipboardBytes changelog

## 0.3.0 — 2026-12-12

- Introduce native CatCopy observation acquisition.
- Preserve exact acquired representation bytes.
- Verify native publication identity, length and SHA-256.
- Preserve original representation MIME independently
  of semantic classification.
- Preserve original publication timestamps and sequence.
- Integrate canonical Register publication receipts.
- Acknowledge retained observations only after a
  matching successful historical receipt.
- Add event-driven delivery and bounded retry backoff.
- Recover native watcher termination.
- Contain idle watcher lifetime after consumer death.
- Add native headless operation without graphical
  clipboard acquisition.
- Preserve existing graphical presentation and
  legacy acquisition modes.
- Add explicit presentation-only mode.
- Prevent the packaged desktop launcher from
  automatically introducing another historical writer.
- Include all native consumer modules in Debian packages.
- Qualify native privacy exclusion and production
  historical delivery.

## 0.2.0

Existing release documentation is preserved in
docs/legacy-0.2-readme.md.

## 0.3.0 qualification

All 92 regression and integration tests passed,
including actual native acquisition, graphical
privacy propagation, canonical historical delivery,
publication chronology and watcher lifetime tests.

No tests were skipped.
