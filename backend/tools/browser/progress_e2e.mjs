// Phase 12 browser test: progress page from real records (stats, weekly hours, achievements, course table,
// certificates with real codes, preview, verification link copied), public certificate verification page
// (valid, typed loosely, unknown, only the allowed fields), course-details reviews (summary, distribution,
// list with public names, own review edit/delete, review form for an enrolled student, HTML shown as text,
// rating required), anonymous visitors and instructors cannot review (headless Chromium).
// Usage: node progress_e2e.mjs <baseUrl> <password>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, password] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));

const browser = await launch({ port: 9352 });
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
  return { status: r.status, data };
})()`);
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
const clearToasts = () => ev(`(document.getElementById('toastWrap')?.replaceChildren(), true)`);
const shown = async (sel) => { await page.waitFor(`document.querySelector(${JSON.stringify(sel)})?.classList.contains('show')`, 6000); await sleep(450); };
const confirmModal = async () => {
  await page.waitFor(`document.querySelector('.modal.show [data-confirm]')`);
  await sleep(450);
  await click('.modal.show [data-confirm]');
};
const EXPECTED = /status of (400|401|403|404|409)/;
const unexpected = (from) => page.consoleErrors.slice(from).filter(e => !EXPECTED.test(e));
const login = async (email) => {
  await page.goto(`${base}/login.html`, { settle: 800 });
  await fill('#email', email); await fill('#password', password);
  await click('#loginForm [type=submit]');
  await page.waitFor(`location.pathname.endsWith('/dashboard.html')`, 15000);
};
const logout = () => ev(`fetch('/api/v1/auth/logout/', {method: 'POST', credentials: 'same-origin', headers: {'X-CSRFToken': (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || ''}}).then(r => r.status)`);
const openCourse = async (id) => {
  await page.goto(`${base}/course-details.html?id=${id}`, { settle: 1200 });
  await page.waitFor(`!!document.querySelector('#reviewList > *') && !!document.querySelector('#ratingBars > *')`, 10000);
};

let certCode = '';
try {
  // ================= Student: progress page =================
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  const p = (await api('GET', '/learn/progress/')).data;
  const certList = (await api('GET', '/learn/certificates/')).data;
  await page.goto(`${base}/student/progress.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#certGrid .certificate').length > 0 && !document.getElementById('progressTable').innerText.includes('Loading')`, 10000);
  check('stats: overall progress from the API', (await text('#statOverall')) === `${p.overallProgress}%` && (await text('#statOverallSub')).includes(`${p.coursesCount} course`), await text('#statOverall'));
  check('stats: lessons completed + this week', (await text('#statLessons')) === p.lessonsCompleted.toLocaleString('en-US') && (await text('#statLessonsSub')).includes(`${p.lessonsThisWeek} this week`), `${await text('#statLessons')} / ${p.lessonsCompleted}`);
  check('stats: quizzes passed / taken', (await text('#statQuizzes')) === `${p.quizzesPassed}/${p.quizzesTaken}`, await text('#statQuizzes'));
  check('stats: certificates + next one', (await text('#statCertificates')) === String(p.certificates)
    && (p.nextCertificate ? (await text('#statCertificatesSub')).includes(`${p.nextCertificate.progress}%`) : true), await text('#statCertificatesSub'));
  check('stats: no prototype numbers left', !/\b214\b|17\/19|87% average/.test(await text('main')));
  check('weekly chart: 12 real weeks drawn', (await ev(`document.querySelectorAll('#weeklyChart svg').length`)) > 0 && p.weeklyHours.length === 12);
  const achRows = await ev(`[...document.querySelectorAll('#achievementList [data-achievement]')].map(r => r.dataset.achievement + ':' + (r.querySelector('.text-muted.title') ? 'locked' : 'earned'))`);
  const earned = p.achievements.filter(a => a.earned).map(a => a.code);
  check('achievements: earned badges first, then locked to fill the card', achRows.length >= 4 && earned.every((c, i) => achRows[i] === `${c}:earned`), achRows.join(','));
  check('course table: one row per enrollment', (await ev(`document.querySelectorAll('#progressTable tr').length`)) === p.courses.length);
  const codes = p.courses.filter(c => c.certificateCode).map(c => c.certificateCode);
  check('course table: completed courses link their certificate', (await ev(`document.querySelectorAll('#progressTable [data-cert-code]').length`)) === codes.length && codes.length === p.certificates);
  const gridText = await text('#certGrid');
  check('certificates: real EDN codes, no placeholder', certList.length >= 1 && certList.every(c => gridText.includes(c.code)) && !/EN-2026-/.test(gridText), gridText.slice(0, 200));
  check('certificates: locked card for the next one', p.nextCertificate ? gridText.includes(p.nextCertificate.title) && gridText.includes('finish to unlock') : true);
  certCode = certList[0].code;

  await click(`#certGrid [data-cert="${certList[0].id}"]`);
  await shown('#certModal');
  check('preview: shows course, name, code', (await text('#certPreview')).includes(certList[0].courseTitle) && (await text('#certPreview')).includes(certCode) && (await text('#certPreview')).includes('Abdirahman Ali'));
  await ev(`(window.__copied = null, navigator.clipboard.writeText = (t) => { window.__copied = t; return Promise.resolve(); }, true)`);
  await click('#copyCertLink');
  await waitToast('Verification link copied');
  const copied = await ev('window.__copied');
  check('preview: verification link copied', copied === `${base}/verify-certificate.html?code=${certCode}`, copied);
  await ev(`bootstrap.Modal.getInstance('#certModal').hide()`); await sleep(500);
  await click(`#progressTable [data-cert-code="${codes[codes.length - 1]}"]`);
  await shown('#certModal');
  check('course table: "Certificate" opens that certificate', (await text('#certPreview')).includes(codes[codes.length - 1]));
  await ev(`bootstrap.Modal.getInstance('#certModal').hide()`); await sleep(500);
  check('progress page: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Course details: own review, edit =================
  e0 = page.consoleErrors.length;
  await openCourse(3);
  const r3 = (await api('GET', '/courses/3/reviews/')).data;
  check('reviews: summary from the API', (await text('#ratingBig')) === r3.average.toFixed(1), `${await text('#ratingBig')} vs ${r3.average}`);
  const bars = await ev(`[...document.querySelectorAll('#ratingBars .progress')].map(b => b.getAttribute('aria-valuenow'))`);
  check('reviews: distribution bars', bars.join(',') === r3.distribution.map(d => d.percent).join(','), bars.join(','));
  check('reviews: own review with edit/delete', !!(await ev(`document.getElementById('editReviewBtn')`)) && (await text('#reviewList')).includes('Abdirahman A.'));
  const listText = await text('#reviewList');
  check('reviews: public names only, no emails', listText.includes('Layla I.') && !/@/.test(listText) && !listText.includes('Ibrahim'), listText.slice(0, 200));
  await click('#editReviewBtn');
  await page.waitFor(`!!document.getElementById('reviewForm')`);
  check('edit: form prefilled with the comment', (await ev(`document.getElementById('reviewComment').value`)).length > 0);
  await click('#reviewStars [data-star="4"]');
  await click('#reviewSubmit');
  await waitToast('Your review is published');
  await page.waitFor(`!document.getElementById('reviewForm') && !!document.getElementById('editReviewBtn')`, 8000);
  const after = (await api('GET', '/courses/3/reviews/')).data;
  check('edit: rating saved and the cached average updated', after.mine.rating === 4 && (await text('#ratingBig')) === after.average.toFixed(1) && after.average < r3.average, `${after.average}`);
  check('edit: course API uses the same cache', (await api('GET', '/courses/3/')).data.rating === after.average);

  // ================= Course details: new review on an enrolled course =================
  await clearToasts();
  await openCourse(8);
  check('form: shown to an enrolled student without a review', !!(await ev(`document.getElementById('reviewForm')`)) && /Rate this course/.test(await text('#reviewForm')));
  await click('#reviewSubmit');
  await waitToast('Choose a rating');
  check('form: rating required', !(await api('GET', '/courses/8/reviews/')).data.mine);
  await click('#reviewStars [data-star="5"]');
  check('form: stars reflect the choice', (await ev(`document.querySelectorAll('#reviewStars .bi-star-fill').length`)) === 5);
  await fill('#reviewComment', '<img src=x onerror="window.__xss=1"> Loved the writing templates');
  await click('#reviewSubmit');
  await waitToast('Your review is published');
  await page.waitFor(`!!document.getElementById('editReviewBtn')`, 8000);
  check('form: review shown, HTML as text', (await text('#reviewList')).includes('<img src=x') && (await ev('window.__xss')) == null);
  const r8 = (await api('GET', '/courses/8/reviews/')).data;
  check('form: count and average updated', r8.count === 2 && (await text('#ratingBig')) === r8.average.toFixed(1), JSON.stringify([r8.count, r8.average]));
  check('form: a second review is refused (409)', (await api('POST', '/courses/8/reviews/', { rating: 3 })).status === 409);
  await clearToasts();
  await click('#deleteReviewBtn');
  await confirmModal();
  await waitToast('Your review was deleted');
  await page.waitFor(`!!document.getElementById('reviewForm')`, 8000);
  check('delete: form back, rating recomputed', (await api('GET', '/courses/8/reviews/')).data.count === 1);

  // ================= Not enrolled: no form =================
  await openCourse(6);
  check('not enrolled: no review form', !(await ev(`document.getElementById('reviewForm')`)));
  check('not enrolled: API refuses (409)', (await api('POST', '/courses/6/reviews/', { rating: 5 })).status === 409);
  check('course pages: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ================= Public verification page =================
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/verify-certificate.html?code=${certCode}`, { settle: 1200 });
  await page.waitFor(`!!document.querySelector('#verifyResult .certificate')`, 8000);
  const vText = await text('#verifyResult');
  check('verify: link from the certificate shows a valid certificate', vText.includes('Valid certificate') && vText.includes('Abdirahman Ali') && vText.includes(certCode), vText);
  check('verify: no email or ids on the page', !/@/.test(vText));
  const v = await api('GET', `/certificates/verify/${certCode}/`);
  check('verify API: only the allowed fields', Object.keys(v.data).sort().join(',') === 'code,courseTitle,hours,issuedAt,revoked,studentName,valid', Object.keys(v.data).join(','));
  await fill('#certCode', certCode.toLowerCase().replace(/-/g, ' '));
  await click('#verifyBtn');
  await page.waitFor(`document.getElementById('certCode').value === ${JSON.stringify(certCode)}`, 8000);
  check('verify: typed loosely (lowercase, spaces) still found', (await text('#verifyResult')).includes('Valid certificate'));
  await fill('#certCode', 'EDN-ZZZZ-ZZZZ');
  await click('#verifyBtn');
  await page.waitFor(`(document.getElementById('verifyResult').innerText || '').includes('No certificate found')`, 8000);
  check('verify: unknown code → not found', true);
  await fill('#certCode', '');
  await click('#verifyBtn');
  check('verify: empty input flagged', await ev(`document.getElementById('certCode').classList.contains('is-invalid')`));
  check('verify page: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Anonymous visitor on course details =================
  await openCourse(1);
  check('anonymous: reviews visible, no form', (await ev(`document.querySelectorAll('#reviewList [data-review]').length`)) > 0 && !(await ev(`document.getElementById('reviewForm')`)));
  check('anonymous: review API refuses', [401, 403].includes((await api('POST', '/courses/1/reviews/', { rating: 5 })).status));
  check('anonymous: progress API refuses', [401, 403].includes((await api('GET', '/learn/progress/')).status));

  // ================= Instructor =================
  await login(INSTRUCTOR);
  await openCourse(1);
  check('instructor: no review form on own course', !(await ev(`document.getElementById('reviewForm')`)));
  check('instructor: review API 403', (await api('POST', '/courses/1/reviews/', { rating: 5 })).status === 403);
  check('instructor: certificates API 403', (await api('GET', '/learn/certificates/')).status === 403);
  await logout();

  // ================= Mobile layout =================
  await login(STUDENT);
  await page.viewport(390, 844, true);
  await page.goto(`${base}/student/progress.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#certGrid .certificate').length > 0`, 10000);
  check('mobile: progress page has no horizontal overflow', await ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
  await logout();
  await page.goto(`${base}/verify-certificate.html?code=${certCode}`, { settle: 1200 });
  await page.waitFor(`!!document.querySelector('#verifyResult .certificate')`, 8000);
  check('mobile: verify page has no horizontal overflow', await ev(`document.documentElement.scrollWidth <= window.innerWidth + 1`));
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
