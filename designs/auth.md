# LEASH_AUTH.md — Authentication and session build brief

Hand this file to Claude Code. It describes the authentication and session layer of Leash: how a user logs in, how the agent app gets a token, and how every request is proven before it reaches the gate. Build it exactly as written. If something here is unclear or looks wrong, stop and ask before changing the design.

The matching diagram is the whiteboard "Leash session design" (numbered requests 1 to 9). The numbers in this file are the same numbers.

> **Changed (app token):** the agent app now proves requests 5 and 7 with a JWT signed by its own key (section 5b), not a hand-built canonical string and `X-Signature`. See sections 5b, 6, 13 and 15.
>
> **Changed earlier:** PKCE (V/H) removed, the session public key is stored in full (no hash/thumbprint), the separate CSRF token is dropped. Added: passkey row stamp, rate limiting, auth audit log, and a CORS lock on the server-to-server endpoints. See section 13 for why.

---

## 0. How to work with me (read first)

- I am Jayu. I build and type the code myself. You guide.
- **One function at a time, smallest first.** For each one: write the failing test, then the function, then a command I can run to see it pass. Then stop and wait for me.
- Explain each function in simple language: what goes in, what comes out, what attack it stops. No skipping steps.
- When I make a mistake, say it first, plainly: "this doesn't work like this, because…"
- Tag interview concepts with `[INTERVIEW]` (for example `[INTERVIEW] algorithm confusion`).
- **Never write crypto by hand.** Use the libraries in section 9. Check their current docs before using an API, because versions change.
- Inspect the repo first. Tell me what exists, what passes, and any risk you see, in a few lines. Then give me the first missing function.

---

## 1. What we are protecting

Leash lets an AI agent move money only inside a signed, expiring spending mandate, enforced by a deterministic gate outside the model. There is one company and one agent app. **No public signup: invite only.**

Three parties:
- **Browser:** Priya's browser. The same browser visits two domains: `agent.com` (the agent app) and `leash.com` (Leash's own login and approval pages).
- **Agent app server:** untrusted. Assume it can be hacked. It may **propose**, never decide, approve, or display approvals.
- **Leash server:** owns identity, sessions, mandates, the gate, and the money.

Rules that never bend:
1. Passkey login and payment approval happen **only on Leash's own domain**.
2. Only Leash signs JWTs. The agent app holds only Leash's **public** key.
3. Identity comes only from inside a verified token (`sub`), never from a request body.
4. Every token is locked to the browser's session key. A copied cookie alone is useless.
5. Trust anchors (app public keys, admin public keys, gate rules) live **outside the database**, in pinned config. The database may narrow trust, never widen it.
6. Fail closed. Any check that errors means "no".

---

## 2. Keys and secrets: what, made when, lives where

| Secret | Made | Lives in |
|---|---|---|
| Passkey private key | Once, at registration | Priya's device security chip |
| Passkey public key | Same moment | Leash DB `passkeys` (with a stamp, section 7) |
| Session private key | Every Login click | Browser, WebCrypto, `extractable: false`, kept in IndexedDB |
| Session public key | Same click | Leash `pending_logins`, then `sessions`, and the JWT `cnf.jwk`. **Stored in full, not hashed.** |
| Leash JWT signing private key (Ed25519) | Once, Leash setup | Leash vault / secret store |
| Leash JWT public key | Same moment | Agent app config |
| Agent app private key (Ed25519) | Once, app setup | Agent app vault / secret store |
| Agent app public key | Same moment | Leash **config** (pinned), not the DB |
| Admin public keys, gate rules | By hand | Leash **config** file, not the DB |
| Stamp key (HMAC) | Once, Leash setup | Leash vault |
| Rail keys (Razorpay), webhook secrets | By the provider | Leash vault |
| `state` | Every Login click | Agent app DB `pre_logins`, 10 min |
| Tickets, nonces, sessions | At runtime | Leash DB (ticket stored as a hash) |

Locally a "vault" can be environment variables loaded from a file outside the repo. Never commit keys. Never log them.

---

## 3. Database tables

