// Phase 6 browser test: instructor course management through the real pages (headless Chromium).
// Usage: node instructor_e2e.mjs <baseUrl> <instructorEmail> <adminEmail> <password> <otherInstructorCourseId> <thumbnailJpgPath>
// Run against a THROWAWAY copy of the demo database.
import { launch } from './cdp.mjs';

const [base, instructorEmail, adminEmail, password, foreignCourseId, thumbPath] = process.argv.slice(2);
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9340 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const api = (method, path, body) => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data };
})()`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);  // wait for Bootstrap's fade-in (hide() is ignored while it is still showing)
  await click('.modal.show [data-confirm]');
};
async function login(email) {
  await page.goto(`${base}/login.html`, { settle: 600 });
  await ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}})`);
  await page.goto(`${base}/login.html`, { settle: 600 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
}
const tableTitles = () => ev(`[...document.querySelectorAll('#courseTable tr .fw-semibold')].map(e => e.innerText)`);
const e0 = () => page.consoleErrors.length;

try {
  // ---------------- My courses table ----------------
  await login(instructorEmail);
  const mine = (await api('GET', '/manage/courses/?pageSize=100')).data;
  await page.goto(`${base}/instructor/courses.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#courseTable tr[data-id]').length > 0`);
  const shown = await tableTitles();
  check('courses: the table lists the instructor\'s own courses', shown.length === Math.min(6, mine.count) && mine.results.every(c => c.instructorInfo.name === mine.results[0].instructorInfo.name), `${shown.length} rows`);
  check('courses: another instructor\'s courses are not listed', !shown.some(t => t.includes('Python for Data Analysis')));
  await fill('#statusFilter', 'In review');
  const pendingRows = await ev(`[...document.querySelectorAll('#courseTable tr[data-id]')].map(r => r.innerText)`);
  check('courses: status filter "In review"', pendingRows.length > 0 && pendingRows.every(t => t.includes('In review')), pendingRows.length);
  await fill('#statusFilter', '');

  // ---------------- Builder: create a course end to end ----------------
  let errorsAt = e0();
  await page.goto(`${base}/instructor/create-course.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#cCategory option').length > 1`);
  await fill('#cTitle', 'Browser-built Course on Testing');
  await fill('#cSubtitle', 'A course created end to end in a real browser to test the course builder.');
  check('builder: no price field (every course is free, U137)', !(await ev(`!!document.getElementById('cPrice')`)));
  await fill('#cCategory', 'web'); await fill('#cLevel', 'Beginner');
  await fill('[data-obj="0"]', 'Write reliable automated tests');
  await fill('#cReq', 'A laptop\nCuriosity');
  await page.setFiles('#thumbUpload', [thumbPath]);
  await waitToast('uploaded when the course draft is saved');
  await click('#nextStep');
  // Step 1 is done when step 2 is shown (the URL changes earlier, before the thumbnail upload finishes).
  await page.waitFor(`!document.querySelector('[data-pane="2"]').classList.contains('d-none')`, 15000);
  const courseId = +(await ev(`new URLSearchParams(location.search).get('edit')`));
  check('builder: leaving step 1 creates the draft (URL becomes ?edit=<id>)', courseId > 0, courseId);
  let detail = (await api('GET', `/manage/courses/${courseId}/`)).data;
  check('builder: basics saved (title, objectives, requirements, status draft; no price)', detail.title === 'Browser-built Course on Testing'
    && !('price' in detail) && detail.objectives[0] === 'Write reliable automated tests' && detail.requirements.length === 2 && detail.status === 'draft');
  check('builder: thumbnail uploaded, re-encoded and served from /media/', /^\/media\/course-thumbnails\/[0-9a-f]+\.jpg$/.test(detail.thumbnailUrl || '')
    && (await ev(`fetch(${JSON.stringify(detail.thumbnailUrl || '/x')}).then(r => r.status + ' ' + r.headers.get('content-type'))`)) === '200 image/jpeg', detail.thumbnailUrl);

  // step 2: add lessons to the default module, add a second module with a lesson
  const addLesson = async (moduleIndex, title, type, dur, video = '') => {
    await click(`[data-add-lesson="${moduleIndex}"]`);
    await page.waitFor(`document.querySelector('#lessonModal.show')`); await sleep(400);
    await fill('#lsTitle', title); await fill('#lsType', type); await fill('#lsDur', dur);
    if (video) await fill('#lsVideo', video);
    await ev(`document.getElementById('lessonForm').requestSubmit(), true`);
    await page.waitFor(`!document.querySelector('#lessonModal.show')`); await sleep(400);
  };
  // U33: only YouTube/Vimeo https links are accepted (the modal stays open with a clear message)
  await click('[data-add-lesson="0"]');
  await page.waitFor(`document.querySelector('#lessonModal.show')`); await sleep(400);
  await fill('#lsTitle', 'Rejected video'); await fill('#lsType', 'video'); await fill('#lsDur', '1:00');
  await fill('#lsVideo', 'https://videos.example/why.mp4');
  await ev(`document.getElementById('lessonForm').requestSubmit(), true`);
  await waitToast('YouTube or Vimeo');
  check('builder: a non-approved video link is refused in the lesson modal', await ev(`!!document.querySelector('#lessonModal.show')`));
  await ev(`bootstrap.Modal.getInstance(document.getElementById('lessonModal')).hide(), true`);
  await page.waitFor(`!document.querySelector('#lessonModal.show')`); await sleep(400);
  await addLesson(0, 'Why we test', 'video', '6:30', 'https://youtu.be/dQw4w9WgXcQ');
  await addLesson(0, 'Testing vocabulary', 'reading', '8 min');
  await click('#addModule');
  await fill('[data-module-title="1"]', 'Writing your first test');
  await addLesson(1, 'First test quiz', 'quiz', '5 Qs');
  await click('#nextStep');
  await page.waitFor(`!document.querySelector('[data-pane="3"]').classList.contains('d-none')`, 10000);
  detail = (await api('GET', `/manage/courses/${courseId}/`)).data;
  const outline = detail.curriculum.map(m => `${m.title}:${m.lessons.map(l => l.title).join('|')}`).join(' / ');
  check('builder: leaving step 2 saves the curriculum (modules, lessons, order, video link)',
    outline === 'Introduction:Why we test|Testing vocabulary / Writing your first test:First test quiz'
    && detail.curriculum[0].lessons[0].videoUrl === 'https://youtu.be/dQw4w9WgXcQ', outline);
  check('builder: counters from real lessons', detail.lessons === 3 && detail.hours === Math.round((390 + 480 + 300) / 360) / 10, `${detail.lessons} lessons, ${detail.hours}h`);

  // steps 3 and 4 are optional (an untouched quiz/assignment form is not saved); step 5 checklist + submit
  await click('#nextStep'); await page.waitFor(`!document.querySelector('[data-pane="4"]').classList.contains('d-none')`);
  await click('#nextStep'); await page.waitFor(`!document.querySelector('[data-pane="5"]').classList.contains('d-none')`);
  check('builder: review checklist lists quiz/assignment as optional and allows submitting',
    (await ev(`document.getElementById('checklist').innerText`)).includes('No quizzes yet (optional)')
    && (await ev(`document.getElementById('checklist').innerText`)).includes('No assignments yet (optional)') && !(await ev(`document.getElementById('publishBtn').disabled`)));
  await click('#publishBtn'); await confirmModal();
  await page.waitFor(`location.pathname === '/instructor/courses.html'`, 10000);
  await page.waitFor(`document.querySelectorAll('#courseTable tr[data-id]').length > 0`);
  check('builder: "Submit for approval" -> course is In review', (await api('GET', `/manage/courses/${courseId}/`)).data.status === 'pending');
  check('builder: the new course is NOT public while in review', (await ev(`fetch('/api/v1/courses/${courseId}/', {credentials: 'omit'}).then(r => r.status)`)) === 404);
  // The test's own "is it hidden from the public?" request returns 404 on purpose.
  const builderErrors = page.consoleErrors.slice(errorsAt).filter(e => !e.includes('favicon') && !e.includes(`/api/v1/courses/${courseId}/`));
  check('builder: no console errors', builderErrors.length === 0, builderErrors.join(' | '));

  // editing a course that is in review is blocked (withdraw first)
  await page.goto(`${base}/instructor/create-course.html?edit=${courseId}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('cTitle').value === 'Browser-built Course on Testing'`);
  await waitToast('waiting for review');
  check('builder: ?edit=<id> loads the real course and warns that it is in review', true);

  // ---------------- Table actions ----------------
  await page.goto(`${base}/instructor/courses.html`, { settle: 1200 });
  await page.waitFor(`document.querySelectorAll('#courseTable tr[data-id]').length > 0`);
  const draft = mine.results.find(c => c.status === 'draft');
  await fill('#courseSearch', draft.title.slice(0, 12));
  await page.waitFor(`document.querySelector('#courseTable tr[data-id="${draft.id}"]')`);
  await click(`#courseTable tr[data-id="${draft.id}"] [data-act="edit"]`);
  await page.waitFor(`document.querySelector('#editModal.show') && document.getElementById('edTitle').value.length > 0`); await sleep(400);
  await fill('#edTitle', 'Node.js and Express: Build Secure REST APIs');
  await ev(`document.getElementById('editForm').requestSubmit(), true`);
  await waitToast('Course details updated');
  check('courses: edit modal saves through the API', (await api('GET', `/manage/courses/${draft.id}/`)).data.title === 'Node.js and Express: Build Secure REST APIs');

  await fill('#courseSearch', 'Node.js and Express');  // the course was just renamed
  await page.waitFor(`document.querySelector('#courseTable tr[data-id="${draft.id}"]')`);
  await click(`#courseTable tr[data-id="${draft.id}"] [data-act="duplicate"]`);
  await waitToast('duplicated');
  const copies = (await api('GET', '/manage/courses/?search=(Copy)')).data.results;
  check('courses: duplicate creates a draft copy', copies.length === 1 && copies[0].status === 'draft', copies.map(c => c.title));
  await fill('#courseSearch', '(Copy)');
  await page.waitFor(`document.querySelector('#courseTable tr[data-id="${copies[0].id}"]')`);
  await click(`#courseTable tr[data-id="${copies[0].id}"] [data-act="delete"]`); await confirmModal();
  await waitToast('Course deleted');
  check('courses: delete removes a draft', (await api('GET', `/manage/courses/${copies[0].id}/`)).status === 404);

  const published = mine.results.find(c => c.status === 'published');
  await fill('#courseSearch', published.title.slice(0, 15));
  await page.waitFor(`document.querySelector('#courseTable tr[data-id="${published.id}"]')`);
  await click(`#courseTable tr[data-id="${published.id}"] [data-act="delete"]`); await confirmModal();
  await waitToast('cannot be deleted');
  check('courses: deleting a published course is refused with an explanation', (await api('GET', `/manage/courses/${published.id}/`)).status === 200);
  await click(`#courseTable tr[data-id="${published.id}"] [data-act="unpublish"]`); await confirmModal();
  await waitToast('unpublished');
  check('courses: unpublish hides the course from the public', (await ev(`fetch('/api/v1/courses/${published.id}/', {credentials: 'omit'}).then(r => r.status)`)) === 404);

  // ---------------- Crafted requests against another instructor's course ----------------
  const crafted = await Promise.all([
    api('GET', `/manage/courses/${foreignCourseId}/`), api('PATCH', `/manage/courses/${foreignCourseId}/`, { title: 'Hijacked by another instructor' }),
    api('POST', `/manage/courses/${foreignCourseId}/unpublish/`), api('DELETE', `/manage/courses/${foreignCourseId}/`),
    // a DRAFT of mine (a course in review is refused with 409 before ids are even looked at); module 1 belongs to a different course
    api('PUT', `/manage/courses/${draft.id}/curriculum/`, { modules: [{ id: 1, title: 'x', lessons: [] }] }),
  ]);
  check('crafted: another instructor\'s course is 404 for read/edit/action/delete; foreign ids in a body are 404',
    crafted.every(r => r.status === 404), crafted.map(r => r.status).join(','));
  await page.goto(`${base}/instructor/create-course.html?edit=${foreignCourseId}`, { settle: 1200 });
  await waitToast('belongs to another instructor');
  await page.waitFor(`location.pathname === '/instructor/courses.html'`, 6000);
  check('crafted: opening another instructor\'s course in the builder is refused', true);

  // ---------------- Admin approves -> public ----------------
  await login(adminEmail);
  const approved = await api('POST', `/manage/courses/${courseId}/approve/`);
  check('admin: approve publishes the course', approved.status === 200 && approved.data.status === 'published', approved.status);
  check('admin: the approved course is public', (await ev(`fetch('/api/v1/courses/${courseId}/', {credentials: 'omit'}).then(r => r.status)`)) === 200);
  await page.goto(`${base}/courses.html`, { settle: 1200 });
  await fill('#searchInput', 'Browser-built');
  await page.waitFor(`document.getElementById('resultCount').innerText.includes('1 course')`, 6000);
  check('catalog: the approved course appears with its uploaded thumbnail',
    (await ev(`(document.querySelector('#courseGrid .thumb')?.getAttribute('style') || '').includes('/media/course-thumbnails/')`)));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
