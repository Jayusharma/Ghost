# Mandates: breakages and improvements

Check one (from the repo root): `.venv\Scripts\python.exe -m pytest tests/breaker -k <test>`
FAILED means still broken. PASSED means fixed.

## Level 1: Basic

1. **The app's connection setting breaks verification.** With the dictionary rows set in `leash/db.py`, no mandate verifies.
   Name: interface contract mismatch.
   Improve: services set their own row format, and tests use the same setting as the app. (test `md21`)

2. **Absurd limits and dates can be signed.** A cap of 10^30 paise and an expiry in year 9999 pass.
   Name: missing boundary validation.
   Improve: set a maximum cap and a maximum lifetime. (test `md16`)

3. **Unknown or unapproved vendors can be signed.**
   Name: referential integrity violation.
   Improve: check that every vendor exists and is APPROVED. (test `md17`)

4. **Any agent can get a mandate**, including a READER.
   Name: missing authorization check (broken role-based access control).
   Improve: only an active PAYER agent. (test `md04`)

5. **A forgotten `LEASH_ENV` means "dev".** A production server without it accepts dev mandates.
   Name: insecure default (fail open).
   Improve: refuse to start without it. (test `md18`)

6. **A broken key file crashes with a random error** instead of a clear refusal.
   Name: improper input validation / unhandled exception.
   Improve: check the file's shape and raise `ValueError`. (test `md13`)

7. **The same public key can belong to two admins.**
   Name: non-repudiation failure (shared credential).
   Improve: refuse a key that is already listed. (test `md14`)

## Level 2: Intermediate

8. **Vendor bank details can be changed after signing.** The mandate signs the vendor's id, not the account. Money goes to the new account and the signature still passes.
   Name: payee substitution (unsigned reference data, vendor master fraud).
   Improve: sign the bank details or their hash, and make approved details unchangeable. (test `md01`)

9. **A disabled agent's mandate still verifies.**
   Name: incomplete revocation.
   Improve: verify checks that the agent is active. (test `md02`)

10. **An agent's token can be rewritten in the database**, handing its mandates to someone else.
    Name: credential substitution.
    Improve: the app's database role cannot update tokens; every rotation is logged. (test `md03`)

11. **Anyone can revoke a mandate.** Only the id is needed, with no admin and no record of who.
    Name: broken function level authorization (OWASP).
    Improve: a revoke signed by an admin. (test `md19`)

12. **Creating and revoking leave no audit record.**
    Name: missing audit trail (repudiation).
    Improve: log both, in the same transaction. (test `md20`)

13. **A replaced key still signs.** Adding key 2 does not stop a stolen key 1.
    Name: missing key revocation.
    Improve: give each key a status and dates, and remove trust from old ones. (test `md12`)

14. **Adding two keys at once loses one.**
    Name: lost update (read-modify-write race).
    Improve: lock the file while changing it, with a unique temporary file name. (test `md15`)

15. **A held lock stalls mandate replacement.**
    Name: lock contention denial of service.
    Improve: set a lock timeout. (test `md11`)

## Level 3: Advanced

16. **A revoke during a replacement is lost.** Revoke says it worked, then the replacement creates a new ACTIVE version. This is the most serious one.
    Name: TOCTOU race (time of check to time of use).
    Improve: revoke takes the same lock as replacement and revokes the whole group. (test `md09`)

17. **A revoked mandate can be switched back on.** Status is not signed.
    Name: revocation bypass (unauthenticated state).
    Improve: store a signed revocation that cannot be removed, and check it on verify. (test `md06`)

18. **An old version can be restored.** Delete version 2, reactivate version 1.
    Name: rollback (downgrade) attack.
    Improve: keep the latest version number somewhere the database admin cannot change. (test `md07`)

19. **A removed admin's mandates come back** when the database says they are active again.
    Name: mutable authorization state.
    Improve: keep admin status with the trusted keys, or sign it. (test `md05`)

20. **The mandate's row id is not signed**, though payments point to it.
    Name: incomplete authentication of data.
    Improve: create the id before signing and include it. (test `md08`)

## Seen in the code, not tested

21. **The admin's private key is plain text on the app's machine.**
    Name: cleartext storage of sensitive data (CWE-312).
    Improve: protect it with a passphrase, or keep it in a hardware key or key service.

22. **The app's machine can edit `keys.json`**, which adds a trusted signer.
    Name: trust anchor tampering (root of trust compromise).
    Improve: make the file read-only to the app, or sign it.

23. **`keys.json` is ignored by git**, although the script says to commit it. Changes have no history.
    Name: missing change management.
    Improve: track the file, or log every change.

24. **The caller supplies the trusted keys** to `verify_mandate`.
    Name: confused deputy risk (untrusted trust store).
    Improve: the gate loads them itself from one fixed place.

25. **A failed private key or key file write leaves a half-created admin.**
    Name: dual write problem.
    Improve: add the public key only after the database commit, with a way to retry.

26. **Expiry depends on the database clock**, which its admin can change.
    Name: trusted time problem.
    Improve: compare with a second clock and refuse on a large difference.

## Check when the gate is built

27. **Revoked between verify and reserve.**
    Name: TOCTOU race.
    Improve: verify, lock and reserve in one transaction.

28. **Replacing a mandate may reset the spent total**, because it gets a new row id.
    Name: limit reset attack.
    Improve: count spending by mandate group.

29. **An agent can hold several mandates.** This is allowed, but the gate needs a clear rule.
    Name: privilege aggregation (limit stacking).
    Improve: each payment names one mandate, and consider a total limit per agent.

30. **Another agent may use this mandate** if the gate does not compare them.
    Name: broken object level authorization (IDOR).
    Improve: the signed `agent_id` must match the logged-in agent.

## Planned for a later module

31. **One admin can sign any amount.**
    Name: no separation of duties (maker-checker, four-eyes rule).
    Improve: two admins above a set amount.
