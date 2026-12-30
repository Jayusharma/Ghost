# Where every key and secret is

Two folders, nothing else.

## `vault/` : secrets. Never committed.
| File | Holds | Read by |
|---|---|---|
| `leash.env` | database logins, `LEASH_STAMP_KEY` | Leash |
| `agent.env` | `agent_app` database login, model API key | agent server |
| `bank.env` | database login | bank |
| `db_password` | Postgres password | docker compose |
| `main_admin.key` | admin's private key | the admin's scripts, never the Leash server |
| `agent_app.key` | agent app's private key | agent server |
| `leash_jwt.key` | Leash's private key that signs login tokens | Leash |

Each program reads only its own file. In production these are separate secrets in a secrets manager,
and an admin's key stays with the admin.

## `config/` : public values. Committed, so a change shows in a diff.
| File | Holds | Read by |
|---|---|---|
| `admin_keys.json` | admins' public keys | Leash |
| `app_keys.json` | apps' public keys | Leash |
| `agent.env` | app id and URLs | agent server |
| `leash.env` | environment name, session length | Leash |
| `leash_keys.json` | Leash's public key, to check login tokens | agent server |
