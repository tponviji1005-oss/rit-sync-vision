# RIT-Sync Vision: Security and Privacy Controls

What the software enforces today, how to deploy it safely, and what it does not protect against.

## 1. Production checklist

Set `APP_ENV=production`. The backend then **refuses to start** unless all of these hold:

| Setting | Rule |
|---|---|
| `SECRET_KEY` | Not the default; 32+ characters. Signs login tokens and capture permits |
| `DEBUG` | `False` |
| `CORS_ORIGINS` | The web app origin(s), never `*` |
| `TEMPLATE_ENCRYPTION_KEY` | 32+ characters. AES-256-GCM key material for face templates |
| Database | Migrated with `alembic upgrade head` (no create-on-first-use in production) |

Generate secrets with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and keep them out of Git. Put the API behind HTTPS (reverse proxy).

## 2. Controls in the software

| Area | Control |
|---|---|
| Authentication | JWT bearer tokens, lifetime `ACCESS_TOKEN_EXPIRE_MINUTES` (default 480 = one school day); bcrypt password hashes |
| Brute force | `LOGIN_MAX_FAILURES` (5) failed logins per account and client within `LOGIN_LOCKOUT_MINUTES` (15) → `429` with `Retry-After` |
| Account probing | Unknown usernames take the same hashing time as wrong passwords |
| Authorization | Server-side roles (admin, teacher); teachers reach only their own sessions |
| Camera access | No capture without a signed, unexpired, unrevoked permit for that session and teacher; one capture per device |
| Camera sources | Requests may only name allow-listed sources; no arbitrary file reads; `gst://` and custom drivers only from server configuration |
| Face templates | Only AES-GCM ciphertext is stored; enrollment photos are decoded in memory and never written; revocation wipes the ciphertext |
| Frames | Processed in memory and released per frame; never stored, logged or synced; CI privacy audit fails on media in `storage/` or `logs/` |
| Attendance authority | The AI only proposes. Teachers finalize. `NOT_OBSERVED` never becomes `ABSENT` automatically. Finalized records are never overwritten by AI or sync |
| Audit | Finalization, corrections (reason required), manual entries, enrollment, revocation and captures are logged; no images, tokens or passwords in entries |
| HTTP | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Permissions-Policy`, `Cache-Control: no-store`; with wildcard CORS, credentials are never allowed |
| Errors | API errors carry no exception text or stack traces |
| Edge sync | Idempotent event IDs; conflicts surface for a person; only `PRESENT`/`ABSENT` decisions leave the device |
| Secrets in logs | Stream credentials are redacted (`rtsp://***@host`) |

## 3. Known limitations

- **No presentation attack detection.** A printed photo or a phone screen showing an enrolled student is accepted. Measure the exposure per attack type with `python scripts/pad_evaluation.py --data <consented set>`; the harness never produces an anti-spoofing claim. Phase 2 mitigations: multi-frame liveness cues, IR or depth sensing, and teacher review of every candidate, which is the final control today.
- A valid permit proves authorization, not that frames came from a live camera.
- The login throttle and capture-job state live in memory: one process, reset on restart.
- Embeddings are biometric data even though raw frames are never stored. Protect and revoke them like templates. A hardware key store (TPM) is recommended on edge devices.
- Demographic differential performance has not been measured (NISTIR 8280).

## 4. Reporting

Report vulnerabilities privately to the project maintainers, not in public issues.
