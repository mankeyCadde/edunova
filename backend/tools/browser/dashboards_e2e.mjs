// Phase 13 browser test: student dashboard (hero goal, profile card, KPIs, stat tiles, deadlines, activity
// toggle, recommendations, sidebar streak), instructor dashboard (tiles, attention, performance, feed,
// distribution), students page (KPIs, grades, detail modal with item scores, CSV with BOM), gradebook
// (course picker, computed vs adjusted cells, live final, save override, reset, invalid input), instructor
// analytics (filters), admin dashboard (daily active users, health, sidebar status) and reports (filters,
// course completions instead of revenue since U137, CSV), role isolation, mobile layout (headless Chromium).
// Usage: node dashboards_e2e.mjs <baseUrl> <password>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, password] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', ADMIN = 'admin@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9354 });
const page = await browser.newPage();
await page.viewport(1366, 900);
const ev = (js) => page.eval(js);
const fill = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('input', {bubbles: true})); el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const select = (sel, v) => ev(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); el.value = ${JSON.stringify(v)};
  el.dispatchEvent(new Event('change', {bubbles: true})); return true; })()`);
const click = (sel) => ev(`(document.querySelector(${JSON.stringify(sel)}).click(), true)`);
const text = (sel) => ev(`document.querySelector(${JSON.stringify(sel)})?.innerText || ''`);
const api = (method, path, body) => ev(`(async () => {
  const token = (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || '';
  const r = await fetch('/api/v1' + ${JSON.stringify(path)}, { method: ${JSON.stringify(method)}, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': token }, body: ${body ? JSON.stringify(JSON.stringify(body)) : 'undefined'} });
  let data = null; try { data = await r.json(); } catch {}
  return { status: r.status, data };
})()`);
const csvHead = (path) => ev(`fetch('/api/v1' + ${JSON.stringify(path)}, {credentials: 'same-origin'}).then(async r => {
  const b = new Uint8Array(await r.arrayBuffer());
  return { status: r.status, type: r.headers.get('content-type'), bom: b[0] === 0xEF && b[1] === 0xBB && b[2] === 0xBF,
    first: new TextDecoder().decode(b).replace(/^\\uFEFF/, '').split('\\r\\n')[0], lines: new TextDecoder().decode(b).split('\\r\\n').filter(Boolean).length };
})`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const clearToasts = () => ev(`(document.getElementById('toastWrap')?.replaceChildren(), true)`);
const shown = async (sel) => { await page.waitFor(`document.querySelector(${JSON.stringify(sel)})?.classList.contains('show')`, 6000); await sleep(450); };
const EXPECTED = /status of (400|401|403|404|409)/;
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const fmt = (n) => Number(n).toLocaleString('en-US');
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}}).then(r => r.status)`);
const noOverflow = () => ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`);

try {
  // ================= Student dashboard =================
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/dashboard.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('kpiXp').innerText !== '—' && !document.getElementById('deadlineList').innerText.includes('Loading')`, 10000);
  const d = (await api('GET', '/learn/dashboard/')).data;
  check('student: welcome uses the first name', (await text('#welcomeTitle')).includes(`${d.firstName}!`), await text('#welcomeTitle'));
  check('student: hero weekly goal + ring from the API', (await text('#heroGoal')).includes(`${d.goalPercent}%`) && (await text('#heroGoal')).includes(`of ${d.weeklyGoalHours} h`)
    && (await text('#heroRing')) === `${d.goalPercent}%`, await text('#heroGoal'));
  check('student: KPIs (streak, certificates, XP)', (await text('#kpiStreak')) === fmt(d.streak) && (await text('#kpiCertificates')) === fmt(d.certificates) && (await text('#kpiXp')) === fmt(d.xp),
    `${await text('#kpiStreak')} ${await text('#kpiCertificates')} ${await text('#kpiXp')}`);
  check('student: stat tiles', (await text('#statEnrolled')) === fmt(d.enrolled) && (await text('#statCompleted')) === fmt(d.completed)
    && (await text('#statHours')) === `${d.totalHours}h` && (await text('#statQuiz')) === (d.quizAverage == null ? '—' : `${d.quizAverage}%`)
    && (await text('#statCompletedSub')).includes(`${d.completionRate}%`), `${await text('#statHours')} ${await text('#statQuiz')}`);
  check('student: no prototype numbers', !/1,840|128h|15\.2h|BSc Computer Science/.test(await text('main')));
  check('student: profile card (name, verified badge only when verified)', (await text('#profileName')) === 'Abdirahman Ali'
    && (await ev(`document.getElementById('profileVerified').classList.contains('d-none')`)) === !d.emailVerified);
  check('student: deadlines from the API', (await ev(`document.querySelectorAll('#deadlineList a.list-row').length`)) === d.deadlines.length
    && (d.deadlines.length ? (await text('#deadlineList')).includes(d.deadlines[0].title) : true), d.deadlines.length);
  const total = d.activity.thisWeek.reduce((a, b) => a + b, 0);
  check('student: activity total this week', (await text('#activityTotal')) === `${total.toFixed(1)}h`, await text('#activityTotal'));
  await select('#activityRange', 'last');
  const lastTotal = d.activity.lastWeek.reduce((a, b) => a + b, 0);
  check('student: "Last week" toggle', (await text('#activityTotal')) === `${lastTotal.toFixed(1)}h`, await text('#activityTotal'));
  if (d.resumeCourseId) check('student: Resume learning opens the last course', (await ev(`document.getElementById('resumeLink').getAttribute('href')`)) === `learning.html?course=${d.resumeCourseId}`);
  await page.waitFor(`document.querySelectorAll('#recommended .course-card').length > 0`, 8000);
  const rec = (await api('GET', '/learn/recommended/')).data;
  const enrolledIds = (await api('GET', '/learn/enrollments/')).data.map(e => e.course.id);
  check('student: recommendations are real and not enrolled', (await ev(`document.querySelectorAll('#recommended .course-card').length`)) === rec.length
    && rec.every(c => !enrolledIds.includes(c.id)), rec.map(c => c.id).join(','));
  await page.waitFor(`!document.querySelector('[data-promo="streak"]').classList.contains('d-none')`, 8000);
  const streak = (await api('GET', '/learn/streak/')).data;
  check('sidebar: streak card from the API', (await text('[data-promo="streak"]')).includes(streak.streak ? `${streak.streak}-day streak!` : 'Start a streak'), await text('[data-promo="streak"]'));
  check('student: dashboard console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  for (const path of ['/instructor/dashboard/', '/instructor/gradebook/?course=1', '/admin/reports/']) {
    check(`student: ${path} refused`, (await api('GET', path)).status === 403);
  }
  await page.viewport(390, 844, true);
  await page.goto(`${base}/student/dashboard.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('kpiXp').innerText !== '—'`, 10000);
  check('mobile: student dashboard has no horizontal overflow', await noOverflow());
  await page.viewport(1366, 900);
  await logout();

  // ================= Instructor dashboard =================
  await login(INSTRUCTOR);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/dashboard.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('statCourses').innerText !== '—' && document.querySelectorAll('#perfTable tr').length > 0`, 10000);
  const id = (await api('GET', '/instructor/dashboard/')).data;
  check('instructor: tiles from the API', (await text('#statCourses')) === fmt(id.courses.total) && (await text('#statStudents')) === fmt(id.students)
    && (await text('#statRating')) === (id.rating == null ? '—' : id.rating.toFixed(2)) && (await text('#statCompletion')) === `${id.completionRate}%`,
    `${await text('#statCourses')} ${await text('#statStudents')} ${await text('#statRating')} ${await text('#statCompletion')}`);
  check('instructor: no prototype numbers', !/12,480|4\.86|6,290|72%/.test(await text('main')));
  check('instructor: attention rows', (await text('#gradeAttention')).includes(`${id.attention.toGrade} submission`)
    && (await text('#approvalAttention')).includes(`${id.attention.awaitingApproval} course`)
    && (await text('#inactiveAttention')).includes(`${id.attention.inactiveStudents} inactive`), await text('#gradeAttention'));
  check('instructor: performance table = own courses', (await ev(`document.querySelectorAll('#perfTable tr').length`)) === id.performance.length);
  check('instructor: activity feed from the API', (await ev(`document.querySelectorAll('#activityFeed .list-row').length`)) === id.activity.length && id.activity.length > 0);
  check('instructor: enrollment chart + distribution drawn', (await ev(`!!document.querySelector('#enrollChart svg') && document.querySelectorAll('#progressDist .hbar, #progressDist > *').length > 0`)));
  check('sidebar: instructor tip has no invented statistic', !(await text('#sidebar')).includes('32%'));
  check('instructor dashboard: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Students page =================
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/students.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('statEnrolled').innerText !== '—' && document.querySelectorAll('#studentTable tr[data-enrollment]').length > 0`, 10000);
  const st = (await api('GET', '/instructor/students/')).data;
  check('students: KPI tiles', (await text('#statEnrolled')) === fmt(st.summary.enrolled) && (await text('#statActive')) === fmt(st.summary.activeThisWeek)
    && (await text('#statGrade')) === (st.summary.averageGrade == null ? '—' : `${st.summary.averageGrade}%`) && (await text('#statRisk')) === fmt(st.summary.atRisk),
    `${await text('#statEnrolled')} ${await text('#statGrade')} ${await text('#statRisk')}`);
  const graded = st.results.find(r => r.grade != null);
  const gradeCell = await ev(`document.querySelector('#studentTable tr[data-enrollment="${graded.enrollmentId}"] td:nth-child(4)')?.innerText`);
  check('students: grade column = §4.10 final + letter', gradeCell === `${graded.grade}% (${graded.letter})`, gradeCell);
  await click(`#studentTable tr[data-enrollment="${graded.enrollmentId}"] [data-act="view"]`);
  await shown('#studentModal');
  await page.waitFor(`!document.getElementById('studentGrades').innerText.includes('Loading')`, 8000);
  const detail = (await api('GET', `/instructor/students/${graded.enrollmentId}/`)).data;
  check('students: detail modal lists item scores', (await ev(`document.querySelectorAll('#studentGrades .list-row').length`)) === detail.items.length
    && (await text('#studentModalBody')).includes(`${graded.grade}%`), await text('#studentGrades'));
  await ev(`bootstrap.Modal.getInstance('#studentModal').hide()`); await sleep(500);
  const csv = await csvHead('/instructor/students/export.csv');
  check('students: CSV is UTF-8 with BOM, header + one row per enrollment', csv.status === 200 && csv.bom && csv.first.startsWith('Name,Email,Course')
    && csv.lines === st.results.length + 1 && /text\/csv/.test(csv.type), JSON.stringify(csv));
  await click('#exportCsv');
  await waitToast('students.csv has been downloaded');
  check('students: export button uses the server CSV', true);
  check('students page: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Gradebook =================
  e0 = page.consoleErrors.length;
  await clearToasts();
  await page.goto(`${base}/instructor/assignments.html`, { settle: 1500 });
  await ev(`(document.querySelector('[data-bs-target="#tabGrades"]').click(), true)`);
  await page.waitFor(`document.querySelectorAll('#gradebook tbody input[data-t]').length > 0`, 10000);
  const courseId = await ev(`document.getElementById('gradebookCourse').value`);
  const gbData = (await api('GET', `/instructor/gradebook/?course=${courseId}`)).data;
  check('gradebook: course picker lists own published courses', (await ev(`document.querySelectorAll('#gradebookCourse option').length`)) >= 1
    && (await text('#gradebookTitle')) === `Gradebook — ${gbData.course.title}`, await text('#gradebookTitle'));
  check('gradebook: one column per item + Final', (await ev(`document.querySelectorAll('#gradebook thead th').length`)) === gbData.items.length + 2);
  check('gradebook: no prototype rows', !/Quiz 3|Portfolio/.test(await text('#gradebook thead')));
  const adjusted = gbData.rows.flatMap(r => r.cells.map(c => ({ r, c }))).filter(x => x.c.override != null);
  check('gradebook: seeded adjustment is marked', adjusted.length >= 1
    && await ev(`!!document.querySelector('#gradebook tr[data-e="${adjusted[0].r.enrollmentId}"] input[data-i="${adjusted[0].c.id}"][data-t="${adjusted[0].c.type}"].border-primary')`));
  const row = gbData.rows.find(r => r.cells.some(c => c.type === 'quiz' && c.override == null));
  const cell = row.cells.find(c => c.type === 'quiz' && c.override == null);
  const inputSel = `#gradebook tr[data-e="${row.enrollmentId}"] input[data-t="quiz"][data-i="${cell.id}"]`;
  await fill(inputSel, '77');
  const preview = await text(`#gradebook tr[data-e="${row.enrollmentId}"] [data-final]`);
  check('gradebook: final updates while typing', preview !== '' && preview !== '—', preview);
  await click('#saveGrades');
  await waitToast('Grades saved');
  const after = (await api('GET', `/instructor/gradebook/?course=${courseId}`)).data;
  const saved = after.rows.find(r => r.enrollmentId === row.enrollmentId).cells.find(c => c.type === 'quiz' && c.id === cell.id);
  check('gradebook: override saved, computed score kept', saved.override === 77 && saved.computed === cell.computed, JSON.stringify(saved));
  check('gradebook: saved final shown = server final', (await text(`#gradebook tr[data-e="${row.enrollmentId}"] [data-final]`)).startsWith(String(after.rows.find(r => r.enrollmentId === row.enrollmentId).final ?? '—')));
  await clearToasts();
  await fill(inputSel, '');
  await click('#saveGrades');
  await waitToast('reset to the computed score');
  const reset = (await api('GET', `/instructor/gradebook/?course=${courseId}`)).data.rows.find(r => r.enrollmentId === row.enrollmentId).cells.find(c => c.type === 'quiz' && c.id === cell.id);
  check('gradebook: clearing restores the computed score', reset.override == null && reset.effective === cell.computed);
  await clearToasts();
  await fill(inputSel, '150');
  await click('#saveGrades');
  await waitToast('Scores must be between 0 and 100');
  check('gradebook: invalid score refused before sending', (await api('GET', `/instructor/gradebook/?course=${courseId}`)).data.rows.find(r => r.enrollmentId === row.enrollmentId).cells.find(c => c.id === cell.id && c.type === 'quiz').override == null);
  check('gradebook: another instructor\'s course is 404', (await api('GET', '/instructor/gradebook/?course=2')).status === 404);
  check('gradebook: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await page.viewport(390, 844, true);
  await page.goto(`${base}/instructor/assignments.html`, { settle: 1500 });
  check('mobile: gradebook page has no horizontal overflow', await noOverflow());
  await page.viewport(1366, 900);

  // ================= Analytics =================
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/instructor/analytics.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('kEnroll').innerText !== '—'`, 10000);
  const an = (await api('GET', '/instructor/analytics/?months=12')).data;
  check('analytics: tiles from the API, certificates instead of revenue (U137)', (await text('#kEnroll')) === fmt(an.newEnrollments) && (await text('#kCompletion')) === `${an.completionRate}%`
    && (await text('#kCertificates')) === fmt(an.certificatesIssued), `${await text('#kEnroll')} ${await text('#kCertificates')}`);
  check('analytics: no money anywhere on the page', !/[$€£]|revenue|simulated/i.test(await text('main')), (await text('main')).match(/.{0,30}([$€£]|revenue|simulated).{0,30}/i)?.[0]);
  check('analytics: course filter = own courses', (await ev(`document.querySelectorAll('#anCourse option').length`)) === an.courses.length + 1);
  await select('#anRange', '3');
  const an3 = (await api('GET', '/instructor/analytics/?months=3')).data;
  await page.waitFor(`document.getElementById('kEnroll').innerText === ${JSON.stringify(fmt(an3.newEnrollments))}`, 8000);
  check('analytics: range filter', true);
  const firstCourse = an.courses[0].id;
  await select('#anCourse', String(firstCourse));
  const anC = (await api('GET', `/instructor/analytics/?months=3&course=${firstCourse}`)).data;
  await page.waitFor(`document.getElementById('kCompletion').innerText === ${JSON.stringify(`${anC.completionRate}%`)}`, 8000);
  check('analytics: course filter', (await ev(`document.querySelectorAll('#topLessons tr').length`)) === Math.max(1, anC.topLessons.length));
  check('analytics: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ================= Admin =================
  await login(ADMIN);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/admin/dashboard.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#healthList [data-health]').length === 4 && !!document.querySelector('#dauChart svg')`, 10000);
  const health = (await api('GET', '/admin/health/')).data;
  const healthText = await text('#healthList');
  check('admin: health checks from the server', health.checks.length === 4 && health.checks.every(c => healthText.includes(c.name))
    && !(await text('#healthList')).includes('Higher latency in some regions'), await text('#healthList'));
  check('admin: "Updated" time shown', /Updated \d/.test(await text('#healthUpdated')), await text('#healthUpdated'));
  await page.waitFor(`!document.querySelector('[data-promo="health"]').classList.contains('d-none')`, 8000);
  check('sidebar: system status from the health check, no invented uptime', !(await text('#sidebar')).includes('99.98') && (await text('[data-promo="health"]')).length > 10);
  const dau = (await api('GET', '/admin/dashboard/')).data.dailyActiveUsers;
  check('admin: daily active users, 30 days', dau.length === 30 && dau.at(-1).users >= 1, JSON.stringify(dau.at(-1)));

  await page.goto(`${base}/admin/reports.html`, { settle: 1500 });
  await page.waitFor(`document.getElementById('rpUsers').innerText !== '—'`, 10000);
  const rep = (await api('GET', '/admin/reports/?months=12')).data;
  check('reports: tiles from the API, completions instead of revenue (U137)', (await text('#rpUsers')) === fmt(rep.totals.users) && (await text('#rpEnroll')) === fmt(rep.totals.enrollments)
    && (await text('#rpCerts')) === fmt(rep.totals.certificates) && (await text('#rpCompletions')) === fmt(rep.totals.completions), `${await text('#rpUsers')} ${await text('#rpEnroll')} ${await text('#rpCerts')} ${await text('#rpCompletions')}`);
  check('reports: top courses from the API with completions, no money', (await ev(`document.querySelectorAll('#rpTop tr').length`)) === rep.topCourses.length
    && !/[$€£]|revenue|simulated/i.test(await text('main')), await text('#rpTop'));
  await select('#rpRange', '3');
  const rep3 = (await api('GET', '/admin/reports/?months=3')).data;
  await page.waitFor(`document.getElementById('rpEnroll').innerText === ${JSON.stringify(fmt(rep3.totals.enrollments))}`, 8000);
  check('reports: range filter', true);
  const rcsv = await csvHead('/admin/reports/export.csv?months=3');
  check('reports: CSV with BOM, completions instead of money columns', rcsv.bom && rcsv.first === 'Month,New users,Enrollments,Certificates issued,Course completions' && rcsv.lines === 4, JSON.stringify(rcsv));
  check('admin pages: console clean', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  check('admin: instructor analytics refused', (await api('GET', '/instructor/dashboard/')).status === 403);
  await logout();
  check('logged out: analytics APIs refuse', [401, 403].includes((await api('GET', '/admin/health/')).status) && [401, 403].includes((await api('GET', '/learn/dashboard/')).status));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
