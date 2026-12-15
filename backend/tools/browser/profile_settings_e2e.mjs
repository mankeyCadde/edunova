// Phase 14 browser test: student profile (load, edit, photo upload/refusal/removal, password change,
// preferences + dark mode remembered on the account, email change confirmed through the link in the
// console email), account deletion, instructor profile, course-builder learning materials (draft: live;
// published: waits for approval, withdraw), admin settings (logo, test email, clear cache, backup, email
// verification on sign-up + verify page), mobile layout, console clean (headless Chromium).
// Usage: node profile_settings_e2e.mjs <baseUrl> <password> <serverLog> <workDir> <draftCourseId> <publishedCourseId>
// Run against a THROWAWAY copy of the demo database and media (DEMO_DB_PATH + DEMO_MEDIA_DIR), with the
// console email backend: confirmation links are read from the server log.
import { readFileSync, writeFileSync, readdirSync, existsSync } from 'node:fs';
import { launch } from './cdp.mjs';

const [base, password, serverLog, workDir, draftId, liveId] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', ADMIN = 'admin@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

// Test files: a real PNG (made by the browser) and a text file pretending to be one.
const FAKE = `${workDir}/not-an-image.png`;
writeFileSync(FAKE, 'this is plain text, not a picture');
const NOTES = `${workDir}/week-1-notes.txt`;
writeFileSync(NOTES, 'Week 1 notes\nFlexbox and grid.\n');

