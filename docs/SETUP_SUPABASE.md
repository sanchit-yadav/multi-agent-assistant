# Supabase Authentication Setup Guide

Beginner-friendly, click-by-click setup for enabling real user sign-up, sign-in, password reset, account export, and self-service account deletion with Supabase Auth.

> **Security model:**
> - **Public browser code (`frontend/`)** receives **only** `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY`.
> - **Backend (`api/` / `.env`)** verifies Supabase JWTs locally via JWKS (`/.well-known/jwks.json`) and holds `SUPABASE_SERVICE_ROLE_KEY` exclusively for `DELETE /account`.
> - **Live Gmail / Google Calendar writes stay owner-only** (`OWNER_USER_ID`). Public and Google OAuth visitors get simulated writes behind the approval gate.

---

## Step 1: Create Your Free Supabase Project

1. Open <https://supabase.com/dashboard> and sign in with GitHub or email.
2. Click **New project**.
3. Pick your Organization, enter a project name (e.g., `multi-agent-assistant`), choose a strong database password (save it securely), select the region closest to you, and click **Create new project**.
4. Wait 1–2 minutes until the dashboard reports the project is ready.

---

## Step 2: Locate Public Keys vs Backend Secret Keys

Open **Project Settings (gear icon) -> Data API / API Keys** in the left sidebar:

| Value in Supabase Dashboard | Where It Goes | Safe for Browser? | Variable Name |
| :--- | :--- | :---: | :--- |
| **Project URL** (`https://<ref>.supabase.co`) | Backend & Frontend | Yes | `SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_URL` |
| **anon / public** key (`eyJ...` or publishable) | Backend & Frontend | Yes | `SUPABASE_ANON_KEY`, `NEXT_PUBLIC_SUPABASE_ANON_KEY` |
| **service_role / secret** key | **Backend `.env` ONLY** | **NEVER** | `SUPABASE_SERVICE_ROLE_KEY` |
| **JWKS Endpoint** (`https://<ref>.supabase.co/auth/v1/.well-known/jwks.json`) | Backend `.env` (optional override; auto-derived from `SUPABASE_URL`) | Yes | `SUPABASE_JWKS_URL` |

> **Never** copy `service_role` into `frontend/.env.local` or any `NEXT_PUBLIC_*` variable.

---

## Step 3: Enable Email/Password Auth & Email Confirmation

1. In the left sidebar, go to **Authentication -> Sign In / Providers** (or **Authentication -> Providers -> Email**).
2. Ensure **Email** is **Enabled**.
3. Ensure **Confirm email** is turned **ON** (prevents fake account sign-ups).
4. Keep **Allow new users to sign up** enabled and click **Save**.

---

## Step 4: Set Site URL & Redirect URLs (Local + Production)

1. Go to **Authentication -> URL Configuration**.
2. Set **Site URL**:
   - Local development: `http://localhost:3000`
   - Production: `https://your-app-domain.com` (replace before production launch)
3. Under **Redirect URLs**, click **Add URL** and add:
   - `http://localhost:3000/auth/callback`
   - `http://localhost:3000/reset-password`
   - When deploying to production, also add `https://your-app-domain.com/auth/callback` and `https://your-app-domain.com/reset-password` (or preview wildcards if needed).
4. Click **Save changes**.

---

## Step 5: Configure Custom SMTP for Production

Supabase's built-in email sender is **strictly rate-limited** (~2–4 emails/hour) and restricted in production.

