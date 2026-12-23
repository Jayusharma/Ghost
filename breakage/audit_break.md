# Audit log: breakages and improvements

Check one (from the repo root): `.venv\Scripts\python.exe -m pytest tests/breaker -k <test>`
FAILED means still broken. PASSED means fixed.

## Level 1: Basic

1. **A refused payment leaves no record.** `reserve` fails and nothing is logged, because nothing calls `append_audit`.
   Improve: the gate decides and logs in one place, and nothing can reserve without it. (test `m1`)

2. **Bad text stops the record.** A NUL byte or broken unicode in `reason` makes the write fail. A hostile invoice can erase its own refusal.
   Improve: clean or escape the text before hashing and saving. (test `m3`)

3. **Rollback removes the refusal.** If the caller logs REFUSE and then raises an error, the row is rolled back.
   Improve: commit the decision first, then raise. (test `m2`)

4. **One half-written line blocks all new checkpoints.** A crash or full disk during the write is enough.
   Improve: write to a temporary file, force it to disk, then rename. (test `c5`)

5. **A deleted checkpoint file is treated as a new log.** A rewritten history gets signed.
   Improve: refuse when the file is missing. Creating a new one must be a separate, deliberate step. (test `c1`)

## Level 2: Intermediate

6. **The app is a database superuser.** It can switch off every protection trigger.
   Improve: one role owns the tables, and the app uses a weaker one. (test `m8`)

7. **Forged rows are accepted.** A plain INSERT with a wrong hash goes in, and normal commands cannot delete it.
   Improve: the app gets no direct INSERT. Only one database function can add rows. (test `m4`)

8. **One row can stop the whole log.** A far-off `leaf_index` makes every later write fail.
   Improve: the database accepts only the next number. (test `m5`)

9. **One junk tree node can stop the log.** A later write fails every time.
   Improve: the app cannot write to `audit_nodes` directly. (test `m6`)

10. **A held lock stalls all writes.** Anyone with a database connection can take lock 7001.
    Improve: set a lock timeout, refuse the payment if logging fails, and use a lock that only the writer can take. (test `m7`)

11. **Writes fail under REPEATABLE READ.** The caller sees old data and reuses a number.
    Improve: reject that isolation level, or take the number from a counter row and retry. (test `m9`)

12. **An old checkpoint can be replayed.** Copy an old line to the end, cut the log, and it is accepted. No key needed.
    Improve: each checkpoint signs the previous one, and the size can never go down. (test `c3`)

13. **The newest history can be cut off.** Remove the last checkpoint line and the newest rows together. No key needed.
    Improve: keep a copy of every checkpoint outside this machine. (test `c2`)

## Level 3: Advanced

14. **An edited old row still gets a new checkpoint.** Only new rows are checked again.
    Improve: run the full check on a schedule. (test `c4`)

15. **A row's `id` can be changed without detection.** It is not part of the hash.
    Improve: use `leaf_index` as the row's public number, or add `id` to the hash. (test `a1`)

16. **A checkpoint does not say which log it is for.** A test checkpoint looks the same as a real one.
    Improve: sign a log id and environment too. (test `c6`)

17. **Whoever owns the machine can rewrite everything.** They have the database, the file and the key. (not tested on its own)
    Improve: keep the key in a separate signer, and have someone outside hold or co-sign checkpoints.

## Not tested yet

18. **Two checkpoints saved at once** may be written in the wrong order.
    Improve: take a lock while saving a checkpoint.

19. **Full checks load every row into memory**, so a large log may be slow or fail.
    Improve: read in batches, and measure at 1k, 10k and 100k rows.

20. **Rows after the last checkpoint are unprotected** until the next one.
    Improve: decide how often to checkpoint, by time and by number of rows.

21. **Checkpoint time comes from your own clock**, so it proves nothing to an outsider.
    Improve: get the time signed by an outside service.

## Missing for an outside auditor

22. **No proof that today's log extends the old one.**
    Improve: add consistency proofs.

23. **No way to hand over proof for one payment.**
    Improve: export the row, its proof and the signed checkpoint together.

24. **No independent verifier.** The auditor would have to run your code against your database.
    Improve: a small separate script that needs only the exported files and the public key.

25. **No rule for the public key.**
    Improve: give it to the auditor separately, with a key id and a way to replace it.