### Leash DB
- `users`: id (UUID), email, role, status (`PENDING` / `ACTIVE` / `DISABLED`), created_at
- `invites`: hash(invite token), email, role, expires_at, used_at
- `passkeys`: id, user_id, credential_id, public_key, sign_count, status (`PENDING` / `ACTIVE` / `REVOKED`), created_at, version, **stamp** (section 7)
- `apps`: app_id, status, key_version, registered return URL. (The app **public key** is read from config, not from here.)
- `pending_logins`: id, app_id, state, session_public_key, return_url, passkey_challenge, user_id (after touch), expires_at (5 min)
- `tickets`: hash(code), pending_login_id, user_id, app_id, expires_at (60 s), used_at
- `sessions`: sid, user_id, app_id, session_public_key, created_at, expires_at, last_seen_at, revoked_at
- `nonces`: app_id, nonce (the app token's `jti`), expires_at (2 min). Unique on `(app_id, nonce)`
- `proof_jtis`: jti, expires_at (2 min). Unique on `jti` (browser proof replay)
- `idempotency`: app_id, key, request_hash, result, created_at
- `approvals`: id, payment_id, payment_hash, challenge, status, expires_at (10 min)
- `audit_log`: id, at, event, user_id, app_id, session_id, detail (section 11)

### Agent app DB
- `pre_logins`: P9 (random id), state, expires_at (10 min)
- `local_users`: leash_user_id, own preferences. **No passwords, no passkeys.**
- `proof_jtis`: jti, expires_at (2 min)

---

## 4. Login flow (requests 1 to 5)

Example values: user Priya, state `s485`, code `T123`.

**1. Browser → agent app: `POST /login/start`**
- Before sending, the page makes the session key pair with WebCrypto (ECDSA P-256, `extractable: false`) and stores it in IndexedDB.
- Agent app makes `state` (random, 32 bytes) and saves `{P9, state}` in `pre_logins`.
- Response: the Leash authorize URL (app_id, return_url, state) plus `Set-Cookie: P9` (`HttpOnly; Secure; SameSite=Lax; Path=/callback`).
- `SameSite=Lax`, not Strict, because Strict is not sent on the cross-site return from Leash.

**2. Browser → Leash: `GET /authorize?app_id&return_url&state&session_public_key`**
- The **browser** puts its session public key in the URL itself, so a hacked agent app server can't swap in its own key.
- Leash checks: the app exists and is active, and the return_url **exactly** matches the registered one (no prefix match).
- Leash saves `pending_logins` (with the session public key), makes a single-use passkey challenge, and shows its own login page.

**3. Browser → Leash: passkey assertion**
- Priya touches. The browser sends credential_id + signature + authenticator data + client data. The browser itself writes the real origin into the signed client data.
- Leash looks up the passkey row by credential_id and **checks its stamp first** (section 7). Then it verifies with py_webauthn: challenge matches and unused, origin = Leash, rp_id = Leash domain, signature with the stored public key, sign count, passkey ACTIVE, user ACTIVE.
- Leash burns the challenge, makes a ticket (random code, 60 s, single use, stored as a hash) tied to the pending login **and the app_id**, and redirects to `return_url?code=T123&state=s485`.

**4. Browser → agent app: `GET /callback?code=T123&state=s485` + P9 cookie**
- The agent app finds the drawer by P9 and checks that state equals `s485` (constant-time compare). Reject early if not. This is what stops login CSRF.
- It then calls step 5. Only after 5 succeeds does it respond: set the JWT cookie (`HttpOnly; Secure; SameSite=Lax`), delete the drawer, clear P9.

**5. Agent app server → Leash: `POST /token` with `{code}` and an app token (section 5b)**
- Leash runs checks 1 to 4 of section 6, then that the ticket exists, is unused, unexpired, and **belongs to this app** (app_id match).
- **Burn the ticket even when a check fails.**
- Leash creates a `sessions` row with the session public key and signs the JWT (section 5a).
- The agent app verifies the returned JWT before trusting it.

There is no V/H / PKCE step. The app token plus the app-bound, single-use ticket already make a stolen ticket useless. `[INTERVIEW] OAuth authorization code flow; why a confidential client with a signed token swap doesn't need PKCE`

---

## 5a. The JWT

- Header: `{"alg": "EdDSA", "kid": "<leash key id>", "typ": "JWT"}`. This is the **login token**.
- Payload: `iss` (Leash), `aud` (agent app id), `sub` (user id), `sid` (session id), `cnf: {"jwk": <session public key>}`, `iat`, `exp` (iat + 24 h), `jti`
- **No role in the token.** Leash reads the role from its own `users` table on every money call.
- `cnf.jwk` carries the **full** session public key, not a hash. (A thumbprint would also work and is the standard `cnf.jkt`; we store the full key for clarity, and it costs nothing because the key is public.)

Verification, the same on both sides:
- The algorithm is **fixed in code** (`algorithms=["EdDSA"]`). Never read `alg` from the token. Reject `none`, HS256, and any other algorithm. `[INTERVIEW] alg none / algorithm confusion`
- Check `iss`, `aud`, and `exp` with 30 s of skew. Check that `kid` is known.
- Leash also checks that the session row exists, isn't revoked or expired, and that the user is ACTIVE.

No refresh tokens yet, so the login token lives 24 hours. When it expires, Priya touches her passkey again.

---

## 5b. The app token

How the agent app proves its calls to Leash (requests 5 and 7). A JWT signed with the agent app's Ed25519 key, sent in the header `X-App-Token`.

- Header: `{"alg": "EdDSA", "kid": "<app key version>", "typ": "leash-req+jwt"}`
- Claims, always:
  - `iss` (app id), `aud` (Leash)
  - `env` (`prod` / `test`)
  - `htm` (method), `path`, `query`
  - `iat`, `exp` (iat + 60 s)
  - `jti` (nonce, new for every request)
  - `body` (the request JSON)
- Request 7 also:
  - `idem` (idempotency key)
  - `ath` = SHA256(login token)
  - `ph` = SHA256(browser proof)
  - `browser_body` = the exact bytes the browser sent
- All hashes and bytes are base64url.

The HTTP body is a readable copy only. **After verifying, read request data only from the app token.**

**One shared verify function** checks every JWT: `verify_jwt(token, key, typ, aud, max_age)`.
- The algorithm is fixed in code.
- `typ` must match, so a login token cannot be used as an app token, or the other way round.
- 30 s of clock skew.
- To pick the public key from config, `iss` and `kid` are read **before** verifying. They are used for nothing else.

`[INTERVIEW] token type confusion; explicit typing (RFC 8725)`

---

## 6. Every request (requests 6 to 9)

**6. Browser → agent app: `POST /pay`**
- Sends: the JWT cookie and a **session proof**. The proof is a DPoP-style signed JWT (ES256, RFC 9449 shape) signed by the session private key. Payload: `htm` (method), `htu` (URL), `iat`, `jti`, `ath` (base64url SHA256 of the JWT), `bh` (base64url SHA256 of the raw body). Header carries the public key as `jwk`.
- The agent app checks: **Origin header** against its own domain; the JWT (section 5a); proof signature with the header `jwk`; the proof `jwk` **equals** the session public key in `cnf.jwk`; `htm`/`htu` match this request; `iat` within 60 s; `jti` unused (store in `proof_jtis`); `ath` and `bh` match.
- Identity = `sub`. Ignore any user id in the body. Reject unknown body fields.
- **No separate CSRF token.** A cross-site page can't produce a valid session proof (it can't reach the non-extractable key on `agent.com`'s origin), so the proof plus `SameSite` and the Origin check already stop CSRF.

**7. Agent app server → Leash: `POST /tools/pay`**

Headers:
- `Authorization: Bearer <login token>`
- `X-Browser-Proof: <browser proof from step 6, passed along unchanged>`
- `X-App-Token: <app token>` (section 5b)

Leash checks in this order. Any failure = reject:
1. Size limit, known and active app. **CORS lock: reject any browser-origin request outright** (this endpoint is server-to-server)
2. App token signature (public key **from config**), `typ`, `aud`, `iss`
3. `exp` / `iat`; `env`; `htm` / `path` / `query` match the real request; the parsed HTTP body equals the `body` claim
4. App token `jti` unused (insert into `nonces`, unique constraint)
5. Login token valid (section 5a), and its hash equals `ath`
6. Browser proof: its hash equals `ph`; signed by the key in the login token; `htm` / `htu`; `ath`; `bh` matches `browser_body`; `jti` unused
7. Session row live, user ACTIVE, role read from the table
8. Idempotency: same key with the same request hash returns the stored result; same key with a **different** request is refused (409). Leash derives the bank idempotency key itself
9. **The gate**, against the signed mandate

Request 5 (`POST /token`) runs checks 1 to 4, then the ticket checks.

Write an `audit_log` row for the outcome. Small payments that pass go to step 9. Risky ones become `pending` and return an approval link.

**8. Browser → Leash approval page (Leash's own domain)**
- Leash renders the payment from its own record, never from agent app text.
- The passkey challenge = hash(random nonce + exact payment fields). Priya taps. Leash verifies that the signature covers exactly what was shown, and checks the passkey row stamp.
- Limits: at most 3 pending approvals per user, 10 min expiry, and a "this wasn't me" button that revokes the session.

**9. Leash → Razorpay: payout with the rail key from the vault**
- Write the ledger and audit log. Webhooks confirm later (separate design).

---

## 7. Passkey row stamp (database-write integrity)

Passkey rows live in the database, so anyone who can write to the database could insert a row for Priya with their own public key and log in as her. The stamp stops that.

```
stamp = HMAC(stamp_key, user_id + credential_id + public_key + status + created_at + version)
```

- `stamp_key` lives in the **vault**, never in the database.
- **Write path** (register, activate, revoke): the Leash code that legitimately changes a passkey row computes a fresh stamp and saves it with the row.
- **Read path** (every login step 3, add-device, approval step 8): Leash recomputes the stamp from the row it just read and compares. Mismatch → reject and write an audit_log row.
- **Fields left out:** `sign_count` and `last_used`, because they change on every login and would force a re-sign on the hot path.
- **What it does not do:** it does not prove identity (the passkey signature does), and it does not stop a *restored old row* (a row that was validly stamped, then revoked). The `version` field plus revocation entries in the audit log handle that — on read, reject a row whose version is behind the latest known for that credential.

HMAC, not a key pair, because only Leash makes and checks it. One secret, one job.

---

## 8. Onboarding (invite only)

- An admin creates an invite: single use, short lived, stored as a hash.
- The user opens the link on Leash's domain and registers a passkey (py_webauthn registration). The passkey stays `PENDING` and gets its first stamp.
- The admin phones the user on a known number. The user reads the code shown on their screen and the admin enters it, which makes the passkey `ACTIVE` (re-stamped).
- A new passkey gets a 24-hour limit on money actions.
- A new admin needs a second admin's approval and their public key added to config by hand.
- Registration never happens through the agent app. Login never creates a key.

---

## 9. Kill switches and page safety

- Revoke one session (`revoked_at`); revoke a user (status `DISABLED`, all sessions revoked, passkeys revoked); disable an app (status off, plus remove its key from config).
- Strict CSP on both apps. Escape everything. No raw HTML from invoices or model output. Separate domain for the Leash pages.
- No state changes on GET.

---

## 10. Libraries (check current docs first)

- Passkeys: `webauthn` (py_webauthn)
- JWT and keys: `joserfc` or `PyJWT` with `cryptography`
- Ed25519 app signing and HMAC: `cryptography`
- Browser: WebCrypto `crypto.subtle.generateKey` (ECDSA P-256, extractable false) plus IndexedDB; `@simplewebauthn/browser` for the passkey calls
- Rate limiting: a fixed-window or token-bucket limiter in front of login, challenge, and token endpoints (library or a small Redis counter)
- Stack: Python, FastAPI, Postgres, pytest (as in LEASH_BUILD.md). If the agent app uses a different stack, tell me before starting.

---

## 11. Rate limiting and audit log

**Rate limiting** on: `/login/start`, `/authorize`, the passkey challenge endpoint, `/token`, and the approval endpoint. Per IP and per app. Return 429 when exceeded. This stops hammering and online guessing.

**Audit log** — one row per security event, append-only:
- login success and failure, token issued, session created and revoked, user disabled
- failed proof, failed app signature, failed stamp, nonce replay
- approval shown, approved, rejected, "this wasn't me"
- Each row: time, event, user_id, app_id, session_id, and a short detail. No secrets in it.

---

## 12. Build order (each step: test first, then function, then wait)

1. **JWT issue and verify** with `cnf.jwk`.
   Tests: `test_token_valid`, `test_token_alg_none_rejected`, `test_token_alg_switch_rejected`, `test_token_wrong_audience_rejected`, `test_token_expired_rejected`, `test_token_edited_payload_rejected`, `test_token_unknown_kid_rejected`, `test_login_token_sent_as_app_token_rejected`
2. **Ticket issue and redeem**, app-bound.
   Tests: `test_ticket_single_use`, `test_ticket_expired_rejected`, `test_ticket_wrong_app_rejected`, `test_failed_redeem_burns_ticket`
3. **Sessions** create, check and revoke.
   Tests: `test_revoked_session_rejected`, `test_disabled_user_rejected`, `test_role_read_from_table_not_token`
4. **App token**: build, verify, nonces, idempotency.
   Tests: `test_replay_rejected`, `test_edited_token_rejected`, `test_body_mismatch_rejected`, `test_wrong_path_rejected`, `test_expired_app_token_rejected`, `test_login_token_sent_as_app_token_rejected`, `test_swapped_browser_proof_rejected`, `test_test_key_rejected_in_prod`, `test_same_key_different_amount_refused`
5. **Session proof verify**, server side first, using keys generated in Python for tests.
   Tests: `test_proof_wrong_key_rejected` (proof jwk ≠ cnf.jwk), `test_proof_replay_rejected`, `test_proof_wrong_url_rejected`, `test_copied_cookie_without_key_rejected`
6. **Passkey row stamp**: make and check.
   Tests: `test_valid_stamp_accepted`, `test_forged_row_rejected`, `test_old_version_row_rejected`, `test_sign_count_change_keeps_stamp_valid`
7. **Login handoff endpoints** (`/login/start`, `/authorize`, `/callback`, `/token`) with the passkey step stubbed.
   Tests: `test_return_url_must_match_exactly`, `test_state_mismatch_rejected`, `test_callback_without_p9_rejected`
8. **Passkeys** with py_webauthn: invite, registration (PENDING + stamp), admin activation, login.
   Tests: `test_invite_single_use`, `test_pending_passkey_cannot_login`, `test_wrong_origin_rejected`, `test_sign_count_regression_rejected`
9. **Browser code**: key generation, session public key in the URL, proof signing.
10. **Approval page** with the payment-hash challenge.
    Tests: `test_approval_for_other_payment_rejected`, `test_approval_expired_rejected`
11. **Rate limiting, CORS lock, audit log, page safety, kill switches.**
    Tests: `test_body_user_id_ignored`, `test_user_cannot_read_other_payment`, `test_unknown_field_rejected`, `test_invoice_html_is_escaped`, `test_csp_header_present`, `test_browser_origin_rejected_on_token`, `test_rate_limit_returns_429`

---

## 13. Why the changes (so you can defend each in an interview)

- **PKCE (V/H) removed.** PKCE protects a *public* client that holds no secret. Our agent app is a *confidential* client: it signs the token swap with its own private key, and the ticket is bound to its app_id and single-use. A stolen ticket is already dead without PKCE. If a client that can't sign is ever added, PKCE comes back. `[INTERVIEW] public vs confidential OAuth client`
- **Session public key stored in full, not hashed.** A public key is public; hashing it hid nothing and added a step. The security comes from the private key never leaving the browser, not from hiding the public key.
- **Separate CSRF token dropped.** The session proof can only be made by the real browser on `agent.com`'s origin; a cross-site attacker can't reach the key. With `SameSite` and an Origin check, that already covers CSRF.
- **Stamp, rate limiting, audit log, CORS lock added** — see sections 7, 11, and step 1 of section 6's checks.

- **Canonical string replaced by the app token.** The 12-line string had to be built identically by two programs, and one wrong line or byte broke it. A JWT is a standard format that a library builds and checks, and the same verify function serves both tokens. `[INTERVIEW] signed JWT client authentication vs HTTP message signing`

## 14. Backlog (not now)

Refresh tokens (opaque, hashed, rotated, reuse detection, idle timeout 30 min, cap 8 h), isolated payer service, mutual TLS, purchase-order matching.

---

## 15. Open questions (not decided; ask before building)

1. Can one browser proof cover more than one payment? As written, check 6 (`jti` unused) says no. Confirm before building request 7.
2. A retry that reuses the same browser proof fails at check 6, so it never reaches the stored idempotency result at check 8.
3. Check 6 ties the proof to `browser_body`, but Leash acts on `body`. Nothing says the two must agree, so a hacked agent app could change the amount; only the mandate limits it.

---

## First message to send Claude Code

> Read LEASH_AUTH.md and LEASH_BUILD.md. Inspect the repo and tell me in a few lines what exists, what passes, and any risk. Then give me only the failing test for build step 1 (JWT issue and verify), explain it simply, and wait.