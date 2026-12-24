# Breaker findings: audit log

Scope: `leash/app/audit/service.py` (uncommitted version) and migrations 001, 003, 011.
Result: **17 failing tests (16 findings, one has two cases) and 3 controls that held.**

Run one finding (from the repo root): `.venv\Scripts\python.exe -m pytest tests/breaker -k c1`
Run all: `.venv\Scripts\python.exe -m pytest tests/breaker -v`
A breaker test states what a safe system should do. **FAILED = reproduced.**
Tests use `leash_test` and wipe it, so don't run them alongside the main tests.

Attackers: **L1** app bug or hijacked agent, **L2** database admin, **L3** owns the machine.
Note: today the app's database role is a superuser, so **L1 = L2** (finding m8).

## Verdict

The Merkle tree is right. The protection around it is not. The log, the proof of the log
and the key all sit where the writer can reach them, and several checks trust the very
thing they should be checking.

What held: root matches a from-scratch tree at every size from 0 to 65; 200 appends from
8 connections; a connection killed between the row and its nodes leaves nothing behind.

## Level 1: basic

| Id | What broke | Severity | Who |
|----|------------|----------|-----|
| m1 | A refused `reserve` writes no audit row. Nothing calls `append_audit` (the gate is not built) | Evidence lost | normal use |
| m3 | A NUL byte or a lone surrogate in `reason` stops the row being written | Evidence lost | L1 |
| m2 | Caller refuses, rolls back, and the REFUSE row is rolled back too | Evidence lost | normal use |
| c5 | One half-written line in the checkpoint file blocks all new checkpoints | Unavailable | crash, full disk |
| c1 | Delete the checkpoint file and a rewritten log is signed as a fresh start | Evidence lost | file access |

**m1.** Why: logging is a separate call that someone has to remember. Pattern: security step
not on the only path. Interview name: complete mediation.
Fixes: (a) one gate function that decides and logs, and is the only way to reserve: simple,
but only as good as the code review. (b) the database refuses a `reserved` payment with no
ALLOW row: cannot be skipped, but puts policy in SQL.

**m3.** Why: invoice text is untrusted, and the database rejects some of it. An attacker can
pick text that erases their own refusal. Interview name: input canonicalisation.
Fixes: (a) escape or replace bad characters before hashing: keeps the row, changes the text.
(b) store raw bytes plus a readable copy: exact, but a schema change.

**m2.** Why: a nested `transaction()` is only a savepoint. Interview name: atomicity,
savepoint versus commit.
Fixes: (a) write the audit row on a separate connection: survives rollback, but can record
an ALLOW for a payment that never happened. (b) return the refusal as a value, commit, then
raise: consistent, but every caller must follow it.

**c5.** Why: append with no recovery and no `fsync`. Interview name: torn write.
Fixes: (a) write a temporary file, `fsync`, rename: atomic, rewrites the file each time.
(b) ignore a broken last line only, loudly: easy, but it also hides a cut.

**c1.** Why: "no file" means "new log". Pattern: fail open. Interview name: fail closed.
Fixes: (a) require an explicit one-time `init`: cheap, stops accidents, not an attacker who
runs `init`. (b) keep the latest checkpoint somewhere else too: much stronger, needs a
second system.

## Level 2: intermediate

| Id | What broke | Severity | Who |
|----|------------|----------|-----|
| m8 | The app's role can switch off every trigger | Evidence lost | L1 |
| m4 | A plain INSERT with a wrong hash is accepted and cannot be deleted | Evidence lost | L1 |
| m6 | One junk row in `audit_nodes` makes a later append fail every time | Unavailable | L1 |
| m5 | One INSERT with `leaf_index` 1002 stops all further appends | Unavailable | L1 |
| m7 | Anyone holding advisory lock 7001 stalls every append (shown with a 2s timeout) | Unavailable | L1 |
| m9 | A REPEATABLE READ caller gets a duplicate `leaf_index` and its append fails | Unavailable | normal use |
| c3 | Copy an old checkpoint line to the end, cut the log, and it is accepted. **No key needed** | Evidence lost | file + database |
| c2 | Drop the last line and the newest rows: accepted. **No key needed** | Evidence lost | file + database |