const browser = await launch({ port: 9355 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const api = (method, path, body) => ev(`(async () => {
  if (!document.cookie.includes('csrftoken=')) await fetch('/api/v1/auth/csrf/', {credentials: 'same-origin'});
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data };
})()`);
const toasts = () => text('#toastWrap');
const waitToast = (needle, t = 10000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t).then(() => true, () => false);
const clearToasts = () => ev(`(document.getElementById('toastWrap')?.replaceChildren(), true)`);
const shownModal = async () => { await page.waitFor(`[...document.querySelectorAll('.modal.show')].length > 0`, 6000); await sleep(450); };
const EXPECTED = /status of (400|401|403|404|409|413|429|502)/;
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const login = async (email, pw = password) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', pw);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => api('POST', '/auth/logout/');
const noOverflow = () => ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`);
// The newest confirmation link sent to an address (console email backend writes messages to the server log).
const linkFor = (address) => {
  const log = readFileSync(serverLog, 'utf8');
  const blocks = log.split(/\n(?=Content-Type: text\/plain)/).filter(b => b.includes(`To: ${address}`));
  const m = blocks.length ? [...blocks.at(-1).matchAll(/(\/verify-email\.html\?token=[^\s]+)/g)].pop() : null;
  return m ? m[1] : null;
};
const mailCount = (needle) => (readFileSync(serverLog, 'utf8').match(new RegExp(needle.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'), 'g')) || []).length;

try {
  // ================= Student profile =================
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('pfEmail').value !== '' && document.getElementById('pfEmail').value.includes('@')`, 10000);
  const me = (await api('GET', '/auth/me/')).data;
  check('profile: form filled from the account', (await ev(`document.getElementById('pfFirst').value`)) === me.firstName
    && (await ev(`document.getElementById('pfEmail').value`)) === me.email, me.email);
  const dash = (await api('GET', '/learn/dashboard/')).data;
  await page.waitFor(`document.querySelector('#avatarPreview').closest('.el-card').querySelectorAll('strong')[0].innerText !== ''`, 6000).catch(() => {});
  const counts = await ev(`[...document.querySelector('#avatarPreview').closest('.el-card').querySelectorAll('strong')].map(s => s.innerText)`);
  check('profile: card counts are real (enrolled, certificates)', counts[0] === String(dash.enrolled) && counts[1] === String(dash.certificates), counts.join(','));
  check('profile: email status shown', /Email confirmed|Not confirmed yet/.test(await text('#pane-profile')));
  check('profile: features without a backend are disabled', await ev(`['Autoplay next lesson','Video quality','Recommendations and offers']
    .every(l => document.querySelector('[aria-label="' + l + '"]').disabled)`));

  // Edit personal info
  await fill('#pfFirst', 'Abdi'); await fill('#pfBio', 'Learning web development <b>and</b> data.');
  await click('#pfFirst'); await ev(`document.getElementById('pfFirst').closest('form').requestSubmit(), true`);
  check('profile: save shows a confirmation', await waitToast('Profile saved'));
  const me2 = (await api('GET', '/auth/me/')).data;
  check('profile: changes stored on the server', me2.firstName === 'Abdi' && me2.bio === 'Learning web development <b>and</b> data.', `${me2.firstName} | ${me2.bio}`);
  check('profile: sidebar/topbar name updated in place', (await text('#topbar')).includes(me2.name), me2.name);
  check('profile: HTML in the bio is shown as text', await ev(`!document.querySelector('#pfBio b') && document.getElementById('pfBio').value.includes('<b>')`));

  // Photo: a fake image is refused, a real one is stored and shown, then removed
  await clearToasts();
  await page.setFiles('#avatarInput', [FAKE]);
  check('photo: a non-image file is refused', await waitToast('Photo not uploaded'), await toasts());
  // Make a real PNG in the browser, save it to disk for the file chooser.
  const pngB64 = await ev(`(() => { const c = document.createElement('canvas'); c.width = 300; c.height = 200; const g = c.getContext('2d');
    g.fillStyle = '#2b6cb0'; g.fillRect(0, 0, 300, 200); g.fillStyle = '#fff'; g.fillRect(60, 40, 120, 120); return c.toDataURL('image/png').split(',')[1]; })()`);
  const PNG = `${workDir}/photo.png`; writeFileSync(PNG, Buffer.from(pngB64, 'base64'));
  await clearToasts();
  await page.setFiles('#avatarInput', [PNG]);
  check('photo: a real image is uploaded', await waitToast('Profile photo updated'), await toasts());
  const me3 = (await api('GET', '/auth/me/')).data;
  check('photo: stored as a processed square image', /^\/media\/avatars\/.+\.(png|jpg)$/.test(me3.avatarUrl || ''), me3.avatarUrl);
  const dim = await ev(`new Promise(r => { const i = new Image(); i.onload = () => r(i.naturalWidth + 'x' + i.naturalHeight); i.onerror = () => r('error'); i.src = ${JSON.stringify(me3.avatarUrl || '')}; })`);
  check('photo: re-encoded as a square, at most 256 px (300x200 upload → 200x200)', dim === '200x200', dim);
  check('photo: shown on the card and in the topbar', await ev(`document.getElementById('avatarPreview').style.background.includes('/media/avatars/')
    && !!document.querySelector('#topbar .avatar')?.outerHTML.includes('/media/avatars/')`));
  await click('[data-remove-photo]');
  check('photo: removed', await waitToast('Profile photo removed') && !(await api('GET', '/auth/me/')).data.avatarUrl);

  // Password change
  await clearToasts();
  await fill('#curPw', 'Wrong-Password-123!'); await fill('#newPw', 'Phase14-New-Pass-2026!'); await fill('#newPw2', 'Phase14-New-Pass-2026!');
  await ev(`document.getElementById('curPw').closest('form').requestSubmit(), true`);
  await page.waitFor(`!document.getElementById('curPw').validity.valid`, 8000).catch(() => {});
  check('password: wrong current password rejected (shown under the field)', await ev(`!document.getElementById('curPw').validity.valid`),
    await ev(`document.getElementById('curPw').validationMessage`));
  await fill('#curPw', '');  // typing clears the server message
  await fill('#curPw', password);
  await ev(`document.getElementById('curPw').closest('form').requestSubmit(), true`);
  check('password: changed with the right current password', await waitToast('Password changed'), await toasts());
  const relog = await ev(`fetch('/api/v1/auth/session/', {credentials: 'same-origin'}).then(r => r.json()).then(s => s.authenticated)`);
  check('password: this session stays signed in', relog === true);
  const back = await api('POST', '/auth/password/change/', { currentPassword: 'Phase14-New-Pass-2026!', newPassword: password, newPasswordConfirm: password });
  check('password: new password works (changed back for the next runs)', back.status === 200, back.status);

  // Preferences: dark mode and a notification switch are stored on the account
  await clearToasts();
  await ev(`(() => { const b = document.querySelector('[data-bs-target="#pane-settings"]'); bootstrap.Tab.getOrCreateInstance(b).show(); return true; })()`);
  await sleep(300);
  const wasDark = await ev(`document.querySelector('[aria-label="Dark mode"]').checked`);
  await ev(`(() => { const s = document.querySelector('[aria-label="Dark mode"]'); s.checked = !s.checked; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await sleep(1200);
  const prefs = (await api('GET', '/auth/me/preferences/')).data;
  check('preferences: dark mode saved to the account', prefs.theme === (wasDark ? 'light' : 'dark'), prefs.theme);
  await ev(`localStorage.clear(), true`);
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  check('preferences: theme comes back from the account on another device', (await ev(`document.documentElement.getAttribute('data-bs-theme')`)) === (wasDark ? 'light' : 'dark'),
    await ev(`document.documentElement.getAttribute('data-bs-theme')`));
  await ev(`(() => { const s = document.querySelector('[aria-label="Dark mode"]'); s.checked = ${wasDark}; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await sleep(800);
  const grades = await ev(`document.querySelector('[aria-label="Grades and feedback"]').checked`);
  await ev(`(() => { const s = document.querySelector('[aria-label="Grades and feedback"]'); s.checked = !s.checked; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  check('preferences: notification switch saved', await waitToast('Grades and feedback') && (await api('GET', '/auth/me/preferences/')).data.notifyGrades === !grades);

  // Email change: password modal → link to the new address → verify page → the address changes
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('pfEmail').value.includes('@')`, 8000);
  const NEW_EMAIL = 'abdi.newmail@example.com';
  const sentBefore = mailCount(`To: ${NEW_EMAIL}`);
  await fill('#pfEmail', NEW_EMAIL);
  await ev(`document.getElementById('pfFirst').closest('form').requestSubmit(), true`);
  await page.waitFor(`!!document.querySelector('.modal.show input[type=password]')`, 8000);
  await sleep(450);
  await ev(`(() => { const i = document.querySelector('.modal.show input[type=password]'); i.value = 'Wrong-Password-123!'; i.form.requestSubmit(); return true; })()`);
  check('email change: wrong password refused', await waitToast('Email not changed'), await toasts());
  check('email change: address unchanged after refusal', (await api('GET', '/auth/me/')).data.email === STUDENT);
  await clearToasts();
  await page.waitFor(`![...document.querySelectorAll('.modal')].some(m => m.classList.contains('show'))`, 6000);
  await fill('#pfEmail', NEW_EMAIL);
  await ev(`document.getElementById('pfFirst').closest('form').requestSubmit(), true`);
  await page.waitFor(`!!document.querySelector('.modal.show input[type=password]')`, 8000);
  await sleep(450);
  await ev(`(() => { const i = document.querySelector('.modal.show input[type=password]'); i.value = ${JSON.stringify(password)}; i.form.requestSubmit(); return true; })()`);
  check('email change: link sent', await waitToast('Check your inbox'), await toasts());
  await sleep(500);
  check('email change: the old address gets a security notice', mailCount('Subject: Email change requested on your EduNova account') >= 1);
  check('email change: nothing changes before confirmation', (await api('GET', '/auth/me/')).data.email === STUDENT);
  const link = linkFor(NEW_EMAIL);
  check('email change: one link to the new address', !!link && mailCount(`To: ${NEW_EMAIL}`) === sentBefore + 1, link);
  await page.goto(`${base}${link}`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('confirmDone').classList.contains('d-none') || !document.getElementById('confirmFailed').classList.contains('d-none')`, 8000).catch(() => {});
  check('verify page: change confirmed', (await text('#confirmDone')).includes(NEW_EMAIL), await text('#confirmDone') || await text('#confirmFailed'));
  check('verify page: token removed from the address bar', !(await ev(`location.search`)).includes('token'));
  check('email change: account now uses the new address', (await api('GET', '/auth/me/')).data.email === NEW_EMAIL);
  await page.goto(`${base}${link}`, { settle: 1200 });
  await page.waitFor(`!document.getElementById('confirmDone').classList.contains('d-none') || !document.getElementById('confirmFailed').classList.contains('d-none')`, 8000).catch(() => {});
  check('verify page: a used link is not applied twice', !(await text('#confirmDone')).includes('changed') || (await text('#confirmFailed')) !== '' ,
    `${await text('#confirmDone')} | ${await text('#confirmFailed')}`);
  await page.goto(`${base}/verify-email.html?token=forged.token.value`, { settle: 1200 });
  await page.waitFor(`!document.getElementById('confirmFailed').classList.contains('d-none')`, 8000).catch(() => {});
  check('verify page: a forged link is refused', await ev(`!document.getElementById('confirmFailed').classList.contains('d-none')`));
  // Put the demo address back (through the same flow, by API) so the other suites keep working.
  await api('POST', '/auth/email/change/', { newEmail: STUDENT, currentPassword: password });
  await sleep(300);
  const backLink = linkFor(STUDENT);
  const restored = await api('POST', '/auth/email/confirm/', { token: decodeURIComponent(backLink.split('token=')[1]) });
  check('email change: changed back through the API', restored.status === 200 && (await api('GET', '/auth/me/')).data.email === STUDENT, restored.status);
  check('student profile: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // Mobile layout
  await page.viewport(390, 844, true);
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  check('mobile: profile has no horizontal overflow', await noOverflow());
  await page.viewport(1366, 900);
  await api('PATCH', '/auth/me/', { firstName: me.firstName, bio: me.bio || '' });
  await logout();

  // ================= Account deletion =================
  await page.goto(`${base}/register.html`, { settle: 800 });
  const DEL = 'delete.me.e2e@example.com';
  const reg = await api('POST', '/auth/register/', { firstName: 'Delete', lastName: 'Me', email: DEL, password: 'Delete-Me-Pass-2026!',
    passwordConfirm: 'Delete-Me-Pass-2026!', role: 'student', acceptTerms: true });
  check('deletion: a new account is created', reg.status === 201, JSON.stringify(reg.data).slice(0, 200));
  // U127: email verification is on by default: confirm the address, then sign in.
  const delConfirm = await api('POST', '/auth/email/confirm/', { token: decodeURIComponent(linkFor(DEL).split('token=')[1]) });
  check('deletion: the address is confirmed with the emailed link', delConfirm.status === 200 && delConfirm.data?.result === 'verified',
    JSON.stringify(delConfirm.data).slice(0, 200));
  await login(DEL, 'Delete-Me-Pass-2026!');
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/profile.html`, { settle: 1500 });
  await click('#deleteAccount');
  await page.waitFor(`!!document.querySelector('.modal.show input[type=password]')`, 8000); await sleep(450);
  await ev(`(() => { const i = document.querySelector('.modal.show input[type=password]'); i.value = 'Wrong-Password-123!'; i.form.requestSubmit(); return true; })()`);
  check('deletion: wrong password refused', await waitToast('Account not deleted'), await toasts());
  await page.waitFor(`![...document.querySelectorAll('.modal')].some(m => m.classList.contains('show'))`, 6000);
  await click('#deleteAccount');
  await page.waitFor(`!!document.querySelector('.modal.show input[type=password]')`, 8000); await sleep(450);
  await ev(`(() => { const i = document.querySelector('.modal.show input[type=password]'); i.value = 'Delete-Me-Pass-2026!'; i.form.requestSubmit(); return true; })()`);
  check('deletion: confirmed', await waitToast('Account deleted'), await toasts());
  await page.waitFor(`location.pathname.endsWith('/index.html')`, 8000).catch(() => {});
  check('deletion: signed out and sent to the home page', (await ev(`location.pathname`)).endsWith('/index.html')
    && (await ev(`fetch('/api/v1/auth/session/', {credentials: 'same-origin'}).then(r => r.json()).then(s => s.authenticated)`)) === false);
  const relogin = await api('POST', '/auth/login/', { email: DEL, password: 'Delete-Me-Pass-2026!' });
  check('deletion: the account can no longer sign in', relogin.status === 400 || relogin.status === 401, relogin.status);
  check('deletion: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Instructor profile =================
  await login(INSTRUCTOR);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/profile.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('pfEmail').value.includes('@')`, 10000);
  const im = (await api('GET', '/auth/me/')).data;
  const idash = (await api('GET', '/instructor/dashboard/')).data;
  check('instructor profile: name and counts', (await text('#profileName')) === im.name && (await text('#countA')) === String(idash.courses.total)
    && (await text('#countB')) === idash.students.toLocaleString('en-US'), `${await text('#countA')} ${await text('#countB')}`);
  check('instructor profile: instructor fields filled', (await ev(`document.getElementById('pfHeadline').value`)) === (im.instructor.headline || ''));
  await fill('#pfHeadline', 'Senior Web Developer & Instructor'); await fill('#pfYears', '9');
  await ev(`document.getElementById('pfFirst').closest('form').requestSubmit(), true`);
  check('instructor profile: saved', await waitToast('Profile saved'));
  const im2 = (await api('GET', '/auth/me/')).data;
  check('instructor profile: headline and years stored', im2.instructor.headline === 'Senior Web Developer & Instructor' && im2.instructor.yearsExperience === 9,
    JSON.stringify(im2.instructor));
  check('instructor profile: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Course builder: learning materials =================
  // Draft course: changes are live at once.
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/create-course.html?edit=${draftId}`, { settle: 2000 });
  await page.waitFor(`document.querySelectorAll('[data-les-act="edit"]').length > 0`, 10000);
  await click('#nextStep');
  await page.waitFor(`!document.querySelector('[data-pane="2"]').classList.contains('d-none')`, 10000);
  const lessonOf = async (courseId) => {
    const c = (await api('GET', `/manage/courses/${courseId}/`)).data;
    return c.curriculum[0].lessons[0];
  };
  const openFirstLesson = async () => {
    await click('[data-m="0"] [data-l="0"] [data-les-act="edit"]');
    await page.waitFor(`document.querySelector('#lessonModal.show')`, 6000); await sleep(450);
  };
  const rows = () => ev(`[...document.querySelectorAll('#lessonModal [data-mat-list] .material-item')].map(r => r.querySelector('[data-mat-name]').innerText.trim())`);
  const waitIdle = () => page.waitFor(`![...document.querySelectorAll('#lessonModal [data-mat-actions] button')].every(b => b.disabled) || document.querySelector('#lessonModal [data-mat-count]').innerText.startsWith('20')`, 8000).catch(() => {});
  let lesson = await lessonOf(draftId);
  await openFirstLesson();
  check('materials: section shown in the lesson window with existing rows', (await rows()).length === lesson.resources.length
    && (await text('#lessonModal [data-mat-hint]')).includes('25 MB'), (await rows()).join(','));
  // add a link
  await click('#lessonModal [data-mat="link"]');
  await fill('#lessonModal [data-mat-title]', 'MDN: Flexbox guide');
  await fill('#lessonModal [data-mat-url]', 'http://developer.mozilla.org/flexbox');
  await click('#lessonModal [data-mat="save-link"]');
  check('materials: http (not https) link refused in the page', await waitToast('https://'), await toasts());
  await clearToasts();
  await fill('#lessonModal [data-mat-url]', 'https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_flexible_box_layout');
  await click('#lessonModal [data-mat="save-link"]');
  check('materials: link added (draft: live at once)', await waitToast('Link added'));
  await waitIdle(); await sleep(300);
  lesson = await lessonOf(draftId);
  check('materials: link stored on the lesson', lesson.resources.some(r => r.title === 'MDN: Flexbox guide' && r.kind === 'link'), lesson.resources.map(r => r.title).join(','));
  // upload a file
  await clearToasts();
  await page.setFiles('#lessonModal [data-mat-file]', [NOTES]);
  check('materials: file uploaded', await waitToast('File uploaded'), await toasts());
  await waitIdle(); await sleep(300);
  check('materials: rows show both new materials', (await rows()).includes('MDN: Flexbox guide') && (await rows()).includes('week-1-notes.txt'), (await rows()).join(','));
  // rename inline
  const idxNotes = (await rows()).indexOf('week-1-notes.txt');
  await click(`#lessonModal [data-mat-i="${idxNotes}"] [data-mat-act="rename"]`);
  await ev(`(() => { const i = document.querySelector('#lessonModal [data-mat-i="${idxNotes}"] input'); i.value = 'Week 1 notes';
    i.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true})); return true; })()`);
  check('materials: renamed inline', await waitToast('Material renamed'));
  await waitIdle(); await sleep(300);
  check('materials: lesson window still open after Enter (form not submitted)', await ev(`!!document.querySelector('#lessonModal.show')`));
  // move up
  const before = await rows();
  const idx = before.indexOf('Week 1 notes');
  await click(`#lessonModal [data-mat-i="${idx}"] [data-mat-act="up"]`);
  await page.waitFor(`[...document.querySelectorAll('#lessonModal [data-mat-list] .material-item')].map(r => r.querySelector('[data-mat-name]').innerText.trim()).indexOf('Week 1 notes') === ${idx - 1}`, 8000).catch(() => {});
  lesson = await lessonOf(draftId);
  check('materials: moved up (order stored)', lesson.resources.map(r => r.title).indexOf('Week 1 notes') === idx - 1, lesson.resources.map(r => r.title).join(','));
  // delete with the confirm window, then the lesson window comes back
  const idxLink = (await rows()).indexOf('MDN: Flexbox guide');
  await click(`#lessonModal [data-mat-i="${idxLink}"] [data-mat-act="delete"]`);
  await page.waitFor(`!!document.querySelector('.modal.show [data-confirm]')`, 8000); await sleep(450);
  await page.screenshot(`${workDir}/materials-delete-confirm.png`);
  await click('.modal.show [data-confirm]');
  check('materials: deleted after confirmation', await waitToast('Material deleted'));
  await page.waitFor(`document.querySelector('#lessonModal.show')`, 6000).catch(() => {});
  await waitIdle(); await sleep(500);
  check('materials: the lesson window comes back after the confirmation', await ev(`!!document.querySelector('#lessonModal.show')`)
    && !(await rows()).includes('MDN: Flexbox guide'));
  await page.screenshot(`${workDir}/materials-draft.png`);
  await ev(`bootstrap.Modal.getInstance(document.getElementById('lessonModal')).hide(), true`);
  await page.waitFor(`!document.querySelector('#lessonModal.show')`, 6000); await sleep(400);
  // a new, unsaved lesson asks to be saved first
  await click('[data-add-lesson="0"]');
  await page.waitFor(`document.querySelector('#lessonModal.show')`, 6000); await sleep(450);
  check('materials: an unsaved lesson asks to be saved first', (await text('#lessonModal [data-mat-hint]')).includes('Save the lesson first')
    && await ev(`[...document.querySelectorAll('#lessonModal [data-mat-actions] button')].every(b => b.disabled)`));
  await ev(`bootstrap.Modal.getInstance(document.getElementById('lessonModal')).hide(), true`);
  await page.waitFor(`!document.querySelector('#lessonModal.show')`, 6000); await sleep(400);
  check('materials (draft): console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // Published course: additions and removals wait for approval.
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/create-course.html?edit=${liveId}`, { settle: 2000 });
  await page.waitFor(`document.querySelectorAll('[data-les-act="edit"]').length > 0`, 10000);
  await click('#nextStep');
  await page.waitFor(`!document.querySelector('[data-pane="2"]').classList.contains('d-none')`, 10000);
  const liveLesson = await lessonOf(liveId);
  const studentView = liveLesson.resources.length;
  await clearToasts();
  await openFirstLesson();
  check('materials (published): hint explains approval', (await text('#lessonModal [data-mat-hint]')).includes('administrator approves'));
  await click('#lessonModal [data-mat="link"]');
  await fill('#lessonModal [data-mat-title]', 'SQL style guide');
  await fill('#lessonModal [data-mat-url]', 'https://www.sqlstyle.guide/');
  await click('#lessonModal [data-mat="save-link"]');
  check('materials (published): link sent for review', await waitToast('Sent for review'), await toasts());
  await waitIdle(); await sleep(400);
  check('materials (published): row marked as awaiting approval', (await text('#lessonModal [data-mat-list]')).includes('Awaiting approval'));
  await page.screenshot(`${workDir}/materials-published.png`);
  const publicLesson = (await api('GET', `/manage/courses/${liveId}/`)).data;
  const liveCount = await ev(`fetch('/api/v1/courses/${liveId}/', {credentials: 'same-origin'}).then(r => r.json()).then(c => JSON.stringify(c).includes('SQL style guide'))`);
  check('materials (published): not visible on the public course', liveCount === false && !!publicLesson.revision);
  const pIdx = (await rows()).findIndex(t => t.startsWith('SQL style guide'));
  await click(`#lessonModal [data-mat-i="${pIdx}"] [data-mat-act="withdraw"]`);
  check('materials (published): proposal withdrawn', await waitToast('withdrawn'));
  await waitIdle(); await sleep(400);
  check('materials (published): row gone after withdrawal', !(await text('#lessonModal [data-mat-list]')).includes('SQL style guide') && (await rows()).length === studentView);
  await ev(`bootstrap.Modal.getInstance(document.getElementById('lessonModal')).hide(), true`);
  check('materials (published): console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await api('PATCH', '/auth/me/', { headline: im.instructor.headline || '', yearsExperience: im.instructor.yearsExperience });
  await logout();

  // ================= Admin settings =================
  await login(ADMIN);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/admin/settings.html`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('sName').disabled && document.getElementById('sName').value !== ''`, 10000);
  check('admin: profile link in the shell goes to settings', await ev(`[...document.querySelectorAll('#topbar a')].some(a => a.getAttribute('href')?.endsWith('settings.html'))`));
  // logo
  await clearToasts();
  await page.setFiles('#sLogo', [FAKE]);
  check('logo: a non-image file is refused', await waitToast('Logo not uploaded'), await toasts());
  await clearToasts();
  await page.setFiles('#sLogo', [PNG]);
  check('logo: uploaded', await waitToast('Logo updated'), await toasts());
  const s1 = (await api('GET', '/admin/settings/')).data;
  check('logo: stored and served from media', /^\/media\/branding\/.+\.(png|jpg)$/.test(s1.logoUrl || ''), s1.logoUrl);
  await page.goto(`${base}/index.html`, { settle: 1500 });
  check('logo: shown in the public header', await ev(`[...document.querySelectorAll('.brand-mark')].some(b => (b.innerHTML + b.getAttribute('style')).includes('/media/branding/'))`));
  await page.goto(`${base}/admin/settings.html`, { settle: 1500 });
  await page.waitFor(`!!document.querySelector('[data-remove-logo]')`, 8000);
  await click('[data-remove-logo]');
  check('logo: removed', await waitToast('Logo removed') && !(await api('GET', '/admin/settings/')).data.logoUrl);
  // test email
  await clearToasts();
  const testBefore = mailCount('Subject: EduNova test email');
  await click('#testEmail');
  check('test email: honest development-mode message', await waitToast('Development mode'), await toasts());
  await sleep(300);
  check('test email: written to the server log', mailCount('Subject: EduNova test email') === testBefore + 1, mailCount('Subject: EduNova test email'));
  // clear cache
  await clearToasts();
  await click('#clearCache');
  check('clear cache: done', await waitToast('Cache cleared'), await toasts());
  // backup
  await clearToasts();
  await click('#backupNow');
  check('backup: created', await waitToast('Backup created'), await toasts());
  await page.waitFor(`document.getElementById('backupNow').closest('.toggle-row').innerText.includes('Last backup')`, 6000).catch(() => {});
  check('backup: status text shows the last backup', (await ev(`document.getElementById('backupNow').closest('.toggle-row').innerText`)).includes('Last backup'));
  const bdir = `${workDir}/media_root/backups`;
  const files = existsSync(bdir) ? readdirSync(bdir).filter(f => /^edunova-\d{8}-\d{6}.*\.sqlite3$/.test(f)) : [];
  check('backup: file written to the copy\'s backup folder (not demo_data)', files.length === 1, `${bdir}: ${files.join(',')}`);
  const dl = await ev(`fetch('/media/../backups/${files[0] || 'x'}', {credentials: 'same-origin'}).then(r => r.status)`);
  check('backup: never downloadable', dl === 404 || dl === 400, dl);
  // email verification on sign-up
  await clearToasts();
  await ev(`(() => { const s = document.querySelector('[data-setting="Email verification"]'); s.checked = true; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await sleep(1000);
  check('verification: setting saved', (await api('GET', '/admin/settings/')).data.requireEmailVerification === true);
  check('admin settings: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  e0 = page.consoleErrors.length;
  const NEWU = 'verify.me.e2e@example.com';
  await page.goto(`${base}/register.html`, { settle: 1000 });
  await fill('#firstName', 'Verify'); await fill('#lastName', 'Learner'); await fill('#regEmail', NEWU);
  await fill('#regPassword', 'Verify-Me-Pass-2026!'); await fill('#regConfirm', 'Verify-Me-Pass-2026!');
  await ev(`(() => { const t = document.getElementById('terms'); t.checked = true; t.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await click('#registerForm [type=submit]');
  check('verification: sign-up asks to confirm the email', await waitToast('Confirm your email'), await toasts());
  const signedIn = await ev(`fetch('/api/v1/auth/session/', {credentials: 'same-origin'}).then(r => r.json()).then(s => s.authenticated)`);
  check('verification: not signed in before confirming', signedIn === false);
  const blocked = await api('POST', '/auth/login/', { email: NEWU, password: 'Verify-Me-Pass-2026!' });
  check('verification: login refused until confirmed', blocked.status === 403 && /confirm/i.test(blocked.data?.detail || ''), `${blocked.status} ${blocked.data?.detail}`);
  const vlink = linkFor(NEWU);
  await page.goto(`${base}${vlink}`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('confirmDone').classList.contains('d-none')`, 8000).catch(() => {});
  check('verification: link confirms the address', (await text('#confirmDone')).length > 0 && await ev(`document.getElementById('confirmFailed').classList.contains('d-none')`),
    await text('#confirmFailed'));
  await login(NEWU, 'Verify-Me-Pass-2026!');
  check('verification: login works after confirming', (await ev(`location.pathname`)).endsWith('/student/dashboard.html'));
  check('verification: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();
  await login(ADMIN);
  await api('PATCH', '/admin/settings/', { requireEmailVerification: true });  // the default since U127
  await logout();
} catch (err) {
  check('test run finished without an exception', false, err.stack || err.message);
} finally {
  await browser.close();
  const passed = results.filter(r => r.ok).length;
  console.log(JSON.stringify({ passed, failed: results.length - passed, results }, null, 1));
}
