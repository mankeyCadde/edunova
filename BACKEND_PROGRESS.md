# EduNova LMS — Backend Progress & Roadmap

> **Read this first when resuming work.** This file is the single source of truth for the Django backend.
> Jump to **[§10 Exact next steps](#10-exact-next-steps)** to continue from where work stopped.
> Update §7–§13 at the end of every work session, and whenever a phase is completed or interrupted.

| | |
|---|---|
| **Last updated** | 2026-12-10 |
| **Current phase** | ✅ **Complete**: all phases 0–15 built, tested and approved (final approval 2026-12-10) |
| **Roadmap status** | ✅ Approved 2026-12-07 (revision 2, with the owner's 10 corrections applied) |
| **Rule** | Only one phase at a time. Stop for owner approval after each phase |

---

## Table of contents
1. [Project overview & technology stack](#1-project-overview--technology-stack)
2. [Backend architecture](#2-backend-architecture)
3. [Frontend analysis](#3-frontend-analysis)
4. [Data model & integrity rules](#4-data-model--integrity-rules)
5. [API catalogue](#5-api-catalogue)
6. [Development roadmap (phases 0–15)](#6-development-roadmap-phases-015)
7. [Phase status tracker](#7-phase-status-tracker)
8. [Files created / modified log](#8-files-created--modified-log)
9. [Database changes & migrations log](#9-database-changes--migrations-log)
10. [Exact next steps](#10-exact-next-steps)
11. [Errors & unresolved issues](#11-errors--unresolved-issues)
12. [Session log](#12-session-log)
13. [Commands executed & test results](#13-commands-executed--test-results)

---

## 1. Project overview & technology stack

**EduNova** is an e-learning management system with three roles: **Student**, **Instructor**, and **Admin**.
It has a finished front-end prototype (HTML5, CSS3, vanilla JS, Bootstrap 5, Bootstrap Icons, English and Somali i18n).
All data is currently fake: it lives in `js/data.js` and in hard-coded arrays inside page scripts.
The goal is a secure, maintainable Django backend that replaces the fake data **without redesigning the UI** (see §2.6).

### Technology stack (versions verified together on Python 3.14.10, 2026-12-07)

| Package | Pinned version | Released | Python 3.14 | Purpose |
|---|---|---|---|---|
| Python | 3.14.10 (system) | — | — | Virtualenv at `backend/.venv` |
| Django | **5.2.19** (LTS series) | 2026-11-03 | ✅ declared | Web framework. 5.2.20 (2026-12-02) is newer than 2 weeks, so upgrade after 2026-12-16 (U4) |
| djangorestframework | 3.18.3 | 2026-10-06 | ✅ declared | JSON API under `/api/v1/` |
| djangorestframework-camel-case | 1.4.2 | 2023-02-13 | ⚠️ not declared; works (pure Python, covered by tests) | `snake_case` in Python ↔ `camelCase` JSON like `data.js` (U5) |
| django-filter | 26.2 | 2026-10-03 | ✅ declared | Catalog and table filters |
| drf-spectacular | 0.30.0 | 2026-07-06 | ✅ declared | OpenAPI schema + Swagger UI (dev only) |
| Pillow | 13.0.0 | 2026-10-16 | ✅ declared | Image validation (avatars, thumbnails, logo) |
| argon2-cffi | 25.1.0 | 2025-06-03 | ✅ declared | Argon2 password hashing |
| python-dotenv | 1.2.4 | 2026-10-01 | ✅ declared | Load `backend/.env` |
| SQLite | bundled with Python | — | — | `backend/db.sqlite3`. No SQLite-only features, so it stays Postgres-ready |

The exact full dependency tree (including transitive packages) is pinned in `backend/requirements.txt`. `pip check` is clean.

---

## 2. Backend architecture

### 2.1 Folder layout

The backend lives **inside the existing git repository**, next to the frontend files (D1):

```
e-learning-lms/                  ← git repo root. The existing frontend stays exactly where it is
├── index.html … student/ instructor/ admin/ css/ js/      (existing frontend)
├── BACKEND_PROGRESS.md · README.md · .gitignore
└── backend/                     ← NEVER publicly served (see §2.5)
    ├── manage.py · requirements.txt · .env.example · .env (git-ignored)
    ├── config/
    │   ├── settings/ base.py · dev.py · prod.py · test.py · demo.py (separate demo database)
    │   ├── urls.py · wsgi.py · asgi.py
    ├── apps/
    │   ├── core/          Phase 0: TimeStampedModel, frontend server, health, exception handler, pagination
    │   │                  Phase 3: PlatformSettings, AuditLog, permissions, maintenance middleware
    │   │                  Phase 4: Testimonial (home page content), seed_demo framework
    │   ├── accounts/      Phase 1: User, InstructorProfile, UserPreferences, PasswordResetCode
    │   ├── courses/       Phase 4: Category, Course, Module, Lesson, LessonResource
    │   │                  Phase 6: CourseReviewDecision · Phase 12: CourseReview
    │   ├── learning/      Phase 7: Enrollment, SimulatedPurchase, LessonProgress, LessonNote, bookmarks, StudyActivity
    │   │                  Phase 12: Certificate, UserAchievement (catalogue in code, U93)
    │   ├── quizzes/       Phase 8: Quiz, Question, Choice, QuizAttempt, AttemptAnswer
    │   ├── assignments/   Phase 9: Assignment, RubricCriterion, Submission, SubmissionFile, RubricScore
    │   ├── communication/ Phase 10: Announcement(+Read), Notification, Discussion*, Message
    │   ├── gradebook/     Phase 13: GradeOverride + gradebook calculation service
    │   └── analytics/     Phase 13: no models. Dashboard, report and CSV endpoints
    ├── media/public/      avatars, course thumbnails, logo (public)
    ├── private_media/     submission files, lesson resources (served ONLY by permission-checked views)
    ├── backups/           SQLite backups (never served)
    ├── db.sqlite3         REAL database (git-ignored, never served). Never receives demo data
    ├── demo_data/         SEPARATE demo database + its files (git-ignored, never served):
    │                      demo.sqlite3 · private_media/ · media/ · demo_credentials.txt (mode 600)
    └── tools/browser/     headless-Chromium test tools (dev only, never served)
```

Each app follows the same file pattern:
`models.py · admin.py · serializers.py · views.py · urls.py · services.py (business rules) · signals.py (if needed) · seed.py (demo data, if needed) · tests/`.
Business rules (scoring, progress, grading, status transitions) live in `services.py`, never in views.

**Cross-app events.** An app never imports a *later-phase* app. Each app sends its own custom signals (`course_submitted`, `course_approved`, `enrollment_created`, `quiz_attempt_submitted`, `submission_graded`, `resubmission_requested`, `certificate_issued`, …). Later apps (communication, achievements) subscribe to them. That keeps every phase runnable and testable on its own.

### 2.2 How the frontend connects

1. **Same origin (D2).** Django serves the existing HTML/CSS/JS and the API from one server (`http://localhost:8000`). The frontend files are served by an **allowlist** view (§2.5). Django admin is at **`/django-admin/`** (D9), because the frontend owns `/admin/…`.
2. **Page guards (Phase 2).** `student/*`, `instructor/*` and `admin/*` pages require a logged-in user with that role. Anonymous users go to `login.html?next=<same-origin path>`; users with the wrong role go to their own dashboard. (Phase 0 serves these pages unguarded, because no auth exists yet.)
3. **Session cookie + CSRF.** No tokens in `localStorage`. JS reads the `csrftoken` cookie **on every unsafe request** (Django rotates it at login) and sends `X-CSRFToken`.
4. **`LMS.api` becomes the only data door.** `main.js` gets an `LMS.http` fetch wrapper (base URL, credentials, CSRF header, JSON errors, 401 → login, 403 → toast). Each `LMS.api.*` function calls one endpoint.
5. **Response shapes mirror `data.js`** (camelCase field names the render code already uses), with related display data embedded. Pages change as little as possible.
6. **Boot step.** `LMS.boot()` loads `/auth/me/` and `/categories/` once per page and fills `LMS.data.currentUser` / `LMS.data.categories`, so existing helpers keep working.

### 2.3 Decisions (approved 2026-12-07)

| # | Decision | Approved outcome |
|---|---|---|
| D1 | Backend location | `e-learning-lms/backend/` in the same git repo |
| D2 | Auth style | Same-origin session cookie + CSRF (no JWT) |
| D3 | Role radio on login | Role comes from the account. The redirect follows the real role. The radio is left in place visually and ignored (no redesign) |
| D4 | Instructor sign-up | Account created with `status=pending`. Login is refused with an "awaiting approval" message until an admin approves |
| D5 | Paid courses | **Simulated purchases only**, stored in a separate `SimulatedPurchase` table. **Never counted as revenue** (see §4.9). Real payments = a future `payments` app. **Superseded 2026-12-15 (U137): every course is free; no price, no `SimulatedPurchase`, no currency.** |
| D6 | Deferred | Social login, real 2FA, gift course, video transcoding. UI keeps its existing "coming soon" toasts |
| D7 | Video lessons | **Owner decision U33 (2026-12-08): no video uploads.** Lessons link to **YouTube or Vimeo over https only** (`courses/video.py`); the server builds the embed URL from the video id and the page plays it inside the existing player box |
| D8 | Small new pages | Notifications list, instructor profile/settings, public certificate verification, student quiz list. Built by **reusing existing page shells and CSS classes only** (§2.6) |
| D9 | Django admin URL | `/django-admin/` |

### 2.4 Security design

**General**
- **Passwords:** Argon2id (PBKDF2 kept as fallback for verification only). Django validators: minimum length (default 8; from PlatformSettings from Phase 3), similarity, common-password and numeric checks.
- **Authorization:** role permission classes (`IsStudent`, `IsInstructor`, `IsPlatformAdmin`) **plus** object-level checks (instructor owns course; student enrolled; preview lessons public). DRF default permission is **`IsAuthenticated`** (secure by default). Public endpoints must opt in to `AllowAny` explicitly.
- **XSS:** the API returns plain text only. The frontend escapes user-supplied text with `LMS.esc()` (F3). Notifications are structured data, not HTML.
- **Headers:** `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, `Cross-Origin-Opener-Policy: same-origin`. In prod also HSTS, secure cookies and an SSL redirect.
- **Secrets:** `SECRET_KEY` and the SMTP password come from `.env` only. `prod.py` refuses to start with a missing or insecure key or `DEBUG=True`.
- **Audit log** (Phase 3+): every admin action and security event (suspend, delete, role change, approve/reject, settings change, password reset completed).
- **401 vs 403:** `SessionAuthentication401` makes "not logged in" a **401** (frontend → login page) and "logged in but not allowed" a **403** (frontend → toast). A failed CSRF check on `/api/` is a JSON 403 (`CSRF_FAILURE_VIEW`).

**Platform settings (Phase 3)**
- One row (`PlatformSettings`, pk = 1, DB-enforced) with **secure defaults**: approvals on, lockout on, 8-character passwords, 2-hour inactivity timeout, maintenance off. Read through `get_platform_settings()` (cached 30 s per process, cleared on save).
- **Validation** at three levels: API serializer (field errors, unknown fields rejected, not silently ignored), model validators (Django admin), and DB check constraints (ranges, choices, singleton).
- **Protections that don't exist yet can't be switched on.** Staff 2FA (D6) defaults to off and is refused by the API, read-only in Django admin, and blocked by a DB constraint, so a setting never claims a protection that isn't enforced. Email verification works since Phase 14 and can be switched on (its constraint was removed in `core.0012`).
- **Never stores secrets:** the SMTP password lives only in `backend/.env`; the API only reports `smtpPasswordConfigured: true/false` and rejects an `smtpPassword` field.
- **Permissions:** `GET/PATCH /api/v1/admin/settings/` for active LMS administrators only (`IsPlatformAdmin`, the LMS role, not Django flags). Students/instructors 403, anonymous 401, PATCH needs CSRF. Django admin: change only, no add/delete. Every change is audited (old → new values).
- **Wired into behaviour:** password minimum length (validator), login lockout on/off, student sign-ups on/off, allowed email domains, instructor approval on/off, inactivity timeout, maintenance mode. Learning/email settings are stored for their phases (8–14).

**Audit log (Phase 3)**
- **Who / what / when / target / where:** actor snapshot (id, email, role; no foreign key, so deleting a user never touches audit rows), action (fixed list), outcome, DB timestamp, target (type, id, label), IP, truncated User-Agent, small JSON metadata.
- **Append-only, 4 layers:** model `save()`/`delete()` and queryset `update()`/`delete()` raise; Django admin read-only for everyone including superusers (no add/change/delete/bulk actions); API read-only and admin-only; **database triggers** reject `UPDATE`/`DELETE` (SQLite) and `UPDATE`/`DELETE`/`TRUNCATE` (PostgreSQL).
- **No secrets:** `audit()` redacts metadata whose key contains a sensitive token (password, code, token, secret, key, hash, cookie, csrf, otp, session id, auth, …) at any depth, caps sizes, and never records request bodies, cookies or headers. Login attempts on unknown accounts do **not** store the typed email (it may be a mistyped password). Tested by running every auth flow and scanning the whole log for each password, reset code, code hash, password hash, session cookie, CSRF token and `SECRET_KEY`.
- **Never breaks requests:** a failed audit write is logged (`apps.core.audit`) and swallowed; each insert runs in its own savepoint.
- **Recorded events:** login succeeded/failed/blocked (locked, pending, suspended, maintenance), account locked, logout, session expired, registered, registration refused, password changed, reset requested/failed/completed, settings updated, maintenance on/off, and Django-admin user created/updated/deleted, privileges changed, password set by an admin.

**Maintenance mode (Phase 3):** only active LMS admins can use the platform. Others get a JSON 503 (API) or the maintenance page (the existing `404.html` design with maintenance texts, served with status 503), and signed-in non-admins are logged out. `login.html`, assets, auth session/csrf/login/logout, health and Django admin stay reachable so an admin can sign in and switch it off; non-admin logins are refused with the maintenance message.

**Privilege model (U12, decided in Phase 2)**

| Level | Field | Grants | How it is granted |
|---|---|---|---|
| LMS administrator | `role="admin"` (+ `status="active"`) | LMS admin pages (`/admin/*.html`) and admin API (`IsPlatformAdmin`) | Admin user management (Phase 11), Django admin, `createsuperuser` |
| Django staff | `is_staff` | Login to `/django-admin/` (back office) | **Never automatic.** `createsuperuser`, or a **superuser** in Django admin |
| Django superuser | `is_superuser` | Every Django model permission | **Never automatic.** `createsuperuser`, or another **superuser** in Django admin |

DB constraints: `is_superuser ⇒ is_staff ⇒ role="admin"`, so a student or instructor can never hold Django privileges. Saving a user may only **remove** privileges automatically (leaving the admin role drops staff + superuser; removing staff drops superuser), never add them. `create_user()` refuses `is_staff`/`is_superuser`. In Django admin only superusers can edit `is_staff`, `is_superuser`, `groups`, `user_permissions` (read-only for other staff, crafted POSTs ignored). LMS permission classes read the LMS role only, never the Django flags.

**Authentication hardening (Phase 2)**

| Threat | Control |
|---|---|
| **Login CSRF** | DRF `APIView`s are CSRF-exempt by default, and `SessionAuthentication` only enforces CSRF for *already authenticated* users. So **login, register, forgot, reset and logout are wrapped with `csrf_protect`** explicitly. `GET /auth/csrf/` (`ensure_csrf_cookie`) issues the token first. Test: a login POST without a token → 403. |
| **Session fixation** | `django.contrib.auth.login()` rotates the session key and the CSRF token. The frontend re-reads the cookie on each request. |
| **Session invalidation** | `User.session_version` (integer) is mixed into the session hash. `User` overrides the two **public** methods Django's auth framework calls by name, `get_session_auth_hash()` and `get_session_auth_fallback_hash()` (U11: not Django's private `_get_session_auth_hash()`). Django re-checks this hash on **every** request, so bumping the version instantly kills **all** of that user's sessions. It is bumped on **suspension**, **password reset**, **admin role change**, **account deletion** and "log out everywhere". **Password change** also invalidates other sessions (hash changes) but keeps the current one via `update_session_auth_hash()`. Belt and braces: `ActiveAccountMiddleware` logs out any session whose user is no longer `active`. |
| **Open redirect** | The login API accepts an optional `next`. The server validates it with `url_has_allowed_host_and_scheme()` (same host, HTTPS when secure) **and** requires a relative path to a frontend page the user's role may open. Otherwise it falls back to the role dashboard. The API returns the validated `redirectTo`, and the JS only ever navigates to that value. Page guards build `next` from `request.get_full_path()` only. |
| **Brute force** | DRF throttles: login 10/min per IP + 20/hour per email; register 5/hour per IP; forgot+reset 20/hour per IP; forgot 1/min and 5/hour per email. Account lockout after **5** failed logins for **15** minutes (`AUTH_LOCKOUT_THRESHOLD`/`AUTH_LOCKOUT_MINUTES` in settings; configurable in PlatformSettings from Phase 3). Unknown emails are locked identically (cache counters) so the lockout never reveals that an account exists. Generic "Invalid email or password" message. Account state (suspended or pending) is revealed only **after** a correct password. |
| **Reset codes** | 6 digits from `secrets`. Stored as **HMAC-SHA256(SECRET_KEY, user_id:code)**, never in plain text. Expire after **15 min**. **Single-use** (`used_at`). Issuing a new code **invalidates all older unused codes**. **5 wrong attempts** kill the code. Constant-time comparison. A successful reset marks the code used, invalidates the others, sets the password, bumps `session_version` and clears the lockout (an audit entry is added in Phase 3). No auto-login (the UI redirects to login). A weak new password is reported **without** using up the code. |
| **Enumeration** | Forgot-password **always** returns the same 200 body, whether or not the email exists, with roughly equal work done (the code hash is computed either way, and the email is sent on a background thread, `EMAIL_ASYNC`). Throttled per IP and per email (1/min, 5/hour). Reset with an unknown email returns the same "invalid or expired code" error as a wrong code. Accepted residual risk: **register** must say "email already in use" for usability. It is throttled (5/hour per IP) instead. |

### 2.5 File exposure policy (what can never be public)

| Content | Where it lives | How it is served |
|---|---|---|
| Frontend pages & assets | repo root | **Allowlist view only.** The path must match one of: `<page>.html` at the root, `student|instructor|admin/<page>.html`, `css/<file>.css`, `js/<file>.js`, `js/pages/<file>.js`. Plus: no `..`, no hidden (dot) segments, no backslashes or NUL bytes; the resolved real path must stay inside the frontend root (symlinks can't escape); the path must not be inside `backend/`; GET/HEAD only; explicit content-type map. Anything else gets the frontend `404.html` with status 404. |
| Backend source, `manage.py`, `.env`, `.venv`, `db.sqlite3`, `backups/`, `.git/`, `.gitignore`, `README.md`, `BACKEND_PROGRESS.md` | repo | **Never** (not on the allowlist). Phase 0 tests request each of these and expect a 404, including traversal (`/js/../backend/.env`, `%2e%2e`, encoded slashes). |
| Public media (avatars, thumbnails, logo) | `backend/media/public/` | `/media/…` served from that folder only (dev: Django view; prod: web server alias). Images are re-validated with Pillow; random file names. |
| Private files (assignment submissions, paid lesson resources) | `backend/private_media/` | **No URL mapping at all.** Download only through permission-checked views (`FileResponse`, `Content-Disposition: attachment`, `nosniff`). |
| Static files for Django admin / Swagger | `STATIC_ROOT` (`backend/staticfiles/`) | `/static/` |
| **Production** | — | Phase 15 adds a `collect_frontend` command that copies **only allowlisted files** into `backend/frontend_build/`. The web server's document root points there, so a web-server misconfiguration still can't reach backend files. |
| **Production as built (Phase 15)** | `backend/deploy/` | `nginx.conf.example`: HTTP → HTTPS; `/css/` and `/js/` from `frontend_build/` (nosniff); `/media/` aliased to `media/public/` with `nosniff` and a sandbox CSP; `/static/` from `STATIC_ROOT`; **everything else** (pages, API, admin, private downloads) proxied to gunicorn, so page guards, maintenance mode and the CSP still apply. `private_media/`, `backups/`, the database and the source are never mapped (probed: 404). `edunova.service.example` (systemd, gunicorn 3 workers), `env.production.example`, `crontab.example`. Every data path can be moved with an environment variable (`DJANGO_MEDIA_ROOT`, `DJANGO_PRIVATE_MEDIA_ROOT`, `DJANGO_BACKUP_DIR`, `DJANGO_STATIC_ROOT`, `DJANGO_FRONTEND_BUILD_DIR`, `DJANGO_DB_PATH`). Verified end to end with nginx 1.30.4 + gunicorn 27.0.1 (U126) |

### 2.6 Frontend change policy (design preservation)

**Allowed (minimum needed to connect and secure):**
- Replacing fake-data reads in JS with `LMS.api` calls; adding `LMS.http`, `LMS.boot`.
- Escaping user-supplied text with `LMS.esc()`.
- Adding `id` / `data-*` attributes to **existing** elements so hard-coded numbers and text can be filled from the API.
- Adding query parameters to existing links (`?course=`, `?lesson=`, `?quiz=`, `?edit=`).
- Swapping the simulated video inside the existing player box for a real `<video>`/embed (D7).
- Hiding demo-only items ("Switch demo role") outside DEBUG.

**Not allowed:** changes to CSS files, colours, typography, layout, component markup structure, breakpoints/responsiveness, or redesigning any page. New pages (D8) **copy an existing page's shell and reuse existing classes**, with no new CSS.
Every frontend file touched is logged in §8 with the reason.

---

### 2.7 Real database vs demo database (owner decision, Phase 4)

| | Real database | Demo database |
|---|---|---|
| File | `backend/db.sqlite3` | `backend/demo_data/demo.sqlite3` |
| Settings | `config.settings.dev` (default) / `prod` | `config.settings.demo` |
| Files | `backend/media/`, `backend/private_media/` | `backend/demo_data/media/`, `backend/demo_data/private_media/` |
| Contents | Schema + platform settings row + the owner's own accounts | Prototype sample data from `js/data.js` (users, catalog, …) |
| `seed_demo` | **Refuses** | Allowed |

`seed_demo` runs only when **both** checks pass against the open connection: `IS_DEMO_DATABASE` is true (only `demo.py` and the throwaway test DB) **and** the database file is not `REAL_DATABASE_PATH`. Browser/manual tests that create records use the demo DB or a throwaway copy (U23). The real DB receives **schema migrations only**.

```bash
cd backend && source .venv/bin/activate
export DJANGO_SETTINGS_MODULE=config.settings.demo
python manage.py migrate && python manage.py seed_demo   # demo password -> demo_data/demo_credentials.txt
python manage.py runserver                               # browse the demo data
```

---

## 3. Frontend analysis

### 3.1 Overview
- **Brand:** EduNova. **Design system:** CSS variables in `css/style.css`, dashboard shell in `css/dashboard.css`, responsive rules in `css/responsive.css`, dark mode via `[data-bs-theme="dark"]`.
- **Inventory:** **28 HTML pages** (8 public, 8 student, 7 instructor, 5 admin), 14 JS files, 3 CSS files.
- **Rendering:** pages are mostly empty containers filled by JS. Navbar and footer come from `LMS.components` (`main.js`); the dashboard sidebar and topbar from `LMS.shell` (`dashboard.js`). `<body data-role data-page data-root>`.
- **Shared JS:** `data.js` (fake data + `LMS.config.apiBase = '/api/v1'`), `main.js` (helpers, `LMS.api` stub, UI components, toasts, confirm, theme, validation, bookmarks), `dashboard.js` (role nav, shell, SVG charts, table helper), `quiz.js`, `i18n.js`, plus `js/pages/*.js`.
- **localStorage today:** `el-theme`, `el-lang`, `el-bookmarks`, `el-lesson-bookmarks`, `el-notes`, `el-done`, `el-course-draft`.
- **Forms:** `<form data-validate>` + `form.onValid = async (form) => {…}`. **This is where the API calls go.**

### 3.2 Page inventory: features and backend needs

#### Public pages
| Page | Features / interactions | Backend data needed |
|---|---|---|
| `index.html` | Categories grid; featured courses with category tabs; top 4 instructors; testimonials; animated counters | `categories` (with counts), `courses?featured=1`, `instructors?top=4`, `testimonials`, `stats/public` |
| `courses.html` | Search, filters (category, level, price, rating), sort, pagination (6/page), chips, URL prefill, skeleton/error/empty states | `courses` with server-side search/filter/sort/pagination |
| `course-details.html?id=` | Hero; objectives; curriculum accordion with preview lessons; requirements; description; instructor; rating breakdown + reviews; enroll / continue, bookmark, share, gift; related | `courses/{id}` (outline only, no locked content), `courses/{id}/reviews`, `courses/{id}/related`, `courses/{id}/enroll` |
| `login.html` | Role radio, email, password, remember me, social (placeholder) | `auth/login` → `redirectTo` |
| `register.html` | Role, names, email, phone, password + strength + confirm, terms | `auth/register` |
| `forgot-password.html` / `reset-password.html` | Email → code sent; 6-digit OTP + new password | `auth/password/forgot`, `auth/password/reset` |
| `404.html` | Static | Served for unknown frontend paths |

#### Student area
| Page | Features / interactions | Backend data needed |
|---|---|---|
| `dashboard.html` | KPIs (streak, certificates, XP, enrolled, completed, hours, avg quiz); continue learning; deadlines; weekly activity; progress by course; recently accessed lessons; notifications; recommendations | `me/dashboard`, `me/enrollments`, `me/deadlines`, `me/activity`, `me/recent-lessons`, `notifications`, `courses/recommended` |
| `my-courses.html` | Status tabs with counts, search, progress cards | `me/enrollments` |
| `learning.html` | Curriculum nav, player, prev/next, mark complete, lesson bookmark, overview, takeaways, materials, timed notes, Q&A | `courses/{id}/learn`, `lessons/{id}`, progress/complete, notes, bookmarks, threads, resource download |
| `quiz.html` | Intro (attempts left), timer + auto-submit, navigator, flags, results, review, retake | `quizzes/{id}`, attempts start/save/submit |
| `assignments.html` | Status filter; detail (deadline, points, attempts); multi-file drag-drop upload; draft; submit; withdraw; graded view with rubric and feedback | `me/assignments`, `assignments/{id}`, submissions, withdraw, file download |
| `progress.html` | Stats, weekly hours, achievements, course table, certificates (preview, verify link, print) | `me/progress`, `me/activity`, `me/achievements`, `me/certificates` |
| `bookmarks.html` | Saved courses and lessons | bookmarks endpoints |
| `profile.html` | Avatar; profile form; password change; 2FA toggle (deferred); delete account; preferences; notification toggles | `auth/me`, avatar, password change, `me/preferences` |

#### Instructor area
| Page | Features / interactions | Backend data needed |
|---|---|---|
| `dashboard.html` | KPIs, enrollments chart, needs-attention counts, performance table, activity feed, progress distribution | `instructor/dashboard`, `instructor/activity` |
| `courses.html` | Table + filters; edit modal; builder link; preview; duplicate; unpublish; delete | instructor course endpoints |
| `create-course.html?edit=` | 5-step wizard: basics, curriculum, quiz builder, assignment + rubric, review → submit; autosave | course create/patch, curriculum PUT, quiz/assignment authoring, submit |
| `students.html` | Table, filters, detail modal, message modal, CSV export | `instructor/students`, messages, CSV |
| `assignments.html` | Submissions table; review modal (score, letter, late penalty, feedback, notify); resubmission; editable gradebook | instructor submissions, grade, resubmission, gradebook |
| `announcements.html` | List with reads; create (course or all, priority, schedule, email); delete | announcements |
| `analytics.html` | Course/range filters, KPIs, charts, most-watched lessons | `instructor/analytics` |

#### Admin area
| Page | Features / interactions | Backend data needed |
|---|---|---|
| `dashboard.html` | KPIs, DAU 30 days, system health, recent registrations, approval list | `admin/dashboard`, `admin/health`, approve |
| `users.html` | Role tabs, search, status filter; instructor applications; add/edit; reset; suspend/reactivate; delete | `admin/users*`, `admin/instructor-applications*` |
| `courses.html` | Approval queue (preview, approve, reject + reason); all courses (featured toggle, remove); categories CRUD | `admin/courses`, approve/reject/archive, categories |
| `reports.html` | Range, KPIs, user and revenue charts, by category, top courses, CSV, print | `admin/reports`, CSV |
| `settings.html` | General, registration, courses, email/SMTP, security, maintenance, cache, backup | `admin/settings`, test email, clear cache, backup |

#### Shared dashboard shell
Sidebar user block and logout (`auth/me`, `auth/logout`); sidebar badges (hard-coded 2/3/3 → counts, wired in Phases 9–11/13); notifications dropdown and mark-all-read (Phase 10); global search (`search?q=`, Phase 5); language/theme saved to preferences (Phase 14); "Switch demo role" hidden outside DEBUG (Phase 2).

### 3.3 Problems in the frontend that the integration must fix
| # | Problem | Fix (minimal) | Phase |
|---|---|---|---|
| F1 | Most pages read `LMS.data.*` directly | Route through `LMS.api` + `LMS.boot()` | 2, 5–14 |
| F2 | `learning.html` / `quiz.html` have no course/quiz id; one shared curriculum | Add `?course=&lesson=` / `?quiz=` to links; render from the API | 7, 8 |
| F3 | Stored-XSS risk: unescaped `innerHTML` with user-supplied text | `LMS.esc()` on user-supplied fields; structured notifications | 5 (+ each later wiring) — ✅ done for home, catalog, course details, global search and the shared card helpers |
| F4 | Login lets the user choose a role | Server role + `redirectTo` | 2 |
| F5 | Logout only redirects | `POST auth/logout` first | 2 |
| F6 | Dashboards reachable without login | Server page guard + 401 handling | 2 |
| F7 | Reset page doesn't know the email | `sessionStorage` hand-off from the forgot page (fallback `?email=`) | 2 |
| F8 | Hard-coded numbers/text in HTML (KPIs, needs-attention, health, achievements, recent lessons, requirements, materials, Q&A, gradebook, analytics) | Add `id`s to existing elements, fill from the API | 5, 7, 12, 13 |
| F9 | Builder always `?edit=1`; draft previews point at course 1 | Real ids | 6 |
| F10 | Course details objectives/bio/reviews are generated | From the API | 5, 12 — ✅ objectives, requirements, instructor bio done (Phase 5); ✅ reviews from the API (Phase 12) |
| F11 | Bookmarks/notes/progress/drafts live in `localStorage` | API (theme/language stay as a local cache) | 6, 7 |
| F12 | Student assignment detail hard-codes file/grader/feedback/rubric | From the submission API | 9 |
| F13 | Public navbar ignores login state; "Dashboards" menu lists every role | Show the own dashboard + logout when logged in | 2 |

### 3.4 Missing functionality
Notifications "View all" page (D8, Phase 10) · instructor profile/settings (D8, Phase 14) · certificate verification page (D8, Phase 12) · quiz list (D8, Phase 8) · student review form (Phase 12) · instructor Q&A replies (Phase 10) · email verification (Phase 14) · maintenance page (Phase 3) · payments/gift/social login/2FA (deferred, D5/D6) · footer Help/Contact/Privacy/Terms (static, optional).

---

## 4. Data model & integrity rules

Conventions: models extend `core.TimeStampedModel` (`created_at`, `updated_at`). Constraints are declared with Django `UniqueConstraint` / `CheckConstraint` so the **database** enforces them, not just Python. Rules that span tables (which SQLite can't enforce) are enforced in `services.py` + `model.clean()` and covered by tests.

### 4.1 Model → phase map (each model is created in exactly one phase)

| Phase | App | Models |
|---|---|---|
| 0 | core | `TimeStampedModel` (abstract, no table) |
| 1 | accounts | `User`, `InstructorProfile`, `UserPreferences`, `PasswordResetCode` |
| 3 | core | `PlatformSettings`, `AuditLog` |
| 4 | core | `Testimonial` |
| 4 | courses | `Category`, `Course`, `Module`, `Lesson`, `LessonResource` |
| 6 | courses | `CourseReviewDecision` |
| 7 | learning | `Enrollment`, `SimulatedPurchase`, `LessonProgress`, `LessonNote`, `CourseBookmark`, `LessonBookmark`, `StudyActivity` |
| 8 | quizzes | `Quiz`, `Question`, `Choice`, `QuizAttempt`, `AttemptAnswer` |
| 9 | assignments | `Assignment`, `RubricCriterion`, `AssignmentAttachment`, `Submission`, `SubmissionFile`, `GradeRecord` (rubric scores kept as JSON on the submission instead of a `RubricScore` table, see §4.7 "As built") |
| 10 | communication | `Announcement` (+ M2M `target_courses`), `AnnouncementRead`, `Notification`, `DiscussionThread`, `DiscussionReply`, `ThreadLike`, `Message` |
| 12 | courses / learning | `CourseReview` / `Certificate`, `Achievement`, `UserAchievement` |
| 13 | gradebook | `GradeOverride` |

### 4.2 accounts (Phase 1)
- **User** (`AbstractUser`, login by **email**, no `username`): `email` (unique, stored lower-case), `first_name`, `last_name`, `phone`, `role` (`student`/`instructor`/`admin`), `status` (`active`/`pending`/`suspended`), `avatar`, `avatar_color`, `bio` (≤300), `university`, `program`, `email_verified`, `last_seen_at`, `failed_login_count`, `locked_until`, **`session_version`** (§2.4), `deleted_at` (anonymised accounts).
  Constraints (since migration `0002`): `is_staff ⇒ role='admin'`, `is_superuser ⇒ is_staff` (Django privileges are never implied by the role; see "Privilege model" in §2.4). Django's `is_active` is kept in sync: `False` unless `status='active'`.
- **InstructorProfile** (1-1 User): `headline`, `expertise`, `years_experience`, `application_note`, `approved_at`, `approved_by`.
- **UserPreferences** (1-1 User, auto-created): `language`, `theme`, `autoplay`, `video_quality`, `weekly_goal_hours`, notification toggles.
- **PasswordResetCode**: FK User, `code_hash`, `expires_at`, `attempts`, `used_at`, `invalidated_at`. Index on (user, used_at, invalidated_at).
- **As built (Phase 14, `accounts/services_profile.py`, no new table):** profile edit (`update_profile`, strict input: unknown or identity fields → 400; instructor fields only for instructors; audit records field **names**, never values); photo (`set_avatar`: Pillow-validated JPEG/PNG/WebP ≤ 5 MB, ≥ 64 px, centre-cropped square, re-encoded to ≤ 256 px, random file name, old file deleted after commit; SVG never accepted); **email confirmation and email change with stateless signed links** (`django.core.signing`, salt `accounts.email-confirm.v1`, payload user id + address + old address, valid `EMAIL_CONFIRM_HOURS` = 48 h; a link stops working once the address changed; the new address must be confirmed before it is used, the old address gets a notice when the change is requested and when it is done; password required); `require_email_verification` blocks unconfirmed students/instructors at login (403, a fresh link at most every 2 minutes), never admins; a password-reset code also confirms the address; preferences (`language`, `theme`, notification switches, weekly goal) are saved from the profile page and the shell (language select, dark-mode toggle) and applied on every device at sign-in.

### 4.3 core (Phases 3–4)
- **PlatformSettings** (Phase 3; singleton, `pk=1` enforced by a CheckConstraint). Fields = every control on `admin/settings.html`: general (`site_name`, `support_email`, `default_language`, `timezone`, `currency`, `logo`, `seo_description`), registration (`allow_student_signups`, `require_email_verification` (works since Phase 14: unconfirmed students/instructors can't sign in; admins are never blocked), `instructor_approval_required`, `allowed_email_domains`), learning (`course_approval_required`, `auto_issue_certificates`, `default_pass_mark`, `late_penalty_percent`, `qa_enabled`), email (`smtp_host`, `smtp_port`, `smtp_username`, `smtp_from_name`; **no password field**), security (`require_two_factor_for_staff` (locked off, D6), `min_password_length` 8–32, `session_timeout_minutes` ∈ {30, 120, 480, 43200}, `login_lockout_enabled`), `maintenance_mode`. 8 check constraints. The row is created by migration `core.0002`.
- **AuditLog** (Phase 3): `created_at`, `action` (choices), `outcome`, actor snapshot `actor_id`/`actor_email`/`actor_role` (**no FK**), `target_type`/`target_id`/`target_repr`, `ip_address`, `user_agent`, `metadata` (JSON, sanitised). Indexes on `created_at`, `action`, `actor_id`, `target_id`, (`target_type`, `target_id`). Append-only (see §2.4, DB triggers in `core.0002`).
- **Testimonial** (Phase 4, home page content, managed in Django admin): `name`, `role_text`, `text`, `rating` (1–5 check), `is_published`, `order`; unique (`name`, `role_text`). *(Moved here from communication, so the communication app is created in Phase 10 only.)*

### 4.4 courses (Phases 4, 6, 12)
- **Category**: `slug` (unique, e.g. `web`), `name`, `name_so`, `icon`, `color`, `order`. Deletion is `PROTECT`ed while courses reference it.
- **Course**: FK `instructor` (PROTECT), FK `category` (PROTECT), `title`, `slug` (unique), `subtitle`, `description`, `level`, `language`, ~~`price`~~ (removed, U137), `color`, `icon`, `thumbnail`, `objectives` (JSON list), `requirements` (JSON list), `status` (`draft`/`pending`/`published`/`rejected`/`archived`), `is_featured`, `submitted_at`, `published_at`. Cached counters (`students_count`, `rating_avg`, `rating_count`, `lessons_count`, `total_duration_seconds`) are recomputed by services from source rows, never hand-edited. They are **0 / null until the source data exists** (enrollments in Phase 7, reviews in Phase 12); the UI shows "—" for a null rating.
- **Module**: FK Course (CASCADE), `title`, `order`; unique (course, order).
- **Lesson**: FK Module (CASCADE), `title`, `type` (check), `duration_label`, `duration_seconds` (≥0; derived from the label: "12:30", "8 min", "10 Qs" ≈ 1 min/question, "Project" = 0), `video_url`, `body`, `key_takeaways`, `is_preview`, `order`; unique (module, order). Lessons can't move to another course. *(Built in Phase 4. `video_file` is deferred to Phase 6/7, with the upload and streaming decision D7, U33.)*
- **Built in Phase 4 also:** Course `content_updated_on` (the "Updated <month year>" date), course/category colour + Bootstrap-icon validators, `CourseQuerySet.published()` / `.visible_to(user)`, counters recomputed by signals on lesson/module save/delete, unique slugs generated from the title. `LessonResource.file` uses **private storage**: `url()` always raises, the folder is never URL-mapped (U32).
- **LessonResource**: FK Lesson, `title`, `file` (private storage) or `url`, `kind`, `size_bytes`. Check: exactly one of file/url.
- **CourseReviewDecision** (Phase 6, built): FK Course (CASCADE), FK `reviewer` (SET_NULL), `decision` (approved/rejected), `reason` (the 5 options of the admin reject modal), `message`, `created_at`. DB check: a rejection always has a reason **and** a message.
- **Course management rules (Phase 6, `courses/workflow.py`):** `draft → (submit) → pending → (approve, admin) → published`; `pending → (reject, admin) → rejected → (submit) → pending`; `pending → (withdraw) → draft`; `published → (unpublish) → draft` (clears featured); any non-archived → `archived` → (restore) → `draft`. `submit` runs the builder's checklist (info, ≥1 objective, ≥1 module, each module titled with ≥1 lesson) and **publishes directly when the "Courses need admin approval" setting is off**. Instructors can't edit a pending course (withdraw first); admins can. Archived courses are read-only. Only draft/rejected courses can be deleted. Every transition is audited and sends a signal for Phase 10. `LessonResource.original_name` added (display only).
- **CourseRevision** (Phase 11, built, U43): FK course (CASCADE, `revisions`), `status` draft/pending/rejected/approved/discarded, `created_by`, `base_version`, `changes` (JSON: changed course fields, proposed curriculum keyed by existing module/lesson ids, `thumbnail`), `base` (live values/hash when proposed, for conflict detection), `reviewer`, `reason`, `message`, `submitted_at`, `decided_at`. Constraints: valid status; **partial unique: one open (draft/pending/rejected) revision per course**; pending ⇒ submitted; decided ⇒ date; rejected ⇒ reason + message. `Course.content_version` (+1 per applied change). `CourseReviewDecision.revision` (SET_NULL) links decisions about changes.
- **Revision rules as built (`courses/revisions.py`):** only for instructors on **published** courses while "Courses need admin approval" is on (admins and approval-off edit live). Always significant: title, subtitle, category, level, language, price, thumbnail, any structural curriculum change (add/remove/reorder/move), lesson type / video link / preview flag. Text (description, objectives, requirements, module/lesson titles, lesson body/takeaways): minor when `difflib` similarity ≥ 0.8, else significant. Always minor: colour, icon, duration labels. Minor edits go live with an audit row `course.minor_edit` (before/after). The builder reads a **working copy** (proposal over live) plus a `revision` summary. Approve applies everything in one transaction through `workflow.replace_curriculum` (ids kept → progress, notes, bookmarks survive); conflicts (live changed after the proposal) → 409 with the list, `force` to override. Reject needs reason + message. Unpublish applies the open changes to the draft; archive discards them. Single-item structural endpoints (create/delete/reorder modules and lessons) answer **409** for instructors on published courses (use the builder); since Phase 14 (U44) adding/removing materials goes into the open revision (staged files stay private until approval); changing a link's address still answers 409. Proposed thumbnails stay in private storage (served to owner/admin only, no-store, sandbox CSP) until approved.
- **CourseReview** (Phase 12, built): FK Course (CASCADE, `reviews`), FK student (PROTECT, `course_reviews`), `rating` (DB check 1–5), `comment` (≤ 2000, optional), `created_at`, `updated_at`; **unique (course, student)**. The service (`learning/services_reviews.py`, because it needs enrollments) requires an active student with an enrollment in a published/archived course; one review per student (409 otherwise); create/update/delete audited. `Course.rating_avg` (2 decimals, half-up) / `rating_count` are recomputed from the rows by a `post_save`/`post_delete` signal (so Django-admin moderation deletes keep the cache right); `null` with no reviews. Instructor rating = weighted average of their published courses (Σ avg×count / Σ count, 1 decimal). Public names are "First L." (never the email); anonymised accounts show "Deleted user". Django admin: moderation (list, search, delete) only.

### 4.5 learning (Phases 7, 12)
- **Enrollment**: FK student (PROTECT), FK Course (PROTECT), `status` (`not-started`/`in-progress`/`completed`), `progress` (0–100), `access_type` (`free`/`simulated`/`admin_grant`; `paid` reserved for the future payments app), `enrolled_at`, `completed_at`, `last_accessed_at`, FK `last_lesson` (SET_NULL).
  **DB constraints:** `UniqueConstraint(student, course)`; `CheckConstraint(0 ≤ progress ≤ 100)`; `CheckConstraint((status='completed') = (completed_at IS NOT NULL))`.
  **Service rules:** only users with `role=student` and `status=active` can enrol; only `published` courses; `access_type` is always `free` (U137; `admin_grant` reserved). Once `completed`, an enrollment **stays completed** (the certificate stays valid) even if lessons are added later. `progress` is recalculated and may drop below 100.
- ~~**SimulatedPurchase**~~ (D5): removed by learning 0003 (U137).
- **LessonProgress**: FK Enrollment (CASCADE), FK Lesson (CASCADE), `completed`, `completed_at`, `position_seconds`, `last_viewed_at`.
  **DB constraints:** `UniqueConstraint(enrollment, lesson)`; `CheckConstraint(position_seconds ≥ 0)`; `CheckConstraint(completed = (completed_at IS NOT NULL))`.
  **Service rules:** `lesson.module.course_id == enrollment.course_id` (also in `clean()`); `position_seconds` clamped to the lesson duration; deleting a lesson cascades its progress rows and triggers a recalculation.
- **LessonNote**: FK student, FK Lesson, `timestamp_seconds` (≥0), `text` (≤1000). Owner-only access.
- **CourseBookmark** / **LessonBookmark**: unique (student, course/lesson).
- **StudyActivity**: FK student, `date`, `seconds` (≥0); unique (student, date). Streaks use the platform timezone.
- **Certificate** (Phase 12): see §4.8.
- **UserAchievement** (Phase 12, built): FK user (CASCADE, `achievements`), `code` (DB check: one of the catalogue codes), `earned_at`, `detail`; **unique (user, code)**. **The catalogue lives in code** (`services_achievements.ACHIEVEMENTS`: title, description, icon, tone, XP), not in an `Achievement` table, so the real database needs no reference rows (U93). Rules (receivers on the Phase 7–8 signals, idempotent, students only): *First steps* (first lesson completed, 20 XP) · *7-day streak* (100) · *Perfect score* (a 100 % quiz attempt; registered by the quizzes app, 100) · *Fast learner* (course completed < 21 days after enrolling, 150) · *Night owl* (10 lessons completed 22:00–04:59 platform time, 50) · *Certified* (first certificate, 100).
- **Streak & XP (Phase 12, derived, no stored counters):** a study day = a `StudyActivity` date with seconds > 0 or a lesson completed that day, **in the platform time zone**; the streak counts back from today, or from yesterday while today has no study yet (so it does not reset at midnight before the student studies). XP = 10 per completed lesson + 100 per completed course + achievement XP + 25 per quiz passed (quizzes app, via `stat_providers`).
- **Built in Phase 7 (`apps/learning`)**, all constraints above plus: Enrollment `access_type` and `status` checks, `completed ⇔ completed_at` both ways; `SimulatedPurchase.list_price > 0`; `LessonNote.text` not empty; `StudyActivity.seconds` 0–86 400. Read-only Django admin for enrollments and simulated purchases; notes and bookmarks are private and not in Django admin.
- **Access rules (`learning/services.py`):** enrolled active student + course **published or archived** → all lessons; anyone (also anonymous) → only lessons explicitly marked *free preview* in **published** courses, **without materials** and without recording progress; course owner / LMS admin → read-only ("manager"); others → 404 if the course isn't public, else 403 (401 when anonymous). Writes (progress, notes, lesson bookmarks, downloads) need an enrollment. Every query is scoped to `request.user`; no endpoint takes a student id.
- **Progress:** `progress = completed lessons × 100 // lessons` (100 only when all are done); adding/removing lessons recalculates every enrollment of the course (signals); completed stays completed. Resume = last opened lesson, else first unfinished. Heartbeat: position clamped to the lesson duration; study time ≤ 120 s per ping and never more than the real time since the student's previous ping (crafted requests can't inflate it).
- **Enrollment:** active students, published courses only; free and immediate, no body needed (U137; the former `expectedPrice` check and `SimulatedPurchase` are gone); duplicate → 409 (+ DB unique); `students_count` recounted from rows; audit `learning.enrolled` / `learning.course_completed`; signals `student_enrolled`, `lesson_completed`, `course_completed` for Phase 10. A course with enrollments can't be deleted (archive it).
- **Materials download:** `GET learn/resources/{id}/download/` → enrolled students only; `Content-Disposition: attachment`, `application/octet-stream`, `nosniff`, `Cache-Control: private, no-store`, `CSP: sandbox`. Links are returned only to enrolled students.

### 4.6 quizzes (Phase 8): history-preserving attempts
- **Quiz**: FK Course, FK Module, 1-1 Lesson (nullable), `title`, `time_limit_minutes`, `pass_mark`, `shuffle_questions`, `show_answers`, `max_attempts`, `is_active`.
- **Question**: FK Quiz, `text`, `explanation`, `order`. **Choice**: FK Question, `text`, `is_correct`, `order`. Exactly one correct choice per question (service validation + test).
- **QuizAttempt**: FK Quiz (**PROTECT**), FK student, `attempt_number`, `status` (`in_progress`/`submitted`/`expired`), `started_at`, `deadline_at`, `submitted_at`, `score_percent`, `correct_count`, `total_questions`, `passed`, `time_taken_seconds`, plus **frozen settings** `pass_mark_snapshot`, `time_limit_snapshot`, and **`questions_snapshot`** (JSON: for each question, its id, text, choice texts, correct index, explanation, in the order shown).
  Constraints: unique (quiz, student, attempt_number); 0 ≤ score ≤ 100.
- **AttemptAnswer**: FK Attempt (CASCADE), FK Question (**SET_NULL**), `position` (index into the snapshot), `selected_index` (nullable), `is_correct`, `flagged`; unique (attempt, position).
- **History rules:** scoring and review use **the attempt's snapshot only**. Editing a quiz (questions, choices, pass mark, time limit) **never changes** past attempts, scores or reviews. Deleting a question keeps old answers (FK set null; the snapshot still holds the text). A quiz with attempts can't be deleted (PROTECT); it is deactivated instead. The correct answers are never sent to the client before submission. The deadline is enforced server-side (`deadline_at` + 30 s grace); late submits are scored only on answers saved before the deadline, then marked `expired`.

**As built (Phase 8, 2026-12-08).** The design above holds, with these details:
- **Placement:** a quiz belongs to a course and optionally to a module and/or one lesson (the lesson must be in that module/course; one quiz per lesson). The builder links a module quiz to the module's first free *quiz*-type lesson automatically.
- **Question types:** `multiple_choice` (2–4 choices, exactly one correct) and `true_false` (choices normalised to "True"/"False"). The roadmap names only single-answer multiple choice; true/false was added because it is objective and cheap. Each question has `points` (1–100, default 1) and an optional `explanation`. Limits: 100 questions, time limit ≤ 300 min, attempts ≤ 100 (`null` = unlimited; default 3), pass mark 1–100 (default `PlatformSettings.default_pass_mark`). Availability: `is_active` + optional `available_from` / `available_until`.
- **DB constraints:** one correct choice per question (partial unique), **one in-progress attempt per (quiz, student)** (partial unique), unique attempt number, checks tying result fields to status (a running attempt has no score; a finished one has all of them), score 0–100, positive limits. `version` increases on every edit.
- **Scores:** points-weighted, `Decimal` with ROUND_HALF_UP to 2 places; passed = score ≥ the attempt's frozen pass mark; unanswered = incorrect.
- **Deadline:** `deadline_at = start + limit`, capped at `available_until`; 30 s grace for network delay. Overdue attempts are finished lazily on the next read/write and by `manage.py expire_quiz_attempts` (cron-ready); they are scored on saved answers and marked `expired` (they **can** still pass).
- **Concurrency:** every write locks the attempt row (`select_for_update` in a transaction, SQLite IMMEDIATE); a start racing another start returns the attempt that won (IntegrityError fallback); a second submit returns the stored result unchanged (idempotent); answers saved after submit → 409.
- **Shuffling:** `shuffle_questions` shuffles question order once per attempt (`secrets.SystemRandom`) into the snapshot; choice order is kept (the "A/B/C/D" letters and true/false order stay meaningful).
- **Review:** after submit, correct answers and explanations are returned **only if `show_answers` is on** (read live, see U64). Before submit they are never sent (tests check the raw JSON).
- **Lesson completion (U56 decided):** a lesson that holds an active quiz can't be marked complete by hand (409, button reads "Pass the quiz to complete"); passing the quiz completes it through `learning.services.complete_lesson`. Lessons of other types and quiz-type lessons without a quiz keep manual completion. Wired by a guard registry in `learning` (learning never imports quizzes).
- **Duplicating a course** copies its quizzes (via a `courses.workflow.course_duplicated` signal), never attempts.
- **Deleting:** a quiz with attempts can't be deleted (409, deactivate instead). Audit actions: `quiz.created`, `quiz.updated`, `quiz.deleted`.

### 4.7 assignments (Phase 9): attempts, resubmissions and lateness
- **Assignment**: FK Course, FK Module, 1-1 Lesson (nullable), `title`, `instructions`, `due_at`, `points` (>0), `max_file_size_mb`, `allowed_file_types`, `max_attempts` (≥1, default 2), `accepts_late` (default true), `late_penalty_percent` (0–100; default copied from PlatformSettings when created).
- **RubricCriterion**: FK Assignment, `name`, `max_points`, `order`. The service validates Σ max_points = points.
- **Submission** (one row **per attempt**): FK Assignment, FK student, `attempt_number`, `status` (`draft`/`submitted`/`graded`/`resubmission_requested`/`withdrawn`), `comment`, `submitted_at`, `is_late`, `score_percent` (0–100), `late_penalty_percent` (0–100), `final_percent`, `feedback`, `graded_by`, `graded_at`.
  **DB constraints:** unique (assignment, student, attempt_number); **partial unique**: at most one row per (assignment, student) with status `draft`, and at most one with status `submitted` (awaiting grading); checks on the 0–100 ranges.
- **SubmissionFile** (private storage), **RubricScore** (unique (submission, criterion), 0 ≤ points ≤ max).
- **Rules:**
  1. **Attempts used** = submissions with status `submitted`, `graded` or `resubmission_requested`. Drafts and withdrawn submissions don't count.
  2. A student may submit when enrolled, **and** there is no ungraded `submitted` attempt, **and** (attempts used < `max_attempts` **or** the latest attempt is `resubmission_requested`; a resubmission request grants exactly **one** extra attempt), **and** (now ≤ `due_at` **or** `accepts_late`).
  3. **Late status** is computed **once at submission time** with server time: `is_late = submitted_at > due_at`. Later changes to `due_at` don't change it.
  4. **Grading:** `final_percent = round(score_percent × (1 − late_penalty_percent/100), 2)`. The penalty defaults to the assignment's `late_penalty_percent` when `is_late`, and is forced to 0 when not late. If rubric scores are given, `score_percent = Σ points / assignment.points × 100`. Points shown in the UI = `final_percent × points / 100`.
  5. **Withdraw:** only status `submitted` (not graded). Files are deleted, status becomes `withdrawn`, and the attempt is no longer counted.
  6. **Resubmission request:** allowed on `submitted` or `graded`; status becomes `resubmission_requested` (any previous grade is kept for history).
  7. **The grade that counts** is the **most recently graded** attempt.
  8. **Derived statuses:** student view: no active attempt and now ≤ due → `pending`; no active attempt and now > due → `late` (shown as "Overdue"); latest `submitted` → `submitted`; latest `graded` → `graded`; latest `resubmission_requested` → `pending` + note. Instructor view: `submitted` and late → "Late", `submitted` → "Needs review", `graded` → "Graded", `resubmission_requested` → "Resubmission requested".

**As built (Phase 9, 2026-12-08).** The rules above hold, with these details and changes:
- **Placement:** course + optional module + optional lesson (the lesson must be an *assignment*-type lesson of that course, one assignment per lesson). The builder links a module's assignment to the first free assignment lesson of the module automatically.
- **Settings:** `submission_type` (`file` / `text` / `text_and_file`), `allowed_file_types` (groups: zip, pdf, code, images, documents; default zip + pdf), `max_file_size_mb` (10/25/50), up to 10 files per attempt, `points` ≤ 1000, `due_at` (a due *date* = 23:59:59 platform time), `accepts_late`, `late_penalty_percent` and `pass_mark` (defaults from `PlatformSettings`), `max_attempts` 1–10 (default 2), `completion_rule` (`submit` default / `pass`), `is_active`, instructor attachments (private, ≤ 10, 25 MB each), rubric (≤ 20 criteria, unique names, Σ = points). `version` increases on every edit.
- **Rubric scores:** stored as JSON on the submission (`rubric_scores`: name, max, points) and copied into every `GradeRecord`, so renaming or deleting a criterion never changes history. No separate `RubricScore` table.
- **Snapshots at submission:** `deadline_snapshot`, `points_snapshot`, `late_penalty_snapshot`, `rubric_snapshot`, `assignment_snapshot` (title, instructions, type). Grading uses the snapshots, so **editing an assignment never changes past submissions, lateness, points or grades** (tests).
- **Late penalty (U25 decided):** applied **once** per late submission, not per day: `final = score × (1 − penalty/100)`, ROUND_HALF_UP to 2 places. The penalty is the one frozen at submission; the grader may waive it (`waiveLatePenalty`). On-time submissions never get a penalty.
- **Grading history:** `GradeRecord` (append-only in the service: `graded` / `regraded` / `resubmission_requested`, grader + name, scores, rubric, feedback, `notify_student`). Regrading updates the submission and appends a record.
- **Resubmission:** only on the student's latest attempt (`submitted` or `graded`); grants exactly one extra attempt with its own deadline `resubmit_until` (given, or by default max(now + 7 days, due date)), which replaces the due date for that attempt (late after it).
- **Withdraw:** ungraded `submitted` only; files deleted on commit, the row stays as `withdrawn` (not counted).
- **Drafts:** one server draft per (assignment, student) (partial unique; IntegrityError retry on a race). Text autosaved by PUT; files uploaded one by one to the draft. Submit is idempotent and checks the type rules (text required for `text`, a file for `file`, either for `text_and_file`).
- **Uploads:** `courses.uploads.validate_upload` (shared with lesson resources): extension allowlist, **content check** (PDF/ZIP/PNG/JPEG/GIF/WEBP magic bytes, Office main part inside the zip, text files must be UTF-8 without NUL), size limit, zip-bomb guard (≤ 10 000 entries, ≤ 1 GB uncompressed). Original names are sanitised; files are stored under random UUID names in private storage (`.url()` raises).
- **Downloads:** only via permission-checked views (`/learn/…/download/` own files or enrolled attachments; `/manage/…/download/` managed courses), served as attachments with `Content-Security-Policy: default-src 'none'; sandbox`, `nosniff`, `Cache-Control: private, no-store`.
- **Lesson completion (as U56):** guard `assignment_lesson_guard` in `learning.manual_completion_guards`: a lesson holding an active assignment can't be completed by hand (409). Rule `submit`: completes on submission; rule `pass`: completes when a grade's `final_percent` ≥ `pass_mark`. Withdrawing under `submit` keeps the lesson completed (U68).
- **Deleting:** an assignment with submissions → 409 (deactivate instead); submissions use PROTECT. Course duplication copies assignments, rubrics and attachment files (never submissions).
- **Audit:** `assignment.created/updated/deleted`, `submission.graded`, `submission.resubmission_requested`. **Signals for Phase 10:** `assignment_submitted`, `submission_graded`, `resubmission_requested` (the "notify" value is stored; sending starts in Phase 10). Throttles: uploads 120/h, submits 30/h.

### 4.8 Certificates (Phase 12): one identifier
- **Certificate**: 1-1 Enrollment, **`code`** (unique), `issued_at`, `revoked_at`, plus snapshots `student_name`, `course_title`, `instructor_name`, `hours` (so later renames don't alter issued certificates).
- **`code` is the only identifier**, used everywhere: printed on the certificate, in the verification link (`/verify-certificate.html?code=…`) and in the API (`GET /api/v1/certificates/verify/{code}/`). Format `EDN-XXXX-XXXX` (8 random Crockford base32 characters from `secrets`). **Not sequential**, so it can't be enumerated. No separate UUID. The frontend's placeholder `EN-2026-0001` is replaced by this code.
- Issued **exactly once** per enrollment (DB 1-1). Verification shows only name, course, hours, issue date and validity.
- **As built (Phase 12):** `learning.Certificate` — enrollment 1-1 (PROTECT), `code` unique, `issued_at`, `revoked_at` + `revoked_reason`, snapshots; DB checks: code starts `EDN-` and is 13 characters (portable: SQLite has no REGEXP outside Django), hours > 0, revoked ≥ issued. `services_certificates.issue()` locks the enrollment row, returns the existing certificate if any, refuses (409) unless the enrollment is completed, retries on a code collision, audits `certificate.issued`, awards *Certified*, and after commit sends `certificate_earned` (notification, Phase 10). **Automatic issue on `course_completed` when the setting "Auto-issue certificates" is on**; with it off an admin issues from Django admin (Enrollments → "Issue certificates"). Revoking (Django admin action) keeps the row and makes verification say `valid: false`. Verification normalises what people type (case, spaces, missing dashes, O→0, I/L→1); unknown and malformed codes get the same 404; `Cache-Control: no-store`; throttled 30/min. When an account is anonymised (§4.12), `student_name` becomes "Deleted user".

### 4.9 Money: simulated purchases vs. real revenue
- Enrolling in a paid course creates `Enrollment(access_type='simulated')` + a `SimulatedPurchase` row. **No money moves.**
- **Revenue** in every KPI, chart, report and CSV is computed **only from real payment records** (the future `payments` app). Until that exists, revenue = **0**.
- Simulated totals are exposed in **separate, clearly named** API fields (`simulatedSales`, `simulatedSalesCount`) and CSV columns (`Simulated sales (not revenue)`), never added to revenue.
- The existing "Revenue" tiles show real revenue only (no redesign). Demo screens may show `$0` until payments exist; that is intended.

### 4.10 Gradebook (Phase 13): calculation and overrides
- **Items:** every active quiz and every assignment of the course, ordered by module, then lesson order.
- **Computed item score (0–100 %):** quiz = **best** `score_percent` among the student's submitted/expired attempts; assignment = `final_percent` of the **most recently graded** submission; nothing yet → `null`.
- **GradeOverride** (`gradebook` app): FK Enrollment, FK Quiz (nullable), FK Assignment (nullable), `score` (0–100), `reason`, `updated_by`. **Check:** exactly one of quiz/assignment is set. **Unique:** (enrollment, quiz) and (enrollment, assignment).
- **Effective score** = override if present, else computed. Overrides **never modify** attempts or submissions. Clearing a cell in the editable gradebook **deletes** the override (reverts to computed). Every change is audited.
- **Final grade:** Q = mean of non-null effective quiz scores; A = mean of non-null effective assignment scores. Final = `0.4·Q + 0.6·A` when both exist; `Q` or `A` alone when only one exists; `null` when neither. Rounded half-up to an integer. Weights are settings constants (`GRADEBOOK_QUIZ_WEIGHT=0.4`, `GRADEBOOK_ASSIGNMENT_WEIGHT=0.6`), matching the existing `final()` in `instructor.js`.
- **Letter:** A ≥ 90, B ≥ 80, C ≥ 70, D ≥ 60, otherwise F (same as `letter()` in the UI).
- The "Grade" column on `instructor/students.html` uses this final grade.
- **As built (2026-12-09):** `apps/gradebook/services.py` computes everything in a fixed number of queries for any number of students: items (2), best quiz attempt per pair via `Max` (1), latest graded submission per pair (1), overrides (1). Math is `Decimal` with `ROUND_HALF_UP`. The service keeps items ordered as module order → lesson order → quiz before assignment → id. Inactive quizzes are excluded. A resubmission request keeps the last graded percent. **Constraints:** `override_exactly_one_item`, `override_score_range` (0–100), and partial unique indexes `override_one_per_quiz` / `override_one_per_assignment`. **Saving** (`PUT instructor/gradebook/?course=`, body `{cells:[{enrollmentId, type, id, score|null}], reason?}`) is atomic and all-or-nothing. A cell outside the course gives **409** and nothing is saved. `null` deletes the override. Re-sending the same value, or clearing a cell that has no override, is a no-op and writes no audit row. Each real change is audited (`gradebook.override_set` / `gradebook.override_cleared`, with old and new values). Owners and admins (`managed_courses`) have access. Another instructor's course gives 404, students 403, anonymous 401. **A computed score cannot be "cleared":** it comes from attempts and submissions, so the UI explains this with an info toast.

### 4.11 communication (Phase 10)
- **Announcement** (FK author, FK Course nullable = all the author's courses, `title` ≤80, `body`, `priority`, `publish_at`, `send_email`), **AnnouncementRead** (unique (announcement, user)), **Notification** (FK recipient, `type`, `actor_name`, `message`, `target_title`, `link` (relative path only), `icon`, `tone`, `is_read`), **DiscussionThread / DiscussionReply / ThreadLike** (unique (thread, user)), **Message** (FK sender, FK recipient, `subject`, `body`, `read_at`).

**As built (Phase 10, 2026-12-08).**
- **Notification** (recipient, `type`, `key`, `actor_name`, `message`, `target_title`, `detail`, `link`, `is_read`/`read_at`, `created_at`). The page shows `<strong>actor</strong> message <strong>target</strong> detail`, all escaped. **No duplicates:** `key` names the event (`grade:<grade record>`, `course_decision:<decision>`, `enrollment:<id>`, `deadline:<assignment>:<deadline>:<3d|1d>`…) and (recipient, key) is unique in the database; a signal or command that runs twice inserts nothing. **Links:** a page of the recipient's own area with numeric query values only (`assignments.html?id=3`, `learning.html?course=1&lesson=9#qa`); checked in the service (regex) and in the database (no `:`, no leading `/`, no `\`), and again by the page before it renders a link.
- **notify()** is the only way to create one: it skips inactive/suspended/pending accounts and honours the profile switches (grades + resubmissions → `notify_grades`, announcements → `notify_announcements`, deadlines → `notify_deadlines`, Q&A replies → `notify_qa_replies`, off by default). Types without a switch are always delivered.
- **Events** (receivers.py; communication imports the earlier apps, never the reverse): student enrolled → course instructor · assignment submitted → instructor · graded / regraded → student (only when the grader kept "Notify student" ticked) · resubmission requested → student · course submitted → every active LMS admin (one per review round) · approved / rejected → instructor (not when approval is switched off and the instructor published directly) · Q&A question → course instructor · Q&A reply → question author · message → recipient · certificate earned → student (signal `learning.services.certificate_earned`, sent by Phase 12) · instructor application decided → applicant (signal `accounts.services.instructor_application_decided`, sent by the Django admin on pending → active/suspended now, by the Phase 11 screens later; approval = notification + email, decline = email only because the applicant can't sign in).
- **Announcement**: author (+ `author_name` snapshot), `course` (the author's choice; empty = "All my courses"), **`target_courses`** (M2M, resolved when saved: the chosen course, or all the author's published/archived courses), `title` ≤ 80, `body` 20–5000, `priority` normal/important, **`publish_at`** (an instant, UTC), `send_email`, **`delivered_at`** (set once), `recipients_count`. Only course owners / LMS admins; a course they don't manage → 400. **Scheduling:** `publishAt` must carry a time-zone offset (no offset → 400, never guessed), at most 365 days ahead, not in the past (5 min tolerance); students see it from `publish_at`. **Delivery exactly once:** `deliver()` claims the row with `UPDATE … SET delivered_at WHERE delivered_at IS NULL AND publish_at <= now` in the transaction that writes the notifications. Scheduled ones are delivered by `manage.py publish_announcements` (cron, every few minutes) and also whenever a page loads notifications. Deleting removes its notifications (audited).
- **Email:** only for announcements with "Also send as email", deadline reminders, and instructor application decisions. One recipient per email (never a shared To/Cc), sent after commit (background thread in requests, synchronous in commands). SMTP settings come from `.env` (`DJANGO_EMAIL_*`; the password is never stored or logged). A failure is logged as the error **type** and a count only (no server reply, addresses or credentials; tested with a fake SMTP auth error that contains them). Links in emails use the new optional `DJANGO_SITE_URL` (empty → no link).
- **Deadline reminders:** `manage.py send_deadline_reminders [--no-email]` (daily cron). Students who can still submit and haven't (state `pending`, from the Phase 9 rules, incl. a resubmission deadline) get a reminder 3 days and 1 day before; days are counted in the **platform time zone** ("due today/tomorrow/in N days", shown with the zone name). Keys contain the deadline, so a re-run sends nothing and a moved deadline is reminded again.
- **Q&A:** `DiscussionThread` (course, lesson, author, body, `replies_count`, `likes_count`, `answered_at` = first reply by a course manager), `DiscussionReply` (`is_instructor` snapshot), `ThreadLike` (unique). Read/write: enrolled students of the course and its managers (instructor, LMS admins); visitors of a free preview → 403; anyone else gets **404 for thread ids** (no leaks). Authors delete their own posts; managers moderate (audit `qa.removed`). `PlatformSettings.qa_enabled = false` → 403.
- **Messages:** only between a student and an instructor who teaches one of the student's (published/archived) courses, both active; anything else → 404. A conversation is visible only to its two participants; opening it marks incoming messages (and their notifications) read. Admins can't message (no requirement yet). Not shown in the Django admin (privacy).
- Throttles: announcements 20/h, Q&A posts 30/h, messages 30/h. Audit: `announcement.created`, `announcement.deleted`, `qa.removed`.

### 4.12 Account deletion rule (Phases 11, 14)
Users with **no** learning or teaching history may be hard-deleted. Users **with** history are **anonymised** (name → "Deleted user", email → `deleted-<id>@invalid`, avatar removed, `status=suspended`, `deleted_at` set, sessions killed). Historical records stay consistent (FKs to users are `PROTECT`). Admin accounts can't be deleted through the API, and nobody can delete themselves through the admin user API.
**As built (Phase 11, `accounts/services_admin.py`):** delete tries a hard delete; a `ProtectedError` (enrollments, attempts, submissions, Q&A, messages, courses taught…) switches to anonymisation (also: unusable password, notifications removed, session version bumped). Anonymised users disappear from the admin list. An instructor who still owns courses can't be deleted or change role (409: transfer or archive the courses first). Audit rows keep the old `actor_email` snapshot (append-only by design, U85).
**As built (Phase 14, self-service):** `POST auth/me/delete/` with the current password uses the same `remove_account` (hard delete, or anonymise when history exists), records `auth.account_deleted`, and signs the user out (session version bumped → every other session ends too). Administrators can't delete themselves (409); an instructor who owns courses gets 409 (hand them over or archive first).

---

## 5. API catalogue

Base `/api/v1/`, camelCase JSON, paginated lists `{count, next, previous, results}`.
Errors: `{"detail": "...", "errors": {"field": ["msg"]}}` (custom exception handler).
Legend: 🌐 public · 🔑 logged in · 🎓 student · 👩‍🏫 instructor (owner) · 🛡 admin. The number in brackets is the phase that delivers it.

| Area | Endpoints |
|---|---|
| Infra | 🌐 `GET health/` [0] · 🌐 `GET /api/schema/`, `/api/docs/` (dev only) [0] · 🌐 `GET /media/<path>` public uploads (dev/demo only; production = web server) [6] |
| Auth [2] | 🌐 `GET auth/csrf/` · 🌐 `GET auth/session/` (always 200: `{authenticated, user}`; sets CSRF cookie) · 🌐 `POST auth/login/` · 🔑 `POST auth/logout/` · 🌐 `POST auth/register/` · 🔑 `GET/PATCH auth/me/` · 🔑 `POST auth/password/change/` · 🌐 `POST auth/password/forgot/` · 🌐 `POST auth/password/reset/` |
| Profile [14] (built) | 🔑 `GET/PATCH auth/me/` (now also `emailVerified`, `preferences{language,theme}`, `instructor{headline,expertise,yearsExperience}`) · `POST/DELETE auth/me/avatar/` (multipart `file`) · `GET/PATCH auth/me/preferences/` · `POST auth/me/delete/` (`currentPassword`) · `POST auth/email/change/` (`newEmail, currentPassword`) · `POST auth/email/resend/` · 🌐 `POST auth/email/confirm/` (`token`; IP-throttled) · `GET auth/session/` now carries `site{name, logoUrl, defaultLanguage, supportEmail}` |
| Public catalog [4] | 🌐 read-only (GET only; any write → 405): `categories/` (with published counts) · `courses/?search=&category=web,data&level=Beginner&minRating=&featured=&instructor=&sort=popular|rating|newest&page=&pageSize=` (published only, default sort popular, page size 12, max 50, invalid values → 400) · `courses/{id}/` (outline only; drafts 404 except owner/LMS admin) · `courses/{id}/related/` (≤ 3) · `instructors/?top=` · `testimonials/` · `stats/public/` · 🔑 `search/?q=` [5] |
| Course management [6] (built) | 👩‍🏫 own courses / 🛡 all courses, under **`/api/v1/manage/`** (the public catalog stays read-only): `courses/` (GET list `?status=&search=`, `?instructor=` admins only; POST create draft) · `courses/{id}/` (GET/PATCH/DELETE) · `courses/{id}/curriculum/` (GET; PUT = atomic replace, ids must belong to the course) · `courses/{id}/thumbnail/` (POST multipart, DELETE) · `courses/{id}/{submit|withdraw|unpublish|archive|restore|duplicate}/` · 🛡 `courses/{id}/{approve|reject}/` · `courses/{id}/modules/` (POST) · `courses/{id}/modules/reorder/` · `modules/{id}/` (PATCH/DELETE) · `modules/{id}/lessons/` (POST) · `modules/{id}/lessons/reorder/` · `lessons/{id}/` (GET/PATCH incl. move within the course/DELETE) · `lessons/{id}/resources/` (POST multipart file or JSON https link) · `resources/{id}/` (PATCH/DELETE). Other instructors' objects: **404**. Students/pending: 403. Anonymous: 401 |
| Instructor courses [6] (original plan) | 👩‍🏫 `instructor/courses/` · `POST courses/` · `PATCH/DELETE courses/{id}/` · `PUT courses/{id}/curriculum/` · `POST courses/{id}/thumbnail/` · `POST courses/{id}/duplicate/` · `POST courses/{id}/submit/` · `POST courses/{id}/unpublish/` |
| Learning [7] (built) | 🎓 under **`/api/v1/learn/`**: `POST courses/{id}/enroll/` (no body; free, U137) · `GET enrollments/?course=&status=` · `GET courses/{id}/` (player outline + my progress + resume) · 🌐 `GET lessons/{id}/` (enrolled: full; visitors: free previews only) · `POST lessons/{id}/complete/` · `POST lessons/{id}/progress/` (`positionSeconds`, `watchedSeconds`) · `GET/POST lessons/{id}/notes/` · `PATCH/DELETE notes/{id}/` · `GET bookmarks/courses/` · `PUT/DELETE bookmarks/courses/{id}/` · `GET bookmarks/lessons/` · `PUT/DELETE bookmarks/lessons/{id}/` · `GET resources/{id}/download/`. Throttles: enroll 30/h, progress 20/min. Another student's objects: **404**; non-students: 403; anonymous/suspended: 401 |
| Quizzes [8] (built) | 🎓 under **`/api/v1/learn/`**: `GET quizzes/` (my quizzes) · `GET courses/{id}/quizzes/` (learning-page links) · `GET quizzes/{id}/` (intro: settings, my attempts, `canStart`, never questions) · `POST quizzes/{id}/attempts/` (201 new / 200 resumes the open one; 409 limit/closed) · `GET/PATCH attempts/{id}/` (snapshot questions without answers; PATCH saves `answers[{position, selected, flagged}]`) · `POST attempts/{id}/submit/` (idempotent; result + review if allowed). 👩‍🏫/🛡 under **`/api/v1/manage/`**: `GET/POST courses/{id}/quizzes/` · `GET/PATCH/DELETE quizzes/{id}/` (questions replaced as a whole list; ids keep identity). Throttles: start 60/h, answers 120/min. Attempt responses `Cache-Control: private, no-store`. Other students' attempts and other instructors' quizzes: **404**; not enrolled: 403; wrong role: 403; anonymous/suspended: 401. Unknown fields: 400 |
| Assignments [9] (built) | 🎓 under **`/api/v1/learn/`**: `GET assignments/` (mine, with derived status) · `GET assignments/summary/` (`todo`) · `GET courses/{id}/assignments/` (learning-page links) · `GET assignments/{id}/` (rules, attachments, draft, my attempts + grades) · `PUT assignments/{id}/draft/` (`text`) · `POST submissions/{id}/files/` (multipart, draft only) · `DELETE submission-files/{id}/` · `POST submissions/{id}/submit/` (idempotent) · `POST submissions/{id}/withdraw/` · `GET submission-files/{id}/download/` · `GET assignment-attachments/{id}/download/`. 👩‍🏫/🛡 under **`/api/v1/manage/`**: `GET/POST courses/{id}/assignments/` · `GET/PATCH/DELETE assignments/{id}/` (rubric replaced as a whole list) · `POST assignments/{id}/attachments/` · `DELETE assignment-attachments/{id}/` · `GET assignment-attachments/{id}/download/` · `GET submissions/?course=&assignment=&status=needs_review|late|graded|resubmission_requested|withdrawn|all&search=` (never drafts) · `GET submissions/summary/` (`needsReview`) · `GET submissions/{id}/` (files, text, snapshots, grade history, attempts) · `POST submissions/{id}/grade/` (`scorePercent` or `rubricScores`, `feedback`, `waiveLatePenalty`, `notify`) · `POST submissions/{id}/request-resubmission/` (`note`, `resubmitUntil`, `notify`) · `GET submission-files/{id}/download/`. Throttles: upload 120/h, submit 30/h. Other students' submissions and other instructors' assignments: **404**; not enrolled: 403; wrong role: 403; anonymous/suspended: 401. Unknown fields: 400 |
| Communication [10] (built) | 🔑 `GET notifications/?unread=1&page=&pageSize=` (+ `unread`) · `GET notifications/summary/` (`{unread, messages}`) · `POST notifications/{id}/read/` · `POST notifications/read-all/` · `GET/POST messages/` (conversations / send `{recipient, subject, body}`) · `GET messages/with/{userId}/` · `GET messages/recipients/?course=&search=` (instructors: their students, one row per enrollment; students: their instructors) · `GET/POST qa/lessons/{id}/threads/` · `GET/DELETE qa/threads/{id}/` · `POST qa/threads/{id}/replies/` · `DELETE qa/replies/{id}/` · `PUT/DELETE qa/threads/{id}/like/` · 👩‍🏫/🛡 `GET qa/questions/?course=&unanswered=1&search=` · `GET qa/questions/summary/` · 🎓 `GET learn/announcements/?course=` · `GET learn/announcements/{id}/` (records the read) · 👩‍🏫/🛡 `GET/POST manage/announcements/` · `GET manage/announcements/courses/` · `DELETE manage/announcements/{id}/`. Another user's notification/conversation/thread: **404**; wrong role: 403; anonymous: 401; unknown fields: 400. Commands: `send_deadline_reminders`, `publish_announcements` |
| Admin settings & audit [3] | 🛡 `GET/PATCH admin/settings/` (unknown fields rejected) · `GET admin/audit-log/?action=&outcome=&actorId=&actorEmail=&actorRole=&targetType=&targetId=&createdAfter=&createdBefore=&search=&page=&pageSize=` (read-only) |
| Admin [11] (built) | 🛡 `GET admin/users/?search=&role=&status=&ordering=-joined|joined|name&page=&pageSize=` · `POST admin/users/` (`name, email, role, status, invite`) · `GET admin/users/summary/` · `GET/PATCH/DELETE admin/users/{id}/` (PATCH `name, email, role, status`; suspend/activate = PATCH status; DELETE → `{result: deleted|anonymised}`) · `POST admin/users/{id}/send-reset/` · `GET admin/instructor-applications/` · `POST admin/instructor-applications/{id}/approve|decline/` (`reason` optional) · `GET admin/courses/queue/` (new courses + revisions) · `GET admin/courses/queue/summary/` · `GET admin/courses/{id}/review/` (outline, or field/curriculum diff + conflicts) · `POST admin/revisions/{id}/approve/` (`force`) · `POST admin/revisions/{id}/reject/` (`reason, message`) · `GET/POST admin/categories/` · `PATCH/DELETE admin/categories/{slug}/` (409 while it has courses). Under `/manage/`: `courses/{id}/{approve|reject|feature|unfeature|archive}/` (admin) and 👩‍🏫 `courses/{id}/{submit|withdraw|discard}/` also act on the open revision of a published course; `courses/{id}/revision-thumbnail/` (owner/admin). Emails (invitation, reset) throttled `admin_email` 60/h. Non-admins 403, anonymous 401, unknown fields 400 |
| Certificates & reviews [12] (built) | 🎓 under **`/api/v1/learn/`** (U92): `GET progress/` (stats, quizzes, certificates + next one, streak, XP, 12 weekly hour buckets, achievements earned/locked, per-course rows with certificate code) · `GET certificates/` (own; code, snapshots, validity, `verifyUrl`) · 🌐 `GET certificates/verify/{code}/` (only `code, valid, studentName, courseTitle, hours, issuedAt, revoked`; 404 unknown; no-store; throttle `certificate_verify` 30/min) · 🌐 `GET courses/{id}/reviews/?page=` (10 per page + `average`, `count`, `distribution` [{stars, count, percent}], `mine`, `canReview`; course must be visible to the caller) · 🎓 `POST courses/{id}/reviews/` (`rating` 1–5, `comment`; 409 not enrolled / already reviewed; throttle `reviews` 20/h) · 🎓 `PATCH/DELETE courses/{id}/reviews/mine/`. Achievements are part of `progress/` (no separate endpoint) |
| Dashboards [13] (built) | 🎓 under **`/api/v1/learn/`** (U98): `GET dashboard/` (name, program, verified, weekly goal + hours, streak, XP, certificates, enrolled/completed/hours/quiz average with trends, `activity{thisWeek,lastWeek}` Mon–Sun hours, `deadlines` (5), `resumeCourseId`) · `GET streak/` (`{streak, studiedToday}`, sidebar card) · `GET recommended/` (4 published courses not enrolled, own categories first). The "Continue learning" list keeps `enrollments/`. 👩‍🏫 `GET instructor/dashboard/` (tiles, enrollments per month, attention counts, course performance, activity feed, progress distribution) · `GET instructor/students/?course=` (`{summary, results}` with §4.10 grade, letter, at-risk) · `GET instructor/students/{enrollmentId}/` (per-item effective scores) · `GET instructor/students/export.csv?course=` · `GET instructor/analytics/?months=3|6|12&course=` (`revenue: 0`, `simulatedSales`, `simulatedSalesCount` apart) · 👩‍🏫/🛡 `GET/PUT instructor/gradebook/?course=`. 🛡 `GET admin/dashboard/` (30-day daily active users) · `GET admin/health/` (no-store) · `GET admin/reports/?months=3|6|12` · `GET admin/reports/export.csv?months=`. Other `months` values give 400. Another instructor's course or student gives **404**. Wrong role 403, anonymous 401. Every CSV export is audited (`report.exported`) |
| Platform settings [14] (built) | 🛡 `POST/DELETE admin/settings/logo/` · `POST admin/settings/test-email/` (`{detail, mode}`; 502 with a safe message on SMTP failure) · `POST admin/maintenance/clear-cache/` · `GET/POST admin/maintenance/backups/` (status + newest 5 / create; 409 when the database is not SQLite; never downloadable) |
| Materials review [14] (built) | 👩‍🏫 `POST manage/lessons/{id}/resources/` and `DELETE manage/resources/{id}/` on a published course → **202** staged in the open revision · `DELETE manage/courses/{id}/pending-materials/?key=` (withdraw a staged addition) or `?resource=` (keep a material proposed for removal) |

---

## 6. Development roadmap (phases 0–15)

**Rules for every phase:** tests must pass; completion criteria checked off in §7; files logged in §8; migrations logged in §9; commands and results logged in §13; frontend edits follow §2.6. **Stop for owner approval after each phase.**

**Demo data (`seed_demo`) grows with the phases.** Phase 4 creates `python manage.py seed_demo`, which runs every installed app's `seed.py` in dependency order. It is idempotent: it uses natural keys and `update_or_create`, so running it twice creates no duplicates. Each phase seeds **only models that exist at that point**:

| Phase | Seeds |
|---|---|
| 4 | demo users (1 admin, 6 instructors, students), categories, courses, modules, lessons, resources, testimonials |
| 6 | course status variety (drafts, pending) from `instructor.js` / `pendingCourses` |
| 7 | enrollments, simulated purchases, lesson progress, notes, bookmarks, study activity |
| 8 | quizzes, questions, choices, sample attempts |
| 9 | assignments, rubrics, submissions (files as small placeholder files) |
| 10 | announcements, notifications, Q&A threads, messages |
| 12 | reviews, certificates, achievements |
| 13 | grade overrides (a few) |

---

### Phase 0: Project setup & skeleton
- **Develop:** virtualenv + pinned `requirements.txt`; `config` project with split settings (`base`/`dev`/`prod`/`test`) and `.env` loading; DRF (camelCase renderer/parsers, `IsAuthenticated` default, session auth, pagination, filter backends, custom exception handler, throttle rates); drf-spectacular (schema + Swagger, enabled by `API_DOCS_ENABLED`); `apps/core` with `TimeStampedModel`, the **frontend allowlist view**, `404.html` handling, JSON 404 for unknown `/api/` paths, health endpoint; Django admin at `/django-admin/`; security headers; `.gitignore`; `.env.example`.
- **Files:** `backend/{manage.py,requirements.txt,.env.example,.env}`, `backend/config/{__init__,urls,wsgi,asgi}.py`, `backend/config/settings/{__init__,base,dev,prod,test}.py`, `backend/apps/__init__.py`, `backend/apps/core/{__init__,apps,models,views,frontend,urls,exceptions,pagination}.py`, `backend/apps/core/tests/…`, root `.gitignore`.
- **Models:** `core.TimeStampedModel` (abstract, no migration). **No `migrate`.**
- **APIs:** `GET /api/v1/health/`, `/api/schema/`, `/api/docs/`.
- **Depends on:** nothing.
- **Done when:** see the Phase 0 checklist in §7.

### Phase 1: Accounts: custom user model
- **Develop:** `accounts` app: email-based `User` (§4.2) with `session_version` in `get_session_auth_hash()`, `UserManager`, `InstructorProfile`, `UserPreferences` (signal), `PasswordResetCode`; admin registration; Argon2 confirmed. **First `makemigrations` + `migrate`** (including Django's built-in apps).
- **Files:** `backend/apps/accounts/{models,managers,admin,signals,apps}.py`, `tests/`; `config/settings/base.py` (`AUTH_USER_MODEL`).
- **Depends on:** 0.
- **Done when:** user/superuser created by email; the password hash starts with `argon2`; preferences auto-created; constraints hold; bumping `session_version` invalidates an existing test session; `/django-admin/` login works.

### Phase 2: Authentication API & frontend auth wiring
- **Develop:** everything in §2.4 "Authentication hardening": csrf/login/logout/register/me/password change/forgot/reset; throttles; lockout (settings constants for now); pending/suspended handling; safe `next`/`redirectTo`; `ActiveAccountMiddleware`; role permission classes; **server-side page guards**. Frontend (F4–F7, F13): `LMS.http`, `LMS.boot`, `auth.js` forms, logout, public navbar login state, demo-role menu hidden (built: hidden for every real session, since page guards make role switching impossible anyway).
- **Files:** `backend/apps/accounts/{serializers,views,urls,services,permissions,throttles,emails,middleware}.py`, tests; `backend/apps/core/frontend.py` (guards); frontend `js/main.js`, `js/pages/auth.js`, `js/dashboard.js` (+ `forgot`/`reset` email hand-off in `auth.js` only).
- **Depends on:** 1.
- **Done when:** API tests cover: login **CSRF enforced**; success/fail/lockout/pending/suspended; **session killed after suspension** (version bump) and **after password reset**; password change keeps the current session but kills others; `next` rejects `//evil.com`, `https://evil.com`, `/\evil`, cross-role paths; reset code single-use, older codes invalidated, expiry, 5-attempt cap; forgot returns an identical response for known and unknown emails. Manual: register → right dashboard; logged-out dashboard → login; student → `/admin/…` → own dashboard.

### Phase 3: Core infrastructure: platform settings & audit
- **Develop:** `PlatformSettings` singleton + cached `get_platform_settings()` (lockout, password length and session timeout now read from it, with the Phase 2 constants as defaults); `AuditLog` + `audit()` helper (back-filled into Phase 2 security events); object-permission helpers (**built: `core.permissions.IsPlatformAdmin`; course/enrollment object checks moved to Phases 6–7, where those models exist**); maintenance-mode middleware (JSON 503 for the API, `maintenance` message page for frontend pages using the existing 404 page shell).
- **Files:** `backend/apps/core/{models,services,middleware,permissions,admin}.py`, tests.
- **Depends on:** 2.
- **Done when:** a second settings row can't be created; settings changes take effect; maintenance blocks non-admins only; audit rows are written for Phase 2 events.

### Phase 4: Catalog (read side) + `seed_demo` framework
- **Develop:** `courses` app models (Category, Course, Module, Lesson, LessonResource); `core.Testimonial`; public read APIs; `seed_demo` command + Phase 4 seeders (see the seeding table).
- **Files:** `backend/apps/courses/{models,admin,serializers,views,urls,filters,services,seed}.py`, tests; `backend/apps/core/{models.py (Testimonial),seed.py,management/commands/seed_demo.py}`.
- **Depends on:** 1 (users for instructors), 3.
- **Done when:** only `published` courses are public; all filters and sorts work; **locked lesson content is absent** from public responses; `seed_demo` is idempotent (run twice → same counts); null rating renders as "—" via the API contract.
- **Built (2026-12-07):** as planned, plus: **separate demo database** with a two-check guard (§2.7); `IsCourseOwnerOrPlatformAdmin` + `can_manage_course()` (the ownership rule for Phase 6 writes, already tested); private file storage without URLs; prototype course ids kept as primary keys in the demo DB.

### Phase 5: Public pages integration
- **Develop:** wire `index.html`, `courses.html`, `course-details.html` and the global search to the API; **escape user-supplied text** (F3) in `main.js` components and the public scripts; real objectives/requirements/instructor bio (F10; reviews arrive in Phase 12, so the empty state shows until then); the enroll button asks the user to log in (enrollment comes in Phase 7).
- **Files:** frontend `js/main.js`, `js/data.js` (keep `LMS.config`; remove fake arrays only once every consumer is migrated), `js/pages/{home,catalog,course-details}.js`, `js/dashboard.js`; `id` attributes added to existing elements in `course-details.html`.
- **Depends on:** 4.
- **Done when:** pages render from the DB with an identical look (side-by-side screenshot check); an XSS test title renders as text; no console errors.

### Phase 6: Instructor course management & builder (basics + curriculum) + approval workflow service
- **Develop:** instructor course list, create/update/delete (delete only drafts without enrollments, otherwise archive), duplicate, thumbnail upload (public media), `PUT curriculum` (atomic, ordered), status workflow service (`submit`, `approve`, `reject`, `unpublish`, `archive`) with `CourseReviewDecision` history and custom signals; admin **endpoints** for approve/reject come in Phase 11 (the service is tested here). Frontend: `instructor/courses.html`, builder steps 1, 2 and 5 with real ids (F9).
- **Files:** `backend/apps/courses/{models.py (CourseReviewDecision),services.py,signals.py,serializers_instructor.py,views_instructor.py,validators.py,seed.py}`, tests; frontend `js/pages/instructor.js` (courses), `js/pages/course-builder.js`.
- **Depends on:** 4, 5.
- **Done when:** owner-only access; pending instructors blocked; curriculum PUT is atomic and preserves order; the submit validator equals the wizard checklist; invalid transitions are rejected.
- **Built (2026-12-08):** as planned, **plus** (owner requirements): module/lesson CRUD + reorder endpoints, private learning materials (upload/link/edit/delete; no builder UI exists, API + Django admin only, U44), secure thumbnail/material validation, admin approve/reject API (pulled forward from Phase 11; the admin *page* stays Phase 11), public media serving in dev, U37 home/register claims replaced with real statistics.

### Phase 7: Enrollment & learning experience
- **Develop:** `learning` app: enroll (free / simulated, §4.9), my courses, learn view, lesson detail, progress/resume, complete → progress recalculation, study-time tracking, notes, bookmarks, private resource download. Frontend: `my-courses`, `learning` (`?course=&lesson=`, real player D7), `bookmarks`, course-details enroll/continue/bookmark, `main.js` bookmarks (F2, F11).
- **Files:** `backend/apps/learning/{models,admin,serializers,views,urls,services,signals,seed}.py`, tests; frontend `js/pages/learning.js`, `js/pages/student.js` (my-courses, bookmarks), `js/main.js`, `js/pages/course-details.js`, `student/learning.html` (player element only).
- **Depends on:** 6.
- **Done when:** the §4.5 constraints are tested (duplicate enrollment → IntegrityError/400; progress outside 0–100 rejected; progress on another course's lesson rejected); non-enrolled → 403 on non-preview content; completed stays completed; simulated purchases are not in any revenue figure.
- **Built (2026-12-08):** as planned, with owner decisions U33 (YouTube/Vimeo links only), U43 (plan below, Phase 11), U44 (plan below, Phase 14). Q&A stays Phase 10; the student dashboard's other widgets, progress page and streak card stay Phases 12–13.

### Phase 8: Quizzes
- **Develop:** `quizzes` app (§4.6): authoring (builder step 3), quiz list page/state (D8), attempt start/save/submit with snapshot scoring, server deadline, attempt limit, review; a passed quiz marks its lesson complete (calls the learning service). Frontend: `js/quiz.js` (`?quiz=`), builder step 3, `student/quiz.html` ids.
- **Files:** `backend/apps/quizzes/{models,admin,serializers,views,urls,services,signals,seed}.py`, tests; frontend `js/quiz.js`, `js/pages/course-builder.js`, `student/quiz.html`.
- **Depends on:** 6, 7.
- **Done when:** no `isCorrect` before submit; **editing a quiz after attempts leaves old scores and reviews unchanged** (test); deadline and attempt limit enforced; unanswered = incorrect.
- **Built (2026-12-08):** as planned (details in §4.6 "As built"), plus true/false questions, availability window, points and the U56 decision (quiz lessons complete by passing). Builder fields the original markup lacks are API-only for now (U61).

### Phase 9: Assignments & submissions
- **Develop:** `assignments` app (§4.7): authoring + rubric (builder step 4), student submission flow (private files, drafts, late detection, attempts, resubmission, withdraw), instructor review/grade/resubmission, permission-checked downloads, `submission_graded` / `resubmission_requested` signals (notifications subscribe in Phase 10; the "notify" checkbox value is stored now). Frontend: student and instructor assignment pages (F12), builder step 4, sidebar assignment/review badges.
- **Files:** `backend/apps/assignments/{models,admin,serializers,views,urls,services,validators,signals,seed}.py`, tests; frontend `js/pages/student.js` (assignments), `js/pages/instructor.js` (assignments, without the gradebook), `js/pages/course-builder.js`.
- **Depends on:** 6, 7.
- **Done when:** every rule in §4.7 has a test (attempt counting, the extra attempt from a resubmission request, late flag frozen, penalty math, withdraw limits, partial-unique constraints); size/type limits enforced; another student → 403 on files.
- **Built (2026-12-08):** as planned (details in §4.7 "As built"), with owner decisions U25 (penalty once per late submission) and U61 (quiz builder fields API-only until Phase 14). Another student's files return **404** (not 403), like every other private object since Phase 6. No `validators.py`: upload checks are shared in `courses/uploads.py`. Rubric grading, late-work settings, attempts, submission type, completion rule and attachments have no inputs in the original markup and are API-only for now (U66).

### Phase 10: Communication
- **Develop:** `communication` app (§4.11): announcements (+ reads, schedule, email), notification service subscribed to the signals from Phases 6–9 (and 11–12 as they arrive), `send_deadline_reminders` command, notifications API + page (D8), Q&A threads/replies/likes (+ instructor answers), messages, `me/badges`. Frontend: topbar dropdown, mark-all-read, notifications page, `learning.html` Q&A, announcements page, student message modal.
- **Files:** `backend/apps/communication/{models,admin,serializers,views,urls,services,receivers,seed}.py`, `management/commands/send_deadline_reminders.py`, tests; frontend `js/dashboard.js`, `js/pages/learning.js`, `js/pages/instructor.js`, new notifications page.
- **Depends on:** 7, 8, 9 (signals exist).
- **Done when:** one notification per event; preferences respected; announcements only reach enrolled students; notification links are relative paths only.
- **Built (2026-12-08):** as planned (details in §4.11 "As built"), with owner decision U71 (real delivery now). Additions: scheduled delivery command `publish_announcements`, review-round and certificate/application events, `GET messages/recipients/` (the students page lists real students so they can be messaged; grades/KPIs/CSV extras stay Phase 13), instructor Q&A page `instructor/questions.html` (D8) and notifications pages for all three roles (D8). `me/badges` was not needed: `notifications/summary/`, `qa/questions/summary/` and the Phase 9 summaries give the counts. Files: `receivers.py` as planned; there is no `urls.py` split by role beyond `urls.py` / `learn_urls.py` / `manage_urls.py`.

### Phase 11: Admin management
- **Develop:** admin user management (create + invitation, edit, role change → session version bump, suspend/activate → session kill, send reset, delete/anonymise per §4.12); instructor applications; approval queue endpoints (using the Phase 6 service) + rejection feedback; featured toggle; archive + notify; categories CRUD (PROTECT); everything audited. Frontend: `admin/users.html`, `admin/courses.html`, admin dashboard approval list, sidebar approvals badge.
- **Files:** `backend/apps/accounts/{views_admin,serializers_admin}.py`, `backend/apps/courses/{views_admin,serializers_admin}.py`, tests; frontend `js/pages/admin.js`.
- **Built (2026-12-09):** as planned, plus `accounts/services_admin.py`, `courses/revisions.py`, the settings page wiring and maintenance mode (owner decision), and a D8 page `admin/audit-log.html`. Course queue serializers live in `courses/views_admin.py` (no separate `serializers_admin.py` was needed).
- **Depends on:** 3, 6, 10.
- **Done when:** non-admins get 403 everywhere; a suspended user's existing session dies on the next request (test); duplicate email gives the field error the UI expects; admin self-delete is blocked.
- **Added by owner decision U43 (2026-12-08): course revisions for published courses** (built in this phase, together with the approval-queue page):
  - **Rule:** *significant* changes to a published course need admin re-approval; *minor corrections* go live at once. Students and visitors keep the **last approved version** while a revision is pending.
  - **Significant:** title, short description, category, level, language, price, thumbnail; adding, removing or reordering modules/lessons; lesson type, video link or free-preview flag; adding/removing materials; and any text edit that rewrites more than ~20 % of a field (`difflib` similarity < 0.8). **Minor:** small text corrections (similarity ≥ 0.8) to the long description, objectives/requirements, module/lesson titles, lesson text and takeaways, duration labels and material titles. Minor edits are audited with before/after values so an admin can revert them.
  - **Model:** `CourseRevision` (FK course, `status` draft/pending/approved/rejected/discarded, `created_by`, `base_version`, `changes` JSON = only the changed course fields + the proposed curriculum, keyed by **existing lesson/module ids** plus temporary keys for new items, reviewer, reason/message, timestamps); `Course.content_version` (+1 on every applied change). **Partial unique constraint:** one open revision per course. New material files are stored with the revision and stay private until approval.
  - **Flow:** editing a published course in the builder writes significant changes into the open revision (live rows untouched) and minor ones directly → instructor submits the revision → admin sees a field/lesson diff in the queue → **approve** applies it in one transaction (lesson ids kept, so progress, notes and bookmarks survive; removed lessons cascade and progress is recalculated; completed stays completed) / **reject** with reason + message (live untouched; the instructor edits and resubmits) / instructor **discards** it. If a minor edit touched the same field after the revision was created, approval shows the conflict and the admin decides.
  - **Side effects:** instructors never need to unpublish to edit, so enrolled students keep access (closes U51). The builder shows the existing status badge "Changes in review"; no new design.
  - **Done when:** students/public see the old content while a revision is pending (test); progress survives approval; crafted requests can't apply a revision; one open revision per course; classification tests for every field; all audited.

### Phase 12: Certificates, reviews, progress & achievements
- **Develop:** `Certificate` (§4.8) auto-issued on completion (setting), list/preview, public verify API + `verify-certificate.html` (D8); `CourseReview` + rating recalculation + course-details reviews and review form; achievements engine via signals; streak/XP; `progress.html` stats.
- **Files:** `backend/apps/learning/{models.py,services_certificates.py,services_achievements.py,seed.py}`, `backend/apps/courses/{models.py (CourseReview),…}`, tests; frontend `js/pages/student.js` (progress), `js/pages/course-details.js`, new `verify-certificate.html`.
- **Depends on:** 7, 8 (perfect-score achievement), 10 (notifications).
- **Done when:** issued exactly once; codes are unique and non-sequential; verify exposes only the allowed fields; review requires an enrollment and one per student; rating cache is correct; streak correct across midnight in the platform timezone.

### Phase 13: Dashboards, analytics, reports & gradebook
- **Develop:** `gradebook` app (`GradeOverride` + §4.10 calculation service, editable gradebook API, audit); `analytics` app endpoints for the student/instructor/admin dashboards, instructor students list/detail/CSV, instructor analytics, admin dashboard/health/reports/CSV; **revenue from real payments only (= 0) + separate simulated fields** (§4.9). Frontend: replace every remaining hard-coded number on these pages (F8), wire the gradebook.
- **Files:** `backend/apps/gradebook/{models,admin,services,serializers,views,urls,seed}.py`, `backend/apps/analytics/{views,urls,services/*,csv}.py`, tests; frontend `js/pages/student.js` (dashboard), `js/pages/instructor.js` (dashboard, students, gradebook, analytics), `js/pages/admin.js` (dashboard, reports); `id`s on existing elements.
- **Depends on:** 7, 8, 9, 10, 11, 12.
- **Done when:** gradebook matches hand-computed fixtures for every §4.10 case (both/one/none categories, overrides, clearing an override); dashboard numbers match fixtures; instructors only see their own data; CSV is valid UTF-8 with a BOM; no N+1 queries (`assertNumQueries`).
- **Built (2026-12-09):** as planned. Details are in §4.10 "As built" and the §5 Dashboards row, and path decisions are in U98. `analytics` has no models. Services: `services/{common,student,instructor,admin}.py`; CSV writer: `csv.py`. There is no `serializers.py` in either app: the services return plain dicts and the camelCase renderer converts them, and input goes through `StrictInput` in `views.py`. The student dashboard's streak, XP and weekly hours **reuse the Phase 12 services** (`study_days`, `xp`, achievements), so nothing is computed twice (U95). Frontend: JS plus `id` attributes only. The gradebook course picker and the sidebar's live streak and system-status cards are built in JS from existing classes (U99, U100).

### Phase 14: Profile, preferences & platform settings UI
- **Develop:** profile update (email change → re-verify), avatar (Pillow-validated), password change UI, preferences sync, account deletion (§4.12), instructor profile/settings page (D8), admin settings page fully wired (logo, test email, clear cache, **SQLite backup** via the `sqlite3` backup API into `backend/backups/`, maintenance toggle), email verification flow.
- **Files:** `backend/apps/accounts/{views,serializers,services}.py`, `backend/apps/core/{views_admin,services_backup}.py`, tests; frontend `js/pages/student.js` (profile), `js/pages/admin.js` (settings), new instructor profile page.
- **Depends on:** 2, 3, 7–13 (deletion/anonymisation touches all user-linked data).
- **Done when:** wrong current password rejected; a non-image avatar rejected; backup restorable (opened and row counts checked in a test); setting changes take effect; deletion anonymises and logs out.
- **Added by owner decision U44 (2026-12-08): learning-materials UI in the course builder** (the API exists since Phase 6; materials stay API-only until then). Planned interface, **no redesign**, to be shown to the owner as a screenshot before it is merged:
  - Inside the existing **lesson modal** (`create-course.html`, below "Video file or URL"), a "Materials" list that reuses the `.material-item` rows of `learning.html` (icon box, name, type · size, buttons) and the standard `btn btn-light btn-sm` buttons: **Upload file** (hidden file input; PDF, ZIP, Office, text/code, images; 25 MB, 20 per lesson, shown as help text) and **Add link** (https URL + title).
  - Per row: rename (inline input), move up/down, delete (existing confirm modal). Server errors appear in the existing toasts.
  - Needs a saved lesson id: for a new lesson the buttons are disabled with the hint "Save the lesson first".
  - Uses `POST manage/lessons/{id}/resources/`, `PATCH/DELETE manage/resources/{id}/`; no new CSS.
  - Under U43, adding or removing materials on a published course goes into the pending revision.
- **Built (2026-12-10):** as planned. Details in §4.2 and §4.12 "As built (Phase 14)", §5 Profile / Platform settings / Materials review rows, decisions U105–U117. New: `core/{images,mail,services_backup}.py`, `accounts/services_profile.py`, management command `backup_database`, pages `instructor/profile.html` (D8, copy of the student profile shell) and `verify-email.html` (copy of the forgot-password shell). Frontend: JS only (no CSS, no change to existing HTML). Screenshots of the materials editor are in the completion report for the owner's review (U44).

### Phase 15: Hardening, full test pass, docs & deployment readiness
- **Develop:** `check --deploy` clean; CSP header tuned for the existing CDNs (jsDelivr, Google Fonts); throttle review; query optimisation; logging; `collect_frontend` command + production web-server notes (§2.5); README backend section (setup, seed, run, test, demo logins); coverage report; end-to-end manual checklist for all three roles.
- **Files:** `backend/config/settings/prod.py`, `backend/apps/core/management/commands/collect_frontend.py`, `README.md`, tests.
- **Depends on:** all.
- **Done when:** full suite green; `check --deploy` without warnings; manual E2E passes for each role; this file says "Complete".
- **Built (2026-12-10):** as planned, plus a security fix found in the throttle review (U118: forged `X-Forwarded-For` escaped every per-IP limit). Security headers middleware with a per-path CSP (pages: exact jsDelivr paths, Google Fonts, the two video hosts, script hashes, no `'unsafe-inline'` scripts; API, media and Django admin each get a stricter policy) (U120); general `anon`/`user` rate limits (U119); deploy-only system checks for a per-process cache (core.W001) and a missing or report-only CSP (core.W002); production ignores the development API-docs flag (U123); structured logging with an optional rotating file (U121); `collect_frontend`; `deploy/` examples and `requirements-{dev,prod}.txt` (U122); query-count growth tests on 35 endpoints (U124); coverage (U125); a production walkthrough through nginx + gunicorn for all three roles (`production_walkthrough_e2e.mjs`, U126) and the manual release checklist (§7). No migrations; no frontend file changed.

---

## 7. Phase status tracker

Legend: ⬜ pending · 🟨 in progress · ✅ completed · ⛔ blocked

| # | Phase | Status | Started | Completed | Notes |
|---|---|---|---|---|---|
| — | Frontend analysis & roadmap | ✅ | 2026-12-07 | 2026-12-07 | Revision 2 approved with corrections |
| 0 | Project setup & skeleton | ✅ | 2026-12-07 | 2026-12-07 | 37/37 tests pass; all checklist items verified |
| 1 | Accounts: custom user model | ✅ | 2026-12-07 | 2026-12-07 | 83/83 tests (46 new); first migration applied |
| 2 | Authentication API & frontend auth | ✅ | 2026-12-07 | 2026-12-07 | 142/142 tests (49 new); browser E2E 23/23 on real DB; migration 0002 |
| 3 | Core: platform settings & audit | ✅ | 2026-12-07 | 2026-12-07 | 184/184 tests (42 new); migrations core 0001–0002; no frontend file changed |
| 4 | Catalog read API + seed framework | ✅ | 2026-12-07 | 2026-12-07 | 216/216 tests (32 new); separate demo DB seeded; real DB schema only |
| 5 | Public pages integration | ✅ | 2026-12-07 | 2026-12-07 | 224/224 tests (8 new); browser E2E 53/53 + auth 23/23; JS-only frontend changes + 1 id attribute |
| 6 | Instructor course management & builder | ✅ | 2026-12-08 | 2026-12-08 | 266/266 tests (42 new); browser: instructor 23/23, public 59/59, auth 23/23 |
| 7 | Enrollment & learning experience | ✅ | 2026-12-08 | 2026-12-08 | 300/300 tests (34 new); browser: learning 42/42, instructor 24/24, public 59/59, auth 23/23 |
| 8 | Quizzes | ✅ | 2026-12-08 | 2026-12-08 | 349/349 tests (49 new); browser: quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23 |
| 9 | Assignments & submissions | ✅ | 2026-12-08 | 2026-12-08 | 405/405 tests (56 new); browser: assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23 |
| 10 | Communication | ✅ | 2026-12-08 | 2026-12-08 | 458/458 tests (53 new); browser: communication 48/48, assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23 |
| 11 | Admin management | ✅ | 2026-12-09 | 2026-12-09 | 507/507 tests (49 new); browser: admin 53/53, communication 48/48, assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23 |
| 12 | Certificates, reviews, achievements | ✅ | 2026-12-09 | 2026-12-09 | 528/528 tests (21 new); browser: progress 47/47, admin 53/53, communication 48/48, assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 60/60, auth 23/23 |
| 13 | Dashboards, analytics, reports, gradebook | ✅ | 2026-12-09 | 2026-12-09 | 550/550 tests (22 new); browser: dashboards 60/60, progress 47/47, admin 53/53, communication 48/48, assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 60/60, auth 23/23 |
| 14 | Profile, preferences & platform settings | ✅ | 2026-12-10 | 2026-12-10 | 594/594 tests (44 new); browser: profile/settings 87/87 + all 10 regressions (learning 42, public 60, instructor 24, auth 23, quiz 41, assignment 43, communication 48, admin 53, progress 47, dashboards 60); migration core 0012 |
| 15 | Hardening, tests, docs, deployment | ✅ | 2026-12-10 | 2026-12-10 | 621/621 tests (27 new), coverage 95%; browser: production walkthrough 63/63 (nginx + gunicorn) + all 11 suites (learning 42, public 60, instructor 24, auth 23, quiz 41, assignment 43, communication 48, admin 53, progress 47, dashboards 60, profile 87); prod `check --deploy` clean; no migrations |
| — | Post-launch: login page, email verification, back-office login (U127–U131) | ✅ | 2026-12-13 | 2026-12-13 | 632/632 backend tests; browser: auth 35/35, profile/settings 88/88, admin 53/53, dashboards 60/60; real email delivery not tested |
| — | Pre-deployment fixes: old links after un-confirming, no social buttons, login minimum 8 (U134–U135) | ✅ | 2026-12-13 | 2026-12-13 | 637/637 backend tests; browser auth 36/36, profile/settings 88/88; real email delivery not tested |

### Phase 0 checklist (completed 2026-12-07; evidence in §13)
- [x] Virtualenv created; dependencies installed with pinned versions; `pip check` clean
- [x] Settings split (base/dev/prod/test); secrets from `.env`; prod refuses insecure config (tested: bad key, DEBUG on, no hosts)
- [x] DRF + camelCase + django-filter + drf-spectacular configured (camelCase in/out and error field names tested)
- [x] `apps/core` created (TimeStampedModel, exception handler, pagination, health, frontend view)
- [x] `python manage.py check` → 0 issues (dev)
- [x] `python manage.py check --deploy --fail-level WARNING` with prod settings → 0 issues (only W021 HSTS-preload reminder silenced, deliberately and only while preload is off; see U7)
- [x] All 28 frontend pages return 200 with `text/html`, **byte-identical** to the files on disk
- [x] Every local CSS/JS file referenced by those pages (and every link to another page) returns 200 with the correct content type
- [x] Sensitive paths (backend source, `.env`, `db.sqlite3`, `.venv`, `.git`, docs, 15 traversal/encoding variants, symlink escapes) return 404 without leaking content
- [x] Unknown frontend path → `404.html` content with status 404; unknown `/api/` path → JSON 404
- [x] `/api/v1/health/` → 200 `{"status": "ok"}`
- [x] `/django-admin/` routed to Django admin; `/admin/dashboard.html` is the frontend page
- [x] `/api/schema/` and `/api/docs/` → 200 when enabled, 404 when disabled
- [x] Test suite passes: **37/37**
- [x] Manual smoke test with `runserver` + curl (pages, assets, API, docs, admin, blocked paths, headers)
- [x] **No migrations created or applied**: no `migrations/` folder, no `backend/db.sqlite3`; tests use no database

### Phase 1 checklist (completed 2026-12-07; evidence in §13)
- [x] Custom `User` (email login, no username) + `UserManager` created **before** the first migration
- [x] `AUTH_USER_MODEL = "accounts.User"` set in `base.py` before `makemigrations`
- [x] `User`, `InstructorProfile`, `UserPreferences`, `PasswordResetCode` implemented per §4.2
- [x] DB constraints: role/status valid, email lower-case, `is_staff ⇔ admin`, superuser ⇒ admin, `is_active ⇔ status=active`, preference ranges, reset-code single outcome and expiry > creation (each proven with a bypass-`save()` test)
- [x] Argon2id hashing (`argon2$argon2id$…` verified with the real hasher list) and password validators (weak, common, numeric, similar-to-email rejected)
- [x] `create_user` / `create_superuser` by email (normalised, case-insensitive, unique); contradictory superuser flags rejected; `createsuperuser --noinput` works with email
- [x] Case-insensitive `authenticate(email=…)`; pending/suspended users can't authenticate
- [x] `UserPreferences` auto-created for every user (incl. superusers) with the UI defaults; `InstructorProfile` auto-created for instructors (incl. later promotion); no duplicates
- [x] `session_version` in the session hash: a bump logs out all of that user's sessions, other users unaffected; password change also invalidates
- [x] Reset codes stored only as HMAC-SHA256, `matches()` constant-time, `is_usable` rules (used / invalidated / 5 attempts / expired)
- [x] Models registered in Django admin (`/django-admin/`): email login, user add/change with inlines, reset codes read-only, hash never shown; non-staff refused
- [x] Initial migrations applied only after all of the above; `makemigrations --check` → "No changes detected"
- [x] End-to-end on the real DB: `createsuperuser` → Argon2id → admin login by email via `runserver` → wrong password refused → temporary user deleted
- [x] All 83 tests pass; dev `check` and prod `check --deploy` clean; no frontend file changed

### Phase 2 checklist (completed 2026-12-07; evidence in §13)
- [x] **U11 reviewed:** the Phase 1 override was Django's *private* `_get_session_auth_hash()`. Replaced by overrides of the two **public** methods Django calls by name (`get_session_auth_hash()`, `get_session_auth_fallback_hash()`) with our own helper; test proves the private method is untouched and secret-key rotation still works
- [x] **U12 reviewed:** LMS admin, Django staff and Django superuser separated (privilege model in §2.4); migration `0002_privilege_constraints`; no automatic staff/superuser; only superusers edit privilege fields in Django admin
- [x] CSRF-protected login, registration, logout, forgot and reset (`csrf_protect`); tested with CSRF-enforcing clients (no token → JSON 403, nobody logged in, no user created, no email sent)
- [x] Email-based, case-insensitive authentication; generic error for wrong password and unknown email (identical responses)
- [x] Student registration → active student, signed in, `/student/dashboard.html`
- [x] Instructor registration → pending instructor with profile, **no** session, "application submitted", back to login; login refused with the approval message
- [x] Admin role cannot be registered
- [x] Login redirect follows the **server-side** role (login-page role radio ignored, D3); pending/suspended refused only after a correct password
- [x] Logout destroys the server-side session (replayed old cookie → 401)
- [x] Password change keeps the current session (rotated) and ends all other sessions; password reset ends **all** sessions (`session_version` bump)
- [x] Forgot/reset: HMAC-stored 6-digit code, 15 min, single use, newer code invalidates older ones, 5 wrong attempts burn the code, enumeration-safe responses, weak password doesn't consume the code
- [x] Rate limiting (IP + email scopes) and account lockout (5 failures / 15 min, identical for unknown emails)
- [x] Suspended/pending accounts: refused at login; existing sessions of a suspended user die on the next request (version bump + `ActiveAccountMiddleware` flush)
- [x] Safe redirects: 20 malicious/foreign `next` values fall back to the dashboard; valid same-role pages and public pages kept
- [x] Server-side page guards for `student/`, `instructor/`, `admin/` (anonymous → `login.html?next=`; wrong role → own dashboard; `Cache-Control: private`)
- [x] Frontend connected: login, register, forgot-password, reset-password, logout, dashboard shell (real user), public navbar login state; server field errors shown in the existing `.invalid-feedback` elements
- [x] **Design preserved:** no HTML/CSS changed (only `js/main.js`, `js/dashboard.js`, `js/pages/auth.js`); 18 page/viewport screenshots vs the original commit: 9 pixel-identical, the rest differ by ≤ 121 isolated anti-aliasing pixels (≤ 0.012 %, max 14/255; same-server comparison max 1–4/255), no layout or colour change
- [x] Real-database E2E in headless Chromium: **23/23**; test accounts removed afterwards
- [x] All 142 tests pass; dev `check`, prod `check --deploy`, `makemigrations --check` clean; JS syntax check OK

### Phase 3 checklist (completed 2026-12-07; evidence in §13)
- [x] `PlatformSettings` singleton with **secure defaults** (row created by migration; a second row is impossible; cannot be deleted)
- [x] Validation: API field errors for 15 invalid inputs, unknown fields rejected (no silent no-op), domain normalisation, GET → PATCH round-trip of every field; DB constraints reject insecure values even via raw `update()`
- [x] Not-yet-built protections (email verification, staff 2FA) default off and cannot be switched on (API, Django admin, DB)
- [x] SMTP password never stored, never returned, rejected if sent
- [x] Permissions: settings and audit API = active LMS admins only; anonymous 401; students/instructors 403 and nothing changes; Django flags alone grant nothing; PATCH requires CSRF; only GET/PATCH (settings) and GET (audit) exist
- [x] Settings take effect: min password length, sign-ups closed, allowed domains, instructor approval off, lockout off, inactivity timeout (non-remembered sessions only), maintenance mode
- [x] Maintenance mode: non-admins get 503 (JSON / maintenance page) and are logged out; login page and assets stay up; non-admin login refused; admins keep working and can switch it off; registration and reset closed
- [x] `AuditLog` records who/what/when/target/IP/User-Agent for every auth event, every settings change, maintenance on/off, and Django-admin user changes (incl. privilege changes and admin-set passwords)
- [x] Append-only: model, queryset, Django admin (even superusers), API, **and DB triggers** (raw SQL `UPDATE`/`DELETE` rejected; verified on the real DB too)
- [x] Deleting a user leaves their audit records intact (actor snapshot, no FK)
- [x] Sensitive-data exclusion: redaction tested for 15 key spellings at any depth; full-flow scan finds no password, reset code, code hash, password hash, session cookie, CSRF token or `SECRET_KEY`; unknown-account login attempts don't store the typed email
- [x] Audit failures never break requests; refused registrations stay logged (no rollback)
- [x] Frontend design preserved: **no frontend file changed** in Phase 3; the 404 page now styled inside folders (server-side `<base href>`), pixel-identical to the root 404 page; maintenance page = the 404 design with new texts (browser screenshot)
- [x] Regression: auth browser E2E 23/23 (on a throwaway DB copy); 184/184 tests; dev/prod checks clean; `makemigrations --check` clean

### Phase 4 checklist (completed 2026-12-07; evidence in §13)
- [x] Models `Category`, `Course`, `Module`, `Lesson`, `LessonResource`, `core.Testimonial` with DB constraints (price 0–500, status, level, colour, published ⇒ date, featured ⇒ published, rating 1–5, unique module/lesson order, resource file XOR url, unique titles) and PROTECT rules (category with courses, instructor with courses)
- [x] Counters (lessons, duration) recomputed from real lessons on save/delete; ratings/students honest (null/0 until Phases 7/12)
- [x] Public read API: categories (published counts), course list (published only, search by title/instructor/category, filters category/level/price/minRating/featured/instructor, 5 sorts, pagination 12/50), detail (**outline only, no lesson content**), related, instructors, testimonials, public stats; no emails exposed
- [x] Invalid filter values → 400 (never silently ignored)
- [x] Visibility: drafts are 404 for anonymous users, students and other instructors; visible (with status) to their instructor and LMS admins
- [x] **Write protection:** POST/PUT/PATCH/DELETE on every catalog endpoint → 405/404 for anonymous, student, owner instructor, other instructor and admin, with the DB unchanged; students and instructors can't open Django admin
- [x] Ownership rule for later write endpoints (`can_manage_course`, `IsCourseOwnerOrPlatformAdmin` on course/module/lesson): owner or active LMS admin only; other instructors, students, pending and suspended accounts refused
- [x] **Separate demo database:** `config.settings.demo` → `backend/demo_data/`; `seed_demo` refuses the real DB (both checks verified against the real settings and a simulated misconfiguration); seeded 17 users, 8 categories, 14 courses (prototype ids), 56 modules, 237 lessons, 4 resources, 3 testimonials; second run creates nothing (idempotent)
- [x] Private files: seeded resources have random names, no public URL (`url()` raises), are readable by server code; tests write files to a temporary folder only
- [x] Real DB: migrations applied (schema only); **zero** catalog/demo rows; `student@edunova.so` untouched (U15)
- [x] No frontend file changed (connecting the pages is Phase 5)
- [x] 216/216 tests; dev, demo and prod (`--deploy`) checks clean; `makemigrations --check` clean; live API smoke test on the demo DB

### Phase 5 checklist (completed 2026-12-07; evidence in §13)
- [x] **Home:** categories (real published counts), featured courses ("All" = featured; category tabs fetched per tab with skeleton), instructors (top 4), testimonials, counters and hero "active learners" from `/stats/public/`, footer categories from the API
- [x] **Catalog:** server-side search (debounced), category/level/price/rating filters, 5 sorts, pagination (6/page), filter chips, "Clear all", `?q=`/`?category=` prefill; stale responses ignored
- [x] **Course details:** hero, breadcrumb, objectives, requirements, long description, curriculum outline (modules, lessons, preview flags, durations), instructor box (real stats, bio/expertise), enroll card (real price, hours, lessons, language, quizzes), related courses, page title; owner/admin see a status badge on unpublished courses
- [x] **Global search** (dashboards) uses the API
- [x] **No prototype sample data** in the connected page scripts (guarded by a test); shared helpers work with API objects and with prototype objects (dashboards keep prototype data until their phases)
- [x] **Honest values:** rating "—" (cards, hero, instructor box, big rating), 0 students/0 reviews, hours and lesson counts from real lessons, satisfaction "—", no prototype numbers (25,000 / 220+ / 94% / 3,240 …), no sample reviews, no invented instructor sentence, **no fake "44% off" discount** (U38)
- [x] **States:** skeletons while loading; empty states (no categories/courses/instructors/testimonials/results, no reviews, empty curriculum); error states with "Try again" (each home section, catalog, details); non-numeric/missing/unknown/unpublished course id → 404 page; API failure on details → error, not 404
- [x] **Security:** every API string escaped (XSS course title/subtitle/objective rendered as text, nothing executed, on all three pages); no private lesson content, video URLs or materials in any page or response (browser scan + API tests)
- [x] **Design preserved:** no CSS change; HTML change = one `id` attribute (`requirementsList`); home and catalog full-page heights identical to the original at desktop and phone width; side-by-side review of all pages
- [x] Tests: 8 new Django tests (frontend–API contract, source guards); browser `public_pages_e2e.mjs` 53/53; auth regression 23/23; empty-catalog check on a copy of the real DB
- [x] Real database untouched (all browser runs on throwaway copies)

### Phase 6 checklist (completed 2026-12-08; evidence in §13)
- [x] **U37:** hero badge = real new-course count, CTA = real free-course count, register page = real course count, hero card = real featured course; "thousands of students" reworded (EN + SO), "Trusted by universities" row removed, static fallbacks neutral ("—") — no invented numbers
- [x] **U38:** real price only (no discount code exists anywhere)
- [x] Course create (draft) / edit: category, short & long description, objectives, requirements, price, level, language, colour, icon, thumbnail; validation mirrors the builder (title 10–120, short description 30–300, price 0–500, …)
- [x] Instructors manage **only their own** courses; LMS admins manage **all** (and must name an active instructor when creating); students/pending → 403, anonymous → 401
- [x] Statuses draft / pending / published / rejected (+ archived) with validated transitions (409 otherwise), approval decisions with reason + message, "approval off" setting publishes directly, audit record + signal per transition
- [x] Unpublished courses invisible to the public (draft, pending, rejected, archived → 404; tested after every transition)
- [x] Modules and lessons: create, edit, delete, reorder; lessons move within their course; atomic curriculum PUT; counters + "Updated" date maintained
- [x] Lesson types, previews, durations (builder formats), https video links; private learning materials (files or https links)
- [x] **Upload security:** thumbnails re-encoded by Pillow (EXIF/GPS stripped, resized), format/size/pixel limits, decompression bomb rejected before decoding, SVG/GIF/fakes rejected, random names, served only from public media; materials checked by **content** (PDF magic, real ZIP/Office, real images, UTF-8 text), 25 MB, 20 per lesson, private storage without URL, file removed when its row is deleted
- [x] **Crafted requests:** every endpoint returns 404 for another instructor's course/module/lesson/material (21 cases, DB unchanged); foreign or cross-course ids inside a curriculum PUT → 404 and nothing changes; lessons can't be moved into foreign modules; ownership can't be reassigned; status/featured/counters can't be patched; instructors can't approve/reject; reorder rejects foreign/missing/duplicate ids
- [x] Design preserved: instructor course table and builder look identical (side-by-side); only JS changes + the U37 text edits the owner approved
- [x] Frontend connected: `instructor/courses.html` (table, filter, edit modal, duplicate, unpublish, delete) and `create-course.html` steps 1, 2, 5 (create on step 1, atomic curriculum on step 2, thumbnail upload, autosave, submit; steps 3/4 honestly marked "not available yet")
- [x] Demo DB only: workflow-state courses seeded (1 draft, 3 pending); real DB: schema migrations only (0 courses, triggers intact)
- [x] 266/266 tests; browser E2E instructor 23/23, public pages 59/59 (incl. 6 U37 checks), auth 23/23; dev/demo/prod checks clean

### Phase 7 checklist (completed 2026-12-08; evidence in §13)
- [x] Enrollment in **published** courses only (draft/pending/rejected/archived/unknown → 404); active students only (instructors/admins 403, anonymous/suspended 401)
- [x] Duplicates prevented: API 409 + DB unique constraint (IntegrityError tested); a concurrent double-click can't create a second row or purchase
- [x] Prices respected: free → `free`; paid → simulated purchase with the list price and platform currency, confirmed in a dialog that says no money is charged; price changed since the page loaded → 409; **no payment processing**, nothing reported as revenue
- [x] Learning page (`learning.html?course=&lesson=`): real curriculum, lesson text and takeaways, materials, approved video embeds in the existing player box, previous/next, mark complete, notes, lesson bookmark; Q&A honest empty state (Phase 10)
- [x] Enrolled students open every lesson; visitors only explicit free previews (course page "Preview" → modal); previews never include materials or record progress
- [x] Private content protected: lesson body/video/materials never in public responses; stored video links never echoed (server-built embed URLs only); downloads permission-checked attachments with `no-store`/`nosniff`/`sandbox`; private files have no URL
- [x] Completion and progress: idempotent completion, percentages, course completion (stays completed when lessons are added), recalculation on lesson add/remove, resume point, study time with anti-inflation caps
- [x] Resume learning: "Continue" (My Courses, dashboard), sidebar "Continue Learning" (most recent course), course page "Continue learning", reopening a course resumes at the last lesson
- [x] Privacy between students: notes, enrollments, progress and bookmarks are scoped to the owner (other ids → 404/empty), tested in the API and the browser
- [x] Suspended/unauthorised users: suspended session → 401 on every learning endpoint (tested); logged-out learning page → login
- [x] Pages connected without redesign: course details (enroll/continue/preview), learning, My Courses, Bookmarks, dashboard "Continue learning" + "Progress by course", course bookmarks everywhere (server-side). Side-by-side screenshots desktop + phone; **no HTML or CSS change**
- [x] U33: YouTube/Vimeo https links only (model, API, builder modal); embed URLs rebuilt from the id; iframe pattern-checked, sandboxed, `strict-origin-when-cross-origin` referrer
- [x] U43 and U44 planned and assigned (Phase 11, Phase 14)
- [x] Demo DB only: 25 enrollments (progress produced by completing lessons), 18 simulated purchases, notes, bookmarks, study days; real DB: schema only
- [x] 300/300 tests; browser learning 42/42 + regressions instructor 24/24, public 59/59, auth 23/23; dev/demo/prod checks clean

### Phase 8 checklist (completed 2026-12-08; evidence in §13)
- [x] Quiz create/edit for the course's instructor and LMS admins only (other instructors 404, students 403, pending instructors 403); validation with question-level errors; audit entries
- [x] Placement: course + optional module + optional lesson (same course, one quiz per lesson, wrong ids 400); builder step 3 "Attach to module" loads/saves that module's quiz
- [x] Question types: multiple choice (single answer) + true/false; choices, exactly one correct (DB constraint), points, explanations, order (kept on edit; ids keep identity)
- [x] Settings: active flag, availability window, attempt limit (or unlimited), time limit, pass mark, shuffle, show answers
- [x] Students take quizzes in the existing `student/quiz.html` (list, intro, run, result, review) and reach them from the learning page ("Take quiz" / "Take module quiz" / "Review quiz")
- [x] Auto-grading (points-weighted, unanswered = incorrect, exact decimals); passing completes the quiz lesson (U56)
- [x] Attempts stored with answers, flags, score, correct/incorrect counts, points, pass/fail, status, start/deadline/submit times, time taken
- [x] Attempt limits and access enforced server-side (crafted start → 409; not enrolled → 403; unpublished course → 404; archived course: enrolled students keep access, owner decision)
- [x] Students see only their own attempts (others → 404 for GET/PATCH/submit)
- [x] **History:** per-attempt snapshot of questions, choices, key, explanations, points, pass mark, time limit; editing/deleting questions or changing the pass mark leaves old scores and reviews unchanged (tests + browser)
- [x] Interrupted attempts resume (answers + flags autosaved); expiry server-side (lazy + management command); duplicate submits idempotent; concurrent start/submit safe (DB constraint + row locks)
- [x] No correct answers or explanations before submission; after it only when `show_answers` is on
- [x] Frontend connected without redesign: JS only + 10 `id` attributes in `student/quiz.html`; **no CSS change**
- [x] Demo DB only: 2 quizzes on course 1 (18 questions) + 3 attempts made through the services; real DB: schema only
- [x] 349/349 tests (49 new); browser quiz 41/41 + regressions learning 42/42, instructor 24/24, public 59/59, auth 23/23; dev/demo/prod checks clean

### Phase 9 checklist (completed 2026-12-08; evidence in §13)
- [x] Assignment create/edit/delete for the course's instructor and LMS admins only (other instructors 404, students 403); validation with field errors; audit entries; delete with submissions → 409
- [x] Placement on course + optional module + optional assignment lesson (same course, one per lesson); builder step 4 loads/saves the module's assignment (autosave, publish, review checklist)
- [x] Instructions, private attachments, points, due date, late acceptance + penalty, max attempts, resubmission rules, submission type, file types, size limit, rubric (Σ = points), completion rule
- [x] Enrolled students submit (server drafts, text and/or files); not enrolled → 403; inactive/unpublished → 404; CSRF + throttles
- [x] Text, file and text+file submission types enforced at submit
- [x] Uploads validated by content (magic bytes / Office main part / UTF-8 text), extension group and size; zip-bomb guard; disguised files rejected (tests + browser)
- [x] Private storage only: no public URLs (storage `.url()` raises); downloads through permission-checked views with `nosniff`, sandbox CSP, `no-store`
- [x] Instructors review, download, give feedback, grade (score or rubric), regrade, waive the late penalty, request resubmission
- [x] Statuses (draft/submitted/graded/resubmission_requested/withdrawn + derived pending/overdue) and attempt history (attempts list + `GradeRecord` history) for both sides
- [x] Deadlines enforced server-side (closed after due when late work is off; resubmission deadline); **late penalty applied once (U25)**, frozen at submission
- [x] Students see only their own submissions, files and feedback (others → 404); drafts never shown to instructors
- [x] Instructors manage and grade only in their own courses (other courses → 404)
- [x] **History:** editing title/instructions/points/rubric/deadline/penalty leaves old submissions, lateness and grades unchanged (snapshots; tests)
- [x] Lesson completion through the assignment (submit or pass rule); manual completion → 409 ("Submit/Pass the assignment to complete")
- [x] Frontend connected without redesign: JS only (student, instructor, builder, learning, dashboard badges, `main.js`); **no HTML or CSS change**; screenshots match the original layout
- [x] Demo DB only: 5 assignments + 5 submissions made through the services (files in demo media); real DB: schema only
- [x] 405/405 tests (56 new); browser assignment 43/43 + regressions quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23; dev/demo/prod checks clean

### Phase 10 checklist (completed 2026-12-08; evidence in §13)
- [x] `communication` app + migration (7 tables, constraints, indexes); imports only earlier apps (accounts, core, courses, learning, quizzes, assignments)
- [x] Announcements for one course or all of the instructor's courses (`target_courses` fixed at save time); only enrolled students receive them; priority normal/important; scheduled publishing with a required time zone offset (naive times → 400), ≤ 365 days ahead
- [x] Scheduled delivery happens exactly once (row claimed with a conditional `UPDATE` in the transaction, notifications `bulk_create(ignore_conflicts)` on the unique key); `publish_announcements` command + delivery when pages load
- [x] Optional announcement emails: one email per recipient, sent after commit, links from `DJANGO_SITE_URL`; mail errors log only the error type and count (test with a fake SMTP error holding a password/token: nothing secret in the log)
- [x] Notification service + receivers: new announcement, assignment graded/regraded, resubmission request, certificate earned (signal ready for Phase 12), course submitted (admins), course approved/rejected, new enrollment (instructor), new submission (instructor), Q&A question (instructor) and reply (author), new message, instructor application decision (Django admin)
- [x] Preferences respected (grades, announcements, deadlines, Q&A replies); inactive users skipped; the stored grading "notify" choice honoured (U71)
- [x] One notification per event: DB unique (recipient, key) + event keys; re-running signals, commands and the seeder adds nothing (tests)
- [x] Notifications API: pagination, unread filter, unread count summary, mark one / mark all read; only the owner's rows (others' ids → 404); `no-store`
- [x] Notification links are relative page paths only (server regex, DB check constraint, same rule in the page JS)
- [x] `send_deadline_reminders` (daily): 3-day and 1-day windows, days counted in the platform time zone, only students who can still submit, once per deadline and window (a moved deadline gets a new reminder), optional email
- [x] Q&A: enrolled students and course managers only (preview/outsiders 403/404), `qa_enabled` respected, questions, replies (instructor badge, "answered"), likes, delete own (manager moderation audited), instructor Q&A page
- [x] Messaging: students ↔ instructors who teach their published/archived courses only (others 404), conversations, read state, unread count; private to the two people
- [x] Throttles: announcements 20/h, Q&A posts 30/h, messages 30/h; audit `announcement.created/deleted`, `qa.removed`
- [x] Frontend connected without redesign: topbar bell, dashboard widget, notifications pages (D8, 3 roles), instructor announcements, students page roster + message modal, lesson Q&A, instructor Q&A page (D8); JS + 2 `id` attributes; **no CSS change**; screenshots match the original layout
- [x] Demo DB only: 4 announcements (1 scheduled), 3 Q&A threads, 1 conversation, notifications for earlier demo events (idempotent); real DB: schema only (0 rows)
- [x] 458/458 tests (53 new); browser communication 48/48 + regressions assignment 43/43, quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23; dev/demo/prod checks clean

### Phase 11 checklist (completed 2026-12-09; evidence in §13)
Owner decisions at the start (2026-12-09): **U43 course revisions are built in this phase** (as planned); the admin Settings page connects every switch/field that has a server setting, incl. maintenance mode, plus an audit-log view; logo upload, test email, clear cache and backup stay in Phase 14.
- [x] Non-admins get 403 on every admin endpoint (students/instructors tested per endpoint; anonymous 401)
- [x] A suspended user's existing session dies on the next request (test)
- [x] Duplicate email (any case) gives the field error the users page shows under the email input
- [x] Admin self-delete, self-suspend and self-demote blocked; admin accounts can't be deleted through the API; only superusers change privileged (Django-admin) accounts
- [x] Users: list/search/filter/paging, create + invitation, edit, role change (sessions end), suspend/activate, send reset, delete or anonymise (§4.12)
- [x] Instructor applications: approve / decline (decline = student account, U84), notified through the Phase 10 receivers
- [x] Approval queue (new courses + revisions) with review/diff, reject with reason/message, featured toggle, archive + notify enrolled students, categories CRUD (PROTECT → 409)
- [x] U43: students/public see the old content while a revision is pending (test); progress survives approval (lesson ids kept); crafted requests can't apply a revision; one open revision per course (DB constraint); classification tests for every field; conflicts shown; all audited
- [x] Settings page and maintenance mode connected (Phase 14 buttons disabled, U88); audit-log page (D8)
- [x] Everything audited; frontend connected without redesign (JS + 8 `id` attributes + 1 D8 page, no CSS); 49 new tests + browser test 53/53; demo data only in the demo DB, real DB schema only

### Phase 12 checklist (completed 2026-12-09; evidence in §13)
- [x] Certificates are issued exactly once: DB 1-1 + row lock + idempotent `issue()`; completion events, re-runs and the admin action never make a second one (tests)
- [x] Automatic issue follows the "Auto-issue certificates" setting; with it off, admins issue from Django admin (tests)
- [x] Codes are unique and non-sequential: `EDN-XXXX-XXXX` from `secrets` (Crockford base32), 500 generated codes unique, DB unique + format check (tests)
- [x] Verification exposes only `code, valid, studentName, courseTitle, hours, issuedAt, revoked`; unknown/malformed → identical 404; revoked → `valid: false`; anonymised → "Deleted user" (tests + browser)
- [x] A review requires an enrollment (409), students only (403/401), one per student (409 + DB unique) (tests + browser)
- [x] The rating cache is correct after create, edit, delete and Django-admin deletion; instructor rating is the weighted average (tests + browser)
- [x] The streak is correct across midnight in the platform time zone (Africa/Mogadishu fixtures at 23:59 / 00:01 and a lesson at 22:30 UTC = next local day) (tests)
- [x] Achievements: first lesson, 7-day streak, perfect score, fast learner, night owl (platform time), certified; idempotent, students only; XP derived from records (tests)
- [x] Frontend: progress page, certificate preview + copied verification link, course-details reviews + form, new `verify-certificate.html` (D8); JS + 9 `id` attributes, no CSS (browser + screenshots)
- [x] Demo DB seeded twice (idempotent); real DB migrated, schema only (0 rows)

### Phase 13 checklist (completed 2026-12-09; evidence in §13)
- [x] Gradebook matches hand-computed fixtures for every §4.10 case: both categories (76, 73), quizzes or assignments only (88), none (null), half-up rounding (72.5 → 73), overrides (77), clearing an override (back to 85), no-op saves, resubmission keeps the last grade (tests)
- [x] Gradebook API: atomic all-or-nothing saves, 409 for cells outside the course, validation 400s, every change audited, DB constraints (one item, 0–100, one override per item) (tests + browser: edit, save, reset, invalid input)
- [x] Dashboard numbers match fixtures: student (streak, XP, hours, quiz average, deadlines, activity), instructor (tiles, attention, grades 74/40, at-risk, average watch 40 min), admin (daily active users, reports) (tests + browser compares every tile with the API)
- [x] Instructors only see their own data: another instructor's course, student or gradebook → 404; students 403; admins 403 on instructor analytics; anonymous 401 (tests + browser)
- [x] CSV is valid UTF-8 with a BOM, CRLF, formula injection escaped, no-store, audited (`report.exported`) (tests + browser byte check)
- [x] No N+1 queries: query counts stay the same when more students/enrollments are added, for every dashboard, list, CSV and the gradebook (tests)
- [x] Revenue = real payments only (0); simulated sales only in separately named fields/columns (tests + browser)
- [x] Frontend: every hard-coded number on the student/instructor/admin dashboards, students, analytics, reports and gradebook replaced; JS + `id` attributes only, CSS identical (diff + screenshots)
- [x] Demo DB seeded twice (1 override, idempotent); real DB migrated, schema only (0 rows)

### Phase 14 checklist (completed 2026-12-10; evidence in §13)
- [x] Wrong current password rejected: password change, email change, account deletion (tests + browser)
- [x] A non-image avatar is rejected (text file named `.png`, SVG, tiny image); a real one is cropped square and re-encoded (tests + browser: 300×200 → 200×200)
- [x] Backup restorable: the backup file is opened with `sqlite3` and every table's row count equals the live database; integrity check; only the newest `BACKUP_KEEP` kept; never served over HTTP; admins only (tests + browser)
- [x] Setting changes take effect: email verification blocks unconfirmed sign-in, SMTP host/port/user from the settings page drive mail, site name / logo / default language reach every page through the session, cache clearing keeps rate limits (tests + browser)
- [x] Deletion anonymises (with history) or deletes (without), logs out every session, and the account can't sign in again; admins and course owners refused (tests + browser)
- [x] Email verification + email change by signed link, old address notified, forged/expired/used links refused (tests + browser through the console email)
- [x] Preferences sync: theme and language stored on the account and applied on another device; notification switches and weekly goal saved (tests + browser)
- [x] Instructor profile page (D8): headline, expertise, years of experience; real course/student counts (browser)
- [x] Admin settings fully wired: logo upload/remove, test email (honest "development mode" message), clear cache, backups, password-length `min` 8 (U22), late-penalty wording (U25) (tests + browser)
- [x] U44 materials editor: upload, link, rename, move, delete (existing confirm window); unsaved lesson → "Save the lesson first"; published course → staged for review with withdraw (tests + browser + screenshots)
- [x] Design: CSS identical to the original; no existing HTML changed; two new pages copy existing shells
- [x] Demo DB and real DB migrated (`core.0012`); real DB schema only (1 user, unchanged)

### Phase 15 checklist (completed 2026-12-10; evidence in §13)
- [x] Full suite green: **621/621** (27 new), coverage 95% (U125)
- [x] `check --deploy --fail-level WARNING` with production settings: no issues (only W021 silenced, U7); warns on purpose for a per-process cache (core.W001) or a report-only CSP (core.W002)
- [x] CSP tuned for jsDelivr and Google Fonts, no inline-script allowance; no violation on any page of any role through nginx (U120, U126)
- [x] Throttle review: forged `X-Forwarded-For` bug fixed (U118); general limits attached (U119); login limit holds across 3 gunicorn workers
- [x] Query review: 35 endpoints keep a flat query count as data grows (U124)
- [x] Logging (U121); `collect_frontend` + `deploy/` examples + README backend section (U122)
- [x] Manual E2E for each role: automated walkthrough on the production stack 63/63 + the 11 feature suites; checklist below for releases
- [x] No frontend file changed in Phase 15 (CSS identical to the original; HTML differs only by the earlier `id`s and U37 text)
- [x] This file says "Complete" (header, §10)

### Manual end-to-end checklist per role (release check, Phase 15)
Run on a **copy** of the demo data (or a staging copy), through the production setup (nginx + gunicorn + prod settings).
Automated equivalent: `production_walkthrough_e2e.mjs` plus the 11 feature suites (§10). Tick by hand before each release.

**Everyone (logged out)**
- [ ] `http://` redirects to `https://`; home, catalog (search, filters, paging), course details, certificate verification load with no console errors
- [ ] Register → confirmation email link (if verification is on) → sign in; wrong password shows the error; "forgot password" email code resets it
- [ ] A role page (e.g. `/student/dashboard.html`) sends you to sign in; `/api/docs/`, `/.env`, `/db.sqlite3`, `/backups/` give "not found"

**Student**
- [ ] Dashboard numbers, deadlines and weekly chart match what you did; streak card in the sidebar
- [ ] Enroll in a free course → learning page: video plays, lesson marked complete, note and bookmark saved, Q&A question posted
- [ ] Take a quiz (timer, answers kept on reload, submit, review); submit an assignment with a file, then see the grade and feedback
- [ ] Progress page: certificate after finishing a course, printable and verifiable by its code; leave a course review
- [ ] Notifications and announcements arrive; profile: photo upload, preferences (theme/language follow to another browser), password change, sign out

**Instructor**
- [ ] Create a course in the builder (modules, lessons, video, materials, quiz, assignment) → submit for review → see the admin decision
- [ ] Edit a published course → change goes to review; materials staged until approved
- [ ] Students page, gradebook (override a grade, reset it), CSV export opens in a spreadsheet with correct accents
- [ ] Review a submission (grade, feedback, ask for resubmission); answer a Q&A question; send an announcement (now and scheduled)
- [ ] Cannot open another instructor's course or students (gets "not found")

**Admin**
- [ ] Dashboard (daily active users, health), users (search, invite, suspend, reset, delete/anonymise), applications
- [ ] Course queue: approve and reject (with changes requested); categories; feature/archive
- [ ] Reports and CSV; audit log shows each action above
- [ ] Settings: site name and logo appear on every page; test email arrives; clear cache; create a backup (file appears in `BACKUP_DIR`, not downloadable); maintenance mode blocks non-admins and then turn it off
- [ ] Django admin (`/django-admin/`) opens for staff only

---

## 8. Files created / modified log

| Date | Phase | File | Action | Notes |
|---|---|---|---|---|
| 2026-12-07 | — | `BACKEND_PROGRESS.md` | created | Analysis, architecture, roadmap |
| 2026-12-07 | — | `BACKEND_PROGRESS.md` | rewritten | Revision 2: owner's 10 corrections; fixed the corrupted tracker |
| 2026-12-07 | 0 | `backend/.venv/` | created | Virtualenv (git-ignored) |
| 2026-12-07 | 0 | `.gitignore` (repo root) | created | Ignores `backend/.env`, `.venv`, `db.sqlite3*`, `media/`, `private_media/`, `backups/`, `staticfiles/`, `frontend_build/`, caches |
| 2026-12-07 | 0 | `backend/requirements.txt` | created | Full pinned tree (Django 5.2.19 …) |
| 2026-12-07 | 0 | `backend/.env.example` | created | Documented environment variables (committed) |
| 2026-12-07 | 0 | `backend/.env` | created | Dev values + generated 86-char `SECRET_KEY`; mode 600; git-ignored |
| 2026-12-07 | 0 | `backend/manage.py` | created | Default `config.settings.dev`; `manage.py test` → `config.settings.test` |
| 2026-12-07 | 0 | `backend/config/__init__.py`, `wsgi.py`, `asgi.py` | created | WSGI/ASGI default to prod settings |
| 2026-12-07 | 0 | `backend/config/settings/{__init__,base,dev,test,prod}.py` | created | Env loading, DRF/camelCase/spectacular, Argon2, security headers, storage paths; prod hard-fails on insecure config |
| 2026-12-07 | 0 | `backend/config/urls.py` | created | `/api/v1/`, docs (runtime switch), JSON 404 for `/api/*`, `/django-admin/`, frontend catch-all, handler404/500 |
| 2026-12-07 | 0 | `backend/apps/__init__.py`, `backend/apps/core/{__init__,apps,models,pagination,exceptions,frontend,views,urls}.py` | created | TimeStampedModel, StandardPagination, error format, frontend allowlist, health view |
| 2026-12-07 | 0 | `backend/apps/core/tests/{__init__,test_frontend,test_api,test_settings}.py` | created | 37 tests (no database) |
| 2026-12-07 | 0 | **Frontend files** | **none modified** | `git diff HEAD` on frontend paths is empty |
| 2026-12-07 | 1 | `backend/apps/accounts/{__init__,apps,managers,models,signals,admin}.py` | created | Custom User + manager, InstructorProfile, UserPreferences, PasswordResetCode, auto-create signals, admin |
| 2026-12-07 | 1 | `backend/apps/accounts/migrations/{__init__,0001_initial}.py` | created | First migration (generated after `AUTH_USER_MODEL` was set) |
| 2026-12-07 | 1 | `backend/apps/accounts/tests/{__init__,test_models,test_admin}.py` | created | 46 tests |
| 2026-12-07 | 1 | `backend/config/settings/base.py` | modified | `apps.accounts` in `INSTALLED_APPS`; `AUTH_USER_MODEL = "accounts.User"`; DB comment updated |
| 2026-12-07 | 1 | `backend/apps/core/tests/test_settings.py` | modified | Phase 0 "no user model yet" guard replaced by "custom user model configured" check |
| 2026-12-07 | 1 | `backend/db.sqlite3` | created by `migrate` | Real dev database (git-ignored, never served). Contains schema only, **0 users** |
| 2026-12-07 | 1 | **Frontend files** | **none modified** | `git diff HEAD` → 0 files |
| 2026-12-07 | 2 | `backend/apps/accounts/models.py` | modified | U11: public `get_session_auth_hash()` / `get_session_auth_fallback_hash()` overrides (private override removed); U12: new privilege constraints, privileges only removed automatically |
| 2026-12-07 | 2 | `backend/apps/accounts/managers.py` | modified | `create_user()` refuses `is_staff`/`is_superuser` |
| 2026-12-07 | 2 | `backend/apps/accounts/admin.py` | modified | Privilege fields editable by superusers only; fieldset texts explain the three levels |
| 2026-12-07 | 2 | `backend/apps/accounts/migrations/0002_privilege_constraints.py` | created | See §9 |
| 2026-12-07 | 2 | `backend/apps/accounts/{services,serializers,views,urls,throttles,emails,permissions,middleware}.py` | created | Auth API, business rules, rate limits, reset emails, role permissions, `ActiveAccountMiddleware` |
| 2026-12-07 | 2 | `backend/apps/accounts/tests/test_auth_api.py` | created | 43 API tests (CSRF-enforcing clients) |
| 2026-12-07 | 2 | `backend/apps/accounts/tests/{test_models,test_admin}.py` | modified | U11/U12 tests; Phase 1 expectations updated for the privilege model |
| 2026-12-07 | 2 | `backend/apps/core/{authentication,schema}.py` | created | `SessionAuthentication401`; OpenAPI extension for it |
| 2026-12-07 | 2 | `backend/apps/core/{frontend,views,exceptions,apps}.py` | modified | Page guards, `ROLE_DASHBOARDS`, `csrf_failure`, throttle message, schema registration |
| 2026-12-07 | 2 | `backend/apps/core/tests/{test_frontend,test_api}.py` | modified | Pages fetched as the right role; new `PageGuardTests`; 401 for anonymous API |
| 2026-12-07 | 2 | `backend/config/settings/{base,test}.py`, `backend/config/urls.py` | modified | Middleware, 401 auth class, throttle rates, lockout constants, 30-day remember-me, `CSRF_FAILURE_VIEW`, `CACHES`, `EMAIL_ASYNC`; `/api/v1/auth/` mounted; quieter test logs |
| 2026-12-07 | 2 | `backend/tools/browser/{cdp,screenshots,auth_e2e}.mjs` | created | Dependency-free headless-Chromium driver, screenshot capture, auth E2E scenario (dev tools; never served) |
| 2026-12-07 | 2 | **`js/main.js`** (frontend) | modified | `LMS.http` (CSRF, JSON errors, 401 → login), `LMS.safePath`, `LMS.session`/`LMS.boot`/`LMS.ready`, real auth functions in `LMS.api`, `LMS.forms.showErrors`, public navbar login state, scroll handler survives re-render, public logout |
| 2026-12-07 | 2 | **`js/dashboard.js`** (frontend) | modified | Shell renders after `LMS.ready` (real user); logout calls the API; "Switch demo role" hidden for real sessions |
| 2026-12-07 | 2 | **`js/pages/auth.js`** (frontend) | modified | Login/register/forgot/reset call the API; server field errors; email hand-off via `sessionStorage`/`?email=` |
| 2026-12-07 | 2 | **HTML / CSS** | **none modified** | `git diff --stat`: only the 3 JS files above |
| 2026-12-07 | 3 | `backend/apps/core/models.py` | modified | `PlatformSettings` (singleton, secure defaults, 8 constraints), `AuditLog` (append-only, actor snapshot) |
| 2026-12-07 | 3 | `backend/apps/core/{audit,services,signals,middleware,permissions,serializers,views_admin,admin_urls,admin}.py` | created | `audit()` + redaction, cached settings + diff/audit helper, cache invalidation, maintenance middleware, `IsPlatformAdmin`, settings/audit serializers + API, Django admin (settings change-only, audit read-only) |
| 2026-12-07 | 3 | `backend/apps/core/{frontend,views,apps}.py` | modified | `with_base_href()` (404 styling fix), `maintenance_page()`; 404 served with base href; signals registered |
| 2026-12-07 | 3 | `backend/apps/core/migrations/{0001_initial,0002_settings_row_and_audit_protection}.py` | created | See §9 |
| 2026-12-07 | 3 | `backend/apps/core/tests/{test_platform_settings,test_audit}.py` | created | 30 + 12 tests |
| 2026-12-07 | 3 | `backend/apps/core/tests/{test_frontend,test_settings}.py` | modified | 404 expectation includes base href; core-migration check |
| 2026-12-07 | 3 | `backend/apps/accounts/services.py` | rewritten | Audit records for all auth events; settings: lockout switch, sign-ups, domains, instructor approval, maintenance login refusal; session "remember"/"last activity" markers |
| 2026-12-07 | 3 | `backend/apps/accounts/{validators}.py` | created | `PlatformMinimumLengthValidator` (floor 8) |
| 2026-12-07 | 3 | `backend/apps/accounts/{middleware,views,admin,permissions}.py` | modified | `SessionIdleTimeoutMiddleware`; request passed for audit + logout audit; Django-admin user audit hooks; `IsPlatformAdmin` re-exported from core |
| 2026-12-07 | 3 | `backend/config/settings/base.py`, `backend/config/urls.py` | modified | Middleware (idle timeout, maintenance), settings-driven password validator; `/api/v1/admin/` mounted |
| 2026-12-07 | 3 | **Frontend files** | **none modified** | `git diff --stat` identical to Phase 2 (3 JS files) |
| 2026-12-07 | 4 | `backend/apps/courses/{__init__,apps,models,services,signals,permissions,serializers,filters,views,urls,admin,seed}.py` | created | Catalog app: models, counters, ownership rule, public read-only API, filters, Django admin, demo seeder |
| 2026-12-07 | 4 | `backend/apps/courses/migrations/0001_initial.py` | created | See §9 |
| 2026-12-07 | 4 | `backend/apps/courses/tests/test_catalog.py` | created | 31 tests |
| 2026-12-07 | 4 | `backend/apps/core/models.py` | modified | `Testimonial` |
| 2026-12-07 | 4 | `backend/apps/core/{storage,demo,seed}.py`, `backend/apps/core/management/commands/seed_demo.py` | created | Private storage (no URLs), demo-DB guard + helpers, testimonial seeder, `seed_demo` command |
| 2026-12-07 | 4 | `backend/apps/core/migrations/0003_testimonial.py` | created | See §9 |
| 2026-12-07 | 4 | `backend/apps/core/admin.py`, `backend/apps/core/tests/test_settings.py` | modified | Testimonial admin; storage-location tests (real settings + tests never use real folders) |
| 2026-12-07 | 4 | `backend/apps/accounts/seed.py` | created | Demo users (demo DB only) |
| 2026-12-07 | 4 | `backend/config/settings/demo.py` | created | Separate demo database and file folders |
| 2026-12-07 | 4 | `backend/config/settings/{base,test}.py`, `backend/config/urls.py` | modified | `apps.courses`; `COERCE_DECIMAL_TO_STRING=False`; `IS_DEMO_DATABASE`/`REAL_DATABASE_PATH`; test media in a temp folder; catalog routes |
| 2026-12-07 | 4 | `.gitignore` | modified | `backend/demo_data/` |
| 2026-12-07 | 4 | `backend/demo_data/` | created by `migrate`/`seed_demo` (demo settings) | demo.sqlite3, 3 private resource files, demo_credentials.txt (mode 600); git-ignored |
| 2026-12-07 | 4 | **Frontend files** | **none modified** | `git diff --stat` identical to Phase 2 |
| 2026-12-07 | 5 | **`js/main.js`** (frontend) | modified | `LMS.catalog` + `LMS.catalogCategory()`; `LMS.boot()` also loads real categories; real `LMS.api.getCourses/getCourse/getRelatedCourses/getInstructors/getTestimonials/getPublicStats` (prototype `getCourses/getCourse` removed); `LMS.ui.ratingText()`; `stars()` handles null; `thumb()`/`courseCard()` read API fields (fallback for dashboard prototype objects) and escape all text; `avatar()`/`level()` escape; footer uses real categories (re-rendered when loaded) |
| 2026-12-07 | 5 | **`js/pages/home.js`** (frontend) | rewritten | API data for every section; per-section loading/empty/error states; honest counters; hero learners count |
| 2026-12-07 | 5 | **`js/pages/catalog.js`** (frontend) | rewritten | Server-side search/filters/sort/pagination; request sequencing; error state with retry |
| 2026-12-07 | 5 | **`js/pages/course-details.js`** (frontend) | rewritten | API detail + related; honest ratings/reviews; 404 vs error handling; enroll placeholder (Phase 7); status badge for owners |
| 2026-12-07 | 5 | **`js/dashboard.js`** (frontend) | modified | Global search uses the API (debounced, stale-safe, escaped) |
| 2026-12-07 | 5 | **`course-details.html`** (frontend) | modified | **One attribute:** `id="requirementsList"` on the existing Requirements `<ul>` |
| 2026-12-07 | 5 | `backend/apps/accounts/seed.py` | modified | Demo instructor bios (demo DB re-seeded: bios only) |
| 2026-12-07 | 5 | `backend/config/settings/demo.py` | modified | Optional `DEMO_DB_PATH` (throwaway copies for browser tests) |
| 2026-12-07 | 5 | `backend/apps/courses/tests/test_frontend_contract.py` | created | 8 tests: frontend–API contract + source guards |
| 2026-12-07 | 5 | `backend/tools/browser/public_pages_e2e.mjs` | created | 53-check browser test for home, catalog, course details, global search |
| 2026-12-07 | 5 | **CSS** | **none modified** | |
| 2026-12-08 | 6 | **`index.html`** (frontend, owner-approved U37) | modified | Hero badge text → `<span id="heroEyebrow">` (filled with real counts); "25,000+" → "—" fallback; "Join thousands of students" reworded; hero card fallbacks neutral (labels "Lessons / Hours / Quizzes"); **"Trusted by … universities" row removed**; CTA `id="ctaText"` without "30+" |
| 2026-12-08 | 6 | **`register.html`** (frontend, U37) | modified | "220+ courses" → `id="courseCountClaim"` (real count) |
| 2026-12-08 | 6 | **`js/i18n.js`** (frontend, U37) | modified | `home.heroLead` EN + SO without "thousands" (SO wording needs native review, U3) |
| 2026-12-08 | 6 | **`js/pages/home.js`**, **`js/pages/auth.js`** (frontend) | modified | Fill U37 values from `/stats/public/` and the first featured course |
| 2026-12-08 | 6 | **`js/main.js`** (frontend) | modified | `LMS.ui.thumbImage()` (pattern-checked `/media/` URL) used by `thumb()` |
| 2026-12-08 | 6 | **`js/pages/instructor.js`** (frontend) | modified | `courses()` rewritten on `/manage/courses/` (table, filter, edit modal + status, duplicate, unpublish, delete) |
| 2026-12-08 | 6 | **`js/pages/course-builder.js`** (frontend) | modified | Real categories; `?edit=<id>` loads the course; saves on step changes + queued autosave; atomic curriculum save that never drops concurrent edits; thumbnail upload; submit; steps 3/4 non-blocking and labelled |
| 2026-12-08 | 6 | `backend/apps/courses/{workflow,uploads,serializers_manage,views_manage,manage_urls}.py` | created | Management rules, upload validation, API |
| 2026-12-08 | 6 | `backend/apps/courses/{models,signals,seed,views}.py` | modified | `CourseReviewDecision`, `original_name`; file-cleanup signals; workflow-state demo courses; stats `newCoursesThisMonth`/`freeCourses` |
| 2026-12-08 | 6 | `backend/apps/core/{models,views}.py`, `backend/config/{urls.py,settings/base.py,settings/prod.py}` | modified | Course audit actions; `public_media` view; `/api/v1/manage/` and `/media/`; `SERVE_PUBLIC_MEDIA`; `ENUM_NAME_OVERRIDES` |
| 2026-12-08 | 6 | `backend/apps/courses/migrations/0002_…`, `backend/apps/core/migrations/0004_alter_auditlog_action.py` | created | See §9 |
| 2026-12-08 | 6 | `backend/apps/courses/tests/test_manage.py` (39), `test_frontend_contract.py` (+3), `test_catalog.py` (updated counts/stats) | created/modified | |
| 2026-12-08 | 6 | `backend/tools/browser/{cdp.mjs (setFiles), instructor_e2e.mjs, public_pages_e2e.mjs (+U37 checks)}` | created/modified | |
| 2026-12-08 | 6 | **CSS** | **none modified** | |
| 2026-12-08 | 7 | **`js/main.js`** (frontend) | modified | Learning API client (+ `put`/`del`), course bookmarks on the server (`LMS.bookmarks` load/sync, no localStorage, students only), `LMS.timeAgo`, `LMS.ui.videoEmbed` (approved embed patterns only, sandboxed iframe) |
| 2026-12-08 | 7 | **`js/pages/learning.js`** (frontend) | rewritten | API-backed learning page: curriculum, lesson content, YouTube/Vimeo player driven by the existing controls (postMessage, origin-checked), completion, heartbeat, notes, lesson bookmark, materials, honest Q&A/empty/error states |
| 2026-12-08 | 7 | **`js/pages/course-details.js`** (frontend) | modified | Real enroll (simulated-purchase confirmation for paid courses), "Continue learning" when enrolled, free-preview modal |
| 2026-12-08 | 7 | **`js/pages/student.js`** (frontend) | modified | My Courses and Bookmarks from the API; dashboard "Continue learning" + "Progress by course" from real enrollments; progress page keeps prototype data until Phase 12 (`prototypeEnrollments`) |
| 2026-12-08 | 7 | **`js/pages/course-builder.js`** (frontend) | modified | Lesson modal refuses non-YouTube/Vimeo links with a clear message (U33) |
| 2026-12-08 | 7 | `backend/apps/learning/{apps,models,services,signals,serializers,views,urls,admin,seed}.py`, `tests/test_learning.py` (30) | created | Phase 7 app |
| 2026-12-08 | 7 | `backend/apps/courses/{video.py (new), models.py, serializers_manage.py, workflow.py, seed.py}` | created/modified | Approved video providers; delete rule checks enrollments; demo video links removed |
| 2026-12-08 | 7 | `backend/apps/core/{models.py, management/commands/seed_demo.py}`, `backend/config/{urls.py, settings/base.py, settings/demo.py}` | modified | Audit actions; learning seeder; `/api/v1/learn/`; `apps.learning`; throttles `enroll`/`progress`; SQLite `IMMEDIATE` transactions + 20 s timeout |
| 2026-12-08 | 7 | `backend/apps/core/tests/{test_api.py, test_frontend.py}` | modified | 5 request-making classes `SimpleTestCase` → `TestCase` (they read PlatformSettings; passed only by test order, U59) |
| 2026-12-08 | 7 | `backend/apps/courses/tests/{test_manage.py, test_frontend_contract.py (+4)}` | modified | `.mp4` link → YouTube (U33); learning-page source guards |
| 2026-12-08 | 7 | `backend/tools/browser/{learning_e2e.mjs (new), instructor_e2e.mjs}` | created/modified | Phase 7 browser test; instructor test uses a YouTube link + checks the modal refusal |
| 2026-12-08 | 7 | **HTML / CSS** | **none modified** | |
| 2026-12-08 | 8 | `backend/apps/quizzes/{apps,models,services,serializers,views,learn_urls,manage_urls,signals,admin,seed}.py`, `management/commands/expire_quiz_attempts.py`, `migrations/0001_initial.py` | created | Phase 8 app |
| 2026-12-08 | 8 | `backend/apps/quizzes/tests/{test_quizzes.py (43), test_frontend_contract.py (6)}` | created | Authoring, attempts, deadlines, history, access, concurrency/DB constraints, lesson completion, demo seed; API contract + source guards |
| 2026-12-08 | 8 | `backend/apps/courses/workflow.py` | modified | `course_duplicated` signal (quizzes copied on duplicate) |
| 2026-12-08 | 8 | `backend/apps/learning/{services.py, views.py}` | modified | `manual_completion_guards` registry; "complete" → 409 when a guard refuses (U56) |
| 2026-12-08 | 8 | `backend/apps/core/{models.py, migrations/0006_alter_auditlog_action.py, management/commands/seed_demo.py}`, `backend/config/{urls.py, settings/base.py}` | modified | Quiz audit actions; quiz seeder; `/learn/` + `/manage/` quiz routes; `apps.quizzes`; throttles; enum name overrides |
| 2026-12-08 | 8 | `backend/tools/browser/quiz_e2e.mjs` | created | Phase 8 browser test (41 checks) |
| 2026-12-08 | 8 | **`js/quiz.js`** (frontend) | rewritten | Quiz list, intro, run (server timer, autosave, resume, flags), result, review from the API; text escaped (backticks → `<code>`) |
| 2026-12-08 | 8 | **`js/main.js`**, **`js/pages/learning.js`**, **`js/pages/course-builder.js`** (frontend) | modified | Quiz API helpers; learning-page quiz link + "Pass the quiz to complete"; builder step 3 loads/saves quizzes (autosave, publish, review checklist) |
| 2026-12-08 | 8 | **`student/quiz.html`** | `id` attributes only (10) | `bcCourse`, `bcQuiz`, `quizSubtitle`, `infoPass`, `infoAttempts`, `instructionsTitle`, `timerRule`, `runTitle`, `continueCourse`, `reviewTitle`; no markup/class/text change. **No CSS change** |
| 2026-12-08 | 9 | `backend/apps/assignments/{__init__,apps,models,services,serializers,views,learn_urls,manage_urls,signals,admin,seed}.py`, `migrations/0001_initial.py` | created | Phase 9 app |
| 2026-12-08 | 9 | `backend/apps/assignments/tests/{test_assignments.py (50), test_frontend_contract.py (6)}` | created | Authoring, submissions, attempt rules, grading, history, privacy/access, lesson completion, concurrency/DB constraints, demo seed; API contract + source guards |
| 2026-12-08 | 9 | `backend/apps/courses/uploads.py` | modified | `validate_upload()` (shared): content check incl. Office main part, zip-bomb guard; `process_resource` uses it |
| 2026-12-08 | 9 | `backend/apps/courses/tests/test_manage.py` | modified | Office fixture now a real-shaped .pptx (`ppt/presentation.xml`) |
| 2026-12-08 | 9 | `backend/apps/core/{models.py, migrations/0007_alter_auditlog_action.py, management/commands/seed_demo.py}`, `backend/config/{urls.py, settings/base.py, settings/demo.py}` | modified | 5 audit actions; assignment seeder; `/learn/` + `/manage/` routes; `apps.assignments`, throttles, `SubmissionTypeEnum`; optional `DEMO_MEDIA_DIR` for throwaway copies |
| 2026-12-08 | 9 | `backend/tools/browser/assignment_e2e.mjs` | created | Phase 9 browser test (43 checks) |
| 2026-12-08 | 9 | `backend/tools/browser/instructor_e2e.mjs` | modified | Review checklist text now "No quizzes yet (optional)" / "No assignments yet (optional)" |
| 2026-12-08 | 9 | **`js/main.js`** (frontend) | modified | `LMS.http.upload`, `LMS.letterGrade`, 14 assignment API helpers |
| 2026-12-08 | 9 | **`js/pages/student.js`** (frontend) | modified | `assignmentsPage()` on the API: list/filter, detail, drafts, uploads, submit, withdraw, graded view, attempt history; text escaped; download links pattern-checked |
| 2026-12-08 | 9 | **`js/pages/instructor.js`** (frontend) | modified | `assignments()` on the API: submissions table (prototype date format), review modal (grade, waive penalty, feedback, resubmission, history); gradebook unchanged (Phase 13) |
| 2026-12-08 | 9 | **`js/pages/course-builder.js`**, **`js/pages/learning.js`**, **`js/dashboard.js`** (frontend) | modified | Builder step 4 load/save/validate/autosave; learning-page assignment links + "Submit/Pass the assignment to complete"; live sidebar badges (`data-live-badge`, hidden at 0) |
| 2026-12-08 | 9 | **HTML / CSS** | **none modified** | |
| 2026-12-08 | 10 | `backend/apps/communication/{__init__,apps,models,services,emails,receivers,serializers,views,urls,learn_urls,manage_urls,admin,seed}.py`, `management/commands/{send_deadline_reminders,publish_announcements}.py`, `migrations/0001_initial.py` | created | Phase 10 app |
| 2026-12-08 | 10 | `backend/apps/communication/tests/{test_communication.py (46), test_frontend_contract.py (6)}` | created | Notification service/API, events, announcements (targeting, scheduling, time zones, email), deadline reminders, Q&A, messages, email safety, demo seed; API contract + source guards |
| 2026-12-08 | 10 | `backend/apps/accounts/{services.py, admin.py}` | modified | Signal `instructor_application_decided`; the Django admin sends it when a pending instructor becomes active (approved) or suspended (declined) |
| 2026-12-08 | 10 | `backend/apps/learning/services.py` | modified | Signal `certificate_earned` (sent by Phase 12) |
| 2026-12-08 | 10 | `backend/apps/courses/workflow.py` | modified | `course_approved` now also carries the review `decision` (None when approval is switched off) |
| 2026-12-08 | 10 | `backend/apps/assignments/tests/test_assignments.py` | modified | +1 test: regrading a late submission never applies the penalty again (owner decision U25) |
| 2026-12-08 | 10 | `backend/apps/core/{models.py, migrations/0008_alter_auditlog_action.py, management/commands/seed_demo.py, tests/test_frontend.py}`, `backend/config/{urls.py, settings/base.py}` | modified | 3 audit actions; communication seeder; routes (`/api/v1/notifications|messages|qa/`, `/learn/announcements/`, `/manage/announcements/`); `apps.communication`, 3 throttles, `DJANGO_SITE_URL`, enum names; page-count test names the 4 D8 pages |
| 2026-12-08 | 10 | `backend/tools/browser/communication_e2e.mjs` | created | Phase 10 browser test (48 checks) |
| 2026-12-08 | 10 | **`js/main.js`** (frontend) | modified | 22 communication API helpers |
| 2026-12-08 | 10 | **`js/dashboard.js`** (frontend) | modified | Topbar bell from the server (latest 8, unread dot, mark one/all read, "View all" → notifications.html); `LMS.notify` (escaped text, link rule = server rule); `LMS.qa` (shared Q&A thread rendering: likes, replies, deletes) |
| 2026-12-08 | 10 | **`js/pages/notifications.js`** (frontend, new) | created | Notifications page: paginated list, unread filter, mark all read, announcement view, conversations + reply |
| 2026-12-08 | 10 | **`js/pages/student.js`**, **`js/pages/learning.js`** (frontend) | modified | Dashboard notifications widget from the server; lesson Q&A (ask, like, reply, delete; `#qa` opens the tab) |
| 2026-12-08 | 10 | **`js/pages/instructor.js`** (frontend) | modified | Announcements on the API (course list, priority, schedule options, email, reads, delete); students page = real enrolled students + message modal + safe CSV; dashboard unanswered-question count; Q&A page logic |
| 2026-12-08 | 10 | **`student/dashboard.html`**, **`instructor/dashboard.html`** | `id` attribute only (1 each) | `notifNew` on the "3 new" badge; `qaAttention` on the "unanswered questions" row. No markup/class/text change |
| 2026-12-08 | 10 | **`student/notifications.html`**, **`instructor/notifications.html`**, **`admin/notifications.html`**, **`instructor/questions.html`** (new, D8) | created | Copied page shell (same head, sidebar, topbar, footer, scripts), existing classes only (`el-card`, `table-card`, `table-toolbar`, `list-row`, `qa-item`, modal). **No CSS change** |

| 2026-12-09 | 11 | `backend/apps/core/models.py` + `migrations/0009_alter_auditlog_action.py` | modified/created | 16 admin/course/revision audit actions (choices only) |
| 2026-12-09 | 11 | `backend/apps/accounts/{services_admin,serializers_admin,views_admin,admin_urls}.py` | created | Users CRUD, summary, send reset, delete/anonymise, instructor applications; guards (self, admin targets, privileged accounts, course owners) |
| 2026-12-09 | 11 | `backend/apps/accounts/emails.py` | modified | `send_invitation` (link to the forgot-password page with the email filled in) |
| 2026-12-09 | 11 | `backend/apps/courses/models.py` + `migrations/0004_course_content_version_courserevision_and_more.py` | modified/created | `CourseRevision`, `Course.content_version`, `CourseReviewDecision.revision` |
| 2026-12-09 | 11 | `backend/apps/courses/revisions.py` | created | U43: classification, proposals, working copy, submit/withdraw/discard, diff, conflicts, approve/reject |
| 2026-12-09 | 11 | `backend/apps/courses/{workflow,views_manage,manage_urls}.py` | modified | `check_curriculum` extracted; pending revision locks editing; unpublish/archive handle revisions; `set_featured`; `course_archived` signal; revision-aware PATCH/thumbnail/curriculum; structural/material 409s; discard/feature/unfeature actions; `revision-thumbnail/` |
| 2026-12-09 | 11 | `backend/apps/courses/{views_admin,admin_urls}.py` | created | Approval queue + summary, review/diff, revision approve/reject, categories CRUD |
| 2026-12-09 | 11 | `backend/apps/courses/seed.py` | modified | Demo: one pending change set on course 9 (through the real service; skipped once any exists) |
| 2026-12-09 | 11 | `backend/apps/communication/{receivers,models,serializers,services}.py` + `migrations/0002_alter_notification_type.py` | modified/created | Revision-aware submitted/approved/rejected texts; `course_archived` notifications (students + owner); decline email mentions the student account |
| 2026-12-09 | 11 | `backend/config/{urls.py,settings/base.py}` | modified | `admin/` routes of accounts + courses; `admin_email` throttle; `AccountRoleEnum` |
| 2026-12-09 | 11 | tests: `accounts/tests/test_admin_api.py`, `courses/tests/{test_revisions,test_admin_courses,test_admin_frontend}.py`, `communication/tests/test_admin_events.py`, `core/tests/test_frontend.py` (D8 list) | created/modified | 49 new tests |
| 2026-12-09 | 11 | `backend/tools/browser/admin_e2e.mjs` | created | Phase 11 browser test (53 checks) |
| 2026-12-09 | 11 | **`js/pages/admin.js`** (frontend) | rewritten | Dashboard (real counts, recent users, queue), users (server paging, tabs, search, modal, reset, suspend, delete/anonymise, applications), courses (queue + review modal, approve/reject incl. changes and conflicts, catalog feature/archive, categories), settings + maintenance, audit log. Reports unchanged (Phase 13) |
| 2026-12-09 | 11 | **`js/main.js`**, **`js/dashboard.js`**, **`js/i18n.js`** (frontend) | modified | Admin API helpers (prototype `getUsers` removed); live "Courses & Categories" badge; "Audit log" sidebar item (+ Somali label) |
| 2026-12-09 | 11 | **`js/pages/course-builder.js`**, **`js/pages/instructor.js`**, **`js/pages/auth.js`** (frontend) | modified | Builder: published-course notices, "Submit changes for review", revision state; course list: changes status + submit/withdraw/discard; forgot-password page fills `?email=` |
| 2026-12-09 | 11 | **`admin/dashboard.html`** | `id` attributes only (8) | `statUsers`, `statStudents`, `statInstructors`, `statCourses` + `…Note`. No markup/class/text change |
| 2026-12-09 | 11 | **`admin/audit-log.html`** (new, D8) | created | Copied admin page shell; existing classes only (`el-card`, `table-card`, `table-toolbar`, `table`, pagination). **No CSS change** |
| 2026-12-09 | 12 | `backend/apps/courses/{models,signals,services,serializers,admin}.py` + `migrations/0005_coursereview.py` | modified/created | `CourseReview` (unique per student, rating check); rating cache recomputed by signal; instructor weighted rating; moderation admin |
| 2026-12-09 | 12 | `backend/apps/learning/models.py` + `migrations/0002_certificate_userachievement.py` | modified/created | `Certificate` (code format, hours, revoke checks), `UserAchievement` (unique per user + code check) |
| 2026-12-09 | 12 | `backend/apps/learning/services_certificates.py` | created | Codes (`secrets`, Crockford base32), normalisation, issue exactly once, revoke, verification view, auto-issue receiver, anonymisation |
| 2026-12-09 | 12 | `backend/apps/learning/services_achievements.py` | created | Catalogue in code, award, study days / streak in the platform time zone, rules, XP, `stat_providers` + `evaluators` registries |
| 2026-12-09 | 12 | `backend/apps/learning/services_reviews.py`, `views_progress.py`, `public_urls.py` | created | Review service + public names; progress, certificates, verify and review API |
| 2026-12-09 | 12 | `backend/apps/learning/{urls,signals,services,admin}.py`, `backend/config/urls.py`, `config/settings/base.py` | modified | Routes; achievement receivers; streak check on study time; admin issue/revoke actions; throttles `reviews`, `certificate_verify` |
| 2026-12-09 | 12 | `backend/apps/quizzes/{signals,services}.py` | modified | Perfect-score award + re-check, quiz stats/XP for the progress page (registered into learning, no reverse import) |
| 2026-12-09 | 12 | `backend/apps/accounts/{services,services_admin}.py` | modified | Signal `user_anonymised` (certificate names scrubbed) |
| 2026-12-09 | 12 | `backend/apps/core/models.py` + `migrations/0010_alter_auditlog_action.py` | modified/created | 5 certificate/review audit actions (choices only) |
| 2026-12-09 | 12 | `backend/apps/learning/seed_progress.py`, `apps/core/management/commands/seed_demo.py` | created/modified | Demo: certificates for completed enrollments, 15 reviews, achievements evaluated (runs last) |
| 2026-12-09 | 12 | `backend/apps/learning/tests/test_phase12.py`, `apps/core/tests/test_frontend.py` | created/modified | 21 tests; new D8 page registered |
| 2026-12-09 | 12 | `backend/tools/browser/progress_e2e.mjs` | created | Browser test (progress, certificates, verify page, reviews) |
| 2026-12-09 | 12 | `backend/tools/browser/public_pages_e2e.mjs` | modified | Rating checks compare with the API (courses are now rated by seeded reviews) instead of expecting "—"; the empty-state check uses a filter with no match |
| 2026-12-09 | 12 | **`js/main.js`** (frontend) | modified | 7 API helpers (progress, certificates, verify, reviews) |
| 2026-12-09 | 12 | **`js/pages/student.js`** (frontend) | modified | Progress page from the API: stats, weekly hours, achievements, course table, real certificates, preview, copy verification link; `prototypeEnrollments` removed |
| 2026-12-09 | 12 | **`js/pages/course-details.js`** (frontend) | modified | Real rating summary, distribution and review list; review form / edit / delete for enrolled students (existing classes) |
| 2026-12-09 | 12 | **`student/progress.html`** (frontend) | modified | 9 `id` attributes only (stat values/subtitles, achievements body) |
| 2026-12-09 | 12 | **`verify-certificate.html`**, **`js/pages/verify-certificate.js`** (frontend) | created | D8 public page: shell copied from `forgot-password.html`, `.certificate` card from `dashboard.css`; no new CSS |
| 2026-12-09 | 13 | `backend/apps/gradebook/{__init__,apps,models,services,views,urls,admin,seed}.py`, `migrations/0001_initial.py`, `tests/test_gradebook.py` | created | `GradeOverride` (4 constraints), §4.10 calculation service (fixed query count), editable gradebook API (atomic, audited), read-only admin, demo seed |
| 2026-12-09 | 13 | `backend/apps/analytics/{__init__,apps,views,csv,learn_urls,instructor_urls,admin_urls}.py`, `services/{__init__,common,student,instructor,admin}.py`, `tests/{test_analytics,test_frontend_contract}.py` | created | No models. Student/instructor/admin dashboards, students list/detail/CSV, instructor analytics, admin health/reports/CSV (BOM, formula-escaped, audited) |
| 2026-12-09 | 13 | `backend/config/settings/base.py`, `backend/config/urls.py`, `backend/apps/core/models.py` (+ migration `0011`), `backend/apps/core/management/commands/seed_demo.py` | modified | 2 apps + gradebook weights; 4 URL includes; 3 audit actions; gradebook seeder registered |
| 2026-12-09 | 13 | `backend/tools/browser/dashboards_e2e.mjs` | created | Phase 13 browser test (60 checks) |
| 2026-12-09 | 13 | **`js/main.js`** (frontend) | modified | 12 API helpers (dashboards, students, analytics, gradebook, health, reports) + `download()` for server CSVs |
| 2026-12-09 | 13 | **`js/dashboard.js`** (frontend) | modified | Sidebar card: live streak (students) / system status (admins), hidden until loaded; instructor tip without the invented "32 %"; charts: all-zero series and small whole-number axes no longer produce `NaN` / repeated ticks |
| 2026-12-09 | 13 | **`js/pages/student.js`** (frontend) | modified | `dashboardPage()`: hero goal + ring, profile card, KPIs, stat tiles with trends, deadlines, activity chart (this/last week), recommendations: all from the API |
| 2026-12-09 | 13 | **`js/pages/instructor.js`** (frontend) | modified | Dashboard (tiles, attention, performance, feed, distribution), students (KPIs, grade + letter, modal item scores, server CSV), editable gradebook (course picker, overrides, live final, save/reset), analytics (tiles, charts, revenue $0 + simulated tooltip) |
| 2026-12-09 | 13 | **`js/pages/admin.js`** (frontend) | modified | Dashboard daily-active-users chart and health list; reports page fully from the API + server CSV |
| 2026-12-09 | 13 | **`student/dashboard.html`, `instructor/{dashboard,students,analytics,assignments}.html`, `admin/dashboard.html`** (frontend) | modified | `id` attributes only (verified: identical after removing `id`s; CSS folder identical) |
| 2026-12-10 | 14 | `backend/apps/core/images.py` | created | Shared Pillow image check + re-encode (`process_image`): thumbnails, avatars, logo |
| 2026-12-10 | 14 | `backend/apps/core/mail.py` | created | `SMTPBackend` (host/port/user from PlatformSettings, password from env, From display name), `delivery_mode()`, `send_test_email()` |
| 2026-12-10 | 14 | `backend/apps/core/services_backup.py` | created | SQLite online backup → `.part`, integrity check, 0600, atomic rename, keep newest `BACKUP_KEEP` |
| 2026-12-10 | 14 | `backend/apps/core/management/commands/backup_database.py` | created | `manage.py backup_database` (audited, source "command") |
| 2026-12-10 | 14 | `backend/apps/core/{models,services,admin,views_admin,admin_urls,frontend}.py` | modified | 10 audit actions; email-verification constraint removed; `clear_data_caches()`; logo/test-email/clear-cache/backup views + URLs; `verify-email.html` is an auth page |
| 2026-12-10 | 14 | `backend/apps/core/migrations/0012_email_verification_and_phase14_actions.py` | created | Drops the email-verification check (table rebuild on SQLite; audit triggers verified intact) + action choices |
| 2026-12-10 | 14 | `backend/apps/accounts/services_profile.py` | created | Profile, photo, preferences, signed email links (confirm/change), self-service deletion |
| 2026-12-10 | 14 | `backend/apps/accounts/{services,services_admin,serializers,views,urls,emails,throttles}.py` | modified | Login verification gate; `remove_account` shared; strict profile input; new endpoints; confirmation/notice emails; IP throttle for links |
| 2026-12-10 | 14 | `backend/apps/courses/{revisions,views_manage,manage_urls,uploads}.py` | modified | U44: materials staged in the open revision (add/remove/withdraw/apply/diff/working copy); `pending-materials/` route before the catch-all action route; thumbnails use `process_image` |
| 2026-12-10 | 14 | `backend/apps/analytics/services/admin.py` | modified | Email health uses `mail.delivery_mode()` |
| 2026-12-10 | 14 | `backend/config/settings/{base,test,demo}.py` | modified | SMTP backend swap, `BACKUP_DIR`/`BACKUP_KEEP`, `EMAIL_CONFIRM_HOURS`, 4 throttle scopes, enum name overrides; demo/test backups follow the throwaway folders |
| 2026-12-10 | 14 | `backend/apps/{accounts/tests/test_profile.py, core/tests/test_maintenance.py, learning/tests/test_account_deletion.py, courses/tests/test_material_revisions.py}` | created | 23 + 13 + 2 + 6 tests |
| 2026-12-10 | 14 | `backend/apps/{accounts/tests/test_auth_api.py, core/tests/test_platform_settings.py, courses/tests/test_revisions.py}` | modified | Session `site` key; strict profile PATCH; verification now allowed; materials no longer 409 |
| 2026-12-10 | 14 | `backend/tools/browser/profile_settings_e2e.mjs` | created | Phase 14 browser test (87 checks) |
| 2026-12-10 | 14 | `backend/tools/browser/admin_e2e.mjs` | modified | Settings check updated for Phase 14 (only 2FA locked); two waits for loaded values (U117) |
| 2026-12-10 | 14 | `backend/apps/core/tests/test_frontend.py` | modified | The two new pages are registered as D8 pages |
| 2026-12-10 | 14 | `js/main.js` | modified | Profile/settings API helpers; `LMS.site` (name, logo, default language); theme/language saved to the account; avatar photos; brand name escaped |
| 2026-12-10 | 14 | `js/dashboard.js` | modified | `LMS.profilePage` (student + instructor), `LMS.ui.askPassword`; shell avatars and escaped user name/email/role |
| 2026-12-10 | 14 | `js/pages/{student,instructor,admin,auth,course-builder,learning}.js` | modified | Profile pages; settings actions (logo, test email, cache, backups, U22, U25); verify-email page; materials editor (U44); file type label |
| 2026-12-10 | 14 | `instructor/profile.html` | created | D8 instructor profile (copy of the student profile shell; instructor fields) |
| 2026-12-10 | 14 | `verify-email.html` | created | Email confirmation page (copy of the forgot-password shell; no-referrer) |
| 2026-12-10 | 15 | `backend/apps/core/security.py` | created | `SecurityHeadersMiddleware`: per-path CSP (pages, API, media, Django admin), Permissions-Policy (U120) |
| 2026-12-10 | 15 | `backend/apps/core/checks.py`, `apps/core/apps.py` | created / modified | Deploy-only checks core.W001 (per-process cache) and core.W002 (CSP off or report-only) |
| 2026-12-10 | 15 | `backend/apps/core/audit.py` | modified | `client_ip()` uses DRF's proxy-aware identity, validated as an IP address (U118) |
| 2026-12-10 | 15 | `backend/config/settings/base.py` | modified | CSP switches; cache from the environment; `NUM_PROXIES`; default `anon`/`user` throttles; data paths from the environment; `FRONTEND_BUILD_DIR`; `logging_config()` |
| 2026-12-10 | 15 | `backend/config/settings/prod.py` | modified | `SINGLE_PROCESS_SERVER`; production logging levels; API docs only via `DJANGO_PROD_API_DOCS` (U123) |
| 2026-12-10 | 15 | `backend/config/settings/test.py` | modified | High general rate limits for the suite; logging merge |
| 2026-12-10 | 15 | `backend/apps/core/management/commands/collect_frontend.py` | created | Copies only allowlisted frontend files into `frontend_build/` (U122) |
| 2026-12-10 | 15 | `backend/deploy/{nginx.conf,edunova.service,env.production,crontab}.example` | created | Production examples (§2.5, U122) |
| 2026-12-10 | 15 | `backend/requirements-dev.txt`, `backend/requirements-prod.txt` | created | `coverage==7.18.0`; `gunicorn==27.0.1` |
| 2026-12-10 | 15 | `backend/apps/core/tests/test_security_headers.py`, `test_deployment.py`; `backend/apps/analytics/tests/test_query_counts.py` | created | CSP/headers/proxy/throttle/deploy-check tests (17); `collect_frontend`, logging and prod-settings tests (6); query growth on 35 endpoints (4) |
| 2026-12-10 | 15 | `backend/tools/browser/production_walkthrough_e2e.mjs`; `cdp.mjs` | created / modified | Production walkthrough for all roles (U126); `CHROME_EXTRA_FLAGS` for a test certificate |
| 2026-12-10 | 15 | `backend/apps/core/tests/test_settings.py` | modified | Phase 0 deploy-check tests now use a shared cache, as production must (core.W001) |
| 2026-12-10 | 15 | `README.md` | modified | Backend section: setup, demo data and logins, tests, scheduled jobs, production, backup restore; outdated prototype notes ("any email", "connect the backend later") replaced |
| 2026-12-12 | post | `css/dashboard.css`, `js/pages/student.js`, `student/progress.html`, `js/qrcode.js` (new) | modified / created | Certificate redesign (U132): formal landscape certificate, seal, QR code to the verification page, A4 print layout; MIT QR library served locally (CSP allows own scripts only) |
| 2026-12-13 | post | `backend/apps/core/migrations/0013_email_verification_required.py` | created | Default ON + existing settings row switched on (U127) |
| 2026-12-13 | post | `backend/apps/accounts/services_profile.py`, `services.py`, `views.py`, `serializers.py`, `throttles.py`, `urls.py`, `emails.py`, `seed.py` | modified | Verification required; expired/invalid/used outcomes; public resend; enumeration-safe sign-up + owner notice; links from `DJANGO_SITE_URL`; `/django-admin/` return path (U127–U130) |
| 2026-12-13 | post | `backend/apps/communication/emails.py`, `backend/config/settings/base.py` | modified | `EMAIL_ASYNC` default False, `EMAIL_TIMEOUT` 15 s, resend throttle rates (U127, U128) |
| 2026-12-13 | post | `backend/config/urls.py` | modified | `/django-admin/login/` redirects to the LMS sign-in (U130) |
| 2026-12-13 | post | `login.html`, `verify-email.html`, `js/pages/auth.js`, `js/main.js` | modified | Student/Teacher chooser only, no Admin, no "(demo)" (U129); "Didn't receive your confirmation email?" link; verify page outcomes + "new link" form (U127). No CSS change; existing classes only |
| 2026-12-13 | post | `backend/deploy/env.pythonanywhere.example` (new), `backend/deploy/env.production.example`, `README.md` | created / modified | PythonAnywhere environment (U131); email settings |
| 2026-12-13 | post | Tests: `accounts/tests/{test_auth_api,test_profile,test_admin,test_admin_api}.py`, `core/tests/{test_api,test_audit,test_maintenance,test_platform_settings}.py`, `courses/tests/{test_manage,test_catalog}.py`; browser `auth_e2e.mjs`, `profile_settings_e2e.mjs` | modified | New tests for U127–U130; fixture users marked as confirmed accounts; browser flows confirm by the emailed link |
| 2026-12-13 | post | `backend/apps/accounts/models.py`, `migrations/0003_email_verified_changed_at.py` (new), `services_profile.py` | modified / created | `email_verified_changed_at` stamped by `save()`; links carry an issue time; older links refused with `link_used` (U134) |
| 2026-12-13 | post | `backend/apps/accounts/serializers.py`, `login.html`, `js/pages/auth.js` | modified | Login password minimum 8 on both sides; Google/Microsoft "Coming soon" buttons and their "or continue with email" divider removed; verify page shows "Link already used" + new-link form for `link_used` (U134, U135) |
| 2026-12-13 | post | Tests: `accounts/tests/test_profile.py`, `test_auth_api.py`, browser `auth_e2e.mjs` | modified | 5 new backend tests, 1 new browser check |
| 2026-12-15 | post | `backend/apps/{core,courses,learning}/models.py`, migrations `core/0014_remove_currency.py`, `courses/0006_all_courses_free.py`, `learning/0003_all_courses_free.py` | modified / created | Price, currency, SimulatedPurchase removed (U137) |
| 2026-12-15 | post | `backend/apps/learning/{services,views,serializers,admin,seed}.py`, `backend/apps/courses/{serializers,serializers_manage,filters,revisions,workflow,views,views_admin,admin,seed}.py`, `backend/apps/core/admin.py`, `backend/apps/analytics/{services/__init__,services/common,services/admin,services/instructor,views}.py`, `backend/config/settings/base.py` (comment) | modified | Free enrollment; no price in APIs, filters, revisions, seeds; completions / certificates instead of revenue (U137) |
| 2026-12-15 | post | `js/main.js`, `js/data.js`, `js/dashboard.js`, `js/pages/{course-details,catalog,course-builder,instructor,admin}.js`, `courses.html`, `instructor/{create-course,courses,analytics}.html`, `admin/{reports,settings}.html` | modified | "Free" everywhere, one-click enroll, gift button / price filter / price inputs / currency select removed, revenue tiles → completions / certificates (U137); `hbars` labels escaped (U138). No CSS change |
| 2026-12-15 | post | Tests: `learning/tests/{test_learning,test_phase12,test_account_deletion}.py`, `analytics/tests/{test_analytics,test_query_counts,test_frontend_contract}.py`, `courses/tests/{test_catalog,test_manage,test_revisions,test_frontend_contract,test_admin_frontend}.py`, `core/tests/test_platform_settings.py`, `assignments`, `quizzes`, `gradebook` fixtures; browser `learning_e2e`, `public_pages_e2e`, `instructor_e2e`, `admin_e2e`, `dashboards_e2e` | modified | Purchase tests replaced by free-enrollment tests; fixtures without price; browser checks for "Free", no dialog, no money anywhere |

> Frontend files must be listed here whenever they are touched (design-preservation audit, §2.6).

---

## 9. Database changes & migrations log

| Date | Phase | App | Migration | Change |
|---|---|---|---|---|
| 2026-12-07 | 1 | accounts | `0001_initial` | Creates `accounts_user` (email unique, role, status, profile fields, lockout fields, `session_version`, `deleted_at`), `accounts_instructorprofile`, `accounts_userpreferences`, `accounts_passwordresetcode` + index `reset_code_lookup_idx` + 12 check constraints (6 user, 4 preferences, 2 reset code) |
| 2026-12-07 | 1 | contenttypes, auth, admin, sessions | Django built-ins (`contenttypes 0001–0002`, `auth 0001–0012`, `admin 0001–0003`, `sessions 0001`) | First `migrate`. `auth.User` is swapped out (no `auth_user` table); `admin.0001` ran after `accounts.0001` |
| 2026-12-07 | 2 | accounts | `0002_privilege_constraints` | Removes `user_staff_iff_admin` and `user_superuser_is_admin`; adds `user_staff_requires_admin_role` (`is_staff ⇒ role=admin`) and `user_superuser_requires_staff` (`is_superuser ⇒ is_staff`). Applied to the real DB while it had 0 users |
| 2026-12-07 | 3 | core | `0001_initial` | Creates `core_platformsettings` (+ 8 check constraints) and `core_auditlog` (+ indexes). Regenerated once before ever being applied, to rename `require_staff_2fa` → `require_two_factor_for_staff` (U27) |
| 2026-12-07 | 3 | core | `0002_settings_row_and_audit_protection` | Hand-written: creates the settings row with defaults; installs append-only triggers `core_auditlog_no_update` / `core_auditlog_no_delete` (SQLite) or a trigger function + `UPDATE/DELETE/TRUNCATE` triggers (PostgreSQL); reversible. Applied to the real DB (verified: raw UPDATE/DELETE blocked) |
| 2026-12-07 | 4 | core | `0003_testimonial` | `core_testimonial` + rating check + unique author. Real DB: schema only (0 rows) |
| 2026-12-08 | 6 | core | `0004_alter_auditlog_action` | New course audit actions (choices only: **SQL no-op**, verified with `sqlmigrate`; the append-only triggers are untouched — a test now asserts they exist after all migrations, since a SQLite table rebuild would drop them) |
| 2026-12-08 | 6 | courses | `0002_lessonresource_original_name_coursereviewdecision` | `LessonResource.original_name`; `courses_coursereviewdecision` (+ 2 checks). Applied to demo and real DB (real: schema only) |
| 2026-12-08 | 7 | core | `0005_alter_auditlog_action` | `learning.enrolled`, `learning.course_completed` (choices only: **SQL no-op**, verified; triggers intact) |
| 2026-12-08 | 7 | courses | `0003_alter_lesson_video_url` | `video_url` max 500 + approved-provider validator (SQLite table rebuild of `courses_lesson`; no triggers on it) |
| 2026-12-08 | 7 | learning | `0001_initial` | 7 tables, 13 check/unique constraints, 1 index. Applied to demo (then seeded) and real DB (**schema only: 0 rows**) |
| 2026-12-08 | 8 | core | `0006_alter_auditlog_action` | `quiz.created/updated/deleted` (choices only: **SQL no-op**; triggers intact, verified) |
| 2026-12-08 | 8 | quizzes | `0001_initial` | 5 tables (quiz, question, choice, attempt, answer) + constraints (one correct choice, one open attempt per student, unique attempt number, status/result checks, ranges). Applied to demo (then seeded) and real DB (**schema only: 0 rows**) |
| 2026-12-08 | 9 | core | `0007_alter_auditlog_action` | `assignment.created/updated/deleted`, `submission.graded`, `submission.resubmission_requested` (choices only: **SQL no-op**; triggers intact, verified) |
| 2026-12-08 | 9 | assignments | `0001_initial` | 6 tables (assignment, rubric criterion, attachment, submission, submission file, grade record) + constraints (one draft and one awaiting-grade submission per student, unique attempt number and criterion order, status/grade consistency, ranges). Applied to demo (then seeded) and real DB (**schema only: 0 rows**) |
| 2026-12-08 | 10 | core | `0008_alter_auditlog_action` | `announcement.created/deleted`, `qa.removed` (choices only: **SQL no-op**, verified with `sqlmigrate`; triggers intact) |
| 2026-12-08 | 10 | communication | `0001_initial` | 7 tables (announcement + target courses, read, notification, thread, reply, like, message) + constraints (one notification per (recipient, event key), relative links, read flag consistent, delivered after publish, one like / one read per user, no message to self, non-blank texts) + 2 indexes. Applied to demo (then seeded) and real DB (**schema only: 0 rows**) |
| 2026-12-09 | 11 | core | `0009_alter_auditlog_action` | 16 admin/course/revision actions (choices only: **SQL no-op**, verified with `sqlmigrate`; triggers intact) |
| 2026-12-09 | 11 | communication | `0002_alter_notification_type` | `course_archived` type (choices only: **SQL no-op**, verified) |
| 2026-12-09 | 11 | courses | `0004_course_content_version_courserevision_and_more` | `courses_courserevision` (+ 4 checks, partial unique one-open-per-course), `Course.content_version`, `CourseReviewDecision.revision`. Applied to demo (then seeded) and real DB (**schema only: 0 rows**) |
| 2026-12-09 | 12 | core | `0010_alter_auditlog_action` | 5 certificate/review actions (choices only: **SQL no-op**, verified with `sqlmigrate`) |
| 2026-12-09 | 12 | courses | `0005_coursereview` | `courses_coursereview` + unique (course, student) + rating 1–5 check |
| 2026-12-09 | 12 | learning | `0002_certificate_userachievement` | `learning_certificate` (code unique, format/hours/revoke checks, 1-1 enrollment PROTECT), `learning_userachievement` (unique user+code, code check). Applied to demo (then seeded twice) and real DB (**schema only: 0 rows**) |
| 2026-12-09 | 13 | core | `0011_alter_auditlog_action` | `gradebook.override_set`, `gradebook.override_cleared`, `report.exported` (choices only: **SQL no-op**, verified with `sqlmigrate`) |
| 2026-12-09 | 13 | gradebook | `0001_initial` | `gradebook_gradeoverride` + checks (exactly one item, score 0–100) + partial unique (enrollment, quiz) / (enrollment, assignment). Applied to demo (then seeded twice: 1 override, idempotent) and real DB (**schema only: 0 rows**) |
| 2026-12-10 | 14 | core | `0012_email_verification_and_phase14_actions` | Removes the `platform_settings_email_verification_not_available` check (SQLite rebuilds `core_platformsettings`; the settings row and the audit-log triggers were verified intact) + 10 action choices. Applied to demo and real DB (**schema only**; real DB still 1 user, 1 settings row) |
| 2026-12-07 | 4 | courses | `0001_initial` | `courses_category`, `courses_course`, `courses_module`, `courses_lesson`, `courses_lessonresource` + 13 check/unique constraints + index (status, category); private storage referenced as a callable. Real DB: schema only (0 rows). Demo DB: migrated and seeded |
| 2026-12-10 | 15 | — | none | Phase 15 adds no migration (`makemigrations --check`: no changes). Real DB untouched |
| 2026-12-13 | post | core | `0013_email_verification_required` | `require_email_verification` default True (AlterField; SQLite rebuilds `core_platformsettings`, audit-log triggers untouched) + RunPython: the existing settings row is switched ON (reverse: no-op, the setting stays as it is). Applied to demo copies in tests. **Applied to the local `db.sqlite3` on 2026-12-15** at the owner's request (backup first, see §12) |
| 2026-12-13 | post | accounts | `0003_email_verified_changed_at` | AddField `User.email_verified_changed_at` (nullable DateTime, not editable). No data change: existing rows stay empty, so links already sent keep working until the account's confirmation state next changes. **Applied to the local `db.sqlite3` on 2026-12-15** (backup first, see §12) |
| 2026-12-15 | post | core | `0014_remove_currency` | RemoveField `PlatformSettings.currency` (SQLite rebuilds the settings table; audit-log triggers untouched). Reverse: the column returns with USD |
| 2026-12-15 | post | courses | `0006_all_courses_free` | RunPython: drop a proposed `price` from **open** revisions' `changes`/`base` (decided revisions are history) → RemoveConstraint `course_price_range` → RemoveField `Course.price`. Reverse: column back at 0 (free) |
| 2026-12-15 | post | learning | `0003_all_courses_free` | RemoveConstraint `enrollment_access_type_valid` → RunPython "simulated" → "free" → drop `SimulatedPurchase` fields and model → AlterField choices → AddConstraint (free, admin_grant). Enrollments, progress, lesson progress, certificates unchanged. Reverse: empty table back, enrollments stay "free". Verified on a demo copy (25 enrollments, 18 simulated → free; checksums of enrollments, lesson progress, certificates, users, modules, lessons identical before/after; unapply + reapply OK). **Applied to the local `db.sqlite3` on 2026-12-15** with the owner's approval (with core 0014 and courses 0006; backup first, see §12) |

---

## 10. Exact next steps

**Status:** ✅ **Complete.** All 16 phases (0–15) are built, tested and approved by the owner (Phase 15 approved 2026-12-10 as the final development phase). There is no Phase 16 in the roadmap: further work is a new request.

**Before deployment (post-launch work U127–U135, 2026-12-15):**
1. Test real email delivery on the server (Admin → Settings → *Send test email*, a real sign-up + confirmation link, a password reset). Email verification is required, so sign-ins depend on it. **Not yet tested with any SMTP server.**
2. Server `.env` from `backend/deploy/env.pythonanywhere.example`: new secret key, `DJANGO_NUM_PROXIES=1`, `DJANGO_EMAIL_ASYNC=False`, SMTP, `DJANGO_SITE_URL`.
3. Fresh production database (`migrate`, `createsuperuser` with a strong unique password), backups, and the remaining items in `EDUNOVA_DEPLOYMENT_READINESS_REPORT.md` §0 and §10.
4. Commit the U127–U135 changes when the owner approves.

**How to run what exists today**
```bash
cd /home/abdi/Desktop/elearning/e-learning-lms/backend && source .venv/bin/activate
python manage.py test --parallel 1                                       # 637 tests (U116: no parallel cloning on Python 3.14)
coverage run --source=apps,config manage.py test --parallel 1 && coverage report --omit='*/tests/*,*/migrations/*'
python manage.py expire_quiz_attempts                                     # finish overdue quiz attempts (cron-ready)
python manage.py send_deadline_reminders [--no-email]                     # daily (e.g. 07:00 platform time)
python manage.py publish_announcements                                    # every 5 minutes (pages also deliver due ones)
python manage.py backup_database                                          # SQLite backup into BACKUP_DIR (e.g. nightly); newest DJANGO_BACKUP_KEEP kept
DJANGO_SETTINGS_MODULE=config.settings.demo python manage.py runserver  # demo data; admin pages, approval queue, audit log
```
Email: set the `DJANGO_EMAIL_*` variables and `DJANGO_SITE_URL` (absolute links in emails; without it emails carry no link). With the SMTP backend, host/port/username/from name come from Platform Settings when the host is filled in; the SMTP **password** stays in the environment (`DJANGO_EMAIL_HOST_PASSWORD`), never in the database or logs. "Send test email" on the settings page checks the setup.

**Restore a backup (U107):** stop the server · copy `db.sqlite3` aside · copy the chosen `backups/edunova-YYYYmmdd-HHMMSS.sqlite3` to `db.sqlite3` · start the server · sign in and check. Backups are never downloadable from the site.

Browser tests (always on throwaway copies of the demo DB **and** demo media: `DEMO_DB_PATH` + `DEMO_MEDIA_DIR`; fixtures in §13): `production_walkthrough_e2e.mjs` (`<httpsUrl> <password> <httpUrl>`; needs the production stack below, `CHROME_EXTRA_FLAGS=--ignore-certificate-errors` and `NODE_TLS_REJECT_UNAUTHORIZED=0` for a test certificate), `profile_settings_e2e.mjs` (`<url> <password> <serverLog> <workDir> <draftCourseId> <publishedCourseId>`; console email backend), `dashboards_e2e.mjs` (`<url> <password>`), `progress_e2e.mjs`, `admin_e2e.mjs`, `communication_e2e.mjs`, `assignment_e2e.mjs`, `quiz_e2e.mjs`, `learning_e2e.mjs`, `instructor_e2e.mjs`, `public_pages_e2e.mjs`, `auth_e2e.mjs`. Pass absolute file paths (the file chooser does not accept `..` paths). The demo's "scheduled" announcement is scheduled for the day after seeding; on a later day reschedule it on the copy (§13, Phase 11 fixtures).

**Production** (README "Production"; files in `backend/deploy/`; §2.5 "as built"):
```bash
pip install -r requirements-prod.txt
export DJANGO_SETTINGS_MODULE=config.settings.prod     # plus the variables in deploy/env.production.example
python manage.py check --deploy --fail-level WARNING   # must print "no issues (1 silenced)"
python manage.py migrate && python manage.py collectstatic --noinput && python manage.py collect_frontend
# nginx: deploy/nginx.conf.example · gunicorn: deploy/edunova.service.example · cron: deploy/crontab.example
```
Behind nginx: `DJANGO_NUM_PROXIES=1`. Several workers: a shared cache (`DJANGO_CACHE_BACKEND`). Do not reuse a development `.env` (U123). HSTS preload stays off until the owner decides (U7).

**Audit-log retention (U85, owner decision 2026-12-10)**
- **Rule:** audit entries are kept for **2 years** (730 days from `created_at`). Older entries are removed together with the email addresses of deleted or anonymised accounts that they carry (`actor_email`, and the address where it appears in `target_repr` or `metadata`). Nothing is removed automatically.
- **Why a deliberate command:** the log is append-only on purpose (model and queryset refuse changes; database triggers `core_auditlog_no_update` / `core_auditlog_no_delete` reject them). A purge must be a visible, logged act by an administrator, not a background job.
- **Command to build when requested** (not built; development closed with Phase 15): `python manage.py purge_audit_log [--older-than-days 730] [--dry-run]`.
  1. Refuses to run without a backup younger than 24 hours in `BACKUP_DIR` (or runs `backup_database` first).
  2. `--dry-run` (default when run without `--confirm`) prints only counts: entries older than the cutoff, and remaining entries that still carry the email of an account deleted or anonymised more than 2 years ago (expected 0, because those entries are older than the deletion).
  3. With `--confirm`, in **one transaction**: drop the two triggers → delete the expired entries → blank those emails in remaining entries → re-create the triggers exactly as in migration `core.0002` → write one new audit entry `audit.purged` (cutoff date, rows removed, emails removed, who ran it; no email values). If any step fails, everything is rolled back and the triggers stay in place.
  4. Needs a migration for the new `audit.purged` action (choices only) and tests: triggers present afterwards, only expired rows removed, dry-run changes nothing, rollback on failure.
- **Procedure for the administrator (once a year, or on request):** take a backup (`backup_database`) → run the dry run and keep its output → run with `--confirm` → check the audit-log page shows the `audit.purged` entry → keep the backup until it ages out of `DJANGO_BACKUP_KEEP` (older backups still contain the purged rows; delete them by hand if the purge must reach backups too).
- **Until the command exists:** no entry can be older than 2 years before late 2028 at the earliest (the real DB has no audit entries today), so nothing is overdue.

**Owner questions open:** none. Decided: U85 (2-year audit retention, deliberate purge command), U113 (page content stays English), U115 (quiz/assignment settings stay API-only).

**If work continues later:** production database stays SQLite unless the owner decides otherwise (then re-run the suite on PostgreSQL, U63/U82); a task queue for email only if volume needs it (U76); streaming upload checks only if large uploads become common (U69).

---

## 11. Errors & unresolved issues

| # | Date | Issue | Status |
|---|---|---|---|
| U1 | 2026-12-07 | Decisions D1–D9 confirmation | ✅ resolved: approved 2026-12-07 |
| U2 | 2026-12-07 | Python 3.14 compatibility of the selected packages | ✅ resolved: all installed, `pip check` clean, smoke-tested |
| U3 | 2026-12-07 | Somali translations are a first draft (frontend README). Out of backend scope | info |
| U4 | 2026-12-07 | Django 5.2.20 (2026-12-02) is newer than the 2-week safety window, so 5.2.19 is pinned. Upgrade to 5.2.20+ after 2026-12-16 after reading its release notes | open (scheduled) |
| U5 | 2026-12-07 | `djangorestframework-camel-case` 1.4.2 is from 2023 and doesn't declare Python 3.14 support. It works (tests cover it). If it ever breaks, replace it with a ~40-line renderer/parser in `core` | watch |
| U6 | 2026-12-07 | The previous revision of this file had Phase 13–15 text spliced into the tracker table | ✅ fixed in revision 2 |
| U7 | 2026-12-07 | `check --deploy` warns `security.W021` (HSTS preload off). Preloading is a hard-to-reverse, domain-owner decision, so it is **opt-in** via `DJANGO_HSTS_PRELOAD=True`. While it is off, only W021 is silenced (tested both ways). Revisit at deployment (Phase 15) | ✅ **resolved (Phase 15):** stays opt-in; prod `check --deploy` is clean with only W021 silenced, and turning preload on removes the silence |
| U8 | 2026-12-07 | Phase 0 had no browser check. **Since Phase 2:** verified in headless Chromium (screenshots vs the original commit + 23-step E2E). Bootstrap, icons and fonts still load from their CDNs (internet needed, as before) | ✅ resolved in Phase 2 |
| U9 | 2026-12-07 | Swagger UI (`/api/docs/`, dev only) loads its JS/CSS from the jsDelivr CDN (drf-spectacular default) | info |
| U10 | 2026-12-07 | `makemigrations` (and `migrate --plan`, `runserver`) open the DB connection, so SQLite creates an **empty 0-byte** `db.sqlite3`. This happened once before the real `migrate`; the file was verified empty (no tables) and deleted before migrating | ✅ resolved |
| U11 | 2026-12-07 | Phase 1 overrode Django's **private** `_get_session_auth_hash()`. **Phase 2:** replaced by overrides of the public `get_session_auth_hash()` and `get_session_auth_fallback_hash()` (the methods `django.contrib.auth` calls by name in `login()`, `get_user()`, `update_session_auth_hash()`). Tests check the private method is untouched, a version bump kills sessions, and key rotation via `SECRET_KEY_FALLBACKS` still works. Still re-run the suite on every Django upgrade (U4) | ✅ resolved |
| U12 | 2026-12-07 | Phase 1 tied `is_staff` to the admin role. **Phase 2:** three separate levels (privilege model, §2.4): LMS admin role ≠ Django staff ≠ Django superuser; nothing granted automatically; DB enforces superuser ⇒ staff ⇒ admin role; only superusers can change Django privileges in Django admin. Phase 11's admin API must never set `is_staff`/`is_superuser` | ✅ resolved |
| U13 | 2026-12-07 | Bug found by a test **before** release: admin user forms checked email uniqueness before lower-casing. Fixed with `NormalizedEmailMixin`. Phase 2 serializers normalise email the same way (tested: `STUDENT@…` duplicate → field error) | ✅ fixed |
| U14 | 2026-12-07 | The owner should create their own admin with `python manage.py createsuperuser`. Demo users arrive with `seed_demo` in Phase 4 | info |
| U15 | 2026-12-07 | `student@edunova.so` in the real DB (origin uncertain, probably the Phase 2 screenshot account). **Owner decision 2026-12-07: do not delete or modify it.** It stays as is | ✅ decided: keep untouched |
| U16 | 2026-12-07 | Two bugs caught **during Phase 2 development, before tests ran:** (a) the wrong-reset-code attempt counter was incremented inside a transaction that the error then rolled back, so the 5-attempt cap would never trigger. Fixed (increment committed outside a transaction); covered by `test_five_wrong_attempts_burn_the_code`. (b) An over-long `next` (> 500 chars) made the serializer reject the whole login. Now ignored (falls back to the dashboard) | ✅ fixed |
| U17 | 2026-12-07 | Throttle and lockout counters for **unknown** emails live in the cache (`LocMemCache` = per process; known accounts use DB fields). Fine for `runserver`/one process; use a shared cache (e.g. Redis) with several workers. Behind a reverse proxy set DRF `NUM_PROXIES` so the client IP is correct. Phase 15 | ✅ **resolved (Phase 15):** `DJANGO_NUM_PROXIES` (default 0, 1 behind nginx; U118) and a configurable cache (`DJANGO_CACHE_BACKEND`/`_LOCATION`; FileBasedCache for one server, Redis/Memcached for several). Deploy check core.W001 warns while the per-process cache is used with several workers. Verified with 3 gunicorn workers: forged addresses still hit one 10/min login limit |
| U18 | 2026-12-07 | The profile page's change-password **form** is not wired yet (the API `POST auth/password/change/` exists and is tested). Profile UI = Phase 14 per the roadmap. The "Two-factor authentication" switch remains a "coming soon" toast (D6) | ✅ done 2026-12-10 (Phase 14): password form wired (wrong current password shown under the field); 2FA stays D6 |
| U19 | 2026-12-07 | The reset email link carries the user's own email in the query (`/reset-password.html?email=…`) so the reset page works from another device. Only the recipient sees it; it is not a credential | accepted |
| U20 | 2026-12-07 | Pre-existing: the frontend has no `favicon.ico` (one 404 per page load in the console). Not added (no design changes); can be added on request | info |
| U22 | 2026-12-07 | **Minimum password length.** Owner decision 2026-12-07: the server minimum **stays 8** (allowed range 8–32), and the settings page must eventually show the same minimum. **Phase 14 task:** when wiring `admin/settings.html`, set the password-length input's `min` to 8 (attribute only, owner-approved; no visual change) | ✅ done 2026-12-10: settings input `min` = 8 |
| U23 | 2026-12-07 | **Audit retention:** records can never be deleted by the app (by design). Purging old records later requires a reviewed migration that drops the triggers first. Consequences today: `manage.py flush` fails while audit rows exist, and browser/manual tests must run on a DB **copy** (as done in Phase 3) to keep test traffic out of the real log | by design / note |
| U24 | 2026-12-07 | Settings stored but not yet used by any feature: course approval, auto certificates, pass mark, late penalty, Q&A (Phases 6–12); currency, language, timezone (display, Phases 5/14); SMTP host/port/username/from (outgoing mail still uses `.env` until Phase 14 wires the test-email action and the backend). The settings **page** UI is Phase 14 | ✅ mail part done 2026-12-10: SMTP host/port/username/from name on the settings page drive outgoing mail (`apps.core.mail.SMTPBackend`; password only from the environment); language/timezone/currency display stays as built |
| U25 | 2026-12-07 | `admin/settings.html` says the late penalty is "applied **per day** after the deadline", while §4.7 applies one flat penalty. **Owner decision 2026-12-07: not finalised. Ask the owner before implementing it in Phase 9.** The stored setting (`late_penalty_percent`, default 10) is just a number for now | ✅ **resolved 2026-12-08 (owner), confirmed again at Phase 10 approval:** the penalty is applied **once per late submission**; grading or regrading never applies it again (tests: grade, regrade and waive use the penalty frozen at submission). The settings-page wording ("per day") is changed in **Phase 14** to match |
| U26 | 2026-12-07 | **Inactivity timeout (owner decision 2026-12-07: keep as is).** The timeout from Platform settings (default 2 hours; options 30 min / 2 h / 8 h / 30 days) logs a user out after that much inactivity **only for sessions started without "Remember me"**. Those sessions also end when the browser closes. Sessions started **with** "Remember me for 30 days" keep a 30-day cookie and are not subject to the inactivity timeout, as the login page promises. Activity is recorded at most once a minute; an expiry writes an `auth.session_expired` audit record | ✅ decided and documented |
| U27 | 2026-12-07 | Bugs caught by the Phase 3 tests **before release**: (a) saving a fresh `PlatformSettings()` wrote NULL into `created_at`, fixed; (b) a field named `require_staff_2fa` doesn't round-trip through camelCase conversion (`requireStaff2fa` → `require_staff2fa`), so PATCHes were silently ignored; renamed to `require_two_factor_for_staff`, and the settings API now **rejects unknown fields**; (c) camelCase query parameters (`?actorEmail=`) were silently ignored, so audit filters now use explicit camelCase names; (d) a refused registration's audit row would have been rolled back (same pattern as U16a); checks moved outside the transaction; (e) `client_ip()` operator-precedence bug, found in review | ✅ fixed |
| U28 | 2026-12-07 | **General camelCase lesson for later phases:** avoid digits right after an underscore in field names, and give filter/query parameters explicit camelCase names (query strings are not auto-converted) | note |
| U29 | 2026-12-07 | Pre-existing Phase 0 bug fixed: the 404 page served for a missing page *inside a folder* (e.g. `/student/nope.html`) was unstyled (relative CSS paths). Fixed server-side with `<base href="/">`; `404.html` itself unchanged | ✅ fixed |
| U30 | 2026-12-07 | **Demo database usage:** see §2.7. Rule for all later phases: demo/test records go to `config.settings.demo` or a throwaway copy, never the real DB (the real DB gets schema migrations only) | rule |
| U31 | 2026-12-07 | Honest catalog counters (null rating, 0 students/reviews until Phases 7/12). **Phase 5: done in the UI** ("—", real zeros, real hours/lessons). The default "popular" sort still falls back to newest-first until enrollments exist | ✅ resolved in UI |
| U32 | 2026-12-07 | Bug caught while writing the Phase 4 tests: `FileSystemStorage(base_url=None)` silently falls back to `MEDIA_URL`, so "private" files would still get a `/media/…` URL. Fixed with `PrivateFileSystemStorage.url()` that always raises (tested) | ✅ fixed |
| U33 | 2026-12-07 | Uploaded videos. **Owner decision 2026-12-08: no direct video uploads; secure https links from approved providers only.** Built: YouTube + Vimeo only (model validator, management API, builder modal); embed URLs rebuilt server-side from the id; the builder's file input explains that files are not uploaded | ✅ resolved |
| U34 | 2026-12-07 | Demo curricula: course 1 uses the prototype's exact curriculum (16 lessons) and materials; the other 13 courses get generated 4-module curricula (17 lessons each). Lesson counts and hours are therefore computed from these rows (e.g. 3.6 h instead of the prototype's invented 42 h) | note |
| U35 | 2026-12-07 | Instructor titles such as "Dr." are stored in `first_name` ("Dr. Amina"), matching the prototype (`LMS.initials()` strips "Dr."). A separate honorific field can be added if needed | note |
| U36 | 2026-12-07 | Public catalog endpoints use DRF anon/user throttles (100/min anonymous, 300/min signed in). Same per-process cache caveat as U17 | note |
| U37 | 2026-12-07 | Invented claims in static HTML. **Owner decision 2026-12-08: remove misleading claims, use real statistics.** Done in Phase 6: hero badge, CTA, register count and hero card use real data; "thousands" reworded; university row removed. The hero card's progress bar, "7-day streak" and "Certificate earned" badges remain as a **decorative preview of the student UI** (no platform statistic) | ✅ resolved |
| U38 | 2026-12-07 | **Owner decision 2026-12-08: real course price only; never restore the fake "44% off" discount.** | ✅ resolved (permanent) |
| U39 | 2026-12-07 | "Enroll now" (course details): visitors → login with `next` back to the course; non-students → "Students only" toast; students → "Coming soon" toast until enrollment is built (Phase 7). The bookmark button still uses `localStorage` until Phase 7 | planned (Phase 7) |
| U40 | 2026-12-07 | `course-details.html` without `?id=` used to show course 1 (prototype default); it now goes to the 404 page, like any invalid id | note |
| U41 | 2026-12-07 | The footer's "Categories" column is empty for a moment until the categories request finishes (rendered before, filled after). Static requirements in the HTML remain visible only if the course request fails | note |
| U42 | 2026-12-07 | Dashboards (student/instructor/admin) still show prototype data from `js/data.js` until Phases 7–14; the shared card helpers support both. "Recommended for you" and bookmarks on the student dashboard use prototype course objects until Phase 7 | planned |
| U43 | 2026-12-08 | Published-course edits. **Owner decision 2026-12-08: significant changes need admin re-approval, minor corrections stay live, students keep the approved version meanwhile.** Design written in §6 Phase 11 (`CourseRevision`, classification, merge keeping lesson ids). **Until then edits still go live immediately** (audited) | planned (Phase 11) |
| U44 | 2026-12-08 | Materials UI. **Owner decision 2026-12-08: keep it API-only now; no builder redesign; plan the interface.** Plan written in §6 Phase 14 (reuses the lesson modal and `.material-item` rows; screenshot to the owner before merging). Students can already download materials (Phase 7) | ✅ done 2026-12-10 (Phase 14): materials editor in the lesson window as planned; published courses stage changes for review (U114); screenshots in the completion report |
| U45 | 2026-12-08 | Builder steps 3 (quiz) and 4 (assignment) stay in the page only until Phases 8/9; the review checklist says "not available yet" and they no longer block submission | planned (Phases 8/9) |
| U46 | 2026-12-08 | The admin approve/reject **API** exists now (owner requirement "admins manage all courses"); the admin approval **page** (`admin/courses.html`) is wired in Phase 11. Django admin can still edit course rows directly (staff only) — such edits bypass the workflow service; use the API for status changes | note |
| U47 | 2026-12-08 | Bugs caught during Phase 6 (all fixed before release): (a) **data loss** in the builder: a curriculum autosave response replaced the page's list and dropped a lesson added meanwhile (found by the browser test) → saves are queued and only assign ids; (b) blank objective entries rejected instead of dropped; (c) a shared DRF child field instance; (d) Pillow's global pixel limit changed per upload (not thread-safe) → header-size check instead; (e) 3 API-schema warnings (enum names, operation id) | ✅ fixed |
| U48 | 2026-12-08 | **SQLite migration trap:** any future migration that rebuilds `core_auditlog` would silently drop the append-only triggers. A test (`AuditTriggerGuardTests`) now fails if they are missing; such a migration must re-create them | guarded |
| U49 | 2026-12-08 | Demo data: the prototype's pending "AWS" course by a *pending* instructor is not seeded (a pending instructor cannot submit) | note |
| U50 | 2026-12-08 | Public uploads (`/media/…`) are served by Django only when `SERVE_PUBLIC_MEDIA` is on (dev/demo/test); production turns it off and the web server must serve `backend/media/public` (Phase 15). Private materials are never under `/media/` | ✅ **resolved (Phase 15):** `deploy/nginx.conf.example` aliases `/media/` to `media/public/` with `nosniff` and a sandbox CSP; verified on the production stack (avatar upload served by nginx) |
| U51 | 2026-12-08 | A published course taken back to draft (unpublish), pending or rejected is **temporarily unavailable to its enrolled students** (learning page says so; progress is kept). Archived courses stay available to enrolled students. U43 removes the need to unpublish for edits | by design until Phase 11 |
| U52 | 2026-12-08 | Still prototype data (their own phases): ~~learning page "Take module quiz" link (Phase 8)~~ (real since Phase 8), ~~Q&A tab (Phase 10)~~ and ~~dashboard notifications~~ (real since Phase 10), student dashboard hero/tiles/deadlines/recommended and the "7-day streak" sidebar card (Phases 10–13), `progress.html` (Phase 12) | planned |
| U53 | 2026-12-08 | Player: the existing controls drive YouTube/Vimeo through their postMessage APIs (messages accepted only from the exact provider frame and origin). Automated tests verify the embed URL, sandbox and controls, **not real playback** (no dependence on external sites in tests); auto-complete on "ended" depends on provider events (manual "Mark as complete" always works). Vimeo hides its own controls only for paid Vimeo accounts | note |
| U54 | 2026-12-08 | Video links can't be fully secret: an enrolled student's browser receives the embed URL, so an *unlisted* YouTube video can be re-shared. Instructors should use Vimeo domain-restricted privacy for sensitive videos. True protection (private hosting/DRM) would need uploads, excluded by U33 | note (owner aware) |
| U55 | 2026-12-08 | Study time = time the learning page is visible, capped (120 s per ping, never more than the real elapsed time). It is an estimate for streaks/charts (Phases 12–13), not exact watch time | note |
| U56 | 2026-12-08 | Any lesson type can be marked complete manually for now; Phases 8/9 decide whether quiz/assignment lessons complete only by passing/submitting. **Phase 8:** a lesson holding an active quiz completes only by passing it (manual → 409); assignments decide in Phase 9 | ✅ quizzes · planned (Phase 9) |
| U57 | 2026-12-08 | Deleting a lesson deletes students' progress, notes and bookmarks for that lesson (CASCADE), then progress is recalculated. Under U43 removing lessons from a published course will need admin approval | note |
| U58 | 2026-12-08 | **Bugs caught by the Phase 7 browser test (fixed):** (a) "database is locked" 500 when two requests wrote at once (lesson switch + heartbeat) → SQLite `transaction_mode=IMMEDIATE` + 20 s busy timeout in base/demo settings; (b) enrollments listed in id order instead of most-recent-first (Django drops `Meta.ordering` on aggregate queries) → explicit ordering + regression test. Production database choice stays Phase 15 | ✅ fixed |
| U59 | 2026-12-08 | 49 existing tests failed once a new app ran last: 5 `SimpleTestCase` classes made requests through middleware that reads `PlatformSettings` and only passed when an earlier test had left it cached. Changed to `TestCase` (test-only fix) | ✅ fixed |
| U60 | 2026-12-08 | Not built (no requirement yet): unenroll/refund, admin-granted enrollments (`admin_grant` is in the model; API in Phase 11), instructor view of their students' progress (Phase 13). New learning-page strings are English only (as the dashboards; i18n in Phase 14) | note |
| U61 | 2026-12-08 | **Owner question.** The original builder step 3 has no inputs for: attempts allowed, availability window, per-question points and explanation, question type (true/false is detected from "True"/"False" options), deleting a quiz, reordering questions. All work through the API and the builder keeps values set there (tested). Options: (a) add the inputs (markup change, needs approval like U44), (b) keep API/Django-admin only until Phase 14. Recommendation: (a) for attempts + explanation (most useful), rest later | ✅ **decided 2026-12-08 (owner): (b)** keep these API-only until Phase 14; the builder's markup and design are not changed before then |
| U62 | 2026-12-08 | The catalog's "Quizzes" count still counts quiz-type lessons (courses can't import the later `quizzes` app). Demo courses other than course 1 have quiz-type lessons without a quiz (they show no quiz link and complete manually). A module quiz whose module was deleted stays on the course (module set null) but the builder lists quizzes by module, so it is visible only in the API/admin | note |
| U63 | 2026-12-08 | Concurrency is tested by forcing the race windows (second start after the first committed, submit on a finished attempt, DB constraints with raw inserts), not with real parallel threads (SQLite test DB). PostgreSQL in Phase 15 should re-run them | note: production stays on SQLite (owner choice so far; backups U107 are SQLite-only). **If the owner moves to PostgreSQL**, re-run the full suite there before going live; the forced race-window tests then also exercise real row locks |
| U64 | 2026-12-08 | `show_answers` is read live, not frozen: turning it off later hides reviews of past attempts too (scores stay visible). Expired attempts are scored on saved answers and can pass. New quiz-page strings are English only (i18n Phase 14) | by design |
| U65 | 2026-12-08 | Side-by-side screenshots of the quiz page and builder step 3 were **not** taken this phase; design preservation rests on the `git diff` (10 `id` attributes, no CSS, no class/markup change) and the browser test using the original elements | note |
| U66 | 2026-12-08 | Assignment fields with no input in the original markup are **API-only** (same approach as U61): late-work acceptance and penalty per assignment, attempts allowed, submission type, completion rule, instructor attachments, more than one assignment per module in the builder, and **rubric grading** (the review modal has one score input; `rubricScores` works through the API). Candidate for Phase 14 with U61 | ✅ **decided 2026-12-08 (owner):** keep these API-only for now (with U61, revisit in Phase 14) |
| U67 | 2026-12-08 | Still prototype data: the student dashboard "deadlines" widget and the instructor gradebook tab (Phase 13). New assignment-page strings are English only (i18n Phase 14) | ✅ **decided 2026-12-08 (owner):** completed in **Phase 13** · ✅ done 2026-12-09 |
| U68 | 2026-12-08 | Under the `submit` completion rule, withdrawing a submission keeps the lesson completed (completion is never taken back, as in Phase 7). Resubmission default window: 7 days or the due date if later | note |
| U69 | 2026-12-08 | Uploads are read into memory for the content check (≤ 50 MB per file, throttled 120/h). A streaming check could be considered in Phase 15 | watch: unchanged in Phase 15 (limits and throttles are enough at this size; nginx also caps bodies at 55 MB). Revisit only if large uploads become common |
| U70 | 2026-12-08 | Demo data: submissions are made through the services at seed time, so their "submitted" times are the seed time. The wireframes assignment's dates were moved back after a real on-time submission so it shows as past and graded. The sidebar badges cost one extra request per dashboard page | ✅ **accepted 2026-12-08 (owner):** fine in the separate demo database |
| U71 | 2026-12-08 | Notifications: the review modal's "notify" checkbox and the resubmission request store `notify_student`; nothing is sent until Phase 10 (the toast says so) | ✅ **resolved in Phase 10:** the stored `notify` choice now decides whether the student is notified (graded, regraded, resubmission) |
| U72 | 2026-12-08 | The sidebars have no "Notifications" or "Q&A" entries (sidebar markup unchanged). The notifications page is reached from the bell's "View all" and the dashboard widget; the instructor Q&A page from the dashboard's "unanswered questions" row and notification links | note (sidebar entries could be added in Phase 14 with owner approval) |
| U73 | 2026-12-08 | The announcement "Publish" select (no date input in the original markup) offers "Immediately" plus 4 fixed slots at 08:00 in the browser's time zone (tomorrow, in 2 days, in 3 days, next Monday), sent with their offset. Any other time works through the API | note |
| U74 | 2026-12-08 | The profile page's notification switches are still prototype (Phase 14). The server already honours the stored preferences (`notify_grades`, `notify_announcements`, `notify_deadlines`, `notify_qa_replies` (off by default)) | ✅ done 2026-12-10: profile notification switches load and save the stored preferences |
| U75 | 2026-12-08 | Students page: the roster, progress, last active, view modal, message modal and CSV export are real; the grade column shows "—" and the 4 KPI tiles are still prototype (gradebook/analytics in Phase 13) | ✅ done in Phase 13 (grade = §4.10 final + letter, KPIs real) |
| U76 | 2026-12-08 | Email is sent only for announcements with "send email", deadline reminders and instructor application decisions (other events notify in the app). Plain-text English emails, no retry queue (a failure is logged without details, the in-app notification still exists). Emails run in a background thread after commit; Phase 15 may move them to a task queue | note: unchanged in Phase 15. Email sending stays in a background thread after commit; a task queue (Celery/RQ + Redis) is worth adding only when email volume or retries need it |
| U77 | 2026-12-08 | Without cron, a scheduled announcement is delivered the first time a notifications/announcements page or the bell loads after its time (any user). With `publish_announcements` every 5 minutes, delivery is at most 5 minutes late | note |
| U78 | 2026-12-08 | Conversations live in the notifications page (messages card + modal with reply). Students have no "new message" button (no markup for it); they reply to instructors or write through the API. Instructors start conversations from the Students page | note |
| U79 | 2026-12-08 | Admin messaging is not built (no requirement). Instructor application decisions come from the Django admin for now: changing a pending instructor to active = approved, to suspended = declined (Phase 11 adds the admin pages) | ✅ Phase 11: admin users page approves/declines (decline = student account, U84) |
| U80 | 2026-12-08 | Q&A has no editing and no pagination (lesson lists are short; instructor list capped at 200). New strings (notifications, Q&A, messages, emails) are English only (i18n Phase 14) | note |
| U81 | 2026-12-08 | Demo notifications for earlier demo events are created at seed time, so their times are the seed time (same as U70, accepted for the demo DB) | ✅ accepted (U70) |
| U82 | 2026-12-08 | Duplicate protection and the scheduled-delivery claim are tested through the DB constraints and repeated runs, not real parallel threads (SQLite test DB, as U63). Re-run on PostgreSQL in Phase 15 | note: as U63 (re-run on PostgreSQL only if the owner moves to it) |
| U83 | 2026-12-08 | Regression tests: `quiz_e2e.mjs` sometimes read the intro before the API answered (its wait matched text already in the prototype markup; an extra notifications request per page made this more likely) → the wait now also needs the server-only title and breadcrumb (test only). `instructor_e2e.mjs` needs an absolute thumbnail path | ✅ fixed (tests only) |
| U84 | 2026-12-09 | Declining an instructor application turns the account into an **active student** account (as the prototype page did), not a suspended one; the decline email says so | ✅ as built |
| U85 | 2026-12-09 | Audit rows keep the email an actor had at the time (append-only snapshot), also after anonymisation. Purging personal data from the audit log needs a retention decision | ✅ **decided 2026-12-10 (owner):** audit entries are kept for **2 years**; after that, expired entries and the deleted-account email addresses they carry are removed by a deliberate maintenance command, never automatically. Procedure in §10 "Audit-log retention". The command is specified, not built: the owner closed development with Phase 15, so it is a separate request (first expiry no earlier than 2 years after the first real audit entry; the real DB has none today) |
| U86 | 2026-12-09 | U43 limits: single-item structural endpoints (create/delete/reorder modules and lessons) answer 409 for instructors on published courses (the builder's curriculum save is the reviewed path); adding/removing/relinking materials of published courses answers 409 until the materials editor (Phase 14, U44). Quizzes/assignments of published courses are edited live (they are versioned per attempt already) | ✅ updated 2026-12-10: materials of published courses are now staged in the revision (U114); module/lesson single-item endpoints unchanged |
| U87 | 2026-12-09 | Invitation emails link to the forgot-password page with the email filled in (no separate invitation token; the reset code proves the mailbox). Created users have an unusable password until then | as built |
| U88 | 2026-12-09 | Settings page: "Require email verification" and "2FA for staff" stay off and locked ("Not available yet"); logo upload, test email, clear cache and backup buttons are disabled until Phase 14 (owner decision). The fake "Last backup" text is replaced by "Available in a later update." | ✅ done 2026-12-10: email verification works and can be switched on; logo, test email, clear cache and backup wired; only 2FA stays locked (D6) |
| U89 | 2026-12-09 | Admin dashboard: the four counters, recent registrations and the queue are real; the daily-active-users chart and "System health" card stay sample data until analytics (Phase 13). The courses counter = published courses | ✅ done in Phase 13 (DAU chart + measured health checks) |
| U90 | 2026-12-09 | Browser test bug found: after a server field error (duplicate email) the users/category modals kept the error's custom validity, so the next edit could not be submitted → modals now clear old server errors when opened. The settings page re-enabled the two locked switches after loading → fixed | ✅ fixed |
| U91 | 2026-12-09 | Scratchpad cleared between sessions (Phase 10 fixtures lost); regression runner and fixtures recreated from the transcript in `scratchpad/p11/` (same fixtures as §13) | note |
| U92 | 2026-12-09 | Phase 12 API placement differs from the §5 plan (`me/certificates/`, `me/progress/`, `me/achievements/`): student endpoints are under `/api/v1/learn/` like the rest of the Phase 7–9 student API, achievements are returned inside `progress/`; public ones (`certificates/verify/{code}/`, `courses/{id}/reviews/`) are at the root as planned | ✅ decided (consistency) |
| U93 | 2026-12-09 | No `Achievement` table: the catalogue (6 badges) lives in code and `UserAchievement.code` is DB-checked against it. Adding a badge = code change + migration of the check. Keeps the real DB free of reference rows | ✅ decided |
| U94 | 2026-12-09 | Certificate code DB check is `LIKE 'EDN-%' AND LENGTH = 13` (a regex check needs REGEXP, which SQLite only has inside Django connections); the full alphabet/format is enforced by the service and tested | ✅ decided |
| U95 | 2026-12-09 | The student dashboard's "7-day streak" sidebar card and dashboard XP/streak tiles are still prototype values: they belong to the dashboard work in Phase 13 (the API values exist since Phase 12: `learn/progress/` `streak`, `xp`). Profile page counts → Phase 14 | ✅ done: dashboard (Phase 13); profile counts (Phase 14) read `learn/dashboard/` (enrolled, certificates) and `instructor/dashboard/` (courses, students) |
| U96 | 2026-12-09 | Demo data: earlier seeders record lesson completions at seed time, so the demo student's "this week" lesson count and weekly-hours chart are concentrated in the latest weeks, and review dates are clamped to the enrollment date ("Yesterday"). Real records, honest numbers; only the demo history is short | note |
| U97 | 2026-12-09 | Certificate "Download" opens the preview and the browser's print dialog (save as PDF), like the prototype's "Download PDF" button; no server-side PDF | note |
| U98 | 2026-12-09 | Phase 13 API placement differs from the §5 plan: student endpoints are `learn/dashboard/`, `learn/streak/`, `learn/recommended/` (not `me/…`, consistent with U92); deadlines and activity are part of `dashboard/`, recent lessons stay on `enrollments/`; `instructor/activity/` is part of `instructor/dashboard/`. Instructor/admin paths as planned | ✅ decided (consistency) |
| U99 | 2026-12-09 | Gradebook: the prototype had one fixed course, so a course picker (published/archived own courses, busiest first, `?course=` honoured) is created in JS with existing classes next to "Save grades". A computed score cannot be cleared (it comes from attempts/submissions); clearing an adjusted cell resets it | ✅ decided |
| U100 | 2026-12-09 | Sidebar card text: student card shows the real streak ("Start a streak today" at 0); admin card shows the overall health status instead of the invented "99.98 % uptime" (no uptime monitor exists); the instructor tip's invented "32 %" statistic is removed (tip kept) | ✅ decided (no invented figures) |
| U101 | 2026-12-09 | Definitions: **daily active users** = distinct users with a successful login or recorded study time that day (platform time zone); **at risk** = no activity for 14 days, or final grade < 60; **inactive** (dashboard) = enrolled, not completed, no activity for 7 days; **active this week** = activity in the last 7 days | ✅ decided |
| U102 | 2026-12-09 | Health checks report only what is measured: API response time, database query latency + storage use, video = "External" (YouTube/Vimeo embeds, count of video lessons), email = "Not configured" in development (console backend), "Operational" only with the SMTP backend. So the demo shows "Some services need attention" (true: email is not configured) | ✅ decided (honest) |
| U103 | 2026-12-09 | Revenue stays $0 everywhere (no payments app); instructor analytics shows the simulated purchase total only as a tooltip on the Revenue tile, admin reports/CSV in a separate "Simulated sales (not revenue)" column (§4.9) | ✅ as designed |
| U104 | 2026-12-09 | Shared chart helper (`js/dashboard.js`): an all-zero series (e.g. revenue) divided by zero (`NaN` SVG attributes) and small integer maxima gave repeated axis labels (0,1,2,2,3). Fixed in JS (all-zero → 0–4 axis; small counts rounded up to a multiple of 4). Found by the browser test's console check | ✅ fixed |
| U105 | 2026-12-10 | **Email change and confirmation** use stateless signed links (no token table, no migration): the link carries user id + new + old address and stops working once the address changed; 48 h validity; password required to request; the old address is notified at request and at completion; administrators are never blocked by the verification setting (they could lock everyone out). Accounts created before Phase 14 (all demo students/instructors) are unconfirmed: with the setting on they are blocked at login until they open the link that sign-in sends them (at most one every 2 minutes); the setting stays **off** by default | ✅ decided |
| U106 | 2026-12-10 | **Clear cache** clears only data caches (the platform-settings cache) and deliberately keeps throttle and lockout counters, so it can't be used to reset rate limits | ✅ decided (security) |
| U107 | 2026-12-10 | **Backups:** SQLite online backup API into `BACKUP_DIR` (`backend/backups/`, 0700; files 0600), integrity-checked, newest `DJANGO_BACKUP_KEEP` (10) kept, never downloadable over HTTP (copy them with server access). **Restore:** stop the server, copy the chosen backup over `db.sqlite3` (keep the old file), start the server. Non-SQLite databases answer 409 (production database choice: Phase 15). A backup can't run inside an open transaction on the same connection (it would wait forever), so the service refuses that case (tests use `TransactionTestCase`) | ✅ decided |
| U108 | 2026-12-10 | **Test email** is sent synchronously so failures can be reported (502 with a safe message, no secrets). In development (console backend) the page says honestly that the message was written to the server log, not delivered | ✅ decided (honest) |
| U109 | 2026-12-10 | Profile switches with no feature behind them (Autoplay next lesson, Video quality, Recommendations and offers) are shown off and disabled with "Not available yet" (same pattern as D6/U88) | ✅ decided (honest) |
| U110 | 2026-12-10 | No sidebar entry for the instructor profile (sidebar markup unchanged, U72 policy): it is reached from the topbar menu ("My Profile", "Settings"). Administrators have no self-profile page: their profile link opens Platform Settings | note |
| U111 | 2026-12-10 | **Pre-existing XSS fixed:** the dashboard shell inserted the user's name, email and role without escaping (a name like `<img onerror>` ran in every dashboard). Now escaped; the brand name from settings is escaped too | ✅ fixed |
| U112 | 2026-12-10 | Branding: the logo is shown inside the existing `.brand-mark`, the site name from settings replaces the hard-coded brand, and the platform default language applies to visitors who have not chosen one. Signed-in users' language and theme come from their account | ✅ as built |
| U113 | 2026-12-10 | **Translations (i18n):** the prototype's dictionary (`js/i18n.js`, English/Somali draft) covers only navigation, sidebar and the home hero; page content is English on every page. Phase 14 makes the language choice work end to end (saved per account, platform default) and keeps new strings in English, the same pattern. Translating page content needs Somali text reviewed by a native speaker. **Owner question**: translate page content (which pages), or keep the current scope | ✅ **decided 2026-12-10 (owner):** page content stays in English; the Somali translation is kept for menus and sidebar (current `js/i18n.js` scope) |
| U114 | 2026-12-10 | **U44 as built:** on a published course (instructor, approval on) adding a file/link or removing a material goes into the open revision (202); files are staged in private storage `revision-materials/` and deleted on withdraw, discard or after approval; renaming and reordering stay live (minor); changing a link's address stays 409. The working copy marks rows `pending` / `pendingRemoval`; the review diff lists Material rows; approval fails with 409 if the lesson was deleted meanwhile. In the builder, the delete confirmation briefly closes the lesson window (Bootstrap can't stack two modals) and reopens it. Tests found the new `pending-materials/` URL was caught by the `courses/{id}/{action}/` route → route order fixed | ✅ as built |
| U115 | 2026-12-10 | U61/U66 (quiz/assignment fields with no input in the original builder) stay API-only as decided; not in the Phase 14 list. **Owner question** whether to add any inputs (needs markup approval) | ✅ **decided 2026-12-10 (owner):** quiz and assignment settings stay API-only; no builder inputs are added |
| U116 | 2026-12-10 | Demo settings wrote backups to `demo_data/backups/` even for throwaway copies → `BACKUP_DIR` now follows `DEMO_MEDIA_DIR` (browser tests never touch the demo folder). Django 5.2 on Python 3.14 can't clone SQLite test databases with `forkserver`, so the suite runs with `--parallel 1` | ✅ fixed / note |
| U117 | 2026-12-10 | `admin_e2e.mjs` (Phase 11 test) failed 2 checks on every Phase 14 run, both test timing: it read the dashboard's "pending review" counter as soon as the user count appeared (both load in parallel; it still held the prototype text "3 pending review"), and clicked "Edit category" while the previous modal was still fading out (Bootstrap ignores it). A reproduction showed the page correct (5 items, no console errors) → the test now waits for the values; and its Phase 11 expectation "Phase 14 buttons disabled" was updated to the Phase 14 behaviour. Test-only changes, 53/53 | ✅ fixed (tests only) |
| U118 | 2026-12-10 | **Security bug fixed (found in the Phase 15 throttle review):** `REST_FRAMEWORK["NUM_PROXIES"]` was unset, and DRF then identifies a client by the whole `X-Forwarded-For` header, which any client can send. Changing that header on each request escaped every per-IP limit (login 10/min, registration, password reset, certificate checks, email links). Now `NUM_PROXIES = DJANGO_NUM_PROXIES` (default **0** = connection address only; behind N trusted proxies set N). The audit log uses the same rule and stores only valid IP addresses. Tests: forged header still hits the login limit (429 on the 11th), audit row keeps 127.0.0.1, proxy case picks the address the proxy added | ✅ fixed |
| U119 | 2026-12-10 | **General rate limits:** the `anon`/`user` rates existed but were never attached. Now `AnonRateThrottle` (per IP, `DJANGO_THROTTLE_ANON`, default 600/min: generous because campus/office visitors share one address) and `UserRateThrottle` (per account, `DJANGO_THROTTLE_USER`, 1200/min) apply to every endpoint without its own stricter throttle. Test settings raise them (the suite runs from one address); a dedicated test checks they work | ✅ decided |
| U120 | 2026-12-10 | **Content-Security-Policy** (`apps/core/security.py`, middleware after `SecurityMiddleware`). Pages: `default-src 'self'`; scripts from `'self'`, the exact Bootstrap bundle URL and two SHA-256 hashes (the inline theme script and the `onclick="window.print()"` handler via `'unsafe-hashes'`), **no `'unsafe-inline'`/`'unsafe-eval'` for scripts**; styles `'self' 'unsafe-inline'` (the prototype uses `style=""` attributes everywhere; changing that would change markup) + the two jsDelivr paths + Google Fonts; fonts from the icon path + fonts.gstatic; frames only the two video hosts (= `EMBED_ORIGINS`); `object-src 'none'`, `base-uri 'self'`, `form-action 'self'`, `frame-ancestors 'none'`; `upgrade-insecure-requests` when HTTPS redirect is on. API: `default-src 'none'`; media: sandbox; Django admin: its own `'self'` policy; Swagger untouched (development only). A test scans every page for inline scripts, handlers and external URLs, so a new one fails the suite until the policy is updated. `DJANGO_CSP_REPORT_ONLY` / `DJANGO_CSP_ENABLED` for emergencies (deploy check core.W002 warns). Also `Permissions-Policy` (camera, microphone, geolocation, payment, usb off) | ✅ done |
| U121 | 2026-12-10 | **Logging:** console always (journald under systemd), plus a rotating file with `DJANGO_LOG_FILE` (10 MB × 5). Production: Django at WARNING (4xx/5xx, CSRF and security events), `apps.*` at INFO (backups, deliveries). Django's default logging puts the `django` logger at INFO, so its level is set explicitly. No passwords, tokens or email bodies are logged (existing rule) | ✅ done |
| U122 | 2026-12-10 | **Deployment pieces:** `collect_frontend` (only allowlisted files, marker file, refuses a non-empty foreign folder, the frontend root or a parent of it, rebuilds from scratch: 55 files = 3 CSS, 36 HTML, 16 JS); `deploy/` examples (nginx, systemd, environment, cron); `requirements-dev.txt` (coverage) and `requirements-prod.txt` (gunicorn). `manage.py` defaults to the development settings and `.env` is read inside the settings, so **cron and manual commands must export `DJANGO_SETTINGS_MODULE`** (the crontab example does) | ✅ done |
| U123 | 2026-12-10 | Found on the production stack: a copied development `.env` with `API_DOCS_ENABLED=True` made `/api/docs/` live in production. Production now reads only `DJANGO_PROD_API_DOCS` (default off), with a test that loads the prod settings with development flags set. README warns not to reuse a development `.env` | ✅ fixed |
| U124 | 2026-12-10 | **Query review:** a growth test on 35 list/dashboard endpoints (public, student, instructor, admin) counts queries, adds more courses, enrollments, attempts, submissions and notifications, and fails if any count rises. All stay flat (the related-courses endpoint may drop by one when its fallback query is not needed). Existing `assertNumQueries` tests (gradebook, dashboards) unchanged | ✅ done |
| U125 | 2026-12-10 | **Coverage** (`coverage run --source=apps,config manage.py test --parallel 1`, tests and migrations omitted): **95% total** (9,782 statements, 450 missed). Lowest: `seed_demo` 79%, `learning/admin.py` 79%, `backup_database` 85%, `core/views.py` 88%, `courses/revisions.py` 88% (the settings modules for dev/demo/prod, `asgi.py` and `wsgi.py` show 0% because the suite runs with test settings; prod settings are exercised in subprocess tests). No target was set in the roadmap; the gaps are defensive branches and management-command error paths | ✅ measured |
| U126 | 2026-12-10 | **Production walkthrough** (`tools/browser/production_walkthrough_e2e.mjs`): nginx (HTTPS, test certificate) → gunicorn 3 workers → prod settings, FileBasedCache, `NUM_PROXIES=1`, on a demo copy. Every page of every role plus the public pages: no CSP violation, no console error, no 5xx; Secure/HttpOnly/SameSite cookies; CSRF (missing token, foreign Origin) refused; role isolation; avatar upload served by nginx; Django admin; hidden paths 404; forged `X-Forwarded-For` throttled. Chromium sometimes drops CDN requests on its very first page while its certificate verifier starts (`ERR_CERT_VERIFIER_CHANGED`, test certificate only), so the test loads one warm-up page first | ✅ done |
| U127 | 2026-12-13 | **Email ownership verification for sign-ups** (owner request after the deployment readiness audit). Builds on Phase 14 (signed links, login gate, `email_verified`): (1) required by default: migration `core 0013` sets the default and switches the existing settings row on; administrators can still switch it off on the settings page (e.g. while email is being set up), and admins are never blocked. (2) Links: `django.core.signing` + own salt + 48 h; **single-use by state**: once confirmed, the same link answers "already used" and changes nothing; it stops working if the account's address changes. Expired (genuine but old) vs invalid links have their own message and `code` (`link_expired` / `invalid_link`). Residual: if an administrator later clears `email_verified` by hand, an unexpired old link for the same address would confirm it again (no per-link record kept; accepted). (3) Login refused for unconfirmed students/instructors (only after the correct password, as before) and a fresh link is sent, at most one per account every 2 min. (4) **Public resend** `POST /api/v1/auth/email/verification/resend/ {email}`: same answer for every address; only unconfirmed, non-suspended, non-admin, non-deleted accounts are mailed; 10/h per IP, 5/h per address, plus the 2-minute cooldown per account. (5) **Sign-up without account discovery**: while verification is required, a taken address gets exactly the answer a new sign-up of that role gets (status, fields, wording), costs the same password hashing, is audited (`registration_refused`, reason `email_exists`) and the owner gets a notice email (at most one per hour); with verification off, the old "already exists" error stays (a new student would be signed in, so hiding it is impossible). (6) Confirming never changes `status`: instructors still need an administrator's approval; pending instructors see the approval message first. (7) Existing unconfirmed accounts: blocked at sign-in with a fresh link; admin-invited accounts confirm through the reset code (Phase 14). Demo seed marks demo accounts confirmed (fictitious addresses). (8) Links use `DJANGO_SITE_URL` when set (no Host header or proxy scheme in emails) | ✅ done |
| U128 | 2026-12-13 | **No background threads for email by default**: `EMAIL_ASYNC` default False (opt-in `DJANGO_EMAIL_ASYNC=True`), `EMAIL_TIMEOUT` 15 s (`DJANGO_EMAIL_TIMEOUT`). PythonAnywhere web apps do not run threads, so a threaded send could silently never happen. Trade-off accepted: password-reset and resend responses take longer when an email is really sent, a timing signal about which addresses exist; it is limited by the per-IP and per-address throttles. Large announcement emails are sent inside the publishing request (readiness report M8) | ✅ done |
| U129 | 2026-12-13 | **Login page**: no Admin option and no "(demo)" label; "I am a Student / Teacher" with the note that the account decides the dashboard. The choice never affects signing in (the API never read it; `LoginSerializer.role` removed); it only points "Sign up" at the student or instructor form. Admins sign in on the same form and land on the admin dashboard (server redirect by role) | ✅ done |
| U130 | 2026-12-13 | **`/django-admin/login/` brute force** (readiness report S1: 12 wrong passwords, no limit): Django's own login view is replaced by a redirect to `/login.html?next=/django-admin/`; it never checks a password. Staff administrators sign in with the LMS lockout, throttles and audit log and are sent back to `/django-admin/` (`safe_redirect_path` allows it only for `is_staff` admins); others go to their dashboard. Back office itself unchanged | ✅ done |
| U131 | 2026-12-13 | **PythonAnywhere configuration**: `backend/deploy/env.pythonanywhere.example` (`DJANGO_NUM_PROXIES=1`, `DJANGO_EMAIL_ASYNC=False`, single-process cache or file cache, Gmail SMTP on free accounts, `DJANGO_SITE_URL`, Force-HTTPS fallback). **Real email delivery has not been tested** (no SMTP credentials used in this work): it must be checked on the server with the settings page's test email and a real sign-up | open (owner: test on the server) |
| U132 | 2026-12-12 | Certificate redesign (owner request, before this change set): see §8. Backend tests passed after it; the browser *progress* suite was not re-run then | info |
| U133 | 2026-12-13 | The original demo database's `admin@edunova.so` password no longer matches `demo_data/demo_credentials.txt` (changed by hand at some point; student and instructor still match). Browser runs set it on their throwaway copies only. Run `seed_demo --reset-passwords` on the demo DB to realign it | info |
| U134 | 2026-12-13 | **Old links after an administrator un-confirms** (residual gap noted in U127). `User.email_verified_changed_at` is stamped by `User.save()` whenever `email_verified` changes in either direction (Django admin form, confirmation, reset code; tracked from the value loaded from the database; `.update()` querysets bypass it and application code never uses them for this field). Every link now carries its issue time (`t`, ms); a link issued at or before the last change is refused with `link_used` ("already used or replaced by a newer one", with the new-link form). Links sent before this change (no `t`) are accepted only while the state has never changed since. No per-link table needed; still stateless signing | ✅ done |
| U135 | 2026-12-13 | **Login page**: the Google/Microsoft "Coming soon" buttons (never connected) and the "or continue with email" divider removed. **Login password minimum 6 → 8**: `minlength="8"` on the page and `min_length=validators.FLOOR` (8) in `LoginSerializer`, the floor every platform password must meet (`PlatformMinimumLengthValidator`, settings range 8–32). A shorter password is refused as a field error before any account lookup: identical for known and unknown addresses, and it does not count toward lockout (no account can have one). An account given a shorter password outside the platform (e.g. `set_password` in a shell) would need a password reset | ✅ done |
| U136 | 2026-12-15 | **"No verification email in Gmail" (local)**: investigated, no code defect. `backend/.env` uses `DJANGO_EMAIL_BACKEND=…console.EmailBackend` with no SMTP host, user or password (Settings page SMTP fields empty too), so every email (confirmation links included) is printed in the `runserver` terminal and never leaves the machine, by design for development (`apps/core/mail.py:delivery_mode()` = "development"). Send errors are not hidden: with SMTP, account emails log "Sending account email failed" + traceback on the console logger (`apps/accounts/emails.py:_dispatch`, sync since U128); the Settings page test email reports failures directly. Links in development come from the request host (`http://localhost:8000/…` or `http://127.0.0.1:8000/…`, matching how the site was opened) because `DJANGO_SITE_URL` is empty: correct locally. `smtp.gmail.com:587` reachable from this machine, STARTTLS ok, AUTH offered (connection test, no login). Real delivery **not tested**: no credentials exist and none were invented. `.env.example` now documents Gmail App Password setup (comments only). Owner action: set the SMTP variables in `backend/.env`, restart, `manage.py sendtestemail` | open (owner adds credentials) |
| U137 | 2026-12-15 | **EduNova is completely free** (owner request). Removed, not hidden: `Course.price` (+ its 0–500 check), `PlatformSettings.currency`, the `SimulatedPurchase` model/table, Django admin page and "simulated" access type, the enroll `expectedPrice` check (409 on a changed price), the price filter and price sorts of the catalog API, `price` in every course API (catalog card/detail, manage, admin review), price in course revisions, revenue/"simulated sales" in instructor analytics, admin reports and the reports CSV. Enrollment = one `POST …/enroll/` (body ignored) for any active student and published course → `access_type` "free", immediate access to every lesson, material, quiz, assignment and certificate (none of them ever checked a price); duplicate protection unchanged (409 + DB unique). **Replacements (so the dashboards keep their layout):** admin reports: "Course completions" tile, per-month chart, CSV column and a "Completed" column in Top courses; instructor analytics: "Certificates issued" tile; public stats `freeCourses` = published courses. **Frontend (no redesign):** cards and course page show "Free" (no currency); one-click "Enroll now" (no purchase dialog); "Gift course" button removed; catalog "Price" filter and price sort options removed; price inputs removed from the course builder and quick-edit modal; currency select removed from Settings. **Migrations:** core 0014, courses 0006, learning 0003 (§9). **Kept on purpose:** the `Permissions-Policy: payment=()` security header (it *blocks* the browser payment API), historical audit-log rows that mention a simulated price (the audit log is append-only), decided course revisions (history; the code ignores a leftover "price" in any revision) | ✅ done |
| U138 | 2026-12-15 | **Stored XSS in bar-chart labels** (found by the browser suites while verifying U137, with a course titled `<img onerror>`): `LMS.charts.hbars` (`js/dashboard.js`) put labels into `innerHTML` unescaped; labels are course titles (instructor analytics completion, student dashboard progress) and category names (admin reports). The CSP blocked the inline handler, so no script ran, but HTML was injected. Fixed: labels go through `LMS.esc` (title attribute and text); source-guard test added. Existed before U137 | ✅ done |
| U21 | 2026-12-07 | Screenshot comparison vs the original commit shows ≤ 121 isolated anti-aliasing pixels per page (≤ 0.012 %, max channel difference 14/255; with the same static server, only 3 pages differ, by ≤ 22 px and ≤ 4/255). Likely cause: the dashboard shell now renders after the session request, which shifts rasterisation timing. Not visible, no layout/colour change | info |

---

## 12. Session log

| Date | Session summary |
|---|---|
| 2026-12-07 | Analysed all 28 HTML pages, 14 JS files and 3 CSS files. Wrote architecture, data model, API catalogue and roadmap. |
| 2026-12-07 | Owner approved with 10 corrections → revision 2 (seeding per phase, Testimonial moved to core, auth hardening, integrity rules for quizzes/gradebook/certificates/submissions/enrollments, simulated purchases separated from revenue, file exposure policy, dependency fixes, tracker fix, verified versions, design-preservation policy). Phase 0 started. |
| 2026-12-07 | **Phase 0 completed.** Backend skeleton, settings (dev/test/prod), DRF + docs, core app, safe frontend allowlist server, `/django-admin/`, health endpoint. 37/37 tests pass, dev check and prod deploy check clean, curl smoke test OK, no migrations, no frontend file changed. Stopped for owner approval before Phase 1. |
| 2026-12-07 | **Phase 1 completed** (approved by owner). `accounts` app: email-based `User` + `UserManager`, `InstructorProfile`, `UserPreferences` (auto-created), `PasswordResetCode`; 12 DB check constraints; `session_version` session invalidation; Django admin. `AUTH_USER_MODEL` set, then the first migration `accounts.0001_initial` created, tested (83/83) and applied. End-to-end superuser + admin login verified on the real DB with Argon2id. One form bug found and fixed (U13). Stopped for owner approval before Phase 2. |
| 2026-12-07 | **Phase 2 completed** (approved by owner with conditions). U11 resolved (public session-hash methods), U12 resolved (privilege model + migration `0002_privilege_constraints`). Full auth API with CSRF, lockout, rate limits, safe redirects, reset codes, page guards. Frontend connected through 3 JS files only (no HTML/CSS). 142/142 tests; browser E2E 23/23 on the real DB; screenshot comparison against the original commit. Session restarted mid-phase (scratchpad lost; baseline screenshots regenerated from git `HEAD`). One unexplained account left for the owner (U15). Stopped for owner approval before Phase 3. |
| 2026-12-07 | **Phase 3 completed** (approved by owner). `PlatformSettings` (secure defaults, 3-level validation, unavailable protections locked off, no stored secrets), admin settings + audit-log API (LMS admins only), append-only `AuditLog` (model, queryset, admin, API, DB triggers), `audit()` with secret redaction, auth/settings/Django-admin events recorded, settings wired into auth (password length, lockout, sign-ups, domains, instructor approval, idle timeout) and maintenance mode. 5 bugs caught before release (U27), 1 pre-existing fixed (U29). 184/184 tests; browser E2E 23/23 and screenshots on a throwaway DB copy; no frontend file changed. Real DB: settings row, empty audit log. Stopped for owner approval before Phase 4. |
| 2026-12-07 | **Phase 4 completed** (approved by owner; decisions U15 keep, U22 server minimum 8 + settings page to match, U25 ask before Phase 9, U26 keep and document; demo data in a separate database). `courses` app (5 models, 13 constraints, counters, visibility, ownership rule), `core.Testimonial`, read-only public catalog API matching the prototype's data shapes and filters, private file storage, `seed_demo` with a two-check guard, separate demo DB seeded (17 users, 14 courses, 237 lessons). Real DB: schema only. 1 bug caught by tests (U32). 216/216 tests. No frontend file changed. Stopped for owner approval before Phase 5. |
| 2026-12-07 | **Phase 5 completed** (approved by owner). Home, catalog, course details and the dashboard global search connected to the API (JS-only changes + one `id` attribute; no CSS change). Honest values everywhere (—, 0, real hours; no invented numbers, sample reviews, invented instructor sentence or fake discount). Loading/empty/error/404 states. All API text escaped (XSS fixture rendered as text). No private lesson content in any page. 224/224 tests; browser E2E 53/53 and auth regression 23/23 on demo-DB copies; empty-catalog check on a real-DB copy; side-by-side screenshots (home/catalog heights identical to the original). Open for the owner: U37 (static marketing claims), U38 (discount). Stopped for owner approval before Phase 6. |
| 2026-12-08 | **Phase 6 completed** (owner decisions U37 replace claims with real data, U38 real price only). Course management API under `/api/v1/manage/` (ownership via scoped querysets → 404, admin manages all), status workflow with decisions, audit and signals, module/lesson CRUD + reorder + atomic curriculum PUT, secure thumbnail and material uploads, file cleanup, admin approve/reject API, public media in dev. Frontend: instructor course table and course builder connected; U37 claims replaced. 5 bugs caught before release incl. a builder data-loss race (U47). 266/266 tests; browser instructor 23/23, public 59/59, auth 23/23. Real DB: schema only. Open: U43 (live edits of published courses), U44 (materials UI), U33 (video files). Stopped for owner approval before Phase 7. |
| 2026-12-08 | **Phase 7 completed** (owner decisions U33 approved video providers only, U43 revision workflow planned for Phase 11, U44 materials UI planned for Phase 14). `learning` app: enrollment with simulated purchases (never revenue), access rules (enrolled / free preview / manager), progress + completion + resume + study time, notes, course and lesson bookmarks, permission-checked downloads, approved YouTube/Vimeo embeds. Frontend: course details (enroll, continue, preview), learning page, My Courses, Bookmarks, dashboard continue/progress; no HTML/CSS change. 2 real bugs found by the browser test and fixed (SQLite lock, ordering, U58); 49 order-dependent tests fixed (U59). 300/300 tests; browser learning 42/42, instructor 24/24, public 59/59, auth 23/23. Real DB: schema only. Stopped for owner approval before Phase 8. |
| 2026-12-08 | **Phase 8 completed** (owner decisions: U33 links only, U43 Phase 11, archived courses keep enrolled access). `quizzes` app: authoring for owners/admins, placement on course/module/lesson, multiple choice + true/false with points/explanations/order, availability/attempt limit/time limit/pass mark, attempts with per-attempt snapshots, server deadline + expiry command, idempotent submit, row locks + DB constraints, review only when allowed, passing completes the quiz lesson (U56). Frontend: quiz page (list/intro/run/result/review), learning-page quiz link, builder step 3 on the server; JS + 10 `id` attributes, no CSS. 349/349 tests (49 new); browser quiz 41/41 (first run: 2 test timing waits fixed, no app bug), learning 42/42, instructor 24/24, public 59/59, auth 23/23. Real DB: schema only. Open: U61 (builder fields, owner question), U25. Stopped for owner approval before Phase 9. |
| 2026-12-08 | **Phase 9 completed** (owner decisions: U25 penalty once per late submission, settings wording in Phase 14; U61 quiz builder fields API-only until Phase 14). `assignments` app: authoring for owners/admins with placement, rubric, attachments, deadlines, late and attempt rules; server drafts; text/file submissions with content-validated private uploads and permission-checked downloads; grading with rubric, one-time late penalty (waivable), regrading history, resubmission requests, withdraw; snapshots keep history unchanged after edits; lesson completion by submit or pass. Frontend: student and instructor assignment pages, builder step 4, learning-page links, live sidebar badges: JS only, **no HTML/CSS change**. 405/405 tests (56 new); browser assignment 43/43 (run 1 stopped at builder step 4: demo seed fixed, app fix: prefer the lesson-linked assignment), quiz 41/41, learning 42/42, instructor 24/24, public 59/59, auth 23/23. Real DB: schema only. Stopped for owner approval before Phase 10. |
| 2026-12-08 | **Phase 10 completed** (owner decisions: U25 penalty once, never re-applied on regrade (new test); U61/U66 API-only; U67 Phase 13; U70 accepted; U71 real delivery now). `communication` app: announcements (one/all courses, priority, scheduled once-only delivery, optional email), notification service + receivers for 13 events with dedup keys and preferences, notifications API (pagination, unread, read one/all), daily deadline reminders in the platform time zone, lesson Q&A with likes and instructor answers, student–instructor messages, safe email logging. Frontend: bell, dashboard widget, notifications pages (D8), announcements, students roster + messages, lesson Q&A, instructor Q&A page (D8): JS + 2 `id` attributes, no CSS. Bugs caught: same-second key collision and reseed duplicates (review-round key), naive scheduled times (now 400), prototype count flash on the dashboard. 458/458 tests; browser communication 48/48 (run 1 46/48: test timing), all regressions pass after 2 test-only fixes (U83). Real DB: schema only. Stopped for owner approval before Phase 11. |

| 2026-12-09 | **Phase 11 completed** (owner decisions: build U43 now; connect existing settings incl. maintenance + audit-log view, Phase 14 items stay). Admin API: users (paging, search, create + invitation, edit, role/status with session end, reset, delete or anonymise per §4.12, guards for self/admins/privileged/course owners), instructor applications, approval queue + review diff, revision approve (conflicts, `force`)/reject, featured, archive with student notifications, categories CRUD. U43 course revisions: classification, working copy, submit/withdraw/discard, ids-preserving apply, private proposed thumbnails, one open revision per course. Frontend: admin dashboard/users/courses/settings connected, new audit-log page (D8), live queue badge, builder + course list revision states, invitation prefill: JS + 8 `id` attributes, no CSS. 2 UI bugs found by the browser test and fixed (U90). 507/507 tests (49 new); browser admin 53/53 and all 7 regressions pass (communication needed its time-relative demo fixture rescheduled, test only). Real DB: schema only. Stopped for owner approval before Phase 12. |
| 2026-12-09 | **Phase 12 completed** (owner approved the start). Certificates (random `EDN-` codes, issued exactly once, auto-issue setting, admin issue/revoke, snapshots, anonymisation), public verification API + new `verify-certificate.html` (D8); course reviews (enrollment required, one per student, rating cache by signal, weighted instructor rating, public "First L." names, moderation admin); achievements engine on the existing signals (catalogue in code), streak in the platform time zone, XP; progress API. Frontend: progress page, certificate preview + verification link, course-details reviews and form; JS + 9 `id` attributes, no CSS. Demo seed: 4 certificates, 15 reviews, achievements. 528/528 tests (21 new); browser progress 47/47 + 8 regressions pass (public suite's "no ratings yet" expectations updated, test only). Real DB: schema only. Stopped for owner approval before Phase 13. |
| 2026-12-09 | **Phase 13 completed** (owner approved the start). `gradebook` app (GradeOverride, §4.10 service with a fixed query count, atomic and audited editable API, demo seed) and `analytics` app (student, instructor and admin dashboards; students list, detail and CSV; instructor analytics; admin daily active users, health, reports and CSV). Revenue stays 0 and simulated sales are kept apart. The student dashboard's streak and points cards now read the Phase 12 data. Frontend: every remaining hard-coded number on these pages is replaced, and the gradebook is wired (JS + `id`s only). Browser tests found two shared-chart bugs, now fixed (U104). 550/550 tests; 10 browser suites green. Stopped for owner approval before Phase 14. |
| 2026-12-10 | **Phase 14 completed** (owner approved the start). Self-service profile (strict edit, Pillow-checked square photo, password change, preferences and theme/language synced to the account, email confirmation and email change by signed link with old-address notices, verification gate on login, self-service deletion via the §4.12 rule) and an instructor profile page (D8). Admin settings fully wired: logo, test email (honest development mode), clear cache (keeps rate limits), SQLite backups (integrity-checked, never downloadable, `backup_database` command), SMTP settings drive mail. U44 materials editor in the builder; on published courses additions/removals are staged in the review (U114). Fixed: pre-existing XSS in the dashboard shell (U111), route-order bug found by tests (U114), demo backups folder (U116). JS only, no CSS, no existing HTML changed; 2 new pages copy existing shells. 594/594 tests (44 new); browser profile/settings 87/87 and all 10 regressions pass (admin needed test-only timing fixes, U117). Real DB: schema only. Owner questions: U113 (translations), U115 (builder fields). Stopped for owner approval before Phase 15. |
| 2026-12-10 | **Phase 14 approved** by the owner, with decisions U113 (page content stays English; Somali kept for menus and sidebar) and U115 (quiz/assignment settings stay API-only). **Phase 15 started.** |
| 2026-12-10 | **Phase 15 approved by the owner as the final development phase. Project complete.** U85 decided: 2-year audit-log retention; expired entries and deleted-account emails removed by a deliberate maintenance command (procedure in §10; command specified, built only on a new request). No further phases. |
| 2026-12-13 | **Post-launch change set (U127–U131)** after the PythonAnywhere readiness audit (`EDUNOVA_DEPLOYMENT_READINESS_REPORT.md`): login page without the Admin choice, `/django-admin/` sign-in through the LMS lockout, email verification required with expired/invalid/used outcomes, public resend, enumeration-safe sign-up, emails without background threads, PythonAnywhere environment example. Results: 632/632 backend tests; browser: auth 35/35, profile/settings 88/88, admin 53/53, dashboards 60/60; real email delivery not tested. |
| 2026-12-13 | **Pre-deployment fixes (U134–U135)** (owner request): old confirmation links no longer work after an administrator un-confirms an address; Google/Microsoft buttons removed; login minimum 8 characters. Results: 637/637 backend tests; browser auth 36/36, profile/settings 88/88. Real email delivery still untested |
| 2026-12-15 | **Local migration + closure check** (owner request). Backup `backend/backups/db-before-migrate-20261215-102459.sqlite3` (SQLite online backup; `PRAGMA integrity_check` ok; 5 users, 1 course, same as the live file), then `migrate`: `accounts.0003_email_verified_changed_at`, `core.0013_email_verification_required` applied, no unapplied migrations left. Email verification is now ON locally; 4 non-admin test accounts are unconfirmed and confirm through the link printed in the `runserver` console at sign-in. No accounts modified or reset. Git: database, `backups/`, `.env`, `media/`, `demo_data/`, `.venv/` and `.coverage` are ignored; the only new untracked files are the two migrations, `deploy/env.pythonanywhere.example` (empty secret placeholders only) and the readiness report. Nothing committed or pushed (owner's decision). Results: 637/637 backend tests, browser auth 36/36, profile/settings 88/88. **Real email delivery still untested.** `EDUNOVA_DEPLOYMENT_READINESS_REPORT.md` §0 updated with the post-audit status |
| 2026-12-15 | **Email delivery investigation (U136)**: local server uses the console backend and has no SMTP credentials, so no email can reach Gmail; Gmail SMTP reachable; `.env.example` Gmail guidance added. No settings, credentials, database or frontend changed |
| 2026-12-15 | **Platform made completely free (U137)** (owner request; Gmail SMTP paused, email verification untouched) + **U138** chart-label XSS fix found on the way. Results: 637/637 backend tests; all 13 browser suites pass on demo copies (see §13). Migrations written and verified on a demo copy, then applied to the local `db.sqlite3` with the owner's approval (next row) |
| 2026-12-15 | **Local database migrated (U137)** with the owner's approval. Backup `backend/backups/db-before-free-migrations-20261215-122028.sqlite3` (SQLite online backup; `integrity_check` ok, 0 foreign-key violations; 6 users, 1 course, 1 enrollment, 1 lesson progress, 1 certificate). `migrate`: core 0014, courses 0006, learning 0003 OK; 0 unapplied. Checksums of users, courses, modules, lessons, enrollments, lesson progress, certificates and audit log identical before/after; migrated DB `integrity_check` ok, 0 FK violations, audit-log triggers present, `require_email_verification` still on. Role walkthrough on the real DB inside one rolled-back transaction (visitor pages; teacher creates → builds → submits; admin approves, settings, reports; student catalog → free enrollment → lesson → duplicate 409 → enrolls in course 1): **30/30**, checksums unchanged afterwards (nothing kept). Full suite 637/637. Not committed |
| 2026-12-10 | **Phase 15 completed** (owner approved the start). CSP and Permissions-Policy middleware (U120), proxy-aware client IP fixing a throttle bypass (U118), general rate limits (U119), deploy checks for cache and CSP, production API docs switch (U123), logging (U121), `collect_frontend` + `deploy/` + requirements files (U122), query growth tests (U124), coverage 95% (U125), production walkthrough through nginx + gunicorn (U126), README backend section, per-role release checklist. 621/621 tests; all 12 browser suites green. No migrations; no frontend file changed. **All phases complete**; waiting for owner approval. Owner question: U85 |
---

## 13. Commands executed & test results

| Date | Phase | Command | Result |
|---|---|---|---|
| 2026-12-07 | 0 | `python3 -m venv backend/.venv` | OK |
| 2026-12-07 | 0 | `pip install Django<5.3 djangorestframework djangorestframework-camel-case django-filter drf-spectacular Pillow argon2-cffi python-dotenv` | OK (resolved Django 5.2.20) |
| 2026-12-07 | 0 | PyPI metadata check (release dates, Python classifiers) | All support 3.14 except camel-case (undeclared, U5); Django 5.2.20 too new (U4) |
| 2026-12-07 | 0 | `pip install Django==5.2.19` + `pip check` | OK: "No broken requirements found" |
| 2026-12-07 | 0 | Import/smoke test of all packages on Python 3.14.10 | OK (camelize/underscoreize, Argon2id hash) |
| 2026-12-07 | 0 | `pip freeze > requirements.txt` | 21 pinned packages |
| 2026-12-07 | 0 | `git check-ignore backend/.env backend/.venv/…` | Both ignored ✅ |
| 2026-12-07 | 0 | `python manage.py check` (dev) | "System check identified no issues (0 silenced)" ✅ |
| 2026-12-07 | 0 | `python manage.py test` (1st run) | 35/36 OK. 1 failure: `check --deploy` warning W021 (HSTS preload) → handled per U7 |
| 2026-12-07 | 0 | `python manage.py test` (after U7 + added preload opt-in test) | 1 failure in the new test only: `shell` prints an auto-import banner before the value; assertion fixed to read the last line |
| 2026-12-07 | 0 | `python manage.py test -v 2` (final) | **Ran 37 tests: OK** ✅ (frontend 14, API 14, settings 9). "Skipping setup of unused database(s)", so no DB touched |
| 2026-12-07 | 0 | `DJANGO_SETTINGS_MODULE=config.settings.prod … manage.py check --deploy --fail-level WARNING` | "no issues (1 silenced)", exit 0 ✅ |
| 2026-12-07 | 0 | `runserver 127.0.0.1:8765` (DB path pointed at the scratchpad) + curl | Pages/CSS/JS 200 with correct types; `/student/` → 302; health `{"status":"ok"}`; `/api/v1/nope/` JSON 404; docs/schema 200; `/django-admin/` 302; admin static 200; `.env`, `manage.py`, `db.sqlite3`, `.git/config`, `BACKEND_PROGRESS.md`, traversal variants all 404; security headers present ✅ |
| 2026-12-07 | 0 | `ls backend/db.sqlite3`; scratch DB size | No project DB; scratch DB 0 bytes (deleted) ✅ |
| 2026-12-07 | 0 | `git diff --name-only HEAD` | 0 tracked (frontend) files changed ✅ |
| 2026-12-07 | 1 | `manage.py check` (after adding `apps.accounts` + `AUTH_USER_MODEL`) | 0 issues ✅ |
| 2026-12-07 | 1 | `manage.py makemigrations --dry-run -v 3 accounts` | Preview: 4 models, 12 constraints, 1 index ✅ |
| 2026-12-07 | 1 | `manage.py makemigrations accounts` | Created `apps/accounts/migrations/0001_initial.py` (side effect: empty `db.sqlite3`, U10) |
| 2026-12-07 | 1 | `manage.py test` (1st run) | 82/83: one **test** error. The expired-code test moved `expires_at` before `created_at`, which the new constraint correctly rejects; the test now back-dates both |
| 2026-12-07 | 1 | `ls -la db.sqlite3` + read-only table listing | 0 bytes, no tables, then deleted ✅ |
| 2026-12-07 | 1 | `manage.py test` (2nd run) | **83/83 OK** ✅; no real DB created by tests |
| 2026-12-07 | 1 | `manage.py migrate --plan` | contenttypes → auth → **accounts.0001** → admin → sessions ✅ |
| 2026-12-07 | 1 | `manage.py migrate` | 19 migrations applied OK ✅ |
| 2026-12-07 | 1 | `manage.py showmigrations` + SQLite table listing | All `[X]`; `accounts_*` tables present; **no `auth_user`**; 6 CHECK constraints in `accounts_user` ✅ |
| 2026-12-07 | 1 | `manage.py makemigrations --check --dry-run` | "No changes detected" ✅ |
| 2026-12-07 | 1 | `createsuperuser --noinput --email Smoke.Admin@Example.COM …` (real DB, dev settings) | Stored lower-case, role admin, staff+superuser+active, hash `argon2$argon2id`, preferences created ✅ |
| 2026-12-07 | 1 | `runserver :8766` + curl admin login (upper-case email, CSRF token) | 302 → `/django-admin/`; index 200; users list 200; wrong password → 200 form (not logged in) ✅ |
| 2026-12-07 | 1 | Delete smoke-test user | users 0, preferences 0 (cascade) ✅ |
| 2026-12-07 | 1 | `manage.py test -v 2` (final) | **Ran 83 tests: OK** (accounts: models 38, admin 8; core: api 14, frontend 14, settings 9) ✅ |
| 2026-12-07 | 1 | dev `check`; prod `check --deploy --fail-level WARNING` | 0 issues; 0 issues (1 silenced, U7) ✅ |
| 2026-12-07 | 1 | `git diff --name-only HEAD` | 0 frontend files changed ✅ |
| 2026-12-07 | 2 | Read `django/contrib/auth/base_user.py` + `__init__.py` | Confirmed: framework calls only public `get_session_auth_hash()` / `get_session_auth_fallback_hash()`; Phase 1 overrode the private helper (U11) |
| 2026-12-07 | 2 | `node tools/browser/screenshots.mjs` (baseline, before JS changes) | 18 screenshots; only console error: pre-existing `favicon.ico` 404 (U20). *(Lost in a session restart; regenerated below from git `HEAD`.)* |
| 2026-12-07 | 2 | `makemigrations accounts --name privilege_constraints` | `0002_privilege_constraints.py` (2 constraints removed, 2 added) |
| 2026-12-07 | 2 | `manage.py check`; `makemigrations --check --dry-run` | 0 issues; no changes ✅ |
| 2026-12-07 | 2 | `manage.py test` (after backend changes, before new tests) | 6 expected failures from intended behaviour changes (no automatic staff, 401 for anonymous API, guarded dashboard pages); tests updated |
| 2026-12-07 | 2 | prod `check --deploy --fail-level WARNING` | Failed: 8 drf-spectacular W001 warnings (unknown auth class, missing type hints) → fixed with an OpenAPI extension + return-type hints; then clean ✅ |
| 2026-12-07 | 2 | `manage.py test` (with `test_auth_api.py`) | Failures from the per-IP rate limits inside two loop tests (the limiter working as designed) → cache cleared per iteration; over-long `next` fixed (U16b) → **142/142 OK** ✅ |
| 2026-12-07 | 2 | `manage.py migrate` (real DB) | `accounts.0002_privilege_constraints` OK; 6 user constraints verified in SQLite schema; 0 users ✅ |
| 2026-12-07 | 2 | `node --check` on `js/main.js`, `js/dashboard.js`, `js/pages/auth.js`, tools | Syntax OK ✅ |
| 2026-12-07 | 2 | `node tools/browser/auth_e2e.mjs` (run 1, real DB) | 7 pass, then stopped at the first logout. Debug run showed the app works (logout POST 200 → `/login.html`); the script clicked the dialog during Bootstrap's fade-in (ignored by design) → script waits for `shown.bs.modal` |
| 2026-12-07 | 2 | `auth_e2e.mjs` (run 2) | 21/22: last step hit the per-IP login rate limit (10/min) instead of the account lockout → script waits 61 s before the lockout check |
| 2026-12-07 | 2 | `auth_e2e.mjs` (run 3, after session restart) | **23/23 PASS** ✅ (registration, guards, navbar, logout, field errors, generic login error, safe/unsafe next, pending instructor, forgot→email code→reset→login, single-use code, lockout, no unexpected console errors) |
| 2026-12-07 | 2 | DB check after E2E, then cleanup | Student locked + Argon2id + not staff; instructor pending/inactive with profile; reset code used. 7 `e2e.*` accounts and all test sessions deleted; `student@edunova.so` left untouched (U15) |
| 2026-12-07 | 2 | Screenshots: original (`git archive HEAD`, static server) vs Phase 2 (Django), plus original vs original and Phase-2 code on the same static server | Original renders deterministically (0 px). Phase 2 via Django: 9/18 identical, rest ≤ 121 px / ≤ 14/255. Same server: 15/18 identical, rest ≤ 22 px / ≤ 4/255. Overlay of the worst case: isolated anti-aliasing pixels only (U21) ✅ |
| 2026-12-07 | 2 | Final: `manage.py test` · dev `check` · prod `check --deploy` · `makemigrations --check` · `git diff --stat` | **142/142 OK** (accounts: auth API 43, models 40, admin 8; core: frontend 19, API 14, settings 9) · 0 issues · 0 issues (1 silenced, U7) · no changes · only `js/main.js`, `js/dashboard.js`, `js/pages/auth.js` changed ✅ |
| 2026-12-07 | 3 | `makemigrations core` + hand-written `0002_settings_row_and_audit_protection.py`; `makemigrations --check` | 0001 + 0002 created; no changes ✅ |
| 2026-12-07 | 3 | `manage.py test` (existing suite after core changes) | 140/142: two intended changes (404 now has base href; core now has migrations); tests updated → 142/142 ✅ |
| 2026-12-07 | 3 | `manage.py test` (with 42 new Phase 3 tests) | 4 problems: singleton `created_at` NULL, `requireStaff2fa` round-trip, blank domain entry, `?actorEmail=` ignored. Debug runs confirmed one audit row per failed login and located the query-parameter issue → fixes (U27); `0001` regenerated (not yet applied) |
| 2026-12-07 | 3 | `manage.py test` | **184/184 OK** ✅ |
| 2026-12-07 | 3 | prod `check --deploy --fail-level WARNING` | 0 issues (1 silenced, U7) ✅ |
| 2026-12-07 | 3 | `manage.py migrate` (real DB) | `core.0001_initial`, `core.0002_settings_row_and_audit_protection` OK ✅ |
| 2026-12-07 | 3 | sqlite3 probe on real DB (insert, then UPDATE/DELETE, then rollback) | Triggers present; UPDATE and DELETE → "audit log is append-only"; settings row = secure defaults; audit rows after rollback: 0 ✅ |
| 2026-12-07 | 3 | `auth_e2e.mjs` on a throwaway copy (`DJANGO_DB_PATH`) | **23/23 PASS** ✅ |
| 2026-12-07 | 3 | Audit log of that browser run + secret scan | 22 rows (2 registered, 3 logins, 7 failed, 2 blocked, 1 locked, 4 logouts, reset requested/failed/completed); 14 secrets checked (passwords, emailed code, `SECRET_KEY`, password hashes): **no leaks** ✅ |
| 2026-12-07 | 3 | Browser screenshots: `/404.html` vs `/student/nope.html`; maintenance page | Nested 404 pixel-identical to root 404 (styled); maintenance page = 404 design with maintenance texts, status 503 ✅ |
| 2026-12-07 | 3 | Final: tests · dev `check` · prod `check --deploy` · `makemigrations --check` · `showmigrations` · real DB state · `git diff --stat` | **184/184 OK** (core: settings 30, audit 12, frontend 20, API 14, settings-file 9; accounts: auth API 48, models 42, admin 9) · 0 issues · 0 (1 silenced) · no changes · all 4 project migrations applied · 1 user (U15), 0 audit rows, 1 settings row · frontend diff unchanged since Phase 2 ✅ |
| 2026-12-07 | 4 | `makemigrations courses core` | `courses.0001_initial` (17 operations), `core.0003_testimonial` ✅ |
| 2026-12-07 | 4 | `seed_demo` with real (dev) settings | Refused: "this is not the demo database", exit 1 ✅ |
| 2026-12-07 | 4 | Guard with demo settings but the connection pointed at `db.sqlite3` (simulated misconfiguration) | Refused: "… is the real database" ✅ |
| 2026-12-07 | 4 | `DJANGO_SETTINGS_MODULE=config.settings.demo`: `migrate`, `seed_demo`, `seed_demo` again | Demo DB created; 1st run: 3 testimonials, 17 users, 8 categories, 14 courses, 56 modules, 237 lessons, 4 resources created; 2nd run: 0 created (idempotent) ✅ |
| 2026-12-07 | 4 | Private resource `file.url` (demo DB) | Raised "Private files have no public URL" after the U32 fix; file readable (594 bytes) ✅ |
| 2026-12-07 | 4 | `manage.py test` (first run with 31 new tests) | 215/216: Phase 0 storage-location test assumed test settings used the real folders → now checks base settings + new "tests never use the real folders" test → **216/216 OK** ✅; real `media/` and `private_media/` folders not created |
| 2026-12-07 | 4 | prod `check --deploy --fail-level WARNING` | 0 issues (1 silenced, U7) ✅ |
| 2026-12-07 | 4 | `manage.py migrate` (real DB) | `core.0003_testimonial`, `courses.0001_initial` OK; row counts afterwards: users 1 (U15), categories/courses/modules/lessons/resources/testimonials/audit 0 ✅ |
| 2026-12-07 | 4 | Live smoke test on the demo DB (runserver demo settings + read-only requests) | 8 categories with counts; 14 courses, pagination; search "flutter"; web+Beginner+free; featured {1,2,3,4,6}; price-asc; detail #1: 4 modules / 16 lessons / 3.6 h, 2 previews, 2 quizzes, **no lesson content leaked**; related; top instructors; testimonials; stats ✅ |
| 2026-12-07 | 4 | Final: tests · dev/demo `check` · `makemigrations --check` · `showmigrations` · `git diff --stat` | **216/216 OK** (courses: catalog 31; core: settings 30, frontend 20, API 14, audit 12, settings-file 10; accounts: auth API 48, models 42, admin 9) · 0 issues · no changes · all applied · frontend diff unchanged since Phase 2 ✅ |
| 2026-12-07 | 5 | `node --check` on every changed JS file | Syntax OK ✅ |
| 2026-12-07 | 5 | `seed_demo` (demo DB) after adding bios | 0 created, all updated; bios present ✅ |
| 2026-12-07 | 5 | Demo-DB copy fixtures (`DEMO_DB_PATH=… manage.py shell`) | XSS course id 15 (title `<img src=x onerror="window.__xss=1">XSS Test Course`, `<script>` subtitle, HTML objective), draft id 16, student `e2e.search@example.com` |
| 2026-12-07 | 5 | `public_pages_e2e.mjs` (run 1) | **53/53 PASS** ✅ (home 13, catalog 19, details 20, global search 1) |
| 2026-12-07 | 5 | `auth_e2e.mjs` on a second demo copy (regression) | **23/23 PASS** ✅ |
| 2026-12-07 | 5 | Full-page screenshots, original commit (static server) vs Phase 5 (demo copy), desktop + phone | Same design; heights identical for home (5082 px / 6000+ px) and catalog (1818 / 4336 px); details −20 px (different review content); no console errors ✅ |
| 2026-12-07 | 5 | Empty-catalog check on a copy of the real DB | Empty states for categories/featured/instructors; counters 1/0/0/—; "Showing 0 courses"; id=1 → 404; no console errors. Found: testimonials had no empty state → added ✅ |
| 2026-12-07 | 5 | `manage.py test` | 224/224 OK (contract test strengthened with a real related card) ✅ |
| 2026-12-07 | 5 | Final: `public_pages_e2e.mjs` again · tests · dev/prod checks · `makemigrations --check` · JS syntax · real DB counts · `git diff --stat` | **53/53** · **224/224** · 0 issues (prod: 1 silenced, U7) · no changes · OK · users 1 (U15), courses 0, audit 0 · 6 JS files + 1 HTML attribute, no CSS ✅ |
| 2026-12-08 | 6 | `manage.py test apps.courses` after U37 stats change | 1 failure: my expectation counted a course published exactly 30 days earlier as "this month" → corrected to 2 ✅ |
| 2026-12-08 | 6 | U37 HTML edits | Block-removal step refused by its own balance assertion (no change made) → redone with the exact block text ✅ |
| 2026-12-08 | 6 | `sqlmigrate core 0004` / `courses 0002` | core 0004 = no-op (triggers safe); courses 0002 = table rebuild of lesson resources (fine) ✅ |
| 2026-12-08 | 6 | `manage.py check` after adding management serializers | DRF error: one child field instance shared by two lists → field factory ✅ |
| 2026-12-08 | 6 | prod `check --deploy` | 3 drf-spectacular warnings → model colour choices, `ENUM_NAME_OVERRIDES`, explicit operation id → clean ✅ |
| 2026-12-08 | 6 | `seed_demo` (demo DB) + `migrate` (demo + real) | 4 workflow courses created (1 draft, 3 pending); real DB 0 courses ✅ |
| 2026-12-08 | 6 | `manage.py test` with `test_manage.py` | 2 failures: seed counts (expected, updated) and blank objectives rejected (bug, U47b) → **263/263**, then +3 guards → **266/266** ✅ |
| 2026-12-08 | 6 | Demo copy fixtures | `amina.yusuf@edunova.so` + `admin@edunova.so` password set on the copy; foreign course id 2 (Farah); 1200×675 JPEG |
| 2026-12-08 | 6 | `instructor_e2e.mjs` run 1 | 10/15: the thumbnail had uploaded (server log: 200, image served); the test raced ahead (URL changes before upload ends); search after rename; own expected 404 in console → test waits for step 2 to be visible |
| 2026-12-08 | 6 | `instructor_e2e.mjs` run 2 | 20/23: **real bug** — lesson added during an autosave was dropped (U47a) → builder fixed; crafted-request check targeted my *pending* course (correct 409) → retargeted to a draft |
| 2026-12-08 | 6 | `instructor_e2e.mjs` run 3 | **23/23 PASS** ✅ (table, filter, full builder flow incl. thumbnail + curriculum + submit, pending lock, edit modal, duplicate, delete rules, unpublish → hidden, crafted 404s, builder refuses foreign course, admin approve → public, catalog shows uploaded thumbnail) |
| 2026-12-08 | 6 | `public_pages_e2e.mjs` (+6 U37 checks) | 57/59: CSS capitalises the badge (compare `textContent`); "University" came from a testimonial author line → check the removed row instead → **59/59** ✅ |
| 2026-12-08 | 6 | `auth_e2e.mjs` regression | **23/23** ✅ |
| 2026-12-08 | 6 | Screenshots (original vs Phase 6): home, instructor courses, builder step 1 | Same design; real data; step-2 capture skipped (hash-only navigation fires no load event in the screenshot script) |
| 2026-12-08 | 6 | Final: tests · checks · JS syntax · real DB · `git diff --stat` | **266/266** (courses: manage 39, catalog 31, contract 11; core 86; accounts 99) · 0 issues · OK · triggers present, users 1, courses/decisions/audit 0, no real media folders · 12 frontend files (JS + owner-approved U37 text), **no CSS** ✅ |
| 2026-12-08 | 7 | `makemigrations` · `sqlmigrate core 0005` / `courses 0003` | learning 0001 (7 tables, 13 constraints); core 0005 = **no-op** (triggers safe); courses 0003 = lesson table rebuild (no triggers there) ✅ |
| 2026-12-08 | 7 | `manage.py test apps.learning` (first run) | 28/29: my heartbeat test sent a position above the input limit (400 is correct) → test value fixed → **29/29** ✅ |
| 2026-12-08 | 7 | `manage.py test` (full) | 49 failures + 1 error: 5 old `SimpleTestCase` classes depended on test order (U59) → `TestCase`; one Phase 6 test used an `.mp4` link now refused by U33 → YouTube link → **295/295** ✅ |
| 2026-12-08 | 7 | `migrate` + `seed_demo` (demo) · `migrate` (real) | demo: 25 enrollments, 18 simulated purchases, 2 notes, 5 bookmarks, 7 study days; progress computed (68 %, 35 %, 100 %, 11 %, 100 %, 0 %); real DB: tables only, 0 rows, triggers present ✅ |
| 2026-12-08 | 7 | Demo copy fixtures (`DEMO_DB_PATH=… manage.py shell`) | password set for `student@edunova.so` + `fartun.m@mail.so` on the copy; YouTube link `https://www.youtube.com/watch?v=dQw4w9WgXcQ` on course 1's first lesson and "Flexbox Layouts in Practice" (copy only); a note by Fartun (id 3); args: paid course 12, free course 11, not-enrolled course 4 |
| 2026-12-08 | 7 | `learning_e2e.mjs` run 1 | 40/42: own deliberate 409 counted as console error (test); **real bug**: "Continue Learning" opened the wrong course (ordering, U58b) → fixed + regression test (30/30) |
| 2026-12-08 | 7 | `learning_e2e.mjs` run 2 (fresh copy) | 41/42: **real bug**: HTTP 500 "database is locked" on the heartbeat during a lesson switch (U58a) → SQLite IMMEDIATE transactions + timeout |
| 2026-12-08 | 7 | `learning_e2e.mjs` run 3 (fresh copy) | **42/42 PASS** ✅, 0 server errors in the log (preview modal + sandboxed embed, visitor 401, login → "Continue learning", simulated purchase dialog + 409 duplicate, free enroll, completion counters, next/URL, resume, sidebar resume, notes escaped/persist/delete, lesson bookmark, Q&A empty state, 4 materials + attachment download, YouTube embed in the player, honest "no video", My Courses counts, dashboard continue list, bookmarks pages, catalog bookmark persists, not-enrolled page, crafted 403/404s, logout 401 + redirect) |
| 2026-12-08 | 7 | `public_pages_e2e.mjs` (Phase 5 fixtures on a fresh copy: XSS id 203, draft 204) | **59/59** ✅ |
| 2026-12-08 | 7 | `auth_e2e.mjs` (fresh copy) | **23/23** ✅ |
| 2026-12-08 | 7 | `instructor_e2e.mjs` run 1 | stopped at step 2: its lesson used an `.mp4` link, now refused (U33, server 400 with only a generic toast) → builder modal checks the link with a clear message; test uses YouTube + new refusal check |
| 2026-12-08 | 7 | `instructor_e2e.mjs` run 2 (fresh copy) | **24/24 PASS** ✅ |
| 2026-12-08 | 7 | Screenshots original (`git archive HEAD`, static) vs Phase 7: learning, My Courses, Bookmarks, dashboard (desktop + phone) | Same layout and components; real data and honest states ✅ |
| 2026-12-08 | 7 | Final: tests · dev/demo/prod checks · `makemigrations --check` · JS syntax · real DB · `git diff --stat` | **300/300** (learning 30, courses 85, core 86, accounts 99) · 0 issues (prod: 1 silenced, U7) · no changes · OK · users 1 (`student@edunova.so`), courses/enrollments/purchases/notes/audit 0, triggers present, no real media folders · Phase 7 touched 5 JS files, **no HTML, no CSS** ✅ |
| 2026-12-08 | 8 | `makemigrations` · `sqlmigrate core 0006` | quizzes 0001; core 0006 = **no-op** (triggers safe) ✅ |
| 2026-12-08 | 8 | `manage.py test apps.quizzes` (development runs) | Bugs found by tests and fixed before release: nested unknown-field check (moved to `to_internal_value`), an `assert` used as a security check (→ explicit raise), deadline helper called `now()` twice (599 vs 600 s) → **49/49** ✅ |
| 2026-12-08 | 8 | prod `check --deploy` (`DJANGO_DEBUG=False`) | drf-spectacular W001 (operationId + `Type` enum collisions) → explicit operation ids + `QuestionTypeEnum`/`LessonTypeEnum` → clean ✅ |
| 2026-12-08 | 8 | `migrate` + `seed_demo` (demo) · `migrate` (real) | demo: 2 quizzes (10 + 8 questions), 3 attempts via the services (student HTML 9/10 passed; Fartun CSS 5/8 failed, HTML 10/10); second seed run idempotent; real DB: tables only, 0 rows ✅ |
| 2026-12-08 | 8 | Quiz copy fixtures | password `E2e-Quiz-Pass-2026!` (copy only) for `student@edunova.so`, `amina.yusuf@edunova.so`, `fartun.m@mail.so`; args: CSS quiz 2, HTML quiz 1, my old attempt 1, Fartun's attempt 3 (`node quiz_e2e.mjs <url> <pw> 2 1 1 3`) |
| 2026-12-08 | 8 | `quiz_e2e.mjs` run 1 | 4/9 then stopped: the test read the intro before the API answered (the static prototype title matched its wait) and one check wrongly treated the real "Module 3 ·" subtitle as prototype text → waits/check fixed (test only) |
| 2026-12-08 | 8 | `quiz_e2e.mjs` run 2 | **41/41 PASS** ✅ (list + statuses, learning-page link + disabled manual completion + crafted 409, intro settings/breadcrumb, run + no key in the running attempt, autosave, interruption → resume with answers/flag, submit 7/8 → result + 8 reviews + `<code>`, duplicate submit unchanged, PATCH after submit 409, lesson completed + "Review quiz", builder loads module quiz, edit autosaves (version ↑, explanations kept), new quiz created, history unchanged after edit, XSS shown as text, 1-minute timer auto-submits, "No attempts left" + crafted 409, other student's attempt 404 ×3, cross-role 403s, logout 401 + redirect; no unexpected console errors) |
| 2026-12-08 | 8 | Regressions on fresh copies (fixtures as Phases 5–7: note 3, XSS 203, draft 204) | learning **42/42**, public **59/59**, auth **23/23**, instructor **24/24** ✅; no 500/traceback in any server log |
| 2026-12-08 | 8 | Final: tests · dev/demo/prod checks · `makemigrations --check` · `node --check` · real DB · `git diff` | **349/349** · 0 issues (prod: 1 silenced, U7) · no changes · OK · users 1, courses/enrollments/audit/quiz tables 0, triggers present · Phase 8 touched 4 JS files + `student/quiz.html` (ids only), **no CSS** ✅ |
| 2026-12-08 | 9 | `makemigrations` · `sqlmigrate core 0007` | assignments 0001; core 0007 = **no-op** (triggers safe) ✅ |
| 2026-12-08 | 9 | `manage.py test` (development runs) | The stricter Office check rejected the old fake .pptx fixture → fixture fixed. Test-only mistakes fixed: suspended user needs `is_active=False`; 2-char title failed `min_length`; file-deletion tests need `captureOnCommitCallbacks(execute=True)`; `dueAt` compared as instants (UTC); `BrowserClient` already enforces CSRF. No app bug found by the unit tests |
| 2026-12-08 | 9 | `migrate` + `seed_demo` (demo) · `migrate` (real) | demo restored from the pre-phase backup, migrated, seeded: 5 assignments (portfolio + wireframes with rubrics), 5 submissions via the services (Fartun portfolio needs review; Layla portfolio graded 88 by Amina, rubric 36/26/26; Bashir gallery late; student closures submitted; student wireframes graded 92); second run idempotent; real DB: tables only, 0 rows ✅ |
| 2026-12-08 | 9 | Assignment copy fixtures | password `E2e-Assign-Pass-2026!` (copy only) for `student@edunova.so`, `amina.yusuf@edunova.so`, `m.farah@edunova.so`; assignment ids 1–5 (1 portfolio, 2 sales, 3 wireframes, 4 closures, 5 gallery); Fartun's file id 3 (`node assignment_e2e.mjs <url> <pw> <workDir> 3`, with `DEMO_DB_PATH` + `DEMO_MEDIA_DIR` on copies) |
| 2026-12-08 | 9 | `assignment_e2e.mjs` run 1 | stopped at builder step 4: two assignments in module 4 of the demo course, the builder opened the wrong one → seed moves the gallery to module 3; builder now prefers the assignment linked to the module's lesson |
| 2026-12-08 | 9 | `assignment_e2e.mjs` run 2 | **43/43 PASS** ✅ (student: 5 demo assignments with real statuses, sidebar badge 3, Late filter, graded view 92/A-/grader/feedback/4 rubric bars, own file download, submitted view, withdraw (attempt not counted), allowed types/size shown, .exe refused in the browser, program renamed .pdf refused by the server, draft text + file survive reload, on-time submit with escaped comment, duplicate submit unchanged, learning-page link + lesson completed by submitting, late submit with "applied once" notice, other student's file 404, review API 403 for students; instructor: real table, badges 4, Late filter, review modal with late badge/file/−10% once preselected, download, letter grade, 85 − 10% once = 76.5, graded row, on-time work has no penalty option, resubmission request, student API 403, builder step 4 loads/autosaves (version up, due date kept)/rejects a rubric that doesn't add up/creates a new assignment, other instructor gets 404; student again: resubmission note + new attempt, late grade 45.9/60 explained; logout 401 + redirect; no unexpected console errors, 0 server errors) |
| 2026-12-08 | 9 | Regressions on fresh copies | quiz **41/41**, learning **42/42**, public **59/59**, auth **23/23**, instructor 23/24 → the checklist check expected the old "saving … not available yet" text → test updated → **24/24** ✅ |
| 2026-12-08 | 9 | Screenshots original (git HEAD, static) vs new (demo copy), 1366×900 | student graded, student pending, instructor submissions: same layout/components; only data differs (real badge counts, order by deadline, "· attempt N"). The Submitted column first showed relative times ("7 minutes ago") → changed to the prototype's `YYYY-MM-DD HH:MM` format; no console errors |
| 2026-12-08 | 9 | Final: tests · dev/demo/prod checks · `makemigrations --check` · `node --check` · real DB · demo media · `git diff` | **405/405** · 0 issues (prod: 1 silenced, U7) · no changes · OK · users 1, courses/enrollments/audit/assignment tables 0, triggers present, no `private_media` folder · demo media untouched by tests · Phase 9 changed 6 JS files, **no HTML, no CSS** ✅ |
| 2026-12-08 | 10 | `makemigrations` · `sqlmigrate core 0008` | communication 0001; core 0008 = **no-op** (triggers safe) ✅ |
| 2026-12-08 | 10 | `manage.py test apps.communication` (development runs) | Test-side fixes: create response is built before the on-commit delivery (check the DB); 2030 date exceeded the 365-day limit; "due in 2 days" expectation; GET with a body broke the query string. **App bugs found and fixed:** two course submissions in the same second shared one key (→ review-round key from the decision count, also stops reseed duplicates); a naive `publishAt` was read in server time (→ 400). Final **52/52** ✅ |
| 2026-12-08 | 10 | Frontend source guards | JS link regex mismatch (capturing groups) → same pattern as the server; one `${c.with.name}` in text → string concatenation; guard narrowed to the Phase 10 code (other code in those files is later phases' prototype) ✅ |
| 2026-12-08 | 10 | `migrate` + `seed_demo` (demo) · `migrate` (real) | demo restored from the pre-phase backup (an earlier seed had made duplicate admin notifications), migrated, seeded twice: 4 announcements (1 scheduled for tomorrow 08:00 platform time), 3 threads + Amina's answer, 1 conversation, 25 notifications; second run adds nothing ✅; real DB: tables only, **0 rows** ✅ |
| 2026-12-08 | 10 | Communication copy fixtures | password `E2e-Comm-Pass-2026!` (copy only) for the demo student, instructors and admin (`node communication_e2e.mjs <url> <pw>`, `DEMO_DB_PATH` + `DEMO_MEDIA_DIR` on copies) |
| 2026-12-08 | 10 | `communication_e2e.mjs` run 1 | 46/48: a wait for the bell list and the first announcement being the scheduled one (test only) |
| 2026-12-08 | 10 | `communication_e2e.mjs` run 2 | **48/48 PASS** ✅, 0 server errors (student: bell with real notifications + unread dot, bell links are pages of this area only, dashboard widget + real "N new", notifications page newest first, announcement opens in the page and marks its notification read, messages card + conversation + "Re:" reply, mark all read; lesson Q&A ask (HTML shown as text), delete own, like, reply; privacy: other users' notifications 404, student-to-student conversation 404, instructor endpoints 403; instructor: dashboard unanswered count → Q&A page, answer marked Answered + Instructor badge, count goes down, announcements list with reads + Scheduled, course list + concrete schedule times, empty form refused, publish now with Important + email to 5 recipients, schedule stored as an exact future instant, real students + message modal + message stored, instructor notifications page; other instructor can't delete/see/open Amina's items; student again: new announcement unread, link opens it, scheduled one invisible with no notification; delete announcement; admin: courses waiting for review, no messages card; logout 401 + page redirect; no unexpected console errors on any role) |
| 2026-12-08 | 10 | Regressions on fresh copies | learning **42/42**, public **59/59**, auth **23/23**, assignment **43/43**; instructor 3/4 (thumbnail fixture path `p10/../p8/thumb.jpg` not read by the file chooser → absolute path) → **24/24**; quiz 5/9 (wait raced with the API, U83) → **41/41**; 0 server errors ✅ |
| 2026-12-08 | 10 | Screenshots original (static) vs new (demo copy), 1366×900 | bell dropdown, dashboard widget, lesson Q&A, announcements, students, instructor dashboard: same layout and components, real data; new notifications and Q&A pages use the existing shell/classes; "1 reads" → "1 read" fixed; no console errors |
| 2026-12-08 | 10 | Final: tests · dev/demo/prod checks · `makemigrations --check` · `node --check` · real DB · `git diff` | **458/458** · 0 issues (prod `--deploy`: 1 silenced, U7) · no changes · OK · communication tables 0 rows, triggers present · Phase 10 changed 5 JS files + 1 new JS file, 2 `id` attributes, 4 new D8 pages, **no CSS** ✅ |
| 2026-12-09 | 11 | `manage.py test` (after backend, before frontend tests) | 497/499: prod deploy check failed on drf-spectacular W001/W002 for the new APIViews + a role enum name clash → `extend_schema(operation_id, responses)` + `AccountRoleEnum` → settings tests 10/10 |
| 2026-12-09 | 11 | `manage.py test` (backend complete) | **499/499 OK** |
| 2026-12-09 | 11 | `node --check` on `js/main.js`, `js/dashboard.js`, `js/pages/{admin,course-builder,instructor,auth}.js`, `tools/browser/admin_e2e.mjs` | Syntax OK |
| 2026-12-09 | 11 | `test_admin_frontend` + `test_frontend_contract` + `core.test_frontend` | 1 failure: an unescaped `${c.title}` in the (prototype) reports code → escaped → **43/43 OK** |
| 2026-12-09 | 11 | demo DB: `migrate` + `seed_demo` twice | 3 migrations applied; run 1 "course changes created 1", run 2 "updated 1" (idempotent); course 9 has 1 pending revision, live title unchanged |
| 2026-12-09 | 11 | real DB: `migrate` | 3 migrations applied; `CourseRevision` 0, notifications 0, users 1 (U15) — schema only ✅ |
| 2026-12-09 | 11 | `sqlmigrate core 0009` / `communication 0002`; `makemigrations --check`; dev + demo `check` | both `(no-op)`; no changes; 0 issues |
| 2026-12-09 | 11 | Phase 11 copy fixtures | every demo user's password set on the copy only (`E2e-Admin-Pass-2026!` for admin_e2e, `E2e-Quiz-Pass-2026!` for regressions); regressions use the Phase 7–10 fixtures (recreated in `scratchpad/p11/fixtures.py`: YouTube links + Fartun note for learning; XSS/draft clones for public); communication: the undelivered demo announcement rescheduled to now + 1 day on the copy |
| 2026-12-09 | 11 | `admin_e2e.mjs` run 1 | 17/18 then stopped: **real bug** — after the duplicate-email error the user modal kept the field's custom validity, so "edit" could not submit (U90) → `clearErrors` on open (users, categories, reject) |
| 2026-12-09 | 11 | `admin_e2e.mjs` run 2 | 30/33: test expectations (anonymised users are hidden from the list; the admin sees archived courses → public check must be anonymous; icon not in the select) |
| 2026-12-09 | 11 | `admin_e2e.mjs` run 3 | 51/53: **real bug** — the settings page re-enabled the locked "Email verification"/"2FA" switches after loading → fixed; the intended maintenance 503 added to the expected console errors |
| 2026-12-09 | 11 | `admin_e2e.mjs` run 4 | 52/53: category grid checked before it re-rendered (test wait) |
| 2026-12-09 | 11 | `admin_e2e.mjs` run 5 | **53/53 PASS** ✅; only 5xx = the deliberate maintenance-mode 503 (builder: published-course notice, working copy, submit changes, live title unchanged, list "Changes in review"; instructor 403 on admin API; dashboard real counts + queue + live badge + audit link; users paging/tab/search/own row protected/applications approve/add + invite/duplicate (any case)/edit/suspend/reactivate/delete/anonymise/reset; queue review modal diff → approve live, reject new course, approve new course, reject changes, badge follows; catalog feature, drafts not featurable, archive → public 404; categories create (HTML as text), edit, duplicate refused, delete, kept with courses; settings load, locked items, switch, number, refused value restored, domains normalised, general form, maintenance on → 503 for visitors / admin works, off; audit log rows/details/filter/search; instructor sees "Changes requested"; student 403 + page not served; logout) |
| 2026-12-09 | 11 | Regressions on fresh copies | learning **42/42**, public **59/59**, instructor **24/24**, auth **23/23**, quiz **41/41**, assignment **43/43**, communication 47/48 (the seeded "tomorrow" announcement is now in the past: time-relative demo data, not a regression) → rescheduled on the copy → **48/48**; 0 server errors |
| 2026-12-09 | 11 | `manage.py test` (final) | **Ran 507 tests: OK** ✅ (incl. prod `check --deploy` tests) |
| 2026-12-09 | 11 | Screenshots: original (`git archive HEAD`, static) vs Phase 11 (demo copy) for admin dashboard, users, courses, settings + new audit-log and notifications pages | Same layout, cards, tables and components; differences are the real data and the new "Audit log" sidebar item; no console errors |
| 2026-12-09 | 11 | `git diff --stat -- css`; `admin/dashboard.html` diff | No CSS change; dashboard: only 8 `id` attributes added (verified by stripping them) ✅ |
| 2026-12-09 | 12 | `manage.py check`; `makemigrations` | 0 issues; `core 0010` (SQL no-op), `courses 0005`, `learning 0002` — first version used a REGEXP check → replaced with portable `LIKE` + `LENGTH` (U94) |
| 2026-12-09 | 12 | `test apps.learning.tests.test_phase12` | **20/20 OK** first run; then + demo seed test → **21/21 OK** |
| 2026-12-09 | 12 | `core.test_frontend` + `test_phase12` + seed tests of catalog/quizzes/assignments/communication | **211/211 OK** |
| 2026-12-09 | 12 | demo DB: `migrate` + `seed_demo` twice | 3 migrations; run 1: certificates 4, reviews 15, achievements 8 created; run 2: 0 created (idempotent). Demo student: 2 certificates, streak 8, 4 badges |
| 2026-12-09 | 12 | real DB: `migrate` | 3 migrations applied; certificates 0, achievements 0, reviews 0 — schema only ✅ |
| 2026-12-09 | 12 | `manage.py test` (full) | **Ran 528 tests: OK** ✅ (incl. prod `check --deploy` tests); `makemigrations --check`: no changes |
| 2026-12-09 | 12 | prod `check --deploy --fail-level WARNING`; `spectacular --validate --fail-on-warn` | 0 issues (1 silenced, U7); schema valid, no warnings |
| 2026-12-09 | 12 | `node --check` on `js/main.js`, `js/pages/{student,course-details,verify-certificate}.js`, `progress_e2e.mjs`, `public_pages_e2e.mjs`; `sqlmigrate core 0010` | Syntax OK; `(no-op)` |
| 2026-12-09 | 12 | Phase 12 copy fixtures | `scratchpad/p12/regress.sh` (copy of the Phase 11 runner + `admin`, `progress` entries); every demo user's password set on each copy only |
| 2026-12-09 | 12 | `progress_e2e.mjs` | **47/47 PASS** ✅ first run, 0 server errors; re-run after the verify-page brand fix: 47/47 |
| 2026-12-09 | 12 | Regressions on fresh copies | learning **42/42**, instructor **24/24**, auth **23/23**, quiz **41/41**, assignment **43/43**, communication **48/48**, admin **53/53**; public 26/30: its Phase 5 checks expected "no ratings yet" → now compared with the API (test only) → **60/60** |
| 2026-12-09 | 12 | Screenshots: original (static `p11/orig`) vs Phase 12 (demo copy), 1366×900 | progress page: identical layout, real numbers; certificate modal with real code; reviews list/form with existing components; verify page uses the auth shell. Found: verify page brand empty + example code wrapping → brand filled by its script, `text-nowrap` on the example |
| 2026-12-09 | 12 | `git diff` of `student/progress.html` with the 9 ids stripped; `git diff --stat -- css` | identical to the original; no CSS change ✅ |
| 2026-12-09 | 13 | `manage.py test apps.gradebook apps.analytics` (development) | 1 error (contract test marker) → fixed; then OK |
| 2026-12-09 | 13 | `migrate` + `seed_demo` ×2 on the demo DB; `migrate` on the real DB | core 0011, gradebook 0001 applied; overrides created 1, then created 0 / updated 1 (idempotent); real DB 0 overrides ✅ |
| 2026-12-09 | 13 | `node dashboards_e2e.mjs` (demo copy) | 31/32 → gradebook opened on an empty course (picker now busiest first); 59/60 → test bug; 59/60 → chart `NaN` on all-zero revenue (U104 fixed); **60/60** ✅ |
| 2026-12-09 | 13 | `manage.py test --parallel 1` | **Ran 550 tests: OK** ✅ |
| 2026-12-09 | 13 | Browser regressions (each on a fresh demo copy) | learning 42/42, public 60/60, instructor 24/24, auth 23/23, quiz 41/41, assignment 43/43, communication 48/48, admin 53/53, progress 47/47; 0 server errors ✅ |
| 2026-12-09 | 13 | After the last JS fixes: targeted tests (analytics, gradebook, learning, core, contracts) + dashboards/admin/instructor browser tests | 165/165 OK; 60/60, 53/53, 24/24 ✅ |
| 2026-12-09 | 13 | `makemigrations --check` · `sqlmigrate core 0011` · prod `check --deploy --fail-level WARNING` · `spectacular --validate --fail-on-warn` · `node --check` (touched JS) | No changes · no-op · no issues (1 silenced) · exit 0 · OK ✅ |
| 2026-12-09 | 13 | CSS folder vs original; HTML of 7 touched pages with `id`s removed vs original; screenshots (7 pages) | CSS identical; HTML identical apart from `id`s; same layout, real values, no console errors ✅ |
| 2026-12-10 | 14 | `manage.py test apps.accounts / apps.core / apps.learning` (development runs) | New tests: profile 23, maintenance 13, deletion 2 all OK after test-side fixes: link token URL-encoded in the email (helper unquotes), traversal URL may answer 400 or 404, session/PATCH tests updated for the new `site` key and strict profile input. App bug found: the SQLite backup **hangs** inside an open transaction on the same connection (reproduced with plain `sqlite3`) → service refuses it, tests use `TransactionTestCase` (U107) |
| 2026-12-10 | 14 | `manage.py test apps.courses --parallel 1` (U44) | First run 4 failures: `pending-materials/` was routed to the `courses/{id}/{action}/` view (405) → route order fixed; test read the wrong diff key → **122/122 OK** ✅ |
| 2026-12-10 | 14 | `makemigrations --check` · `migrate` demo + real · `sqlite_master` triggers | No changes; `core.0012` applied to both; `core_auditlog_no_update/no_delete` present in both; real DB 1 user, 1 settings row, verification off ✅ |
| 2026-12-10 | 14 | `node profile_settings_e2e.mjs` (demo copy, console email) | Run 1 84/87: test expected 256×256 for a 300×200 upload (correct result 200×200, no upscaling), read `is-invalid` instead of the field's validity, expected a `code` field the API doesn't send → **87/87** ✅ |
| 2026-12-10 | 14 | `manage.py test --parallel 1` (full) | Run 1: 593/594 (frontend page-count guard needed the 2 new D8 pages) → **Ran 594 tests: OK** ✅ |
| 2026-12-10 | 14 | Browser regressions (each on a fresh demo copy, `scratchpad/p14/regress.sh`; fixtures as §13 Phase 11–13) | learning 42/42, public 60/60, instructor 24/24, auth 23/23, quiz 41/41, assignment 43/43, communication 48/48, progress 47/47, dashboards 60/60, profile 87/87; admin 32/34 twice → reproduction showed the page correct → test timing + Phase 11 expectation updated (U117) → **53/53**; 0 server errors ✅ |
| 2026-12-10 | 14 | prod `check --deploy --fail-level WARNING` · demo `check` · `spectacular --validate --fail-on-warn` · `node --check` (all JS) · `sqlmigrate core 0012` | 0 issues (1 silenced, U7) · 0 issues · valid, no warnings · OK · table rebuild only ✅ |
| 2026-12-10 | 14 | CSS folder vs original commit · HTML diff with `id`s removed · screenshots original vs Phase 14 (student profile, settings, instructor profile, verify page, builder materials) | CSS identical; no existing HTML file changed in Phase 14 (earlier `id`-only/U37 changes unchanged); same layout with real values ✅ |
| 2026-12-10 | 15 | `manage.py test apps.core.tests.test_security_headers / test_deployment`, `apps.analytics.tests.test_query_counts` (development) | CSP URL matcher mishandled host-only sources (test helper fixed); notification fixture used an absolute link (DB constraint) → relative; query test relaxed to fail only on growth → 17 + 6 + 4 OK ✅ |
| 2026-12-10 | 15 | Production stack (`scratchpad/p15/stack.sh`: demo copy, prod settings, `collectstatic`, `collect_frontend`, nginx 1.30.4 on 8080/8443 with a test certificate, gunicorn 27.0.1 × 3, FileBasedCache, `NUM_PROXIES=1`) + curl probes | HTTP→HTTPS 301; headers present; backend/env/db/private/backup paths 404; **found `/api/docs/` live** from a copied development `.env` → U123 fixed → 404 ✅ |
| 2026-12-10 | 15 | `node production_walkthrough_e2e.mjs` (all roles through nginx) | Run 1 57/63: 4 test mistakes (camelCase `avatarUrl`, Referer-only CSRF case, signed-in admin skips the Django login form, throttle probe sent no CSRF token) → 61/63: Chromium certificate-verifier start-up (warm-up load added) and avatar shown as a CSS background → **63/63** ✅; nginx log: 1,295 requests, 0 × 5xx; app log only the expected 4xx/429 warnings |
| 2026-12-10 | 15 | `coverage run manage.py test --parallel 1` (full) | Run 1: 619/621: the Phase 0 deploy-check tests used a per-process cache, which the new core.W001 check flags → test environment given a shared cache → **Ran 621 tests: OK** ✅; coverage **95%** |
| 2026-12-10 | 15 | Browser regressions (fresh demo copy each, `scratchpad/p15/regress.sh`) | learning 42/42, public 60/60, instructor 24/24, auth 23/23, quiz 41/41, assignment 43/43, communication 48/48, admin 53/53, progress 47/47, dashboards 60/60, profile 87/87; 0 server errors ✅ |
| 2026-12-10 | 15 | prod `check --deploy --fail-level WARNING` (shared cache) · same with memory cache · with report-only CSP | no issues (1 silenced, U7) · core.W001 · core.W002 (both intended) ✅ |
| 2026-12-10 | 15 | `makemigrations --check` · `spectacular --validate --fail-on-warn` · `node --check` (30 JS/MJS files) | No changes · exit 0 · OK ✅ |
| 2026-12-10 | 15 | CSS folder vs original commit; 28 tracked HTML files with `id`s removed vs original; frontend files modified since Phase 15 began | CSS identical; only `index.html`/`register.html` differ (U37 text, earlier phases); none modified in Phase 15 ✅ |
| 2026-12-10 | 15 | Final confirmation after owner approval: `manage.py test --parallel 1` · `makemigrations --check` | **Ran 621 tests: OK** · no changes ✅ |

### 2026-12-13 — post-launch change set (U127–U131)

| Command | Result |
|---|---|
| `python manage.py test apps.accounts apps.core --parallel 1` | 268 tests OK (targeted, first) |
| `python manage.py test apps.courses apps.accounts apps.core --parallel 1` | 390 tests OK |
| `python manage.py test --parallel 1` | **Ran 632 tests: OK** |
| `python manage.py makemigrations --check --dry-run` | No changes detected |
| `python manage.py spectacular --validate --fail-on-warn` | OK |
| `node --check` on `js/main.js`, `js/pages/auth.js`, `tools/browser/auth_e2e.mjs`, `profile_settings_e2e.mjs` | OK |
| Browser (headless Chromium, throwaway demo DB copies, console email backend): `auth_e2e` / `profile_settings_e2e` / `admin_e2e` / `dashboards_e2e` | 35/35 · 88/88 · 53/53 · 60/60 |
| Real SMTP delivery | **Not tested**: check on the server (settings page test email + a real sign-up) |

### 2026-12-13 — pre-deployment fixes (U134–U135)

| Command | Result |
|---|---|
| `python manage.py test apps.accounts --parallel 1` | 151 tests OK (targeted, first) |
| `python manage.py test --parallel 1` | **Ran 637 tests: OK** |
| `python manage.py makemigrations --check --dry-run` · `spectacular --validate --fail-on-warn` | No changes detected · OK |
| `node --check js/pages/auth.js tools/browser/auth_e2e.mjs` | OK |
| Browser (headless Chromium, throwaway demo DB copies): `auth_e2e` / `profile_settings_e2e` | 36/36 · 88/88 |
| Real SMTP delivery | **Not tested** |

### 2026-12-15 — closure check after the local migration

| Command | Result |
|---|---|
| `python manage.py showmigrations` | `accounts.0003_email_verified_changed_at` [X], `core.0013_email_verification_required` [X]; 0 unapplied |
| Backup `PRAGMA integrity_check` (read-only) | ok (5 users, 1 course; pre-migration schema) |
| `python manage.py makemigrations --check --dry-run` | No changes detected |
| `python manage.py test --parallel 1` | **Ran 637 tests: OK** |
| Browser (headless Chromium, throwaway demo DB copies): `auth_e2e` / `profile_settings_e2e` | 36/36 · 88/88 |
| `git status --ignored` | No database, backup, `.env` or media file staged or untracked-visible |
| Real SMTP delivery | **Not tested** |

### 2026-12-15 — platform made free (U137) + chart-label escaping (U138)

| Command | Result |
|---|---|
| `python manage.py test --parallel 1` (first run after the code change) | 537 ran, 7 failures + 164 errors: test fixtures still created priced courses / imported `SimulatedPurchase` → fixtures and payment tests rewritten |
| `python manage.py test --parallel 1` | **Ran 636 tests: OK** (purchase tests replaced by free-enrollment tests); after the U138 guard test: **Ran 637 tests: OK** |
| `makemigrations --check` · `spectacular --validate --fail-on-warn` | No changes · OK (0 price/currency/revenue/simulated in the schema) |
| Migrations on a demo copy: `migrate`, checksums before/after, `migrate learning 0002` / `courses 0005` / `core 0013` then `migrate` | Data identical except access_type simulated→free (18); unapply/reapply OK |
| Browser, throwaway demo copies (fixtures recreated in the scratchpad: XSS course 203, draft 204, Fartun note 3, all demo passwords on the copy) | learning 42/42 · public pages 60/60 · instructor 25/25 · admin 54/54 · dashboards 59/60 → U138 fix → **60/60** · auth 36/36 · profile/settings 88/88 · progress 47/47 · quiz 41/41 · communication 48/48 · assignment 43/43 |
| assignment / communication first runs | 29/35 and 47/48: **date drift**, not U137 — the demo data's due dates (seeded 2026-12-08) had passed and the Phase 10 announcement fixture was missing. With the copy's dates shifted by the elapsed 7 days and the announcement rescheduled (original fixture): 43/43 and 48/48 |
| Real SMTP delivery | **Not tested** (paused by the owner) |

### 2026-12-15 — local database migrated (U137)

| Command | Result |
|---|---|
| SQLite online backup → `backend/backups/db-before-free-migrations-20261215-122028.sqlite3` | `integrity_check` ok, `foreign_key_check` 0 |
| `python manage.py migrate` (local `db.sqlite3`) | core 0014, courses 0006, learning 0003: OK; `showmigrations`: 0 unapplied |
| Data checksums before/after (users, courses, modules, lessons, enrollments, lesson progress, certificates, audit log) | identical |
| Migrated DB `integrity_check` / `foreign_key_check` | ok / 0; `price`, `currency`, `learning_simulatedpurchase` gone; audit-log triggers kept |
| Role walkthrough on the real DB (one transaction, rolled back) | 30/30 (first attempt: test-script error, invalid lesson type "text" → "reading"; rolled back, data unchanged) |
| `python manage.py test --parallel 1` · `manage.py check` | **Ran 637 tests: OK** · no issues |

