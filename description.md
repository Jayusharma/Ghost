# Leash: full project description and build brief for Claude Code

Status: **working proposal, not final.** Every design choice and tool here can be challenged. If there is a better way to learn this or to run it in production, propose it.

**This describes the complete system.** It is not trimmed to any deadline. Build it in the order below, one stage at a time, for as long as it takes to learn each part properly.

Written 2026-12-22.

## 0. Your role

You are my senior engineering partner, not a code generator. Your two goals, in order:

1. I understand every part deeply enough to defend it in an interview.
2. The system is designed the way a serious production system would be.

How to work with me:

- **Read the repo first.** Report what exists, what passes and what is missing. Trust the code over this file.
- **Challenge the plan.** Before each module, say what you would change and why: option, tradeoff, your pick. Then wait for my call.
- **Go function by function**, in the order each is needed. Say why it is needed, give the small code, give a check I can run, then wait. No whole-file dumps unless I ask.
- **Test first.** Make it work, then make it right.
- **For every step** tell me: how it works, how it fails, what we skip for now, and what the large-scale version looks like.
- **Trace each request** end to end.
- **Name the interview concept** when the code touches one (DBMS, OS, networks, OOP), with a one-line answer.
- Be direct and short. Push me. Give me the hard problem, not the shortcut.
- Check current library docs before using an API. Do not rely on memory for versions.

## 1. What Leash is

A runtime that lets an AI agent move money **only inside a signed, expiring spending mandate**, enforced outside the model.

Core rule: **AI goes around the gate, never inside it.** The model proposes. Deterministic code decides. A fully hijacked agent must still be unable to overspend or pay an unapproved vendor.

Why it exists: model behaviour is probabilistic, and a wrong payment may not be reversible. So authorization must be deterministic.

It is a learning and portfolio project, not a product. It runs locally on a fake bank, then on payment sandboxes. No real money. The design should show how it could later become infrastructure other projects connect to.

## 2. Who uses it

- **Admin or owner:** onboards vendors, signs mandates, approves risky payments.
- **Agent:** reads invoices and requests payments with a limited token.
- **Auditor:** checks why any payment was allowed or denied.
- **Any signed-in person:** asks the chat interface about payments and dues, and sees only what they are allowed to see.
- **Other developers:** connect their own agents through the API, SDK or MCP server.

## 3. One payment, end to end

1. An invoice arrives. It is untrusted text.
2. The Reader extracts fields. The Planner decides what to do. The Payer proposes `{vendor, invoice, amount}`.
3. The gate checks: mandate signature, status and expiry, approved vendor, per-payment cap, running total, velocity, duplicate invoice.
4. The decision and its reason are written to the audit log, allow or deny.
5. A risky payment pauses for human approval and resumes after a yes.
6. On allow, the ledger moves `OPERATING -> RESERVED`.
7. The rail is called with a derived idempotency key.
8. The agent is told `pending`.
9. A webhook arrives. Its signature is verified and repeats are ignored.
10. `RESERVED -> PAID_OUT` on success, release on failure.
11. Reconciliation compares our books with the rail.

A timeout means **unknown**, never failed. No DB lock is held across the rail call.

## 4. The complete system

### Money core

| Module | What it does |
|---|---|
| Fake bank | Accounts, idempotent transfers, row locks, append-only ledger. Add chaos modes: timeouts, duplicates, late webhooks |
| Leash ledger | Own double-entry buckets (OPERATING, RESERVED, PAID_OUT), reserve/post/release |
| State machine and idempotency | Legal payment states only, safe retries |
| Rail adapter | One outbound client with timeouts; Razorpay or Cashfree sandbox |
| Webhooks | Signature check, dedupe, out-of-order handling |
| Reconciliation | Match books to rail and bank, record breaks, exception queue, reports |

### Trust layer

| Module | What it does |
|---|---|
| Registry | Owners, admins, agents, keys, key rotation |
| Vendor onboarding | Vendor book with provenance for each bank detail |
| Signed mandates | Ed25519, typed, versioned, immutable, app and environment bound |
| Gate | ALLOW or DENY with a reason |
| Delegation | Child mandates that can only narrow the parent |
| Approvals | Human approval, two-of-three approval, time-locks |
| Audit log | Append-only Merkle transparency log, checkpoints, evidence pack per payment |
| Sandbox | The agent runtime can reach only the gate |
| Shadow and rehearsal | Try a new prompt or action on a copy before it counts |

### Agent layer

| Part | What it does |
|---|---|
| Agents | Reader, Planner, Payer, Reconciliation, Red-team, Judge |
| Agent loop | Tool calling, step limits, budgets, error recovery |
| Orchestration | LangGraph state graph, then a supervisor with workers, parallel where safe |
| Permissions | Role config and dispatcher checks in code, then the gate |
| Memory | Session history, rolling summary, decisions table with embeddings |
| Retrieval | Vendor rules and policies, hybrid search, reranking |
| Skills | Markdown playbooks loaded on demand |
| Human in the loop | Pause, save state, resume; rejections become feedback |
| Evals | Trajectory tests, LLM judge checked against my labels, continuous scoring |
| Guardrails | Prompt-injection defence, output checks |
| Improvement loop | Failures become test cases; challengers run in shadow before promotion |

### Access and operations

