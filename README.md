# EduNova — E-Learning Management System

An LMS for students, instructors and administrators. The frontend is **HTML5, CSS3, vanilla JavaScript, Bootstrap 5 and
Bootstrap Icons**; the backend (`backend/`) is **Django 5.2 + Django REST Framework** on Python 3.14 with SQLite.
Django serves the pages and the JSON API (`/api/v1/`) from one origin, so sign-in uses secure session cookies.

The full design and decision record is `BACKEND_PROGRESS.md` (architecture, API catalogue, security, every phase).

## Running it (development)

```bash
cd backend
python3.14 -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
cp .env.example .env              # then set DJANGO_SECRET_KEY; never commit .env
python manage.py migrate          # real database: backend/db.sqlite3 (schema only)
python manage.py createsuperuser  # your first LMS administrator (signs in by email)
python manage.py runserver        # http://127.0.0.1:8000/
```

An internet connection is needed for Bootstrap, Bootstrap Icons and the Google font (loaded from CDNs).
Opening the HTML files directly (double-click) shows the layout only: data, sign-in and every action need the server.

### Demo data and demo logins

Sample data never goes into the real database. It lives in a separate demo database (`backend/demo_data/`):

```bash
export DJANGO_SETTINGS_MODULE=config.settings.demo
python manage.py migrate && python manage.py seed_demo   # safe to run again; it refuses the real database
python manage.py runserver
```

Demo accounts: `student@edunova.so` (student), `amina.yusuf@edunova.so` (instructor), `admin@edunova.so` (admin), and
the other users from the prototype data. The demo password is written to `backend/demo_data/demo_credentials.txt`
when the data is seeded; it is not printed anywhere else.

### Tests

```bash
cd backend && source .venv/bin/activate
python manage.py test --parallel 1                      # whole backend suite (SQLite on Python 3.14 needs --parallel 1)
coverage run manage.py test --parallel 1 && coverage report
python manage.py check --deploy --settings=config.settings.prod   # with production environment variables set
```

Browser tests (headless Chromium, no npm packages) are in `backend/tools/browser/*.mjs`. Run them only against a
**throwaway copy** of the demo database and demo media (`DEMO_DB_PATH`, `DEMO_MEDIA_DIR`); arguments and fixtures are
listed in `BACKEND_PROGRESS.md` §10 and §13.

### Scheduled jobs

| Command | When |
|---|---|
| `python manage.py publish_announcements` | every 5 minutes |
| `python manage.py expire_quiz_attempts` | every 5 minutes |
| `python manage.py send_deadline_reminders` | daily, e.g. 07:00 platform time |
| `python manage.py backup_database` | nightly (keeps the newest `DJANGO_BACKUP_KEEP` copies) |

`backend/deploy/crontab.example` has the lines. Cron jobs must export `DJANGO_SETTINGS_MODULE` themselves:
`manage.py` defaults to the development settings and does not read it from `.env`.

## Production

Example files are in `backend/deploy/`: `nginx.conf.example`, `edunova.service.example` (systemd + gunicorn),
`env.production.example` and `crontab.example`. For PythonAnywhere use `env.pythonanywhere.example` instead of
`env.production.example` (one proxy, no background email threads, Gmail SMTP on free accounts).

1. `pip install -r requirements-prod.txt` (adds gunicorn).
2. Create the environment from `env.production.example`: `DJANGO_SETTINGS_MODULE=config.settings.prod`, a new
   `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS`, `DJANGO_SITE_URL`, email settings.
   Do not reuse a development `.env`: production ignores the development API-docs switch, but other values would carry over.
3. `python manage.py migrate`, `python manage.py collectstatic`, and `python manage.py collect_frontend`.
   `collect_frontend` copies **only** the allowlisted pages, CSS and JS into `backend/frontend_build/`; nginx serves
   that folder, so a web-server mistake cannot expose backend files.
