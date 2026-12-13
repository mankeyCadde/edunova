// Phase 9 browser test: student assignments (list, graded view, withdraw, draft with files and text,
// invalid upload refused, submit, late work with the one-time penalty, resubmission), instructor review
// (download, grade with the late penalty, request resubmission, live badges), builder step 4 (load,
// edit, create), learning-page link + completion, XSS, privacy and logout (headless Chromium).
// Usage: node assignment_e2e.mjs <baseUrl> <password> <workDir> <foreignFileId>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { writeFileSync } from 'node:fs';
import { launch } from './cdp.mjs';

const [base, password, workDir, foreignFileId] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', OTHER_INSTRUCTOR = 'm.farah@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

// Files the "user" picks
const files = {
  pdf: `${workDir}/portfolio-final.pdf`, fake: `${workDir}/virus.pdf`, js: `${workDir}/gallery.js`, exe: `${workDir}/tool.exe`
};
writeFileSync(files.pdf, '%PDF-1.4\n% browser test\n%%EOF\n');
writeFileSync(files.fake, Buffer.from([0x4d, 0x5a, 0x90, 0, 3, 0, 0, 0]));   // a Windows program renamed .pdf
writeFileSync(files.js, 'const grid = document.querySelector(".grid");\n');
writeFileSync(files.exe, Buffer.from([0x4d, 0x5a, 0x90, 0]));

const browser = await launch({ port: 9343 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const api = (method, path, body) => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data, raw: JSON.stringify(data) };
})()`);
const fetchStatus = (url) => ev(`fetch(${JSON.stringify(url)}, {credentials: 'same-origin'}).then(r => r.status + ' ' + (r.headers.get('content-disposition') || ''))`);
const toastText = () => text('#toastWrap');
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const clearToasts = () => ev(`(document.getElementById('toastWrap') && (document.getElementById('toastWrap').innerHTML = ''), true)`);
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);
  await click('.modal.show [data-confirm]');
};
const EXPECTED = /status of (400|401|403|404|409)/;  // answers this test provokes on purpose
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}}).then(r => r.status)`);
const openAssignment = async (title) => {
  await ev(`([...document.querySelectorAll('#assignList [data-id]')].find(b => b.innerText.includes(${JSON.stringify(title)})).click(), true)`);
  await page.waitFor(`(document.querySelector('#assignDetail h5')?.innerText || '') === ${JSON.stringify(title)}`, 8000);
  await sleep(300);
};
const badge = () => ev(`(() => { const b = document.querySelector('[data-live-badge="assignments"]'); return b && !b.classList.contains('d-none') ? b.innerText : ''; })()`);

