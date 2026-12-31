# QueueGuard
A small, durable, local-first job queue in the [Blood programming language](https://github.com/anomalyco/blood). A worked systems-engineering project for the [BSBA educational series](https://pulkit12dhingra.github.io/Blog/). It demonstrates transactional state changes, idempotent submission, lease fencing, bounded retries, persistence, testable effects and a local HTTP API.

**Status:** research/education prototype engineered with production-oriented practices, not a production-ready queue. Blood v0.0.28 is pre-alpha. Run only with synthetic jobs on a trusted local machine. The API has no authentication and binds loopback only; do not expose it externally or enable unaudited crypto/TLS.

## Architecture
- `queueguard/`: core state, schema, transactions, property tests and finite model. No process or network capability.
- `queueguard_cli/`: user-facing CLI, filesystem/clock and JSON output. Built-in worker is intentionally synthetic.
- `queueguard_api/`: loopback HTTP adapter with typed request/response definitions, validation, error mapping, bounded requests and graceful shutdown. Network/process capabilities are confined to the server package's dependency declaration; it does not run subprocess jobs.
- `scripts/`: pinned compiler bootstrap/wrapper and black-box test harnesses. Python harnesses only verify the native Blood binaries; the queue, SQLite adapter, API, and workers are Blood. GitHub Linguist currently ignores the .blood extension in this repository; at the verified implementation commit it counted only Python and shell, despite 671 lines of Blood versus 240 Python lines. Python supports toolchain installation and independent process-level tests, not business logic.

Each SQLite write mutation uses a transaction. Job IDs are database generated. An idempotency key persists uniquely; duplicate submission with matching input returns the existing record; mismatched payload or attempts limit is rejected. A claim increments the attempt number and fencing token, associates the worker and expiry. Completion, failure, or renewal must match the currently running job's worker and token and precede lease expiry. Expired jobs are reclaimed in bounded batches of 100; if the attempt budget is exhausted they enter dead state. A terminal successful result cannot be overwritten. Event rows are recorded in the same transaction as each state mutation.

State transitions:
```
queued --claim--> running --complete--> succeeded
                   |  |
                   |  +--fail/expired, attempts exhausted--> dead
                   +--fail/expired, attempts remaining--> queued
```
Retry backoff: 1, 2, 4, 8, 16, 32, then 60 seconds, capped thereafter. An expired lease is immediately eligible for reclaim; a failure follows the retry delay. The worker can renew a live lease. Leases use persistent wall-clock seconds, so a major clock adjustment can affect timing; the fencing token protects against stale completion, not arbitrary external work. Only database state transitions can be made exactly-once. External side effects must themselves be idempotent; the queue is not a globally exactly-once execution service.

## Setup (verified on Apple Silicon macOS)
Requires macOS 15+ and Apple Command Line Tools, Python 3.12+ for safe tar extraction and test harness, 2 GiB free recommended. Compiler release pinned to [0.0.28](https://github.com/anomalyco/blood/releases/tag/v0.0.28). No global installation, paid APIs or global PATH changes.
```sh
python3 scripts/bootstrap.py
scripts/blood pkg fetch
scripts/blood --version
scripts/check.sh
```
The bootstrap validates the exact immutable release archive SHA-256, rejects unsafe archive entries, unpacks only into .toolchain, and checks the compiler version. Workspace manifests and package.lock pin first-party packages at the same release. The wrapper disables automatic toolchain switching and places cache/store outside the checkout in a dedicated sibling directory. No downloaded compiler or generated database is committed.

## Try the CLI
```sh
scripts/blood build queueguard_cli.main -o "$PWD/output/queueguard"
DB="$PWD/output/demo.sqlite"
output/queueguard "$DB" init
output/queueguard "$DB" enqueue demo-1 "summarize synthetic log" 3
output/queueguard "$DB" claim worker-a 30
# Use the returned job id and token.
output/queueguard "$DB" complete 1 worker-a 1 "done"
output/queueguard "$DB" get 1
output/queueguard "$DB" events 1
output/queueguard "$DB" list 20
```
A new DB returns a queued job (token 0), one claim (token 1), then succeeded. Its audit sequence is enqueued, claimed, completed. For repeat runs use a new demo id or database; never repurpose a real application database. `work-once` claims and completes a synthetic job without interpreting payload, invoking shells, or making network requests.
```
output/queueguard --help
```
Errors: invalid input (2), duplicate-key conflict (3), stale lease (4), schema incompatible (5), generic I/O/database error (1). JSON output on stdout only. File-backed connections explicitly configure synchronous FULL and verify the setting plus WAL adapter defaults. Schema uses explicit checks, indexes, unique key, and audit foreign key. Audit reads are bounded to 1,000 events and list to 1,000 items (HTTP list to 100); no pagination yet.

## Local API
```sh
scripts/blood build queueguard_api.main -o "$PWD/output/queueguard-api"
output/queueguard-api "$PWD/output/api-demo.sqlite" 8080
# In a separate terminal:
curl -s http://127.0.0.1:8080/health
curl -s -H 'Content-Type: application/json' -d '{"key":"api-1","payload":"synthetic","max_attempts":3}' http://127.0.0.1:8080/jobs
curl -s -H 'Content-Type: application/json' -d '{"worker":"worker-a","lease_seconds":30}' http://127.0.0.1:8080/claims
curl -s -H 'Content-Type: application/json' -d '{"worker":"worker-a","token":1,"result":"ok"}' http://127.0.0.1:8080/jobs/1/complete
curl -s http://127.0.0.1:8080/jobs/1/events
```
Routes: GET /health, GET/POST /jobs, GET /jobs/{id}, GET /jobs/{id}/events; POST /claims; POST /jobs/{id}/complete, /fail, /renew. Use worker and token from claim. Bad request 400, unknown job 404, conflicting key/stale lease 409, malformed JSON 422, oversize 413 and unavailable DB 503. No auth, no CORS, no remote TLS; the server limits body to 128 KiB, 32 concurrent connections, timeouts, requests per connection, loopback address, signal drain. Stop with Ctrl-C. Do not send untrusted or confidential job input.

## Verification
`scripts/check.sh` runs the real compiler check/test/lint, both builds, 5 CLI black-box integration tests and 2 live loopback HTTP tests. Native tests cover idempotency, concurrency controls, recovery, retries, invalid input, bounded model safety and a seeded property suite; the model alone is not a proof of the implementation. The integration harness uses isolated temp databases, no network beyond 127.0.0.1, spawns only the two compiled test binaries, and terminates its specific server. The same commands are a CI-ready local gate; no hosted runner is configured until free capacity is verified.

See docs/PLAN.md for scope, docs/VERIFICATION.md for recorded test receipts, TASKS.md and RUN_HANDOFF.md for continuation. Source references: official [Blood repository](https://github.com/anomalyco/blood), [SQL package](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/sql), [HTTP package](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/http), [verify package](https://github.com/anomalyco/blood/tree/v0.0.28/pkg/verify).
