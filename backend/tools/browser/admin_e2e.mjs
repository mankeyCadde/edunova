// Phase 11 browser test: admin dashboard (real counts, recent users, queue), live sidebar badge, users
// (server paging, role tabs, search, add with invitation, duplicate email, edit, suspend/reactivate, delete
// vs anonymise, own account protected), instructor applications, approval queue (review modal with the
// proposed changes, approve changes → live, reject a new course, approve one), catalog (feature, archive),
// categories (CRUD, HTML shown as text), settings (load, switches, numbers, refused values, forms,
// maintenance mode), audit-log page, instructor editing a published course (changes wait for review),
// non-admins refused, logout (headless Chromium).
// Usage: node admin_e2e.mjs <baseUrl> <password>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, password] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', ADMIN = 'admin@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const stamp = Date.now().toString(36);

const browser = await launch({ port: 9348 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const api = (method, path, body, credentials = 'same-origin') => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: ${JSON.stringify(credentials)},
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data, raw: JSON.stringify(data) };
})()`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const shown = async (sel) => { await page.waitFor(`document.querySelector(${JSON.stringify(sel)})?.classList.contains('show')`, 6000); await sleep(450); };
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);  // Bootstrap ignores hide() during the fade-in
  await click('.modal.show [data-confirm]');
};
const EXPECTED = /status of (400|401|403|404|409)|status of 503 .*\/api\/v1\/courses\/$/;  // 503: the maintenance-mode check
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}}).then(r => r.status)`);
const userRows = () => ev(`[...document.querySelectorAll('#userTable tr[data-id]')].map(r => r.innerText)`);
const rowAction = async (needle, act) => {
  const id = await ev(`[...document.querySelectorAll('#userTable tr[data-id]')].find(r => r.innerText.includes(${JSON.stringify(needle)}))?.dataset.id`);
  await click(`#userTable tr[data-id="${id}"] [data-act="${act}"]`);
  return id;
};
const searchUsers = async (q) => {
  await fill('#userSearch', q);
  await page.waitFor(`[...document.querySelectorAll('#userTable tr')].every(r => !r.innerText.includes('Loading')) && document.querySelectorAll('#userTable tr').length > 0`, 8000);
  await sleep(500);
};