**m8.** Why: one role (`leash`) owns the tables, runs the app and is a superuser. The
triggers are a speed bump. Interview name: least privilege.
Fixes: (a) a second role with INSERT and SELECT only: small change, does nothing against L2.
(b) no table access at all, only a `SECURITY DEFINER` append function: also closes m4, m5
and m6, but the logic moves into SQL.

**m4, m5, m6.** Why: the database trusts whatever is inserted. Append-only then makes the
damage permanent. Interview name: integrity constraints, poison record.
Fixes: (a) the role change in m8(b): strongest, more SQL. (b) a trigger that requires the
next `leaf_index`: small, but does not check hashes or `audit_nodes`.

**m7.** Why: a lock with a public number and no timeout. Interview name: denial of service
through lock contention.
Fixes: (a) `lock_timeout` and refuse the payment if the log is unavailable: fail closed, but
payments stop. (b) lock one row in a permission-controlled table: only granted roles can
hold it, one more table.

**m9.** Why: the snapshot is older than the lock. Interview name: isolation levels.
Fixes: (a) refuse any isolation level except READ COMMITTED: tiny, limits callers.
(b) allocate the index from a counter row with `UPDATE ... RETURNING`: the caller gets a
clear serialisation error and can retry, needs one more table.

**c2, c3.** Why: the code trusts the last line. Lines are signed one by one, but nothing
links them, and a shorter file is still a valid file. Interview name: rollback (replay)
attack.
Fixes: (a) each checkpoint signs the previous one's hash and sizes must not shrink: stops c3,
**not** c2. (b) send each checkpoint outside the machine: stops both, needs outside storage.

## Level 3: advanced

| Id | What broke | Severity | Who |
|----|------------|----------|-----|
| c4 | Edit an old row, and `save_checkpoint` still signs a new checkpoint | Evidence lost | L2 |
| a1 | `audit_log.id` can be changed and the full check passes | Evidence lost | L2 |
| c6 | A checkpoint does not say which log or environment it belongs to | Evidence lost | design gap |

**c4.** Why: only new rows are re-read. Old rows are trusted through stored hashes, which
the edit did not touch. `verify_checkpoint` would catch it, but nothing runs it.
Interview name: incremental versus full verification.
Fixes: (a) run the full check on a schedule: simple, detects late, gets slower as the log
grows. (b) re-check a random sample of old rows each time: cheap, only likely to catch it.

**a1.** Why: `id` is not in the leaf hash, and `append_audit` returns it as the row's name.
Interview name: incomplete authentication of data.
Fixes: (a) hand out `leaf_index` instead of `id`: no format change. (b) add `id` to the
leaf as version 2: must fetch the id before hashing, and keep verifying version 1.

**c6.** Why: the signed note is only size, root and time. Interview name: domain separation.
Fixes: (a) add `log_id` and environment to the note: easy, needs a place to pin the expected
value. (b) one key per environment: no format change, more keys to manage.

## What L3 does, and why no local change stops it

With the key and the file, L3 rewrites the history and signs it again. An auditor can only
catch this by comparing with a checkpoint that **left the machine earlier**.

## Missing for an outside auditor (from reading, no tests)

1. **Consistency proofs.** Nothing proves that today's log extends last month's. This is the
   most important missing feature.
2. **Evidence pack.** Row fields, proof, signed checkpoint and public key in one file.
3. **Standalone verifier** that needs no database and none of your service code.
4. **Public key given to the auditor separately**, with a key id and a rotation plan.

## Suspected, not tested

- Two `save_checkpoint` calls at once can write lines out of order.
- `verify_checkpoint` and the first `save_checkpoint` load every row into memory. Speed at
  1k, 10k and 100k rows is not measured.
- Rows written after the last checkpoint can be rewritten freely until the next one. How
  often to checkpoint is undecided.
- `saved_at` is your own clock, so it proves nothing about time to an auditor.
- Outside this review: `request_payment` accepts a reused key with different data and a
  repeated invoice; the services do not match the `dict_row` pool; `reserve` and
  `payment_refused` may deadlock.

## Suggested order of work

1. Split database roles, and add the append function (m8, m4, m5, m6).
2. Build the gate so deciding and logging are one path (m1, m2, m3).
3. Fail closed on checkpoints; atomic writes; link each to the previous (c1, c3, c5, c6).
4. Send checkpoints off the machine (c2, L3).
5. Consistency proofs, evidence pack, verifier.
6. Scheduled full check, lock timeout, isolation guard, `id` (c4, m7, m9, a1).