1. For **production**, create a free SMTP sender on Resend (<https://resend.com>), Brevo, or Amazon SES.
2. In Supabase Dashboard, go to **Project Settings -> Authentication -> SMTP Settings** and toggle **Enable Custom SMTP**.
3. Enter your SMTP Host, Port (`587` or `465`), Username, Password / API Key, Sender Email (verified domain), and Sender Name.
4. Increase auth email rate limits under **Authentication -> Rate Limits** only as needed after SMTP is active.

---

## Step 6: Optional Google Sign-In Provider (App Login Only)

> Enabling Google Sign-In in Supabase only authenticates users into this assistant's UI. It does **not** grant access to live Gmail or Google Calendar tools unless that user's Supabase UUID matches `OWNER_USER_ID`.

1. Open <https://console.cloud.google.com/apis/credentials> and create an **OAuth 2.0 Client ID -> Web application**.
2. Under **Authorized redirect URIs**, add Supabase's callback URL:
   `https://<project-ref>.supabase.co/auth/v1/callback`
3. Copy the Google **Client ID** and **Client Secret**.
4. In Supabase Dashboard -> **Authentication -> Providers -> Google**, toggle **Enable**, paste Client ID and Client Secret, and click **Save**.

---

## Step 7: Configure Backend `.env` and Verify with `core.doctor`

Add your Supabase values to `.env` (never commit `.env`):

```ini
SUPABASE_URL="https://<project-ref>.supabase.co"
SUPABASE_ANON_KEY="<anon-key>"
SUPABASE_SERVICE_ROLE_KEY="<backend-only-service-role-key>"
SUPABASE_JWT_AUDIENCE="authenticated"
```

Run the setup doctor to confirm keys, JWKS reachability, and secret isolation:

```bash
uv run python -m core.doctor
```

Expected output includes:
- `[PASS] SUPABASE_SERVICE_ROLE_KEY: Configured separately from anon key (redacted)`
- `[PASS] SUPABASE_JWKS: Reachable (<n> keys)`

---

## Step 8: Test Sign-Up with a Real Inbox & Map Existing Owner Data

1. Create your personal owner account via sign-up (real inbox) and confirm via the verification email (or inspect the user UUID in **Authentication -> Users** -> copy **User UID**).
2. Copy that **User UID** (UUID string) and set it as your server-configured owner in `.env`:
   ```ini
   OWNER_USER_ID="<your-supabase-user-uuid>"
   ```
3. If you already created chat history, pending actions, or Qdrant vector memories locally under legacy `USER_TOKENS` ID (for example `owner-1`), migrate them once:
   ```bash
   uv run python -m core.migrate_owner --from-user owner-1 --to-user "<your-supabase-user-uuid>"
   ```
4. Never trust client-supplied profile/role claims: ownership for live Gmail/Calendar actions is enforced solely by matching the verified JWT `sub` claim against `OWNER_USER_ID`.

---

## Troubleshooting

| Symptom / Error | Likely Cause | Fix |
| :--- | :--- | :--- |
| `401 Unauthorized` on valid Supabase token | Wrong `SUPABASE_URL`, issuer, or audience | Ensure `SUPABASE_JWT_AUDIENCE="authenticated"` and `SUPABASE_URL="https://<ref>.supabase.co"` (matching JWT `iss: .../auth/v1`). Run `uv run python -m core.doctor`. |
| `SUPABASE_JWKS: Unreachable` | Typo in `SUPABASE_URL` or firewall blocking HTTPS | Check `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json` opens valid JSON with `"keys": [...]`. |
| Confirmation emails stop sending (`429`) | Default Supabase built-in email cap exceeded | Configure custom SMTP under **Authentication -> SMTP Settings**. |
| OAuth or confirmation link opens wrong host | Redirect URL missing from Supabase allow-list | Add `http://localhost:3000/auth/callback` (and production URL) under **Authentication -> URL Configuration**. |
| `DELETE /account` reports `partial_failure: true` on `supabase_auth` | `SUPABASE_SERVICE_ROLE_KEY` missing or invalid on backend | Set `SUPABASE_SERVICE_ROLE_KEY` in backend `.env` / host secrets (never `frontend/`). |
| Signed-in user can still only run `[DEMO]` Gmail/Calendar | `DEMO_MODE=true` or `OWNER_USER_ID` != user UUID | Check `OWNER_USER_ID` equals your Supabase `sub` UUID, and keep `DEMO_MODE=true` on public deployments. |