try {
  // ================= Instructor: edit a published course (U43) =================
  await login(INSTRUCTOR);
  let e0 = page.consoleErrors.length;
  const sqlBefore = (await api('GET', '/courses/14/')).data.title;
  await page.goto(`${base}/instructor/create-course.html?edit=14`, { settle: 1500 });
  await page.waitFor(`document.getElementById('cTitle').value.length > 0`, 8000);
  await waitToast('This course is live.');
  check('builder: a published course says that changes go to review', /Submit changes for review/.test(await text('#publishBtn')));
  await fill('#cTitle', `SQL and Relational Database Design (${stamp})`);
  await click('#nextStep');
  await page.waitFor(`!document.querySelector('[data-pane="2"]').classList.contains('d-none')`, 10000);
  await page.goto(`${base}/instructor/create-course.html?edit=14`, { settle: 1500 });
  await page.waitFor(`document.getElementById('cTitle').value.includes(${JSON.stringify(stamp)})`, 8000);
  check('builder: reopening shows the proposed title (working copy)', true);
  await click('#stepper [data-step="5"]');
  await page.waitFor(`!document.querySelector('[data-pane="5"]').classList.contains('d-none') && !document.getElementById('publishBtn').disabled`, 10000);
  await click('#publishBtn');
  await confirmModal();
  await waitToast('Your changes were submitted for review.');
  check('builder: submit changes → in review, students still see the live title', (await api('GET', '/courses/14/')).data.title === sqlBefore, sqlBefore);
  await page.goto(`${base}/instructor/courses.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#courseTable tr[data-id]').length > 0`, 8000);
  await fill('#courseSearch', 'SQL');
  await sleep(400);
  check('instructor list: "Changes in review" under Published', /Published[\s\S]*Changes in review/.test(await text('#courseTable tr[data-id="14"]')));
  check('instructor: admin endpoints refused (403)', (await api('GET', '/admin/users/')).status === 403 && (await api('GET', '/admin/courses/queue/')).status === 403);
  check('instructor: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ================= Admin: dashboard =================
  await login(ADMIN);
  e0 = page.consoleErrors.length;
  check('login: admin lands on the admin dashboard', (await ev('location.pathname')) === '/admin/dashboard.html');
  const summary = (await api('GET', '/admin/users/summary/')).data;
  const queue = (await api('GET', '/admin/courses/queue/')).data;
  await page.waitFor(`document.querySelectorAll('#recentUsers tr').length === 6 && !document.getElementById('pendingList').innerText.includes('Queue is empty')`, 10000);
  await page.waitFor(`document.getElementById('statUsers').innerText === ${JSON.stringify(summary.all.toLocaleString('en-US'))}`, 8000).catch(() => {});
  const stats = await ev(`({ users: statUsers.innerText, students: statStudents.innerText, instr: statInstructors.innerText, note: statInstructorsNote.innerText, courses: statCoursesNote.innerText })`);
  check('dashboard: real user counts', stats.users === String(summary.all) && stats.students === String(summary.student) && stats.instr === String(summary.instructor)
    && stats.note === `${summary.pendingInstructors} awaiting approval`, JSON.stringify(stats));
  // The counts load in parallel: wait for the queue's own request instead of reading once (test timing, U117).
  await page.waitFor(`document.getElementById('statCoursesNote').innerText === ${JSON.stringify(`${queue.length} pending review`)}`, 8000).catch(() => {});
  stats.courses = await text('#statCoursesNote');
  check('dashboard: queue count and pending list (new courses + changes)', stats.courses === `${queue.length} pending review`
    && /Changes to a published course/.test(await text('#pendingList')), stats.courses);
  await page.waitFor(`!document.querySelector('[data-live-badge="courses"]').classList.contains('d-none')`, 8000);
  check('sidebar: live queue badge + Audit log link', (await text('[data-live-badge="courses"]')) === String(queue.length)
    && await ev(`!!document.querySelector('.sidebar a[href="audit-log.html"]')`), await text('[data-live-badge="courses"]'));

  // ================= Admin: users =================
  await page.goto(`${base}/admin/users.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#userTable tr[data-id]').length > 0`, 8000);
  const all = (await api('GET', '/admin/users/?pageSize=1')).data.count;
  check('users: server paging (8 per page, "of N")', (await userRows()).length === Math.min(8, all) && (await text('#tableInfo')).endsWith(`of ${all}`), await text('#tableInfo'));
  await click('#roleTabs [data-role-tab="Instructor"]');
  await page.waitFor(`[...document.querySelectorAll('#userTable tr[data-id]')].length > 0 && [...document.querySelectorAll('#userTable tr[data-id]')].every(r => r.innerText.includes('Instructor'))`, 8000);
  check('users: Instructors tab', true);
  await click('#roleTabs [data-role-tab=""]');
  await searchUsers('admin@edunova');
  const me = await userRows();
  check('users: own account marked, suspend/delete disabled', me.length === 1 && me[0].includes('(you)')
    && await ev(`document.querySelector('#userTable tr[data-id] [data-act="suspend"]').disabled && document.querySelector('#userTable tr[data-id] [data-act="delete"]').disabled`));
  await page.waitFor(`/Yusuf Warsame/.test(document.getElementById('pendingInstructors').innerText)`, 8000);
  check('applications: pending instructor with expertise', /Cloud computing/.test(await text('#pendingInstructors')));
  await click('#pendingInstructors [data-inst="approve"]');
  await waitToast('can now create courses.');
  await page.waitFor(`document.getElementById('pendingInstructors').classList.contains('d-none')`, 8000).catch(() => {});
  const yusuf = (await api('GET', '/admin/users/?search=yusuf.w')).data.results[0];
  check('applications: approve → active instructor', yusuf.status === 'active' && yusuf.role === 'instructor', JSON.stringify(yusuf));

  // Add, duplicate, edit, suspend, reactivate, delete
  const email = `e2e.newuser.${stamp}@example.com`;
  await click('#addUserBtn'); await shown('#userModal');
  await fill('#uName', 'Hodan E2E Test'); await fill('#uEmail', email); await fill('#uRole', 'Student');
  await click('#userSubmit');
  await waitToast('was added and invited by email');
  check('users: add with invitation', (await api('GET', `/admin/users/?search=${encodeURIComponent(email)}`)).data.count === 1);
  await sleep(600);
  await click('#addUserBtn'); await shown('#userModal');
  await fill('#uName', 'Somebody Else'); await fill('#uEmail', email.toUpperCase());
  await click('#userSubmit');
  await page.waitFor(`/already exists/.test(document.querySelector('#uEmail').parentElement.innerText)`, 8000);
  check('users: duplicate email (any case) shown under the field', true);
  await click('#userModal [data-bs-dismiss="modal"]'); await sleep(600);
  await searchUsers(email);
  await rowAction(email, 'edit'); await shown('#userModal');
  await fill('#uName', 'Hodan Edited');
  await click('#userSubmit');
  await waitToast('User updated.');
  await searchUsers(email);
  check('users: edit name', (await userRows())[0]?.includes('Hodan Edited'));
  await rowAction(email, 'suspend'); await confirmModal();
  await waitToast('has been suspended.');
  await searchUsers(email);
  check('users: suspend', (await userRows())[0]?.includes('Suspended'));
  await rowAction(email, 'activate');
  await waitToast('has been reactivated.');
  await searchUsers(email);
  await rowAction(email, 'delete'); await confirmModal();
  await waitToast('User deleted.');
  check('users: a user without history is deleted', (await api('GET', `/admin/users/?search=${encodeURIComponent(email)}`)).data.count === 0);
  await searchUsers('fartun.m@mail.so');
  await rowAction('fartun.m@mail.so', 'delete'); await confirmModal();
  await waitToast('anonymised');
  check('users: a student with course history is anonymised (hidden from the list)', (await api('GET', '/admin/users/?search=fartun.m')).data.count === 0);
  await searchUsers(STUDENT);
  await rowAction(STUDENT, 'reset');
  await waitToast('A password reset link was sent');
  check('users: send password reset', true);

  // ================= Admin: approval queue =================
  await page.goto(`${base}/admin/courses.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#approvalGrid [data-i]').length > 0`, 8000);
  const q = (await api('GET', '/admin/courses/queue/')).data;
  check('queue: one card per item, tab count', (await ev(`document.querySelectorAll('#approvalGrid [data-i]').length`)) === q.length && (await text('#queueCount')) === String(q.length));
  const jsIdx = q.findIndex(i => i.courseId === 9);
  await click(`#approvalGrid [data-i="${jsIdx}"] [data-q="preview"]`);
  await shown('#reviewModal');
  const modal = await text('#reviewModal');
  check('review: proposed changes table (now → proposed)', /Title/.test(modal) && /JavaScript Advanced Concepts & Async Programming/.test(modal) && /Async, Closures & Modules/.test(modal), modal.slice(0, 200));
  await click('#reviewModal [data-decide="approve"]');
  await waitToast('are now live.');
  check('review: approve changes → live for students', (await api('GET', '/courses/9/')).data.title === 'JavaScript Advanced Concepts: Async, Closures & Modules');
  await page.waitFor(`document.querySelectorAll('#approvalGrid [data-i]').length === ${q.length - 1}`, 8000);
  const q2 = (await api('GET', '/admin/courses/queue/')).data;
  const ts = q2.findIndex(i => i.courseId === 202);
  await click(`#approvalGrid [data-i="${ts}"] [data-q="reject"]`);
  await shown('#rejectModal');
  await fill('#rjReason', 'Missing assessments'); await fill('#rjNote', 'Please add a quiz to every module before publishing.');
  await click('#rejectForm [type=submit]');
  await waitToast('Feedback was sent to');
  const ts202 = (await api('GET', '/manage/courses/202/')).data;
  check('queue: reject a new course with a reason', ts202.status === 'rejected' && ts202.lastDecision?.reason === 'Missing assessments', ts202.status);
  await page.waitFor(`document.querySelectorAll('#approvalGrid [data-i]').length === ${q.length - 2}`, 8000);
  const q3 = (await api('GET', '/admin/courses/queue/')).data;
  const so = q3.findIndex(i => i.courseId === 102);
  await click(`#approvalGrid [data-i="${so}"] [data-q="approve"]`); await confirmModal();
  await waitToast('is now published.');
  check('queue: approve a new course → public', (await api('GET', '/courses/102/', null, 'omit')).status === 200);
  const sq = (await api('GET', '/admin/courses/queue/')).data.findIndex(i => i.courseId === 14);
  check('queue: the instructor\'s SQL changes are waiting', sq >= 0);
  await click(`#approvalGrid [data-i="${sq}"] [data-q="reject"]`);
  await shown('#rejectModal');
  await fill('#rjReason', 'Other'); await fill('#rjNote', 'Keep the original title, it matches the certificate.');
  await click('#rejectForm [type=submit]');
  await waitToast('Feedback was sent to');
  await sleep(800);
  check('sidebar: the badge follows the queue', (await text('[data-live-badge="courses"]')) === String((await api('GET', '/admin/courses/queue/summary/')).data.count || ''));

  // All courses: feature, archive
  await click('[data-bs-target="#tabAll"]'); await sleep(500);
  await page.waitFor(`document.querySelectorAll('#allCourses tr[data-id]').length > 0`, 8000);
  await fill('#courseSearch', 'Somali Language'); await sleep(400);
  await click('#allCourses tr[data-id="102"] [data-feature]');
  await waitToast('will be featured');
  check('catalog: feature a course → API featured', (await api('GET', '/manage/courses/102/')).data.featured === true);
  await fill('#courseSearch', 'Node.js'); await sleep(400);
  check('catalog: draft courses cannot be featured', await ev(`document.querySelector('#allCourses tr[data-id="201"] [data-feature]').disabled`));
  await fill('#courseSearch', 'Somali Language'); await sleep(400);
  await click('#allCourses tr[data-id="102"] [data-remove]'); await confirmModal();
  await waitToast('Course archived');
  check('catalog: remove = archive, gone from the public catalog', (await api('GET', '/courses/102/', null, 'omit')).status === 404
    && (await api('GET', '/manage/courses/102/')).data.status === 'archived');

  // Categories
  await click('[data-bs-target="#tabCategories"]'); await sleep(500);
  await click('#addCategory'); await shown('#catModal');
  await fill('#catName', `<img src=x onerror="window.__xss=1">Robotics ${stamp}`); await fill('#catIcon', 'bi-camera');
  await click('#catForm [type=submit]');
  await waitToast('Category created.');
  await page.waitFor(`document.getElementById('categoryGrid').innerText.includes('Robotics ${stamp}')`, 8000);
  check('categories: create; HTML shown as text', /<img src=x/.test(await text('#categoryGrid')) && !(await ev('window.__xss')));
  const catIdx = await ev(`[...document.querySelectorAll('#categoryGrid [data-i]')].find(c => c.innerText.includes('Robotics ${stamp}')).dataset.i`);
  await page.waitFor(`!document.querySelector('.modal.show, .modal-backdrop')`, 6000);  // Bootstrap ignores show() while the last modal fades out (U117)
  await click(`#categoryGrid [data-i="${catIdx}"] [data-cat="edit"]`); await shown('#catModal');
  await fill('#catName', `Robotics ${stamp}`);
  await click('#catForm [type=submit]');
  await waitToast('Category updated.');
  await sleep(600);
  await click('#addCategory'); await shown('#catModal');
  await fill('#catName', `robotics ${stamp}`); await click('#catForm [type=submit]');
  await page.waitFor(`/already exists/.test(document.querySelector('#catName').parentElement.innerText)`, 8000);
  check('categories: duplicate name refused under the field', true);
  await click('#catModal [data-bs-dismiss="modal"]'); await sleep(600);
  await click(`#categoryGrid [data-i="${catIdx}"] [data-cat="delete"]`); await confirmModal();
  await waitToast('Category deleted.');
  await page.waitFor(`!document.getElementById('categoryGrid').innerText.includes('Robotics ${stamp}')`, 8000);
  const webIdx = await ev(`[...document.querySelectorAll('#categoryGrid [data-i]')].find(c => c.innerText.includes('Web Development')).dataset.i`);
  await click(`#categoryGrid [data-i="${webIdx}"] [data-cat="delete"]`);
  await waitToast('Move them to another category first.');
  check('categories: delete empty; a category with courses is kept', !(await text('#categoryGrid')).includes(`Robotics ${stamp}`));

  // ================= Admin: settings =================
  await page.goto(`${base}/admin/settings.html`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('sName').disabled`, 8000);
  const s0 = (await api('GET', '/admin/settings/')).data;
  check('settings: loaded from the server', (await ev(`sName.value`)) === s0.siteName && (await ev(`sTz.value`)) === s0.timezone
    && (await ev(`document.querySelector('[aria-label="Session timeout"]').value`)) === String(s0.sessionTimeoutMinutes));
  // Phase 14: only staff 2FA stays locked (D6); email verification and the maintenance buttons work (profile_settings_e2e.mjs).
  check('settings: 2FA off and locked; email verification and Phase 14 buttons enabled',
    await ev(`(() => { const tfa = document.querySelector('[data-setting="2FA for staff"]'), ev = document.querySelector('[data-setting="Email verification"]');
      return tfa.disabled && !tfa.checked && !ev.disabled && ev.checked === ${JSON.stringify(!!s0.requireEmailVerification)}
        && !testEmail.disabled && !backupNow.disabled && !clearCache.disabled && !sLogo.disabled; })()`));
  await click('[data-setting="Q&A"]');
  await waitToast('Q&A disabled.');
  check('settings: switch saved (Q&A off)', (await api('GET', '/admin/settings/')).data.qaEnabled === false);
  await click('[data-setting="Q&A"]'); await waitToast('Q&A enabled.');
  await fill('[aria-label="Default pass mark"]', '75');
  await waitToast('Default pass mark set to 75%.');
  check('settings: number saved', (await api('GET', '/admin/settings/')).data.defaultPassMark === 75);
  await fill('[aria-label="Minimum password length"]', '5');
  await page.waitFor(`/Not saved/.test(document.getElementById('toastWrap').innerText)`, 8000);
  check('settings: refused value restored', (await ev(`document.querySelector('[aria-label="Minimum password length"]').value`)) === String(s0.minPasswordLength));
  await fill('[aria-label="Allowed email domains"]', 'simad.edu.so, @Example.COM');
  await waitToast('Allowed email domains updated.');
  check('settings: domains normalised', JSON.stringify((await api('GET', '/admin/settings/')).data.allowedEmailDomains) === '["example.com","simad.edu.so"]');
  await fill('[aria-label="Allowed email domains"]', ''); await waitToast('Any email domain can sign up.');
  await click('[data-bs-target="#s-general"]'); await sleep(300);
  check('settings: no currency setting (every course is free, U137)', !(await ev(`!!document.getElementById('sCurrency')`)));
  await fill('#sEmail', 'help@edunova.so');
  await click('#s-general [type=submit]');
  await waitToast('General settings saved.');
  const s1 = (await api('GET', '/admin/settings/')).data;
  check('settings: general form saved', s1.supportEmail === 'help@edunova.so' && !('currency' in s1));
  await click('[data-bs-target="#s-maintenance"]'); await sleep(300);
  await click('#maintenance'); await confirmModal();
  await waitToast('Maintenance mode is on.');
  const blocked = await api('GET', '/courses/', null, 'omit');
  check('maintenance: on → visitors get 503, the admin keeps working', blocked.status === 503 && (await api('GET', '/admin/settings/')).status === 200, blocked.status);
  await click('#maintenance');
  await waitToast('Maintenance mode is off.');
  check('maintenance: off → visitors served again', (await api('GET', '/courses/', null, 'omit')).status === 200);

  // ================= Admin: audit log =================
  await page.goto(`${base}/admin/audit-log.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#auditTable tr[data-i]').length > 0`, 8000);
  const firstRows = await ev(`[...document.querySelectorAll('#auditTable tr[data-i]')].slice(0, 30).map(r => r.innerText).join(' | ')`);
  check('audit log: newest first, the actions of this run', /Settings/i.test(firstRows) && /admin@edunova\.so/.test(firstRows), firstRows.slice(0, 200));
  await click('#auditTable tr[data-i="0"]');
  check('audit log: row details (metadata)', await ev(`!!document.querySelector('#auditTable .audit-detail')`));
  await fill('#auditOutcome', 'failure');
  await page.waitFor(`[...document.querySelectorAll('#auditTable tr[data-i]')].every(r => r.innerText.includes('Failure')) || /No entries found/.test(auditTable.innerText)`, 8000);
  check('audit log: outcome filter', true);
  await fill('#auditOutcome', '');
  await fill('#auditSearch', 'zz-no-such-entry');
  await page.waitFor(`/No entries found/.test(document.getElementById('auditTable').innerText)`, 8000);
  check('audit log: search', true);
  check('admin: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ================= Instructor sees the decision; student refused =================
  await login(INSTRUCTOR);
  await page.goto(`${base}/instructor/courses.html`, { settle: 1500 });
  await page.waitFor(`!!document.querySelector('#courseTable tr')`, 8000);
  await fill('#courseSearch', 'SQL'); await sleep(400);
  check('instructor list: "Changes requested" after the rejection', /Changes requested/.test(await text('#courseTable tr[data-id="14"]')));
  await logout();
  await login(STUDENT);
  check('student: admin API 403', (await api('GET', '/admin/settings/')).status === 403 && (await api('PATCH', '/admin/settings/', { maintenanceMode: true })).status === 403);
  await page.goto(`${base}/admin/users.html`, { settle: 1500 });
  check('student: admin page not served', (await ev('location.pathname')) !== '/admin/users.html', await ev('location.pathname'));
  await logout();
  check('logout: admin API answers 401/403', [401, 403].includes((await api('GET', '/admin/users/')).status));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
