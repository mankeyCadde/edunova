// Phase 7 browser test: enrollment, learning page, progress, notes, bookmarks, materials and privacy (headless Chromium).
// Usage: node learning_e2e.mjs <baseUrl> <studentEmail> <password> <paidCourseId> <freeCourseId> <lockedCourseId> <foreignNoteId>
// Run against a THROWAWAY copy of the demo database (the fixtures are described in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, studentEmail, password, paidId, freeId, lockedId, foreignNoteId] = process.argv.slice(2);
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9341 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const api = (method, path, body) => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data, disposition: r.headers.get('Content-Disposition') };
})()`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);
  await click('.modal.show [data-confirm]');
};
// Console noise this test causes on purpose (403/404 API answers it provokes).
const EXPECTED = /status of (401|403|404|409)/;  // 409: the deliberate second enrollment
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const waitLesson = (title) => page.waitFor(`document.getElementById('lessonTitle').innerText === ${JSON.stringify(title)}`, 10000);

try {
  // ---------------- Visitors: previews only, enroll asks to log in ----------------
  await page.goto(`${base}/course-details.html?id=1`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#curriculum [data-preview]').length > 0`);
  const previewId = await ev(`document.querySelector('#curriculum [data-preview]').dataset.preview`);
  await click('#curriculum [data-preview]');
  await page.waitFor(`document.querySelector('.modal.show .modal-title')`, 8000);
  const preview = await api('GET', `/learn/lessons/${previewId}/`);
  check('visitor: free-preview lesson opens in a modal', (await text('.modal.show .modal-title')) === preview.data.title && preview.data.access === 'preview', await text('.modal.show .modal-title'));
  const frameSrc = await ev(`document.querySelector('.modal.show iframe')?.src || ''`);
  check('visitor: preview video is an approved embed (youtube-nocookie, sandboxed)', frameSrc.startsWith('https://www.youtube-nocookie.com/embed/')
    && (await ev(`document.querySelector('.modal.show iframe').getAttribute('sandbox')`)).includes('allow-scripts'), frameSrc);
  await ev(`bootstrap.Modal.getInstance(document.querySelector('.modal.show')).hide(), true`);
  await sleep(500);
  const locked = await api('GET', `/learn/lessons/${(await api('GET', '/courses/1/')).data.curriculum[1].lessons[0].id}/`);
  check('visitor: a locked lesson is refused (401) without content', locked.status === 401 && !JSON.stringify(locked.data).includes('body'), locked.status);
  await click('#enrollBtn');
  await page.waitFor(`location.pathname === '/login.html'`, 5000);
  check('visitor: "Enroll now" goes to login', true);

  // ---------------- Student: log in ----------------
  await fill('#email', studentEmail); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname === '/course-details.html'`, 15000);
  await page.waitFor(`document.getElementById('enrollBtn')?.innerText.includes('Continue learning')`, 8000).catch(() => {});
  check('student: enrolled course shows "Continue learning"', (await text('#enrollBtn')).includes('Continue learning'), await text('#enrollBtn'));

  // ---------------- Paid course: simulated purchase ----------------
  let e0 = page.consoleErrors.length;
  const paid = (await api('GET', `/courses/${paidId}/`)).data;
  await page.goto(`${base}/course-details.html?id=${paidId}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('enrollBtn')`);
  check('paid: shows "Enroll now" and the real price', (await text('#enrollBtn')).includes('Enroll now') && (await text('#enrollCard')).includes(`$${paid.price}`));
  await click('#enrollBtn');
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  const modalText = await text('.modal.show');
  check('paid: confirmation explains the simulated purchase (no payment)', modalText.includes('Simulated purchase') && modalText.includes('no money is charged') && modalText.includes(`$${paid.price}`), modalText.replace(/\s+/g, ' '));
  await confirmModal();
  await page.waitFor(`location.pathname === '/student/learning.html'`, 10000);
  const learnPaid = (await api('GET', `/learn/courses/${paidId}/`)).data;
  const firstPaid = learnPaid.curriculum[0].lessons[0];
  await waitLesson(firstPaid.title);
  check('paid: enrolled and taken to the first lesson', learnPaid.enrollment.accessType === 'simulated' && (await ev('location.search')).includes(`course=${paidId}`));
  check('paid: progress starts at 0%', (await text('#progressPct')) === '0%' && (await text('#progressText')).startsWith('0 of '), await text('#progressText'));
  const again = await api('POST', `/learn/courses/${paidId}/enroll/`, {});
  check('paid: a second enrollment is refused (409)', again.status === 409, again.status);
  check('paid: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ---------------- Free course: no confirmation ----------------
  await page.goto(`${base}/course-details.html?id=${freeId}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('enrollBtn')`);
  await click('#enrollBtn');
  await page.waitFor(`location.pathname === '/student/learning.html'`, 10000);
  check('free: enrolled without a purchase dialog', (await api('GET', `/learn/enrollments/?course=${freeId}`)).data[0]?.accessType === 'free');

  // ---------------- Learning page: progress, resume, navigation ----------------
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/learning.html?course=${paidId}`, { settle: 1500 });
  await waitLesson(firstPaid.title);
  const total = learnPaid.enrollment.totalLessons;
  await click('#markComplete');
  await waitToast('Lesson marked as complete');
  check('progress: mark complete updates the counter', (await text('#progressText')) === `1 of ${total} lessons` && (await text('#progressPct')) === `${Math.floor(100 / total)}%`, await text('#progressText'));
  check('progress: the lesson shows as done in the curriculum', await ev(`document.querySelector('.lesson-link.active').classList.contains('done')`));
  await click('#nextLesson');
  const second = learnPaid.curriculum[0].lessons[1];
  await waitLesson(second.title);
  check('navigation: next lesson + URL', (await ev('location.search')).includes(`lesson=${second.id}`));
  await page.goto(`${base}/student/learning.html?course=${paidId}`, { settle: 1500 });
  await waitLesson(second.title);
  check('resume: reopening the course continues at the last lesson (server-side)', (await text('#progressText')) === `1 of ${total} lessons`);
  await page.goto(`${base}/student/learning.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('lessonTitle').innerText !== 'Loading lesson…'`, 10000);
  check('resume: sidebar "Continue Learning" opens the most recent course', (await ev('location.search')).includes(`course=${freeId}`) || (await ev('location.search')).includes(`course=${paidId}`), await ev('location.search'));

  // ---------------- Notes, lesson bookmark, Q&A ----------------
  await page.goto(`${base}/student/learning.html?course=${paidId}&lesson=${second.id}`, { settle: 1500 });
  await waitLesson(second.title);
  await fill('#noteText', 'Browser test note <b>not bold</b>');
  await click('#noteForm [type=submit]');
  await waitToast('Note saved');
  check('notes: saved and shown (escaped)', (await text('#noteList')).includes('Browser test note <b>not bold</b>') && (await text('#noteCount')) === '1');
  await page.goto(`${base}/student/learning.html?course=${paidId}&lesson=${second.id}`, { settle: 1500 });
  await waitLesson(second.title);
  check('notes: persist after reload', (await text('#noteList')).includes('Browser test note'));
  await click('[data-del-note]');
  await confirmModal();
  await page.waitFor(`document.getElementById('noteCount').innerText === '0'`, 5000);
  check('notes: delete', true);
  await click('#lessonBookmark');
  await waitToast('Lesson bookmarked');
  check('qa: honest empty state (no sample people)', (await text('#qaList')).includes('No questions yet') && !(await text('#tabQa')).includes('Fartun'));
  check('learning: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ---------------- Materials and video (course 1, Flexbox lesson) ----------------
  const c1 = (await api('GET', '/learn/courses/1/')).data;
  const flex = c1.curriculum.flatMap(m => m.lessons).find(l => l.title === 'Flexbox Layouts in Practice');
  await page.goto(`${base}/student/learning.html?course=1&lesson=${flex.id}`, { settle: 1500 });
  await waitLesson('Flexbox Layouts in Practice');
  const items = await ev(`[...document.querySelectorAll('#tabMaterials .material-item')].map(e => e.innerText.replace(/\\s+/g, ' '))`);
  check('materials: the lesson\'s real materials are listed', items.length === 4 && items.some(t => t.includes('Flexbox Cheat Sheet.pdf')) && items.some(t => t.includes('External resource')), items.join(' / '));
  const href = await ev(`document.querySelector('#tabMaterials a[download]').getAttribute('href')`);
  const dl = await ev(`fetch(${JSON.stringify(href)}, {credentials: 'same-origin'}).then(r => ({s: r.status, d: r.headers.get('Content-Disposition'), t: r.headers.get('Content-Type')}))`);
  check('materials: download is a permission-checked attachment', /^\/api\/v1\/learn\/resources\/\d+\/download\/$/.test(href) && dl.s === 200 && dl.d.startsWith('attachment') && dl.t === 'application/octet-stream', JSON.stringify(dl));
  const frame = await ev(`document.querySelector('#player iframe')?.src || ''`);
  check('video: the lesson video is an approved YouTube embed in the existing player box', frame.startsWith('https://www.youtube-nocookie.com/embed/') && !(await ev(`document.getElementById('ctrlPlay').disabled`)), frame);
  check('overview: real body and key takeaways', (await text('#tabOverview')).includes('responsive navigation bar') && (await ev(`document.querySelectorAll('#tabOverview .check-list li').length`)) > 0);
  await click('#nextLesson');
  await page.waitFor(`document.getElementById('lessonTitle').innerText !== 'Flexbox Layouts in Practice'`);
  await sleep(600);
  check('video: a lesson without a video says so honestly (controls disabled)', (await text('#videoCaption')).length > 0 && (await ev(`document.getElementById('ctrlPlay').disabled`)), await text('#videoCaption'));

  // ---------------- My courses, dashboard, bookmarks ----------------
  const mine = (await api('GET', '/learn/enrollments/')).data;
  await page.goto(`${base}/student/my-courses.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#myCourseGrid .course-card').length > 0`);
  const cards = await ev(`document.querySelectorAll('#myCourseGrid .course-card').length`);
  check('my courses: one card per real enrollment', cards === mine.length && (await text('[data-count="all"]')) === String(mine.length), `${cards} vs ${mine.length}`);
  const firstCard = mine[0];
  check('my courses: real progress and lesson counts', (await text('#myCourseGrid')).includes(`${firstCard.completedLessons}/${firstCard.totalLessons} lessons`));
  check('my courses: Continue links open the learning page for that course',
    (await ev(`[...document.querySelectorAll('#myCourseGrid a[href^="learning.html?course="]')].length`)) > 0);
  await page.goto(`${base}/student/dashboard.html`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('continueList').innerText.includes('Loading')`, 8000);
  const inProgress = mine.filter(e => e.status === 'in-progress' && e.available);
  check('dashboard: "Continue learning" lists real in-progress courses', (await ev(`document.querySelectorAll('#continueList .list-row').length`)) === inProgress.length
    && (await text('#continueList')).includes(inProgress[0].course.title), inProgress.length);
  await page.goto(`${base}/student/bookmarks.html`, { settle: 1500 });
  await page.waitFor(`!document.getElementById('lessonBookmarks').innerText.includes('Loading')`);
  await sleep(500);
  check('bookmarks: the lesson bookmarked in the player is listed', (await text('#lessonBookmarks')).includes(second.title));
  const savedBefore = (await api('GET', '/learn/bookmarks/courses/')).data.map(c => c.id);
  check('bookmarks: saved courses come from the server', (await ev(`document.querySelectorAll('#bookmarkGrid .course-card').length`)) === savedBefore.length, savedBefore.join(','));
  await page.goto(`${base}/courses.html`, { settle: 1800 });
  await page.waitFor(`document.querySelector('#courseGrid [data-bookmark]')`);
  const target = await ev(`[...document.querySelectorAll('#courseGrid [data-bookmark]')].map(b => +b.dataset.bookmark).find(id => !${JSON.stringify(savedBefore)}.includes(id))`);
  await click(`#courseGrid [data-bookmark="${target}"]`);
  await waitToast('Course saved to your bookmarks');
  check('bookmarks: saving from the catalog persists on the server', (await api('GET', '/learn/bookmarks/courses/')).data.some(c => c.id === target));

  // ---------------- Privacy and crafted requests ----------------
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/learning.html?course=${lockedId}`, { settle: 1500 });
  await page.waitFor(`document.querySelector('.learn-main').innerText.includes('not enrolled')`, 8000);
  check('privacy: a course the student is not enrolled in shows "not enrolled"', true);
  const lockedCourse = (await api('GET', `/courses/${lockedId}/`)).data;
  const lockedLesson = lockedCourse.curriculum.flatMap(m => m.lessons).find(l => !l.isPreview);
  check('privacy: crafted lesson request for a non-enrolled course -> 403', (await api('GET', `/learn/lessons/${lockedLesson.id}/`)).status === 403);
  check('privacy: crafted complete for a non-enrolled course -> 403', (await api('POST', `/learn/lessons/${lockedLesson.id}/complete/`)).status === 403);
  check('privacy: another student\'s note cannot be edited or deleted (404)', (await api('PATCH', `/learn/notes/${foreignNoteId}/`, { text: 'x' })).status === 404
    && (await api('DELETE', `/learn/notes/${foreignNoteId}/`)).status === 404);
  check('privacy: enrollments list only contains the student\'s own rows', (await api('GET', '/learn/enrollments/')).data.length === mine.length);
  check('privacy: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ---------------- Logged out: learning API is closed ----------------
  await ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}})`);
  check('logout: learning API answers 401', (await api('GET', `/learn/courses/${paidId}/`)).status === 401 && (await api('GET', '/learn/enrollments/')).status === 401);
  await page.goto(`${base}/student/learning.html?course=${paidId}`, { settle: 1200 });
  await page.waitFor(`location.pathname === '/login.html'`, 6000).catch(() => {});
  check('logout: the learning page redirects to login', (await ev('location.pathname')) === '/login.html', await ev('location.pathname'));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
