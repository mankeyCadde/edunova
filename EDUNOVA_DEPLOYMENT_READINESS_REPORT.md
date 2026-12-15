# EduNova – Deployment Readiness Report (PythonAnywhere)

**System:** EduNova Online Learning System (OLS), Somali National University
**Audit date:** 13 December 2026
**Scope:** Read-only audit of the project at `e-learning-lms/` (git `main`, commit `66cd82d`), with targeted, non-destructive checks.
**Changes made:** none to the application during the audit. This report was the only new file.
**Updated:** 15 December 2026. Fixes made after the audit are listed in §0; the original findings below are kept, with their status marked.

---

## 0. Status after the audit (updated 15 December 2026)

The owner asked for these fixes after the audit. They are implemented and tested, but **not committed** (owner's decision). Details: `BACKEND_PROGRESS.md` U127–U135.

| Finding | Status | What was done |
|---|---|---|
| S1 `/django-admin/login/` brute force | **Fixed** (U130) | The Django admin login page no longer checks passwords: it redirects to `/login.html?next=/django-admin/`, which has the LMS lockout, throttles and audit log. Staff administrators are sent back to `/django-admin/` |
| S3 email in background threads | **Fixed in code** (U128) | `EMAIL_ASYNC` now defaults to `False`, with a 15 s `EMAIL_TIMEOUT`. Still set `DJANGO_EMAIL_ASYNC=False` in the server `.env` |
| S2 client IP behind the proxy | Configuration prepared (U131) | `backend/deploy/env.pythonanywhere.example` sets `DJANGO_NUM_PROXIES=1`. **Verify on the server** |
| Login page (§6): demo role picker, Admin option, social buttons, 6-character hint | **Fixed** (U129, U135) | Only Student / Teacher, which only steers "Sign up"; the account's real role decides the dashboard. Google/Microsoft buttons removed. Minimum 8 characters on the page and in the API |
| Email ownership verification | **Added** (U127, U134) | Required by default. Signed links valid 48 h and single use; old links stop working after an admin un-confirms an address; public "send a new link" form with rate limits; sign-up does not reveal which addresses are registered; confirming never approves an instructor |
| PythonAnywhere documentation (P2) | Partly done (U131) | `env.pythonanywhere.example` and a README note |
| Completely free platform (15 Dec) | **Done in code** (U137) | No prices, currency, purchases or revenue anywhere; one-click free enrollment. Migrations core 0014, courses 0006, learning 0003 tested on a demo copy and **applied to the local database on 15 Dec** (backup first; data unchanged; 30/30 role walkthrough); on the server, `migrate` applies them |
| Chart labels (found 15 Dec) | **Fixed** (U138) | Course titles in dashboard bar charts were inserted as HTML (CSP blocked scripts); now escaped |

**Migrations applied to the local `backend/db.sqlite3`** on 15 December 2026: `accounts.0003_email_verified_changed_at` and `core.0013_email_verification_required`. A backup taken just before is in `backend/backups/` (integrity check: ok). After this, the 4 local non-admin test accounts must confirm their email before signing in. The production database will get both migrations through `migrate` on the server.

**Tests run on 15 December 2026** (after the fixes and the local migration):
- Backend: **637/637 OK** (`manage.py test --parallel 1`); `makemigrations --check`: no changes.
- Browser (headless Chromium, throwaway demo database copies): **auth 36/36**, **profile/settings 88/88**. On 13 December also admin 53/53 and dashboards 60/60.

**Latest tests (15 December 2026, after making the platform free, U137/U138):**
- Backend: **637/637 OK**; `makemigrations --check`: no changes; OpenAPI schema valid.
- Browser, all 13 suites on throwaway demo copies: learning 42/42, public pages 60/60, instructor 25/25, admin 54/54, dashboards 60/60, auth 36/36, profile/settings 88/88, progress 47/47, quiz 41/41, communication 48/48, assignment 43/43 (the last two with the demo's dates moved forward 7 days, because the demo data's due dates had passed).

**Real email delivery has NOT been tested.** All tests used Django's in-memory or console email backends; no SMTP server was used. Because email verification is now required, **students and instructors cannot sign in until email works on the server**. Test it before inviting anyone: Admin → Settings → *Send test email*, then a real sign-up, confirmation link and password reset.

**Still required before deployment:** everything in §10 except P0 item 6 and P1 item 3, which are done. Most important: the server `.env` (secret key, `DJANGO_NUM_PROXIES=1`, `DJANGO_EMAIL_ASYNC=False`, SMTP, `DJANGO_SITE_URL`), a fresh database with a strong administrator password, backups, the plan choice, and the live checks in §13. The verdict stays **READY WITH CHANGES**.

---

## 1. Executive summary

EduNova is well built and well secured **as an application**. I found evidence for this, not just the documentation's claims:

- All 621 backend tests pass today on the local Python 3.14 environment.
- Production settings refuse to start when they are insecure.
- A live probe found no way for students, instructors or visitors to reach any of the 22 administrator API routes or the 7 administrator pages.
- Uploads, password-reset codes and login lockout are implemented carefully.

The project is **not ready to publish on PythonAnywhere exactly as it is**. The problems are almost all about *where* it will run, not *what* it does. The deployment design (README, `backend/deploy/`) assumes your own Linux server with nginx, gunicorn, cron, background threads and any SMTP server. PythonAnywhere differs on every one of those points:

| Area | What EduNova expects | What PythonAnywhere does (verified sources in §8) |
|---|---|---|
| Python | 3.14 (only version tested before this audit) | Newest confirmed image offers 3.11–3.13. 3.14 had no ETA as of Feb 2026 |
| Background email | Sends mail on a background thread (`EMAIL_ASYNC=True`) | Threads are disabled in web apps |
| Client IP | `REMOTE_ADDR`, or `X-Forwarded-For` with `DJANGO_NUM_PROXIES` | `REMOTE_ADDR` is the load balancer; the real IP is in `X-Real-IP` and the last `X-Forwarded-For` entry |
| Scheduled jobs | cron every 5–10 min, daily, nightly | Free accounts created after 15 Jan 2026: **no** scheduled tasks. Paid: daily or hourly only |
| Email | Any SMTP server | Free accounts: Gmail SMTP only |
| Database | SQLite on local disk | SQLite on network storage; PythonAnywhere staff advise against it for production sites |

There is also one real application-level security gap. The Django back-office login at `/django-admin/login/` has **no rate limit or lockout**: I made 12 wrong attempts and all 12 were accepted for checking. The main API login correctly locks after 5.

Almost every P0 item is a **configuration** step on the server (the `.env` file, the PythonAnywhere WSGI file, the Web tab). Only the `/django-admin/` brute-force gap needs a small code change, and even that has a configuration workaround.

## 2. Overall deployment readiness

### **READY WITH CHANGES**

EduNova can go live on PythonAnywhere for an initial SNU pilot once the P0 items in §10 are done. Passing tests alone does not justify READY: the tests and the documented production walkthrough ran under nginx + gunicorn, not under PythonAnywhere's uWSGI, proxy and storage. Several behaviours (HTTPS detection, client IP, email delivery) can only be confirmed on the real PythonAnywhere account (§13).

---

## 3. Critical security problems

### S1 (P0) – `/django-admin/login/` has no brute-force protection
> **Status 15 Dec 2026: fixed** (U130, see §0). The text below describes the situation at the audit.

- **File:** `backend/config/urls.py` (`path("django-admin/", admin.site.urls)`). The default `django.contrib.admin` login view is used unchanged.
- **Problem:** The API login (`apps/accounts/services.py`, lockout after `AUTH_LOCKOUT_THRESHOLD = 5` failures, plus `login` 10/min and `login_email` 20/hour throttles) protects only `/api/v1/auth/login/`. The Django admin login form authenticates through `ModelBackend` directly, with no throttle, no lockout and no audit record for failures.
- **Evidence (executed):** 12 wrong-password POSTs to `/django-admin/login/` → `[200 ×12]`. The same 12 to `/api/v1/auth/login/` → `[400 ×5, 429 ×7]`.
- **Why it matters:** Every account created by `createsuperuser` gets `is_staff=True` (`apps/accounts/managers.py:39`), so the platform's most powerful account can be password-guessed on a well-known URL with no limit. On PythonAnywhere it is internet-facing by default.
- **Recommended correction (pick one):**
  1. *Code (preferred):* send the Django admin login through the same lockout and throttle as the API login, e.g. a custom `AdminSite.login` / authentication form that calls the existing service in `apps/accounts/services.py`. Files: `backend/config/urls.py` and/or `backend/apps/accounts/admin.py`.
  2. *Configuration workaround, no code:* after creating the first administrator, remove `is_staff` from every account (Django shell or the Django admin itself). The LMS admin pages (`/admin/*.html`) need only `role="admin"`, not `is_staff`, so `/django-admin/` then accepts nobody. Restore `is_staff` temporarily only when you need the back office.
  3. In every case, use a long, unique administrator password.

### S2 (P0) – Rate limits and lockouts will use the load balancer's IP unless configured
- **File:** `backend/config/settings/base.py`, `REST_FRAMEWORK["NUM_PROXIES"]` (env `DJANGO_NUM_PROXIES`, default `0`). Used by `apps/core/audit.py:client_ip()` and all DRF throttles.
- **Problem:** With the default `0`, Django uses `REMOTE_ADDR`. PythonAnywhere documents that this is the load balancer's internal address.
- **Why it matters:** Every visitor would share one IP. Ten failed logins per minute *from anyone* (`login: 10/min`) would block login for the **whole university**, `register: 5/hour` would allow 5 sign-ups per hour site-wide, and the audit log would record useless IP addresses.
- **Recommended correction (configuration only):** set `DJANGO_NUM_PROXIES=1` in the server `.env`. PythonAnywhere states that the **last** `X-Forwarded-For` entry is the one it vouches for, and DRF's `NUM_PROXIES=1` uses exactly that entry. **Verify after deployment** (§13): sign in, then check that the Audit Log shows your real public IP.

### S3 (P0) – Account emails rely on background threads, which PythonAnywhere disables
> **Status 15 Dec 2026: fixed in code** (U128: default `False`). Keep `DJANGO_EMAIL_ASYNC=False` in the server `.env`.

- **Files:** `backend/apps/accounts/emails.py:_dispatch()` and `backend/apps/communication/emails.py:send()` (both `threading.Thread`), switched by `EMAIL_ASYNC` in `backend/config/settings/base.py` (env `DJANGO_EMAIL_ASYNC`, default `True`).
- **Problem:** PythonAnywhere staff say web apps cannot start threads.
- **Why it matters:** Password-reset codes, invitations, email confirmations and announcement emails could silently never leave, or hang. A student who forgets their password could not recover the account.
- **Recommended correction (configuration only):** `DJANGO_EMAIL_ASYNC=False`. Accepted trade-offs:
  - The forgot-password response will be slightly slower for existing accounts than for unknown ones. That is a small timing signal about which emails are registered; the per-email throttles still apply.
  - An announcement emailed to a large course is sent inside the request that publishes it (see M8).

### S4 (P1) – HTTPS detection behind PythonAnywhere's proxy is unverified
- **File:** `backend/config/settings/prod.py`: `SECURE_SSL_REDIRECT` (env `DJANGO_SECURE_SSL_REDIRECT`, default True) and `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`.
- **Problem:** I could not confirm from PythonAnywhere documentation that its load balancer sets and strips `X-Forwarded-Proto`.
- **Why it matters:** If the header is missing, the HTTPS redirect loops forever and the site does not load. Also, `request.build_absolute_uri()` produces `http://` links, including the verification URL and QR code on certificates (`apps/learning/services_certificates.py:certificate_row`).
- **Recommended correction:** Deploy with the default. If the site loops, set `DJANGO_SECURE_SSL_REDIRECT=False` and switch on **Force HTTPS** in the PythonAnywhere Web tab instead. Then check that a certificate's "Copy verification link" starts with `https://`.

### Security areas checked with no problem found

| Area | Evidence |
|---|---|
| Admin isolation (API) | Executed probe: 22 `/api/v1/admin/` routes × visitor/student/instructor → **0** non-error responses. Admin permission = `role == "admin"` **and** `status == "active"` (`apps/core/permissions.py:is_platform_admin`) |
| Admin isolation (pages) | Executed: all 7 `/admin/*.html` pages → visitor redirected to login; student → `/student/dashboard.html`; instructor → `/instructor/dashboard.html` (server-side guard `apps/core/frontend.py:guard_redirect`) |
| Default API permission | `DEFAULT_PERMISSION_CLASSES = IsAuthenticated`. The 18 `AllowAny` views reviewed: auth endpoints, health, public course catalogue/reviews, certificate verification, and `LessonView`, which serves visitors only free-preview lessons of published courses, without materials |
| Role escalation at sign-up | `apps/accounts/serializers.py:133` allows only `student`/`instructor`; `services.py:238` refuses anything else. Instructors wait for admin approval (`instructor_approval_required`, default True). Role/status are read-only in the profile serializer |
| Passwords | Argon2id first (`PASSWORD_HASHERS`), similarity/common/numeric validators, configurable minimum length (default 8) |
| Login lockout | 5 failures → 15 min lock, per-IP and per-email throttles (executed: 429 after the 5th failure) |
| Password reset | 6-digit code stored only as an HMAC, 15-minute lifetime, 5 attempts, per-IP and per-email throttles |
| CSRF / sessions | CSRF middleware on, HttpOnly + SameSite=Lax session cookie, Secure cookies and HSTS (1 year) in prod, idle timeout middleware |
| Uploads | Images re-encoded with Pillow (strips metadata/payloads), size and pixel limits; materials and submissions: extension allowlist **and** content check, stored privately under random names, downloads permission-checked |
| Debug / errors | `prod.py` forces `DEBUG=False` and refuses to start if `DJANGO_DEBUG=True` (executed: it refused with the local development `.env`). 500 handler returns no traceback |
| Security headers | CSP (scripts: own origin + one Bootstrap file only), X-Frame-Options DENY, nosniff, Referrer-Policy, COOP, Permissions-Policy |
| Secrets in git | Executed scan of 324 tracked files: no keys or passwords. `.gitignore` excludes `backend/.env`, `db.sqlite3`, `media/`, `private_media/`, `backups/`, `demo_data/` |
| API docs | Off in production unless `DJANGO_PROD_API_DOCS=True` |
| Audit log | Append-only design, never stores passwords, codes or tokens (`apps/core/audit.py`). It records admin actions, login failures and lockouts. Only as useful as the IP fix (S2) |

---

## 4. Deployment configuration problems

| # | File / component | Problem | Why it matters | Correction |
|---|---|---|---|---|
| C1 | Python version (`backend/requirements.txt` header: "Verified together on Python 3.14.10") | PythonAnywhere's newest confirmed image offers Python 3.11–3.13 | The tested version may not exist on the host | Use Python **3.13** on PythonAnywhere. Executed: all pinned packages resolve to ready-made 3.13 Linux wheels, and the full suite was run on 3.13 (§12). Check your account's *System Image* tab first |
| C2 | `backend/config/wsgi.py` | PythonAnywhere does not use this file directly; it has its own WSGI file under `/var/www/` | The app won't start until that file is edited | In the PythonAnywhere WSGI file: add `/home/<user>/<repo>/backend` to `sys.path`, set `DJANGO_SETTINGS_MODULE=config.settings.prod`, then `from django.core.wsgi import get_wsgi_application`. `base.py` already loads `backend/.env` |
| C3 | `backend/manage.py` | Defaults to `config.settings.dev` (except `test`) and does not read the module from `.env` | `migrate`, `createsuperuser`, `collectstatic` or `backup_database` in a console would silently use **development** settings | Add `export DJANGO_SETTINGS_MODULE=config.settings.prod` to `~/.bashrc` on PythonAnywhere and to every scheduled task command |
| C4 | `backend/.env` (server) | Must be created from `backend/deploy/env.production.example`, **not** copied from the development `.env` (which has `DJANGO_DEBUG=True`, `API_DOCS_ENABLED`, console email) | Wrong values carry over | New file, `chmod 600`, with the PythonAnywhere values in §11 |
| C5 | `CACHES` in `base.py` (env `DJANGO_CACHE_BACKEND`) | Default LocMemCache is per worker process | With more than one worker, each worker counts lockouts separately | Free plan (1 worker): `DJANGO_SINGLE_PROCESS=True`. Paid with several workers: `FileBasedCache` with `DJANGO_CACHE_LOCATION=/home/<user>/edunova-cache`. Executed `check --deploy` confirms both choices clear warning core.W001 |
| C6 | Static/media (`STATIC_ROOT`, `MEDIA_ROOT`, `SERVE_PUBLIC_MEDIA`) | `prod.py` turns Django's public-media serving off and expects nginx | Course thumbnails, avatars and the logo would 404 | Web tab static mappings: `/static/` → `backend/staticfiles` (after `collectstatic`) and `/media/` → `backend/media/public`. Never map `backend/`, `private_media/` or `backups/`. Optionally map `/css/` and `/js/` to `backend/frontend_build/css` and `/js` after `collect_frontend`. **HTML pages must stay served by Django** (role guard + CSP) |
| C7 | `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SITE_URL` | Required; prod refuses to start without `ALLOWED_HOSTS` | Without `SITE_URL`, emails sent by scheduled jobs have no links | `<user>.pythonanywhere.com`, `https://<user>.pythonanywhere.com` (or your custom domain) |
| C8 | `backend/deploy/crontab.example`, README "Production" | Written for cron/systemd/nginx; none of it applies to PythonAnywhere | Operators follow the wrong instructions | Add a PythonAnywhere section to `README.md` (P2) |
| C9 | Email (`DJANGO_EMAIL_*`) | Free accounts may only reach Gmail SMTP | Password resets and invitations fail with any other provider | Free: Gmail with an app password, mindful of Gmail's daily sending limit. Paid: SNU's or any SMTP provider |

---

## 5. Database and backup recommendations

**Current state (executed checks):**
- 0 unapplied migrations; `makemigrations --check` → no changes.
- The local `backend/db.sqlite3` (~1 MB) holds **test data**: 1 admin, 1 instructor (`teacher@gmail.com`), 3 students, 1 draft course.
- Demo data is properly separated: `backend/demo_data/` is gitignored, and `seed_demo` refuses to run unless `IS_DEMO_DATABASE` is set *and* the file is not the real database (`apps/core/demo.py`).
- `SQLITE_OPTIONS = {"transaction_mode": "IMMEDIATE", "timeout": 20}`: writers queue for up to 20 s instead of failing.

**Recommendations:**
1. **Start production with a fresh database.** Do not upload the local `db.sqlite3`: it contains test accounts and their passwords. On the server run `migrate` then `createsuperuser` (with prod settings, C3). The manager makes that account `role=admin`, active, staff and superuser (`apps/accounts/managers.py:36`). Then apply S1.
2. **Set Platform Settings before inviting anyone** (Admin → Settings): site name, support email, `allowed_email_domains` (e.g. the SNU domain, *if* every student has one), `require_email_verification` (default **off**; turn on only after email delivery is confirmed), keep `instructor_approval_required` and `course_approval_required` on.
3. **Backups.** `backup_database` (and the admin Settings "backup" button) makes an integrity-checked online copy in `backend/backups/` and keeps the newest 10. On PythonAnywhere:
   - **Paid plan:** a daily scheduled task `cd ~/<repo>/backend && DJANGO_SETTINGS_MODULE=config.settings.prod ~/.virtualenvs/<venv>/bin/python manage.py backup_database`.
   - **Free plan (new accounts have no scheduled tasks):** press the backup button daily, by hand.
   - In both cases backups sit on the **same storage** as the live database. At least weekly, **download** the newest backup *and* `backend/media/` + `backend/private_media/` (student submissions) off PythonAnywhere.
4. **Restore drill before launch.** The README procedure (stop the app, keep the current file, copy a backup over `db.sqlite3`, reload, sign in) has not been rehearsed on PythonAnywhere. Do it once with test data. On PythonAnywhere "stop" means *Disable* in the Web tab, then *Reload*.

**Is SQLite suitable for the first deployment?** Yes, for a **pilot** (a few classes, tens of concurrent users), with these limitations:
- One writer at a time. The learning page writes progress about every 30 s per active student, and quiz autosave writes too. Many simultaneous learners queue behind each other. The 20 s timeout prevents errors, not slowness.
- PythonAnywhere stores files on network storage. Their staff report SQLite being slow and lock problems there as databases and concurrent writers grow, and recommend MySQL/Postgres for production sites.
- No point-in-time recovery: you can lose everything since the last backup.
- Watch the error log for `database is locked` and for slow pages during exams or deadlines. Those are the signals to plan a move (not part of this audit, as requested).

---

## 6. Login and administrator visibility findings

| Question | Finding | Evidence |
|---|---|---|
| Is the Admin option visible to ordinary users? | **Yes.** `login.html` shows a "Log in as (demo)" choice of Student / Instructor / **Admin** to every visitor | `login.html` lines 50–57 (fieldset with `#r-student`, `#r-instructor`, `#r-admin`) |
| Does it do anything? | **No.** It is decorative. `js/pages/auth.js` does not send the role at login, the server ignores any role it receives, and redirects by the account's real role | `js/pages/auth.js:5-7` comment; login payload (lines 60-63) has no role; `apps/accounts/serializers.py:119` "it is ignored (D3)" |
| Does hiding it need only frontend changes? | **Yes, only `login.html`.** Remove the whole `<fieldset>` (all three radios, since the picker is meaningless). `auth.js` needs no change: `role()` falls back to `'student'` and is unused at login, and the `?role=` pre-select code does nothing if the radios are gone | — |
| Is administrator authentication independently protected? | **Yes** for the LMS. Admin pages and APIs check `role == "admin"` and `status == "active"` on the server. **Exception:** `/django-admin/login/` has no lockout (S1) | Executed probe, §3 |
| Can students or instructors accidentally reach admin pages? | **No.** Typing `/admin/…html` redirects them to their own dashboard; admin API calls are refused | Executed probe |

Other public-login items (P1, frontend only, `login.html` / `register.html`):
- The **Google** and **Microsoft** buttons are placeholders that show "coming soon". Remove them for real users.
- The password field says "at least **6** characters" (`minlength="6"`), but the server requires **8** by default. Align it to 8.
- The "(demo)" label itself signals a prototype.
- The Terms of Service and Privacy Policy links on `register.html` point to `#`. SNU should provide real text, because students must tick that they accept it.

---

## 7. Module-by-module deployment assessment

Status key: ✅ no deployment risk found · ⚠️ works, but depends on a P0/P1 configuration item · ❗ needs action.

| Module | Status | Deployment-specific notes |
|---|---|---|
| Authentication & accounts | ⚠️ | Depends on S2 (real IP for lockouts), S3 (emails for reset/invitations/confirmation), C9 (SMTP). Logic verified by tests and the live lockout check |
| Student dashboard | ✅ | Read-only aggregates |
| Instructor dashboard / analytics | ✅ | Read-only aggregates, CSV exports |
| Course management | ✅ | Draft → submit → admin approve → published. Students see only published courses; instructors must click *Submit for approval* (a source of confusion in local testing, not a bug). Uploads go to `private_media/` (count against disk quota) |
| Enrollment & learning | ⚠️ | The most write-heavy module (progress heartbeat): the main SQLite concurrency risk (§5). YouTube/Vimeo embeds load in the browser, unaffected by PythonAnywhere's outbound limits |
| Quizzes | ✅ | Overdue attempts are expired **lazily** when the student opens the quiz, so `expire_quiz_attempts` is optional |
| Assignments | ⚠️ | Submissions and materials up to 25 MB each stored on the account disk: monitor the quota (§13). Private files are never URL-mapped |
| Communication | ⚠️ | Scheduled announcements are delivered **lazily** when users load notifications (a scheduled task only makes them timely when nobody is online). With `EMAIL_ASYNC=False`, emailing a large course happens inside the request (M8). **Deadline reminders** (`send_deadline_reminders`) run **only** as a scheduled job: free plan = no reminders |
| Gradebook | ✅ | Pure database logic |
| Administration | ⚠️ | Backups land on the same disk (§5). "Test email" button is the quickest check of SMTP on the server. Maintenance mode available |
| Certificates & reviews | ⚠️ | Verification links/QR code use the request's scheme (S4). The certificate design was changed on 12 Dec 2026 (`css/dashboard.css`, `js/pages/student.js`, `student/progress.html`, new `js/qrcode.js`). Backend tests pass after it, but the browser "progress" suite has **not** been re-run since |
| Profiles & settings | ⚠️ | Avatars and logo need the `/media/` mapping (C6) |

**M8 (P1): announcement email inside the request.** `apps/communication/emails.py:send()` with `EMAIL_ASYNC=False` sends one SMTP batch for every recipient before the response returns. For a course of several hundred students this can take long enough to hit the web worker's request timeout. *Correction options:* keep announcement emails optional for large courses, or (paid plan) publish with a schedule time so the `publish_announcements` scheduled task sends them (it already uses `background_email=False`).

---

## 8. PythonAnywhere compatibility assessment

| Topic | Finding | Verified? |
|---|---|---|
| Python 3.14 | Not offered on the newest documented image ("innit": 3.11–3.13). Staff: new image planned, no ETA (Feb 2026) | Documentation and forum ([1][2][3]). **Check your account's System Image tab** |
| Python 3.13 | Pinned requirements resolve to binary wheels for CPython 3.13 / manylinux. Full test suite run on 3.13 locally (§12) | Executed |
| Django 5.2.19 | Requires Python ≥ 3.10, so 3.13 is fine | PyPI metadata, executed |
| Project structure | Suitable. Django serves the HTML through its allowlist (`apps/core/frontend.py`), so the "frontend at repo root, backend in `backend/`" layout works without nginx. Clone the repo into your home directory | Code review |
| Web server | uWSGI managed by PythonAnywhere; gunicorn and `edunova.service.example` / `nginx.conf.example` are **not used** | Docs |
| Threads | Disabled in web apps → `DJANGO_EMAIL_ASYNC=False` (S3) | Forum (staff) [6] |
| Client IP | Use the last `X-Forwarded-For` entry or `X-Real-IP` → `DJANGO_NUM_PROXIES=1` (S2) | Help page [4] |
| HTTPS | Provided on `*.pythonanywhere.com`; "Force HTTPS" toggle in Web tab. `X-Forwarded-Proto` behaviour not confirmed (S4) | Blog [7]; header **unverified** |
| Web workers | Free: 1 per web app; paid: you choose | Pricing [5] |
| Outbound network (free) | HTTP(S) through a proxy to an allowlist only; SMTP to Gmail only | Forum (staff) [5] |
| Scheduled tasks | Free accounts created **after 15 Jan 2026: none**. Older free accounts: 1 daily task. Paid: up to 20 daily/hourly tasks (no 5- or 10-minute schedule) | Help page [8] |
| SQLite | Works; slow/locking risk on network storage; staff recommend MySQL/Postgres for production | Forum (staff) [9] |

**What needs a paid plan** (verify current prices and limits on the pricing page):
- **Scheduled tasks** (backups, deadline reminders, timely announcements) for any account created after 15 Jan 2026.
- **SMTP to anything other than Gmail** (e.g. an SNU mail server or a transactional email service).
- **More than one web worker** (more simultaneous requests).
- **A custom domain** such as `lms.snu.edu.so`. Free plan = `<user>.pythonanywhere.com`; my searches did not confirm this restriction directly, so verify it.
- **More disk space** if many assignment files are expected (quota not verified, §13).

**Recommendation:** for real students, use at least the entry-level paid plan. The free plan can run EduNova for a demonstration, but without scheduled backups, deadline reminders or non-Gmail email.

Sources:
1. [Supported Python versions on PythonAnywhere](https://help.pythonanywhere.com/pages/PythonVersions/) · [pythonanywhere-core Python versions](https://core.pythonanywhere.com/reference/python-versions.html)
2. [innit: a new system image, with Python 3.13 and Ubuntu 22.04](https://blog.pythonanywhere.com/219/)
3. [Forum: Possible ETA on Python 3.14 support?](https://www.pythonanywhere.com/forums/topic/36568/)
4. [How to get the IP addresses of clients for your web app](https://help.pythonanywhere.com/pages/WebAppClientIPAddresses/)
5. [Plans and pricing](https://www.pythonanywhere.com/pricing/) · [Forum: Yahoo mail connection refused (Gmail-only SMTP on free)](https://www.pythonanywhere.com/forums/topic/35452/) · [Forum: blocked requests / allowlist](https://www.pythonanywhere.com/forums/topic/31895/)
6. [Forum: How to enable threads?](https://www.pythonanywhere.com/forums/topic/3627/) · [Forum: uWSGI running without --enable-threads](https://www.pythonanywhere.com/forums/topic/36376/)
7. [Force HTTPS on your website](https://blog.pythonanywhere.com/167)
8. [Scheduled tasks](https://help.pythonanywhere.com/pages/ScheduledTasks/)
9. [Forum: Advising using SQLite](https://www.pythonanywhere.com/forums/topic/1847/) · [Forum: sqlite3 databases locked](https://www.pythonanywhere.com/forums/topic/2746/)

---

## 9. Exact list of files that need changes

**Must create or change on the server (configuration, no application code):**

| File | Change |
|---|---|
| `backend/.env` (server copy, new) | From `backend/deploy/env.production.example`, adapted for PythonAnywhere (§11) |
| `/var/www/<user>_pythonanywhere_com_wsgi.py` (PythonAnywhere) | Point to `backend/`, set `config.settings.prod` (C2) |
| `~/.bashrc` (PythonAnywhere) | `export DJANGO_SETTINGS_MODULE=config.settings.prod` (C3) |
| PythonAnywhere Web tab | Static mappings (C6), Python 3.13 virtualenv path, Force HTTPS decision (S4) |

**Application files (changes recommended, not made):**

| Priority | File | Component | Change |
|---|---|---|---|
| P0 | `backend/config/urls.py` and/or `backend/apps/accounts/admin.py` | Django admin login | Add lockout/throttle to `/django-admin/login/` (S1), or apply the `is_staff` workaround instead. **Done 15 Dec (U130)** |
| P1 | `login.html` | "Log in as (demo)" fieldset, Google/Microsoft buttons, `minlength="6"` | Remove the role fieldset and social buttons; set `minlength="8"` and its message. **Done 15 Dec (U129, U135)** |
| P1 | `register.html` | Social buttons (none found), Terms/Privacy links (`href="#"`) | Link to real SNU terms/privacy text |
| P2 | `README.md` | "Production" section | Add a PythonAnywhere deployment section |
| P2 | `backend/deploy/` | New `pythonanywhere.md` or `wsgi_pythonanywhere.py.example`, scheduled-task commands | Document the PythonAnywhere setup |
| P2 | `backend/requirements.txt` | Header comment | Record that Python 3.13 is also verified |
| P2 | `backend/apps/core/views.py` | `handler500` returns plain text "Internal server error" | Optional friendlier HTML error page |

No changes are needed to requirements pins, settings files or migrations for PythonAnywhere: all required differences are environment variables.

---

## 10. Prioritized action plan

### P0 – Critical, before deployment
1. **Choose the plan.** For real students, a paid plan (scheduled backups and reminders, any SMTP, more workers). Free is acceptable only for a demonstration.
2. **Python 3.13 virtualenv** on PythonAnywhere; `pip install -r backend/requirements.txt` (gunicorn not needed).
3. **Server `.env`** with: prod settings, a new 64-character secret key, `DJANGO_DEBUG=False`, hosts, CSRF origins, `SITE_URL`, `DJANGO_NUM_PROXIES=1` (S2), `DJANGO_EMAIL_ASYNC=False` (S3), cache choice (C5), SMTP settings (C9).
4. **WSGI file and `~/.bashrc`** (C2, C3).
5. **Fresh database:** `migrate`, `createsuperuser` with a strong unique password, `collectstatic`. Do **not** upload the local `db.sqlite3`.
6. ~~**Close the `/django-admin/` brute-force gap** (S1)~~ **Done** (U130). Still give the administrator a strong, unique password.
7. **Static mappings** for `/static/` and `/media/` only (C6).
8. **Run `python manage.py check --deploy`** on the server with prod settings: expect "no issues (1 silenced)".
9. **First backup and restore drill** (§5).

### P1 – Before students use the system
1. Confirm HTTPS detection (S4) and real client IPs in the Audit Log (S2).
2. Confirm email delivery with Admin → Settings → *Send test email*, then a real password reset.
3. ~~Clean up the login page (§6)~~ **Done** (U129, U135).
4. Real Terms of Service / Privacy Policy for SNU.
5. Platform Settings: site name, support email, allowed email domains, email verification once mail works.
6. Scheduled tasks (paid): daily `backup_database`, daily `send_deadline_reminders`, hourly `publish_announcements`. Each command prefixed with `DJANGO_SETTINGS_MODULE=config.settings.prod`.
7. Weekly off-site copy of the backup plus `media/` and `private_media/`.
8. Re-run the browser test suites (at least *progress* after the certificate redesign, and *auth*) against a demo copy.
9. A small concurrency trial on PythonAnywhere: 10–20 people taking a quiz and watching lessons at the same time. Check the error log for `database is locked`.
10. Large-course announcement emails (M8): test with the real class size.

### P2 – Improvements that can wait
1. PythonAnywhere section in `README.md` and `backend/deploy/`.
2. HTML 500 error page.
3. Monitoring: PythonAnywhere error/server logs reviewed weekly; optional uptime check on `/api/v1/health/`.
4. Plan the move off SQLite when concurrency signals appear (§5).
5. Two-factor authentication for staff (the setting exists but is marked "not available yet").

---

## 11. Deployment checklist

```
[ ] Account plan chosen (paid recommended); System Image tab shows Python 3.13 (or 3.14)
[ ] git clone the repository into /home/<user>/
[ ] mkvirtualenv --python=python3.13 edunova ; pip install -r backend/requirements.txt
[ ] backend/.env created (chmod 600):
      DJANGO_SETTINGS_MODULE=config.settings.prod
      DJANGO_DEBUG=False
      DJANGO_SECRET_KEY=<new: python -c "import secrets; print(secrets.token_urlsafe(64))">
      DJANGO_ALLOWED_HOSTS=<user>.pythonanywhere.com
      DJANGO_CSRF_TRUSTED_ORIGINS=https://<user>.pythonanywhere.com
      DJANGO_SITE_URL=https://<user>.pythonanywhere.com
      DJANGO_TIME_ZONE=Africa/Mogadishu
      DJANGO_NUM_PROXIES=1
      DJANGO_EMAIL_ASYNC=False
      DJANGO_SINGLE_PROCESS=True            # free / 1 worker
      # or, several workers:
      # DJANGO_CACHE_BACKEND=django.core.cache.backends.filebased.FileBasedCache
      # DJANGO_CACHE_LOCATION=/home/<user>/edunova-cache
      DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
      DJANGO_EMAIL_HOST=... DJANGO_EMAIL_PORT=587 DJANGO_EMAIL_HOST_USER=...
      DJANGO_EMAIL_HOST_PASSWORD=... DJANGO_EMAIL_USE_TLS=True
      DJANGO_DEFAULT_FROM_EMAIL=EduNova <...>
[ ] ~/.bashrc: export DJANGO_SETTINGS_MODULE=config.settings.prod
[ ] Web tab: new manual-configuration web app, Python 3.13, virtualenv path set
[ ] WSGI file: sys.path += backend dir; DJANGO_SETTINGS_MODULE=config.settings.prod; get_wsgi_application()
[ ] python manage.py migrate
[ ] python manage.py createsuperuser        (strong, unique password)
[ ] Django admin brute-force gap closed (code fix, or is_staff removed)
[ ] python manage.py collectstatic
[ ] Static mappings: /static/ -> backend/staticfiles ; /media/ -> backend/media/public
[ ] python manage.py check --deploy        -> "no issues (1 silenced)"
[ ] Reload web app; open the site over https; no redirect loop (else S4 fallback)
[ ] Sign in as admin; Audit Log shows your real IP
[ ] Admin → Settings: site name, support email, test email received
[ ] Password reset tested end to end
[ ] Instructor registers → admin approves → course created → submitted → approved → student enrolls,
    completes, receives certificate; verification link/QR opens https verify page
[ ] Backup created; downloaded; restore rehearsed
[ ] Scheduled tasks created (paid): backup_database, send_deadline_reminders, publish_announcements
[ ] login.html demo role picker and social buttons removed; terms/privacy pages linked
```

---

## 12. Tests executed and their actual results

**Executed during this audit (13 Dec 2026):**

| # | Check | Result |
|---|---|---|
| 1 | Full backend suite, local Python 3.14.10 (`manage.py test`, throwaway test database) | **Ran 621 tests: OK** (2 min 27 s) |
| 2 | Full backend suite on **Python 3.13** in a separate scratch virtualenv (same pinned requirements) | **Ran 621 tests: OK** on Python 3.13.15 + Django 5.2.19 (2 min 05 s) |
| 3 | `check --deploy` with `config.settings.prod`, temporary in-memory environment (random key, example host, SMTP backend), default LocMem cache | 1 warning: **core.W001** (per-process cache), 1 silenced (W021, HSTS preload, intentional) |
| 4 | Same, with `DJANGO_SINGLE_PROCESS=True` | **No issues** (1 silenced) |
| 5 | Prod settings with the local development `.env` | Refused to start: `DJANGO_DEBUG must be False in production` (safety check works) |
| 6 | Permission probe: GET on all 22 `/api/v1/admin/` routes as visitor, student, instructor (real local DB, rolled-back transaction) | **0** successful responses for every role |
| 7 | Page guard: 7 `/admin/*.html` pages + `/django-admin/` as visitor, student, instructor | Visitor → login; student/instructor → own dashboard; `/django-admin/` → its login |
| 8 | Brute-force comparison, 12 wrong passwords (fake email, rolled back) | API: 400 ×5 then **429** ×7 · `/django-admin/login/`: **200 ×12** (S1) |
| 9 | `showmigrations` / `makemigrations --check --dry-run` | 0 unapplied / no changes |
| 10 | Dependency resolution for CPython 3.13 manylinux (pip `--dry-run`, binary only) | All 21 packages + gunicorn resolve to wheels. `djangorestframework-camel-case` is source-only, pure Python, requires Python ≥ 3.5 |
| 11 | Secret scan of all 324 git-tracked files | No keys/passwords; sensitive paths gitignored |
| 12 | (12 Dec, after the certificate redesign) `test_frontend`, `test_security_headers`, `learning.test_phase12`; `node --check js/pages/student.js` | 58 tests OK; JS syntax OK |

**Existing results found in documentation (`BACKEND_PROGRESS.md`, not re-run by me):**
- 10 Dec 2026, Phase 15 final: **621/621** backend tests, 95% coverage. Your brief mentions 594/594; that was the Phase 14 figure.
- Browser suites (fresh demo copy each): learning 42/42, public 60/60, instructor 24/24, auth 23/23, quiz 41/41, assignment 43/43, communication 48/48, admin 53/53, progress 47/47, dashboards 60/60, profile 87/87.
- Production walkthrough `tools/browser/production_walkthrough_e2e.mjs`: nginx (HTTPS) → gunicorn 3 workers → prod settings → every page of every role, no CSP violations or 5xx. **This was nginx/gunicorn, not PythonAnywhere.**
- `check --deploy --fail-level WARNING` with shared cache: no issues.

**Still to be performed:**
- All browser suites after the 12 Dec certificate change (at least *progress*).
- Everything in §13 on the real PythonAnywhere account.
- A concurrency trial on PythonAnywhere storage.
- A backup-restore rehearsal.

---

## 13. Remaining uncertainties and items requiring manual verification

1. **Python version on your account.** Open Account → *System Image*. If 3.14 is offered by then, you can use it; otherwise use 3.13.
2. **`X-Forwarded-Proto`** set by PythonAnywhere's load balancer (S4): confirm no redirect loop, and that certificate links start with `https://`.
3. **Client IP with `DJANGO_NUM_PROXIES=1`** (S2): confirm in the Audit Log that your own public IP is recorded, not a `10.x` internal address.
4. **Threads:** the evidence is staff forum posts, not a current help page. `DJANGO_EMAIL_ASYNC=False` is safe either way.
5. **Email delivery** from your plan: Gmail-only on free; Gmail's own daily sending limits apply. **Not tested with any real SMTP server yet.** Since 15 Dec, email verification is required, so sign-ins depend on it.
6. **Disk quota** for your plan versus expected uploads (materials and submissions up to 25 MB each). I did not verify the current quota.
7. **Free web-app expiry / renewal rules and custom-domain availability.** My searches did not confirm the current terms. Read the pricing page before choosing the free plan.
8. **SQLite performance on PythonAnywhere storage** under real class sizes: only a live trial can answer this.
9. **Request timeout** of PythonAnywhere workers for long requests such as large announcement emails (M8).
10. Whether all SNU students have an institutional email address (determines `allowed_email_domains`).
11. Whether the GitHub repository `edunova` is public. No secrets are tracked, but the source of a live system is then visible to anyone; this is a policy choice for SNU.

---

## Five most important things to address before publishing EduNova for real students

1. **Run on Python 3.13 with a production `.env` written for PythonAnywhere:** prod settings, new secret key, `DJANGO_NUM_PROXIES=1`, `DJANGO_EMAIL_ASYNC=False`, single-process or file cache, and hosts/CSRF/site URL. Without the IP and email settings, one bad actor can lock the whole university out of login, and password resets may never arrive.
2. **Close the `/django-admin/login/` brute-force gap** (code fix, or remove `is_staff` from all accounts) and give the first administrator a strong, unique password.
3. **Start from a fresh database and protect it:** don't upload the local test database; set up daily backups (scheduled on a paid plan, manual on free), copy them and the media folders off PythonAnywhere weekly, and rehearse a restore once.
4. **Pick the PythonAnywhere plan deliberately.** New free accounts get no scheduled tasks, Gmail-only email and one worker; for real students a paid plan is the realistic minimum.
5. **Verify on the live server before inviting students:** HTTPS without a redirect loop, real IPs in the Audit Log, a received test email and password reset, and the full instructor → admin approval → student → certificate flow. Then remove the demo role picker and placeholder social buttons from the login page.
