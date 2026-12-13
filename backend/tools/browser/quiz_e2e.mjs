// Phase 8 browser test: quiz list, learning-page link, taking a quiz (autosave, interruption + resume, flags,
// submit, review), lesson completion by passing, instructor quiz builder (edit + create), history of old
// attempts, XSS in question text, timer auto-submit, attempt limit and privacy (headless Chromium).
// Usage: node quiz_e2e.mjs <baseUrl> <password> <cssQuizId> <htmlQuizId> <myOldAttemptId> <foreignAttemptId>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, password, cssQuizId, htmlQuizId, myOldAttemptId, foreignAttemptId] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so';
const CSS_KEY = [1, 2, 1, 2, 1, 1, 1, 2];  // the prototype quiz's answer key (seeded unshuffled)
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9342 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const visible = (id) => ev(`!document.getElementById(${JSON.stringify(id)}).classList.contains('d-none')`);
const api = (method, path, body) => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data, raw: JSON.stringify(data) };
})()`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);
  await click('.modal.show [data-confirm]');
};
const EXPECTED = /status of (401|403|404|409)/;  // answers this test provokes on purpose
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}}).then(r => r.status)`);
const pick = async (n) => { await click(`#options [data-opt="${n}"]`); await sleep(120); };
const nextQ = async () => { await click('#nextQ'); await sleep(120); };