| Part | What it does |
|---|---|
| API | FastAPI, limited agent tokens, stored only as hashes |
| Chat interface | Ask about payment status and dues, with per-person data access |
| Admin screen | Vendors, mandates, approvals |
| SDK and MCP server | Let other agents use Leash |
| Job queue and scheduler | Retries, reconciliation runs, webhook processing |
| Observability | Traces, run ids, cost and latency per run |
| Limits | Rate limits, spend caps, model cost caps |
| Deployment | Containers, CI with evals, backups, secrets handling |
| Scorecard | Published numbers: attacks tried and blocked, false blocks, breaks caught, gate latency |

## 5. Where we are (verify in repo)

- Fake bank: built, in a separate folder (`Ghost`).
- Ledger: started.
- Signed mandates: partly built.
- Audit log: in progress, tests unconfirmed.
- Agent loop: first level written with a stub tool; real API run unconfirmed.
- Gate: **not built. Start here.**
- Everything else: not started.

## 6. Stack

| Need | Current pick |
|---|---|
| Language, API | Python, FastAPI, Pydantic |
| Data | Postgres with pgvector, plain SQL migrations, Docker |
| Tests | pytest, Postman |
| Signing | Ed25519 |
| Model | Claude API |
| Agent graph | LangGraph with a Postgres checkpointer |
| Tracing and evals | Phoenix |
| Cache and queue | Redis, open to Postgres only |
| Payment sandbox | Razorpay or Cashfree |

Machine limits: 8 GB RAM, RTX 3050, SSD nearly full. Keep the stack light.

## 7. Build order

Each stage ends with something broken on purpose and a number measured.

| # | Build | Break it | Measure |
|---|---|---|---|
| 1 | Ledger, state machine, idempotency | Retry and reorder requests | Money created or lost (0) |
| 2 | Signed mandates, vendor onboarding | Tamper with each signed field | Forgeries accepted (0) |
| 3 | Gate | Parallel payments against one limit | Overspends (0), latency |
| 4 | Audit log | Edit and delete old records | Tampering detected (all) |
| 5 | Rail adapter and webhooks | Timeouts, duplicate and late webhooks | Double payments (0) |
| 6 | Reconciliation | Plant mismatches | Breaks caught |
| 7 | Agent loop, roles, sandbox | Reader asks for the pay tool | Rejections, cost per run |
| 8 | Tracing | Fail a tool mid-run | Can one trace explain it? |
| 9 | Memory | Stale or poisoned memory | Correct recall rate |
| 10 | Retrieval | Missing or conflicting policy | recall@k, MRR |
| 11 | Skills | Wrong skill loaded | Selection accuracy, tokens saved |
| 12 | LangGraph | Kill the process mid-payment | Double payments (0) |
| 13 | Approvals and time-locks | Approve twice, approve after expiry | Wrong resumes (0) |
| 14 | Multi-agent and delegation | Child asks for more than parent | Escalations (0), gain over one agent |
| 15 | Evals | Plant a bad judge case | Judge agreement with my labels |
| 16 | Guardrails and red-team agent | Malicious invoices | Attack success rate |
| 17 | Improvement loop and shadow | A worse prompt as challenger | Is promotion blocked? |
| 18 | Chat interface and admin screen | Ask for another user's data | Leaks (0) |
| 19 | SDK and MCP server | Hostile external agent | Gate bypasses (0) |
| 20 | Queue, limits, deployment, load | Kill workers, flood requests | Throughput, p95 latency, recovery time |

Evals and tracing can start earlier if it helps. Argue the order if you disagree.

Multi-agent rule: split only for a named reason (too many tools, conflicting instructions, parallel work, separate permissions), and compare against the single agent with numbers.

## 8. Invariants (tests must prove these)

- The model never writes to the ledger or calls the rail directly.
- Spent plus reserved never exceeds the mandate limit.
- One invoice is paid at most once.
- Same idempotency key with a different amount or vendor is refused.
- Every allow and deny is in the audit log.
- Changing any signed field breaks verification.
- A child mandate never exceeds its parent.
- Tool permissions are checked in code, not in the prompt.
- Nobody sees data they are not authorized for.

## 9. Security backlog (after the core)

- DB roles: the app role cannot insert users or mandates; audit is insert-only.
- Freeze `users.public_key` and role; pin admin keys outside the DB.
- Two-person approval for new admins.
- Generate keys client-side or in hardware; passphrase on key files.
- Record key registrations and mandate creation in the audit log.
- Seed system accounts by script, not migration.
- Split the hot OPERATING row per tenant at scale.

## 10. Open questions for you to argue

1. Is LangGraph worth it over our own state machine? Should we build both and compare?
2. Do we need Redis, or is Postgres enough for session memory and queues?
3. Should durable execution (for example Temporal) replace hand-written recovery, or come after we have written it once?
4. Is retrieval justified for vendor rules, or are plain lookups correct for anything the gate depends on?
5. What is missing that a production payments team would expect?

## 11. Done means

- A README with the architecture, the invariants, the tests and real numbers.
- For each stage, three lines: what broke, what we measured, which tradeoff we chose.

## 12. First message

Inspect the repo. Give me: what exists, what passes, the top three design risks, your changes to this plan, and the first function of the next missing piece with its test. Then wait.