4. nginx serves `frontend_build/` (CSS/JS), `/media/` (public uploads, from `media/public/`) and `/static/`, and
   proxies everything else to gunicorn. `private_media/` and `backups/` are never mapped; Django serves private files
   after a permission check.
5. Behind nginx set `DJANGO_NUM_PROXIES=1` so the real client address is used for rate limits and the audit log.
6. Several gunicorn workers need a shared cache for rate limits and lockouts:
   `DJANGO_CACHE_BACKEND=django.core.cache.backends.filebased.FileBasedCache` (one server) or Redis/Memcached.
   `check --deploy` warns (core.W001) while the per-process memory cache is configured.
7. HTTPS: HSTS is on (1 year). Preload stays off until the owner submits the domain (`DJANGO_HSTS_PRELOAD=True`).
8. Logs go to the console (journald) and, with `DJANGO_LOG_FILE`, to a rotating file (10 MB × 5).

**Restore a backup:** stop the server, keep a copy of the current `db.sqlite3`, copy the chosen
`backups/edunova-YYYYmmdd-HHMMSS.sqlite3` over `db.sqlite3`, start the server and sign in to check. Backups are never
downloadable from the site.

## Project structure

```
e-learning/
├── index.html               Home page
├── courses.html             Course catalog (search, filters, sorting, pagination)
├── course-details.html      Course details (?id=1..14) + enrollment
├── login.html / register.html / forgot-password.html / reset-password.html
├── 404.html                 Error page
├── student/                 dashboard, my-courses, learning, quiz, assignments,
│                            progress (+certificates), bookmarks, profile (+settings)
├── instructor/              dashboard, courses, create-course (create/edit builder),
│                            students, assignments (review + gradebook), announcements, analytics
├── admin/                   dashboard, users, courses (approval + categories), reports, settings
├── css/
│   ├── style.css            Design system (colors, typography, components) + public pages
│   ├── dashboard.css        Dashboard shell, widgets, charts, learning/quiz/builder UI
│   └── responsive.css       Tablet & mobile adjustments
└── js/
    ├── data.js              ALL sample data + config (brand name, API base URL)
    ├── i18n.js              English / Somali translations
    ├── main.js              Shared helpers, components, toasts, modals, validation, theme
    ├── dashboard.js         Sidebar/topbar rendering, SVG charts, table helper
    ├── quiz.js              Quiz engine (timer, navigation, scoring, review)
    └── pages/               One script per page or area (home, catalog, auth, student,
                             learning, instructor, course-builder, admin)
```

## How it is organised

- **Reusable components:** the public navbar/footer and the dashboard sidebar/topbar are rendered by JavaScript
  (`LMS.components` in `main.js`, `LMS.shell` in `dashboard.js`), so a menu change happens in one place.
  Each page only declares `<body data-role="student" data-page="dashboard" data-root="../">`.
- **Rename the platform:** change `LMS.config.brand` in `js/data.js` (and the `<title>` tags).
- **Design tokens:** all colors, radii and shadows are CSS variables at the top of `css/style.css`.
  Dark mode overrides them under `[data-bs-theme="dark"]`.

## How pages get their data

Pages call the API through `LMS.http` / `LMS.api` in `js/main.js` (same origin, session cookie, CSRF header on writes).
`js/data.js` still holds configuration and the labels the pages render around the data.

## Somali / English

Add `data-i18n="key"` to any element and put the key in **both** dictionaries in `js/i18n.js`.
Menus, sidebars and common UI labels are translated; page content stays in English (owner decision U113).
The language choice is saved in the user's preferences.
**The Somali strings are a first draft. Have a native speaker on the team review them.**

## Features checklist

Responsive navigation · notifications dropdown · profile dropdown · global search (press `/`) · dark mode ·
language selection · breadcrumbs · toast notifications · confirmation modals · loading skeletons ·
empty states · error states · form validation (with password strength meter) · hover effects · mobile sidebar.