try {
  // ---------------- Student: list, graded, submitted ----------------
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/assignments.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#assignList [data-id]').length === 5`, 10000);
  const list = (await text('#assignList')).replace(/\s+/g, ' ');
  check('list: the five demo assignments with real statuses', ['Mobile App Wireframes', 'CSS Grid Photo Gallery', 'Build a Responsive Portfolio Page',
    'Sales Data Cleaning Report', 'JavaScript Closures Exercise Set'].every(t => list.includes(t)) && /Overdue/.test(list) && /Graded/.test(list) && /Submitted/.test(list), list);
  await page.waitFor(`document.querySelector('[data-live-badge="assignments"]') && !document.querySelector('[data-live-badge="assignments"]').classList.contains('d-none')`, 6000).catch(() => {});
  check('sidebar: badge = assignments still to submit (3)', (await badge()) === '3', await badge());
  await ev(`(document.getElementById('assignFilter').value = 'late', document.getElementById('assignFilter').dispatchEvent(new Event('change')), true)`);
  check('filter: "Late" shows only the overdue one', (await ev(`document.querySelectorAll('#assignList [data-id]').length`)) === 1);
  await ev(`(document.getElementById('assignFilter').value = 'all', document.getElementById('assignFilter').dispatchEvent(new Event('change')), true)`);

  await openAssignment('Mobile App Wireframes');
  const graded = await text('#assignDetail');
  check('graded: 92 / 100, letter A-, grader, feedback, 4 rubric bars', graded.includes('92') && graded.includes('/ 100') && graded.includes('Grade: A-')
    && graded.includes('Sarah Johnson') && graded.includes('Excellent wireframes') && (await ev(`document.querySelectorAll('#assignDetail .progress').length`)) === 4, graded.slice(0, 200));
  const myFile = await ev(`document.querySelector('#assignDetail a[download]')?.getAttribute('href')`);
  check('graded: my file downloads through the permission-checked view', /^\/api\/v1\/learn\/submission-files\/\d+\/download\/$/.test(myFile)
    && (await fetchStatus(myFile)).startsWith('200 attachment'), myFile);

  await openAssignment('JavaScript Closures Exercise Set');
  check('submitted: waiting for grading, file listed', (await text('#assignDetail')).includes('Waiting for the instructor') && (await text('#assignDetail')).includes('closures-exercises.js'));
  await click('#withdraw');
  await confirmModal();
  await page.waitFor(`!!document.getElementById('dropzone')`, 8000);
  check('withdraw: back to the submission form, attempt not counted', (await text('#assignDetail')).includes('Previous attempts') && (await text('#assignDetail')).includes('Withdrawn')
    && (await text('#assignDetail .row')).includes('0 of 2'), await text('#assignDetail .row'));

  // ---------------- Student: draft, invalid file, text, submit ----------------
  await openAssignment('Build a Responsive Portfolio Page');
  check('form: allowed types and size from the assignment', (await text('#dropzone')).includes('ZIP, PDF, code files') && (await text('#dropzone')).includes('max 25 MB'));
  await page.setFiles('#fileInput', [files.exe]);
  await sleep(300);
  check('client check: .exe refused before uploading', (await toastText()).includes('not an allowed file type') && (await ev(`document.querySelectorAll('#fileList .file-item').length`)) === 0);
  await clearToasts();
  await page.setFiles('#fileInput', [files.fake, files.pdf]);
  await sleep(300);
  await fill('#subComment', 'My notes <img src=x onerror="window.__xss=1"> dark mode included');
  await click('#saveDraft');
  await waitToast('File not accepted');
  check('server check: a program renamed .pdf is refused (content, not name)', (await toastText()).includes('does not match'), await toastText());
  await sleep(600);
  check('draft: the valid file is stored on the server', (await ev(`document.querySelectorAll('#fileList [data-remove-saved]').length`)) === 1);
  await page.goto(`${base}/student/assignments.html?id=1`, { settle: 1500 });
  await page.waitFor(`!!document.getElementById('subComment')`, 8000);
  check('draft: text and file survive a reload', (await ev(`document.getElementById('subComment').value`)).includes('dark mode')
    && (await text('#fileList')).includes('portfolio-final.pdf'));
  await click('#submitAssign');
  await confirmModal();
  await page.waitFor(`(document.getElementById('assignDetail').innerText || '').includes('Waiting for the instructor')`, 10000);
  const subText = await text('#assignDetail');
  check('submit: submitted on time with file and escaped comment', subText.includes('portfolio-final.pdf') && subText.includes('<img src=x') && !subText.includes('(late)')
    && (await ev('window.__xss')) === undefined && (await ev(`document.querySelectorAll('#assignDetail img').length`)) === 0);
  const portfolio = (await api('GET', '/learn/assignments/1/')).data;
  const subId = portfolio.submissions[0].id;
  const again = await api('POST', `/learn/submissions/${subId}/submit/`, { text: 'changed' });
  check('duplicate submit returns the stored submission unchanged', again.status === 200 && again.data.submissions[0].text.includes('dark mode') && again.data.attemptsUsed === 1);

  // learning page: assignment lesson link + completion by submitting
  const lessonId = portfolio.lessonId;
  await page.goto(`${base}/student/learning.html?course=1&lesson=${lessonId}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('lessonTitle').innerText === 'Build a Portfolio Page'`, 10000);
  await sleep(500);
  check('learning: assignment lesson links to its assignment', (await ev(`document.querySelector('#tabOverview a[href^="assignments.html"]')?.getAttribute('href')`)) === 'assignments.html?id=1'
    && (await text('#tabOverview a[href^="assignments.html"]')).includes('View submission'));
  check('learning: submitting completed the lesson', (await text('#markComplete')).includes('Completed'), await text('#markComplete'));

  // late work: one-time penalty announced, then submitted late
  await page.goto(`${base}/student/assignments.html?id=5`, { settle: 1500 });
  await page.waitFor(`!!document.getElementById('dropzone')`, 8000);
  check('late: penalty announced as applied once', (await text('#assignDetail')).includes('10% penalty (applied once)') && (await text('#assignDetail')).includes('Overdue by'));
  await page.setFiles('#fileInput', [files.js]);
  await sleep(200);
  await click('#submitAssign');
  await page.waitFor(`document.querySelector('.modal.show') && document.querySelector('.modal.show').innerText.includes('penalty will be applied once')`, 6000);
  await confirmModal();
  await page.waitFor(`(document.getElementById('assignDetail').innerText || '').includes('(late)')`, 10000);
  check('late: submitted and marked late', true);
  check('privacy: another student\'s file is not found (404)', (await fetchStatus(`/api/v1/learn/submission-files/${foreignFileId}/download/`)).startsWith('404'));
  check('privacy: the review API is closed to students (403)', (await api('GET', '/manage/submissions/')).status === 403);
  check('student: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ---------------- Instructor: review, grade with penalty, resubmission ----------------
  await login(INSTRUCTOR);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/assignments.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#subTable tr[data-id]').length > 0`, 10000);
  const rowsText = (await text('#subTable')).replace(/\s+/g, ' ');
  check('table: real submissions of my courses', rowsText.includes('Fartun Mohamud') && rowsText.includes('Bashir Nur') && rowsText.includes('Layla Ibrahim')
    && rowsText.includes('Abdirahman Ali') && !rowsText.includes('Wireframes') && !rowsText.includes('Closures'), rowsText.slice(0, 300));
  check('tab badge + sidebar badge = submissions to review (4)', (await text('#pendingCount')) === '4' && (await badge()) === '4', `${await text('#pendingCount')} / ${await badge()}`);
  await ev(`(document.getElementById('subStatus').value = 'Late', document.getElementById('subStatus').dispatchEvent(new Event('change')), true)`);
  check('filter: Late = Bashir + my late gallery', (await ev(`document.querySelectorAll('#subTable tr[data-id]').length`)) === 2);
  await ev(`([...document.querySelectorAll('#subTable tr[data-id]')].find(r => r.innerText.includes('Abdirahman')).querySelector('[data-review]').click(), true)`);
  await page.waitFor(`document.querySelector('#reviewModal.show')`, 8000);
  await sleep(400);
  check('review: late badge, file link, penalty preselected (−10%, once)', (await text('#reviewMeta')).includes('Late') && (await text('#reviewMeta')).includes('gallery.js')
    && (await ev(`document.getElementById('rvLate').value`)) === '10' && (await text('#rvLate')).includes('applied once'));
  const dl = await ev(`document.querySelector('#reviewMeta a[download]').getAttribute('href')`);
  check('review: the file downloads for the course instructor', (await fetchStatus(dl)).startsWith('200 attachment'), dl);
  await fill('#rvGrade', '85');
  check('review: letter grade follows the score', (await ev(`document.getElementById('rvLetter').value`)) === 'B');
  await fill('#rvFeedback', 'Nice grid. Mind the deadline next time.');
  await click('#reviewForm [type=submit]');
  await waitToast('Grade saved');
  check('grade: 85 − 10% once = 76.5', (await toastText()).includes('76.5/100') && (await toastText()).includes('10% late penalty'), await toastText());
  await ev(`(document.getElementById('subStatus').value = '', document.getElementById('subStatus').dispatchEvent(new Event('change')), true)`);
  await page.waitFor(`document.getElementById('subTable').innerText.includes('76.5/100')`, 8000);
  check('table: graded row shows the final grade', true);

  await ev(`([...document.querySelectorAll('#subTable tr[data-id]')].find(r => r.innerText.includes('Abdirahman') && r.innerText.includes('Portfolio')).querySelector('[data-review]').click(), true)`);
  await page.waitFor(`document.querySelector('#reviewModal.show')`, 8000);
  await sleep(400);
  check('review: on-time work has no penalty option', (await ev(`document.getElementById('rvLate').disabled`)) && (await text('#rvLate')).includes('on time'));
  await fill('#rvFeedback', 'Please add a README file.');
  await click('#requestResubmit');
  await confirmModal();
  await waitToast('Resubmission requested');
  await page.waitFor(`document.getElementById('subTable').innerText.includes('Resubmission requested')`, 8000);
  check('resubmission requested from the modal', true);
  check('instructor: student learning API closed (403)', (await api('GET', '/learn/assignments/')).status === 403);

  // ---------------- Instructor: builder step 4 ----------------
  await page.goto(`${base}/instructor/create-course.html?edit=1`, { settle: 1500 });
  await page.waitFor(`document.getElementById('cTitle').value.length > 0`, 10000);
  await click('#stepper [data-step="4"]');
  await page.waitFor(`!document.querySelector('[data-pane="4"]').classList.contains('d-none')`, 20000);
  await sleep(1200);
  await ev(`(() => { const s = document.getElementById('asModule'); s.value = '3'; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await page.waitFor(`document.getElementById('asTitle').value === 'Build a Responsive Portfolio Page'`, 8000);
  check('builder: module 4 loads its saved assignment (rubric, types, points)', (await ev(`document.querySelectorAll('#rubricList [data-rub-name]').length`)) === 3
    && (await ev(`document.getElementById('ftCode').checked && !document.getElementById('ftImg').checked`)) && (await ev(`document.getElementById('asPoints').value`)) === '100');
  await fill('#asTitle', 'Build a Responsive Portfolio Page (v2)');
  await sleep(2500);
  const edited = (await api('GET', '/manage/assignments/1/')).data;
  check('builder: edits autosave (version up, due date kept)', edited.title.endsWith('(v2)') && edited.version >= 2 && edited.dueAt === portfolio.dueAt, `${edited.title} v${edited.version}`);
  await ev(`(() => { const s = document.getElementById('asModule'); s.value = '0'; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await page.waitFor(`document.getElementById('asTitle').value === ''`, 8000);
  await fill('#asTitle', 'HTML Basics Mini Project');
  await fill('#asInstr', 'Build a small page using semantic HTML elements and upload it as a ZIP.');
  await fill('#asPoints', '50');
  await sleep(1600);
  check('builder: a rubric that does not add up is not saved', (await text('#autosave')).includes('Unsaved') && (await text('#rubricTotal')).includes('100'), await text('#autosave'));
  await ev(`(() => { const set = (i, v) => { const el = document.querySelector('[data-rub-pts="' + i + '"]'); el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); };
    set(0, 20); set(1, 15); set(2, 15); return true; })()`);
  await sleep(2500);
  const rows = (await api('GET', '/manage/courses/1/assignments/')).data;
  const created = rows.find(a => a.title === 'HTML Basics Mini Project');
  check('builder: new module-1 assignment created with its rubric', !!created && created.points === 50 && rows.length === 3, JSON.stringify(rows.map(r => r.title)));
  check('instructor: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ---------------- Other instructor ----------------
  await login(OTHER_INSTRUCTOR);
  check('other instructor: Amina\'s submission and file are not found (404)', (await api('GET', `/manage/submissions/${subId}/`)).status === 404
    && (await fetchStatus(dl)).startsWith('404'));
  await logout();

  // ---------------- Student: resubmission + graded late work ----------------
  await login(STUDENT);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/assignments.html?id=1`, { settle: 1500 });
  await page.waitFor(`!!document.getElementById('subComment')`, 8000);
  const resub = await text('#assignDetail');
  check('resubmission: note shown and a new attempt is open', resub.includes('revise and resubmit') && resub.includes('Please add a README file.') && resub.includes('Previous attempts'), resub.slice(0, 200));
  await page.goto(`${base}/student/assignments.html?id=5`, { settle: 1500 });
  await page.waitFor(`!!document.querySelector('#assignDetail .grade-circle')`, 8000);
  const late = await text('#assignDetail');
  check('late grade: 45.9 / 60 with the penalty explained', late.includes('45.9') && late.includes('/ 60') && late.includes('85% − 10% late penalty (applied once) = 76.5%'), late.slice(0, 300));
  check('student: no unexpected console errors (2)', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();
  check('logout: assignment API answers 401', (await api('GET', '/learn/assignments/')).status === 401);
  await page.goto(`${base}/student/assignments.html`, { settle: 1200 });
  await page.waitFor(`location.pathname === '/login.html'`, 6000).catch(() => {});
  check('logout: the assignments page redirects to login', (await ev('location.pathname')) === '/login.html');
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
