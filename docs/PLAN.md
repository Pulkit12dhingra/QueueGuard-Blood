# QueueGuard — engineering plan
Goal: a small industrial-pattern durable job queue built in Anomaly Blood, not a production deployment. A developer or AI runner queues jobs, workers claim them with bounded leases, retries cannot overwrite a newer worker's outcome, and state survives restarts. Use only synthetic text jobs.

## Deliverables
1. Reproducible verified toolchain wrapper and pinned package.lock, setup guide; no global environment changes.
2. SQL schema with constraints, version gate, unique idempotency key, transactional audit trail, explicit state machine (queued/running/succeeded/dead), deterministic queue operations; explicit bounded request validation.
3. Atomic claiming, monotonically increasing per-job fencing token, lease expiry and reclaim, renew, completion, failure/dead-letter policy, bounded backoff, stale writer rejection, idempotent enqueue and conflict detection.
4. Usable CLI with local file-backed database, structured JSON output, actionable failures, no shell execution, no external side effects. List and inspect status, events, demo worker.
5. Optional localhost HTTP adapter after CLI/core validation, using pinned upstream package and loopback tests. No external service or security claims; omit if dependency constraints make it unsafe/unusable and document limitation.
6. Tests: valid state transitions, duplicate/conflicting idempotency key, invalid inputs, stale/expired leases, retries exhausted, renew, transactional audit, worker contention, restart and database invariants; use deterministic clocks/fixtures, data versioning and exact CLI integration verification. Property/finite model verification if current verify package supports bounded model.
7. Private remote Git repository or local commits if remote unavailable; README architecture/usage/reproducibility, test receipt and limitations. Then draft the four blog articles using actual code and results; no public publication without review.

## Acceptance
Correctness over benchmark. No hidden data, no paid compute, no network other than authenticated GitHub and approved first-party dependencies. All SQL parameterized. File storage restricted to caller-supplied local database. Atomic claim/complete/fail and audit. Max attempts 1–10; lease 1–3600 sec; time bounds prevent overflow. Fencing token is per-job attempt number; reject stale or expired completion. Any external work is at-least-once and must be independently idempotent. Use one transaction per mutation. Tests and lint must run from pinned CLI. Measure only actual results. Document compiler limitations and avoid production-readiness claims.
