// Phase 15 browser test: the production stack (nginx -> gunicorn -> config.settings.prod), one walkthrough per role.
// Every page of every role loads with no Content-Security-Policy violation, no unexpected console error and no
// server error; secure session/CSRF cookies; sign-in and sign-out; an avatar upload is served by nginx from /media/;
// Django admin and the hidden API docs; a forged X-Forwarded-For cannot dodge the login throttle (shared cache,
// several gunicorn workers). Needs CHROME_EXTRA_FLAGS=--ignore-certificate-errors for a local test certificate.
// Usage: node production_walkthrough_e2e.mjs <httpsBaseUrl> <password> <httpBaseUrl>
// Run against a THROWAWAY copy of the demo database (deploy notes in BACKEND_PROGRESS.md §2.5, fixtures in §13).
import { launch } from './cdp.mjs';

const [base, password, httpBase] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', ADMIN = 'admin@edunova.so';
const PAGES = {
  student: ['dashboard', 'my-courses', 'learning', 'progress', 'assignments', 'bookmarks', 'notifications', 'profile'],
  instructor: ['dashboard', 'courses', 'create-course', 'students', 'assignments', 'questions', 'announcements',
    'analytics', 'notifications', 'profile'],
  admin: ['dashboard', 'users', 'courses', 'reports', 'notifications', 'audit-log', 'settings'],
};
const PUBLIC = ['index.html', 'courses.html', 'course-details.html?id=1', 'login.html', 'register.html', 'forgot-password.html',
  'verify-certificate.html', '404.html'];
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9361 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
// Record CSP violations from the first script of every document (the DevTools-injected script is not subject to CSP).
await page.send('Page.addScriptToEvaluateOnNewDocument', { source: `window.__csp = [];
  document.addEventListener('securitypolicyviolation', e => window.__csp.push(e.violatedDirective + ' ' + (e.blockedURI || 'inline')));` });
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const EXPECTED = /status of (400|401|403|404|409)|favicon\.ico/;
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const csrf = `(document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''`;
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': ${csrf}}}).then(r => r.status)`);
// The document's status (fetched again), resources that came back 5xx (browser timing entries) and CSP violations.
const pageHealth = () => ev(`(async () => {
  const doc = await fetch(location.href, {credentials: 'same-origin'}).then(r => r.status);
  const failed = performance.getEntriesByType('resource').filter(e => e.responseStatus >= 500).map(e => e.name);
  return { doc, failed, csp: window.__csp || [] };
})()`);

async function walk(role, pages) {
  for (const name of pages) {
    const e0 = page.consoleErrors.length;
    await page.goto(`${base}/${role}/${name}.html`, { settle: 1600 });
    const h = await pageHealth();
    const here = await page.url();
    const errs = unexpected(e0);
    check(`${role}/${name}: loads, no CSP violation, no console error, no 5xx`,
      here.startsWith(`/${role}/${name}.html`) && h.doc === 200 && !h.csp.length && !errs.length && !h.failed.length,
      `${here} doc=${h.doc} csp=${h.csp.join('|')} errs=${errs.join('|')} 5xx=${h.failed.join('|')}`);
  }
}

