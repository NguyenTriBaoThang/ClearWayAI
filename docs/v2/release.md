# v0.2.0 release proposal

**Proposed on 13 December 2026.** The package covers local dispatch, isolated SUMO and offline playback. Version numbers in runtime packages remain unchanged. The repository contains no new release tag from this task. The [changelog](../../CHANGELOG.md) and [completion matrix](COMPLETION_MATRIX.md) distinguish implementation evidence from field authorization.

## Reproduce the local checks

Start at the repository root with dependencies installed. Use a clean environment without camera grants or operator secrets. Install SUMO 1.29.0 and put its bin directory on PATH to reproduce pinned replay tests. Missing tools can cause skips. Review the summary before accepting a run.

```bash
npm --prefix docs-site run build
npm --prefix apps/web run build
npm --prefix apps/web test
python -X utf8 scripts/check_all.py
python -X utf8 scripts/package_release.py --verify-only
```

The docs site uses the /ClearWayAI/ base path. Check the start page, API table, browser navigation and a search for BLOCKED_EXTERNAL. The Python gates cover relative links, schemas, lint, API typing and tests. The manifest lists a review bundle of source, docs and evidence. After an intentional change, regenerate its hashes with python -X utf8 scripts/package_release.py and review the diff. A review bundle is not an installer.

## Reviewer checklist

- [ ] Check the branch and git diff, including newly added evidence files. Inspect the [manifest](../../release_manifest.json) for unexpected files, credentials and unapproved footage.
- [ ] Verify builds, schema checks and both test suites on the release revision. Record skipped integrations, compiler warnings, CI results and host versions separately.
- [ ] Confirm the registry is in replay-only configuration. Review source IDs, timestamps, sampled labels, model hashes and null semantics against [data and model cards](validation.md).
- [ ] Check stale GPS, route revision conflicts, blocked exits, gate expiry, safety fallback and WebSocket resynchronization with the isolated fixtures.
- [ ] Recreate the offline ZIP and test it after extraction without network access. Obtain a separate operator signature on the [acceptance form](T107-operator.md).
- [ ] Review the [T83 confidence intervals](task-reports/T83/paired.csv) alongside the failed initial attempts. State which outcomes depend on the simulation and chosen seed.
- [ ] Obtain maintainer approval before version changes, tagging, uploading, publishing or deployment. Check the Pages workflow before merging documentation changes to main.

## Open evidence

**BLOCKED.** Review the [T105 paired comparisons](task-reports/T105/paired.csv), [T106 rendering and dependency findings](task-reports/T106.md) and [remaining gaps](readiness.md). The [T107 video](task-reports/T107/capture.json) is available locally with Git LFS. The recording does not close independent acceptance or physical testing. Check the [local PR](PR-DRAFT.md) and [draft notes](RELEASE-DRAFT.md).

Live HCMC ingestion and field validation remain BLOCKED_EXTERNAL. Physical LED acceptance, independent operator sign-off and hosted CI results require separate evidence. No field response-time or production safety claim is supported. For rollback, stop the local session and reopen the last reviewed offline package. Keep the failing logs for review.