try {
  // ---------------- Student: quiz list and the learning page ----------------
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/quiz.html`, { settle: 1200 });
  await page.waitFor(`document.querySelectorAll('#quizIntro .list-row').length > 0`, 8000);
  const listText = await text('#quizIntro');
  check('list: my quizzes from enrolled courses, with status', (await ev(`document.querySelectorAll('#quizIntro .list-row').length`)) === 2
    && listText.includes('HTML Fundamentals Quiz') && listText.includes('Passed') && listText.includes('CSS Layouts Quiz') && listText.includes('Not started'), listText.replace(/\s+/g, ' '));
  check('list: the prototype intro card is replaced by the list', (await ev(`!document.getElementById('infoQuestions')`)) && (await text('#bcQuiz')) === 'Quizzes');

  const course = (await api('GET', '/learn/courses/1/')).data;
  const cssLesson = course.curriculum.flatMap(m => m.lessons).find(l => l.title === 'CSS Layouts Quiz');
  await page.goto(`${base}/student/learning.html?course=1&lesson=${cssLesson.id}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('lessonTitle').innerText === 'CSS Layouts Quiz'`, 10000);
  await page.waitFor(`!document.querySelector('#tabOverview a[href^="quiz.html"]').classList.contains('d-none')`, 8000);
  const link = await ev(`document.querySelector('#tabOverview a[href^="quiz.html"]').getAttribute('href')`);
  check('learning: "Take quiz" opens the lesson\'s quiz', link === `quiz.html?quiz=${cssQuizId}` && (await text('#tabOverview a[href^="quiz.html"]')).includes('Take quiz'), link);
  check('learning: a quiz lesson completes by passing (button disabled)', (await ev(`document.getElementById('markComplete').disabled`))
    && (await text('#markComplete')).includes('Pass the quiz'), await text('#markComplete'));
  check('learning: crafted "complete" on the quiz lesson is refused (409)', (await api('POST', `/learn/lessons/${cssLesson.id}/complete/`)).status === 409);

  // ---------------- Intro ----------------
  await click('#tabOverview a[href^="quiz.html"]');
  await page.waitFor(`location.pathname === '/student/quiz.html' && document.getElementById('quizTitle').innerText === 'CSS Layouts Quiz'`, 10000);
  // quizTitle and infoAttempts already hold these values in the prototype markup: wait for server-only data.
  await page.waitFor(`document.getElementById('infoAttempts').innerText === '3' && document.title.startsWith('Quiz: CSS Layouts Quiz')
    && (document.getElementById('bcCourse')?.innerText || '').startsWith('Complete Web Development')`, 8000);
  check('intro: real settings', (await text('#infoQuestions')) === '8' && (await text('#infoTime')) === '10 min' && (await text('#infoPass')) === '70%'
    && (await text('#infoAttempts')) === '3', [await text('#infoQuestions'), await text('#infoTime'), await text('#infoPass'), await text('#infoAttempts')].join('/'));
  check('intro: breadcrumb and subtitle from the course', (await text('#bcCourse')).startsWith('Complete Web Development') && (await text('#quizSubtitle')).startsWith('Module 3 ·')
    && (await ev(`document.getElementById('bcCourse').getAttribute('href')`)) === `learning.html?course=1&lesson=${cssLesson.id}`, await text('#quizSubtitle'));
  check('intro: page title', (await ev('document.title')).startsWith('Quiz: CSS Layouts Quiz'));

  // ---------------- Taking it: answers, flag, interruption, resume ----------------
  await click('#startQuiz');
  await page.waitFor(`!document.getElementById('quizRun').classList.contains('d-none')`, 8000);
  check('run: first question and four options from the server', (await text('#questionText')).includes('flex container')
    && (await ev(`document.querySelectorAll('#options .answer-option').length`)) === 4 && (await text('#qCounter')) === 'Question 1 of 8');
  check('run: server timer is running', /^(9|10):\d\d$/.test(await text('#timerText')), await text('#timerText'));
  const attemptId = await ev(`new URLSearchParams(location.search).get('attempt')`);
  const running = await api('GET', `/learn/attempts/${attemptId}/`);
  check('security: the running attempt carries no answer key or explanations', running.status === 200
    && !/correctIndex|isCorrect|explanation|"correct"/.test(running.raw), running.raw.slice(0, 120));
  await pick(CSS_KEY[0]); await nextQ(); await pick(CSS_KEY[1]); await nextQ(); await pick(CSS_KEY[2]);
  await click('#flagBtn');
  await sleep(1300);  // autosave (400 ms debounce)
  await page.goto(`${base}/student/quiz.html?quiz=${cssQuizId}`, { settle: 1200 });  // interrupted: the student comes back
  await page.waitFor(`document.getElementById('startQuiz').innerText.includes('Resume quiz')`, 8000);
  check('resume: intro offers "Resume quiz"', true);
  await click('#startQuiz');
  await page.waitFor(`!document.getElementById('quizRun').classList.contains('d-none')`, 8000);
  check('resume: same attempt, saved answers and flag restored', (await ev(`new URLSearchParams(location.search).get('attempt')`)) === attemptId
    && (await ev(`document.querySelectorAll('#qNav .answered').length`)) === 3 && (await ev(`document.querySelectorAll('#qNav .flagged').length`)) === 1
    && (await text('#qCounter')) === 'Question 4 of 8', await text('#qCounter'));
  for (let i = 3; i < 8; i++) { await pick(i === 7 ? 0 : CSS_KEY[i]); if (i < 7) await nextQ(); }  // last one wrong
  await click('#submitQuiz');
  await confirmModal();
  await page.waitFor(`!document.getElementById('quizResult').classList.contains('d-none')`, 10000);
  await sleep(600);
  check('result: passed with 7 of 8', (await text('#resultTitle')).includes('Congratulations') && (await text('#rCorrect')) === '7' && (await text('#rWrong')) === '1'
    && (await text('#resultText')).includes('87.5'), await text('#resultText'));
  check('result: review of all 8 questions with explanations', (await ev(`document.querySelectorAll('#reviewList .review-item').length`)) === 8
    && (await ev(`document.querySelectorAll('#reviewList .feedback-box').length`)) === 8
    && (await ev(`document.querySelectorAll('#reviewList .answer-option.wrong').length`)) === 1);
  check('result: `code` in question text renders as <code> (escaped text otherwise)', (await ev(`document.querySelectorAll('#reviewList code').length`)) > 0);
  check('result: retake available (2 attempts left)', !(await ev(`document.getElementById('retakeQuiz').disabled`)));
  const again = await api('POST', `/learn/attempts/${attemptId}/submit/`, { answers: [{ position: 7, selected: 2 }] });
  check('duplicate submit returns the stored result unchanged', again.status === 200 && again.data.result.scorePercent === 87.5 && again.data.result.correctCount === 7, again.raw.slice(0, 160));
  check('saving answers after submitting is refused (409)', (await api('PATCH', `/learn/attempts/${attemptId}/`, { answers: [{ position: 0, selected: 0 }] })).status === 409);

  await page.goto(`${base}/student/learning.html?course=1&lesson=${cssLesson.id}`, { settle: 1500 });
  await page.waitFor(`document.getElementById('lessonTitle').innerText === 'CSS Layouts Quiz'`, 10000);
  await page.waitFor(`document.getElementById('markComplete').innerText.includes('Completed')`, 6000).catch(() => {});
  check('learning: passing completed the quiz lesson', (await text('#markComplete')).includes('Completed')
    && (await text('#tabOverview a[href^="quiz.html"]')).includes('Review quiz'), await text('#markComplete'));
  check('student: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  check('student: the instructor quiz API is closed to students (403)', (await api('GET', '/manage/courses/1/quizzes/')).status === 403);
  await logout();

  // ---------------- Instructor: quiz builder ----------------
  await login(INSTRUCTOR);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/create-course.html?edit=1`, { settle: 1500 });
  await page.waitFor(`document.getElementById('cTitle').value.length > 0`, 10000);
  await click('#stepper [data-step="3"]');
  await page.waitFor(`!document.querySelector('[data-pane="3"]').classList.contains('d-none')`, 15000);
  await page.waitFor(`document.getElementById('qzTitle').value === 'Module 1 Quiz'`, 8000);
  check('builder: module without a quiz shows an empty form', (await ev(`document.querySelectorAll('#questionList .question-builder').length`)) === 1);
  await ev(`(() => { const s = document.getElementById('qzModule'); s.value = '1'; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await page.waitFor(`document.getElementById('qzTitle').value === 'HTML Fundamentals Quiz'`, 8000);
  check('builder: "Attach to module" loads that module\'s saved quiz', (await ev(`document.querySelectorAll('#questionList .question-builder').length`)) === 10
    && (await ev(`document.querySelector('#questionList [name="correct-0"]:checked')?.dataset.correct`)) === '1');
  await fill('#qzTitle', 'HTML Fundamentals Quiz (updated)');
  await click('#addQuestion');
  await sleep(200);
  await ev(`(() => { const q = [...document.querySelectorAll('#questionList .question-builder')].pop();
    const set = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); };
    set(q.querySelector('[data-q-text]'), 'Which element holds JavaScript code?');
    ['<script>', '<js>', '<code>'].forEach((v, i) => set(q.querySelector('[data-opt="' + i + '"]'), v));
    const r = q.querySelector('[data-correct="0"]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await page.waitFor(`document.getElementById('autosave').innerText.includes('All changes saved')`, 10000).catch(() => {});
  await sleep(1500);
  const edited = await api('GET', `/manage/quizzes/${htmlQuizId}/`);
  check('builder: edits autosave (title, new question, version)', edited.data.title === 'HTML Fundamentals Quiz (updated)' && edited.data.questions.length === 11
    && edited.data.version >= 2 && edited.data.questions[10].choices[0].isCorrect && edited.data.lessonId, `${edited.data.title} ${edited.data.questions.length} v${edited.data.version}`);
  check('builder: explanations set outside the form are kept', edited.data.questions[0].explanation.startsWith('HTML is the HyperText'));

  await ev(`(() => { const s = document.getElementById('qzModule'); s.value = '0'; s.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await page.waitFor(`document.getElementById('qzTitle').value === 'Module 1 Quiz'`, 8000);
  await fill('#qzTitle', 'Speed check');
  await fill('#qzTime', '1');
  await fill('#qzPass', '50');
  await ev(`(() => { const q = document.querySelector('#questionList .question-builder');
    const set = (el, v) => { el.value = v; el.dispatchEvent(new Event('input', {bubbles: true})); };
    set(q.querySelector('[data-q-text]'), '<img src=x onerror="window.__xss=1"> Is this text?');
    set(q.querySelector('[data-opt="0"]'), 'Yes <b>bold</b>'); set(q.querySelector('[data-opt="1"]'), 'No');
    const r = q.querySelector('[data-correct="0"]'); r.checked = true; r.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
  await sleep(2500);
  const rows = (await api('GET', '/manage/courses/1/quizzes/')).data;
  const speed = rows.find(q => q.title === 'Speed check');
  check('builder: a new quiz is created for module 1', !!speed && speed.timeLimitMinutes === 1 && speed.passMark === 50 && speed.questionCount === 1 && rows.length === 3,
    JSON.stringify(rows.map(r => r.title)));
  check('instructor: attempt limit set through the API (no builder field, U61)', (await api('PATCH', `/manage/quizzes/${speed.id}/`, { maxAttempts: 1 })).status === 200);
  check('instructor: student quiz API is closed to instructors (403)', (await api('GET', `/learn/quizzes/${cssQuizId}/`)).status === 403);
  check('instructor: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ---------------- Student: history, XSS, timer, attempt limit, privacy ----------------
  await login(STUDENT);
  e0 = page.consoleErrors.length;
  const old = await api('GET', `/learn/attempts/${myOldAttemptId}/`);
  check('history: the earlier HTML attempt is unchanged after the quiz was edited', old.data.result.correctCount === 9 && old.data.totalQuestions === 10
    && old.data.review.length === 10 && old.data.result.scorePercent === 90, old.raw.slice(0, 160));
  await page.goto(`${base}/student/quiz.html?quiz=${speed.id}`, { settle: 1200 });
  await page.waitFor(`document.getElementById('quizTitle').innerText === 'Speed check'`, 8000);
  check('intro: 1 minute, 1 attempt', (await text('#infoTime')) === '1 min' && (await text('#infoAttempts')) === '1');
  await click('#startQuiz');
  await page.waitFor(`!document.getElementById('quizRun').classList.contains('d-none')`, 8000);
  const qText = await text('#questionText');
  check('XSS: question and choice markup shown as text, never executed', qText.includes('<img src=x') && (await ev(`document.querySelectorAll('#questionText img, #options b').length`)) === 0
    && (await ev('window.__xss')) === undefined && (await text('#options')).includes('Yes <b>bold</b>'), qText);
  await pick(0);
  await page.waitFor(`!document.getElementById('quizResult').classList.contains('d-none')`, 80000);
  await waitToast('Time is up', 3000).catch(() => {});
  const speedResult = await api('GET', `/learn/attempts/${await ev(`new URLSearchParams(location.search).get('attempt')`)}/`);
  check('timer: auto-submitted at zero with the saved answer', speedResult.data.status === 'submitted' && speedResult.data.result.scorePercent === 100
    && speedResult.data.result.timeTakenSeconds <= 61, speedResult.raw.slice(0, 200));
  check('limit: retake disabled after the only attempt', (await ev(`document.getElementById('retakeQuiz').disabled`)) && (await text('#retakeQuiz')).includes('No attempts left'));
  check('limit: crafted start is refused (409)', (await api('POST', `/learn/quizzes/${speed.id}/attempts/`)).status === 409);
  check('privacy: another student\'s attempt is not found (GET/PATCH/submit 404)', (await api('GET', `/learn/attempts/${foreignAttemptId}/`)).status === 404
    && (await api('PATCH', `/learn/attempts/${foreignAttemptId}/`, { answers: [] })).status === 404
    && (await api('POST', `/learn/attempts/${foreignAttemptId}/submit/`, { answers: [] })).status === 404);
  await page.goto(`${base}/student/quiz.html?quiz=${cssQuizId}&attempt=${attemptId}`, { settle: 1200 });
  await page.waitFor(`!document.getElementById('quizResult').classList.contains('d-none')`, 8000);
  check('result link: a finished attempt opens on its result', (await text('#rCorrect')) === '7');
  check('student: no unexpected console errors (2)', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  await logout();
  check('logout: quiz API answers 401', (await api('GET', '/learn/quizzes/')).status === 401);
  await page.goto(`${base}/student/quiz.html?quiz=${cssQuizId}`, { settle: 1200 });
  await page.waitFor(`location.pathname === '/login.html'`, 6000).catch(() => {});
  check('logout: the quiz page redirects to login', (await ev('location.pathname')) === '/login.html');
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