try {
  // ================= Transport =================
  const plain = await fetch(`${httpBase}/login.html`, { redirect: 'manual' });
  check('http redirects to https (301)', plain.status === 301 && (plain.headers.get('location') || '').startsWith('https://'), plain.status);

  // ================= Public pages (logged out) =================
  // Warm-up load: Chromium can drop CDN requests made while its certificate verifier is still starting
  // (net::ERR_CERT_VERIFIER_CHANGED); that is a browser start-up effect, not the site.
  await page.goto(`${base}/index.html`, { settle: 1500 });
  for (const p of PUBLIC) {
    const e0 = page.consoleErrors.length;
    await page.goto(`${base}/${p}`, { settle: 1200 });
    const h = await pageHealth();
    const errs = unexpected(e0);
    check(`public ${p}: no CSP violation, no console error, no 5xx`, !h.csp.length && !errs.length && !h.failed.length,
      `csp=${h.csp.join('|')} errs=${errs.join('|')}`);
  }
  check('public: Bootstrap, icon font and Plus Jakarta Sans load under the CSP', await ev(`(async () => {
    await document.fonts.ready;
    const bs = getComputedStyle(document.body).getPropertyValue('--bs-body-font-family') !== '';
    return bs && document.fonts.check('16px "bootstrap-icons"') && document.fonts.check('16px "Plus Jakarta Sans"');
  })()`));
  await page.goto(`${base}/student/dashboard.html`, { settle: 1200 });
  check('logged out: a role page sends the visitor to sign in', (await page.url()).startsWith('/login.html'), await page.url());

  // ================= Student =================
  await login(STUDENT);
  const cookies = await page.cookies();
  const sid = cookies.find(c => c.name === 'sessionid'), tok = cookies.find(c => c.name === 'csrftoken');
  check('cookies: session is Secure + HttpOnly + SameSite=Lax; CSRF is Secure', sid?.secure && sid?.httpOnly && sid?.sameSite === 'Lax' && tok?.secure,
    JSON.stringify({ sid: sid && [sid.secure, sid.httpOnly, sid.sameSite], tok: tok && [tok.secure] }));
  check('cookies: the session cookie is host-only and site-wide', sid?.path === '/' && sid?.domain === 'localhost', sid?.domain);
  await walk('student', PAGES.student);
  // Quiz page through the first quiz link of the resumed course, when the course has one.
  await page.goto(`${base}/student/learning.html`, { settle: 1800 });
  const quizHref = await ev(`document.querySelector('a[href*="quiz.html?quiz="]')?.getAttribute('href') || ''`);
  if (quizHref) {
    const e0 = page.consoleErrors.length;
    await page.goto(`${base}/student/${quizHref}`, { settle: 1600 });
    const h = await pageHealth();
    check('student/quiz: loads, no CSP violation, no console error', !h.csp.length && !unexpected(e0).length && !h.failed.length,
      `${h.csp.join('|')} ${unexpected(e0).join('|')}`);
  }
  // Avatar upload through gunicorn, served back by nginx from /media/ with the sandbox policy.
  const avatar = await ev(`(async () => {
    const c = document.createElement('canvas'); c.width = c.height = 240;
    const g = c.getContext('2d'); g.fillStyle = '#4f46e5'; g.fillRect(0, 0, 240, 240);
    const blob = await new Promise(r => c.toBlob(r, 'image/png'));
    const fd = new FormData(); fd.append('file', blob, 'me.png');
    const r = await fetch('/api/v1/auth/me/avatar/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': ${csrf}}, body: fd});
    const data = await r.json();
    const url = data.avatarUrl;
    const m = await fetch(url);
    return { status: r.status, url, media: m.status, type: m.headers.get('content-type'),
      csp: m.headers.get('content-security-policy'), nosniff: m.headers.get('x-content-type-options'), server: m.headers.get('server') };
  })()`);
  check('avatar: upload accepted and served from /media/ by nginx', avatar.status === 200 && avatar.url?.startsWith('/media/') && avatar.media === 200
    && /^image\//.test(avatar.type) && avatar.server === 'nginx', JSON.stringify(avatar));
  check('avatar: media carries nosniff and the sandbox policy', avatar.nosniff === 'nosniff' && /sandbox/.test(avatar.csp || ''), avatar.csp);
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  // The profile card shows the photo as the avatar's background; the loaded image proves nginx served it to the page.
  check('avatar: the profile page shows the uploaded photo', await ev(`(async () => {
    const bg = getComputedStyle(document.getElementById('avatarPreview')).backgroundImage;
    if (!bg.includes(${JSON.stringify(avatar.url || '#')})) return false;
    const img = new Image(); img.src = ${JSON.stringify(avatar.url || '#')}; await img.decode(); return img.naturalWidth === 240;
  })()`), await ev(`getComputedStyle(document.getElementById('avatarPreview')).backgroundImage`));
  const removed = await ev(`fetch('/api/v1/auth/me/avatar/', {method: 'DELETE', credentials: 'same-origin', headers: {'X-CSRFToken': ${csrf}}}).then(r => r.status)`);
  check('avatar: removed again (demo copy left as found)', removed === 200, removed);
  const noToken = await ev(`fetch('/api/v1/auth/me/preferences/', {method: 'PATCH', credentials: 'same-origin', headers: {'Content-Type': 'application/json'}, body: '{}'}).then(r => r.status)`);
  check('CSRF: a write without the token is refused (403)', noToken === 403, noToken);
  const own = await ev(`fetch('/api/v1/auth/me/preferences/', {method: 'PATCH', credentials: 'same-origin', headers: {'Content-Type': 'application/json', 'X-CSRFToken': ${csrf}}, body: '{}'}).then(r => r.status)`);
  check('CSRF: the same write from the page succeeds', own === 200, own);
  const other = await ev(`fetch('/api/v1/manage/courses/', {credentials: 'same-origin'}).then(r => r.status)`);
  check('roles: a student cannot read instructor data', other === 403, other);
  check('sign-out: 200 and the session ends', (await logout()) === 200
    && (await ev(`fetch('/api/v1/auth/session/', {credentials: 'same-origin'}).then(r => r.json()).then(d => !d.authenticated && !d.user)`)));

  // ================= Instructor =================
  await login(INSTRUCTOR);
  await walk('instructor', PAGES.instructor);
  const admins = await ev(`fetch('/api/v1/admin/users/', {credentials: 'same-origin'}).then(r => r.status)`);
  check('roles: an instructor cannot read admin data', admins === 403, admins);
  await logout();

  // ================= Admin =================
  await login(ADMIN);
  await walk('admin', PAGES.admin);
  const djadmin = await fetch(`${base}/django-admin/`, { redirect: 'manual' });
  check('Django admin: answers with its own sign-in redirect', djadmin.status === 302 && /django-admin\/login/.test(djadmin.headers.get('location') || ''), djadmin.status);
  const e0 = page.consoleErrors.length;
  await page.goto(`${base}/django-admin/login/`, { settle: 1000 });
  const dj = await pageHealth();
  // Signed in as a staff admin, the sign-in URL shows the Django admin index instead of the form.
  check('Django admin: renders under its policy with no CSP violation', dj.doc === 200 && !dj.csp.length
    && (await ev(`!!document.querySelector('#login-form, #content-main')`)) && !unexpected(e0).length, `${dj.csp.join('|')} ${unexpected(e0).join('|')}`);
  await page.goto(`${base}/admin/dashboard.html`, { settle: 1000 });
  await logout();

  // ================= Hidden in production =================
  for (const p of ['/api/docs/', '/api/schema/', '/.env', '/db.sqlite3', '/manage.py', '/config/settings/prod.py', '/media/../db.sqlite3',
    '/private_media/', '/backups/', '/frontend_build/.edunova-frontend-build', '/.git/config']) {
    const r = await fetch(`${base}${p}`, { redirect: 'manual' });
    const body = r.status === 200 ? await r.text() : '';
    check(`hidden: ${p}`, r.status === 404 || r.status === 400 || (r.status === 200 && /<title>[^<]*Page not found/i.test(body)), r.status);
  }

  // ================= Login throttle with forged X-Forwarded-For =================
  // nginx appends the real address; with DJANGO_NUM_PROXIES=1 only that one counts, and the shared cache makes
  // the limit hold across all gunicorn workers. Unknown e-mails, so no real account is locked.
  const c = await fetch(`${base}/api/v1/auth/csrf/`);
  const token = ((c.headers.get('set-cookie') || '').match(/csrftoken=([^;]+)/) || [])[1] || '';
  const post = (origin, xff, i) => fetch(`${base}/api/v1/auth/login/`, { method: 'POST', headers: { 'Content-Type': 'application/json',
    Cookie: `csrftoken=${token}`, 'X-CSRFToken': token, Origin: origin, Referer: `${origin}/login.html`, ...(xff ? { 'X-Forwarded-For': xff } : {}) },
    body: JSON.stringify({ email: `nobody${i}@example.com`, password: 'wrong-Pass-1' }) });
  const foreign = await post('https://evil.example', '', 99);
  check('CSRF: a write from a foreign Origin is refused even with a valid token (403)', token && foreign.status === 403, `${foreign.status} ${token ? 'token' : 'no token'}`);
  const codes = [];
  for (let i = 0; i < 14; i++) codes.push((await post(base, `203.0.113.${i + 1}`, i)).status);
  // The three sign-ins above count against the same per-IP limit (10/min), so the first 429 comes by the 11th try.
  const first = codes.indexOf(429);
  check('throttle: forged X-Forwarded-For values still hit one per-IP login limit (10/min)', first > 0 && first <= 10
    && codes.slice(0, first).every(c => c === 400 || c === 401) && codes.slice(first).every(c => c === 429), codes.join(','));
} catch (err) {
  check('walkthrough ran to the end', false, err.stack || err.message);
} finally {
  browser.close();
}
const failed = results.filter(r => !r.ok);
for (const r of results) console.log(`${r.ok ? 'PASS' : 'FAIL'}  ${r.name}${r.ok ? '' : `  -> ${r.info}`}`);
console.log(`\n${results.length - failed.length}/${results.length} passed`);
process.exit(failed.length ? 1 : 0);
