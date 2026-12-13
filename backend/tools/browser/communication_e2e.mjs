// Phase 10 browser test: the bell and dashboard notifications, the notifications page (announcement and
// conversation), mark read / all read, lesson Q&A (ask, like, reply, delete, XSS as text), instructor
// announcements (publish with email, schedule, delete, reads), the students page + message modal, the
// instructor Q&A page and dashboard count, privacy checks and logout (headless Chromium).
// Usage: node communication_e2e.mjs <baseUrl> <password>
// Run against a THROWAWAY copy of the demo database (fixtures in BACKEND_PROGRESS.md §13).
import { launch } from './cdp.mjs';

const [base, password] = process.argv.slice(2);
const STUDENT = 'student@edunova.so', INSTRUCTOR = 'amina.yusuf@edunova.so', OTHER_INSTRUCTOR = 'm.farah@edunova.so',
  ADMIN = 'admin@edunova.so';
const results = [];
const check = (name, ok, info = '') => results.push({ name, ok: !!ok, info: String(info).slice(0, 300) });
const sleep = (ms) => new Promise(r => setTimeout(r, ms));
const stamp = Date.now().toString(36);

const browser = await launch({ port: 9347 });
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
const waitToast = (needle, t = 8000) => page.waitFor(`(document.getElementById('toastWrap')?.innerText || '').includes(${JSON.stringify(needle)})`, t);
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
const dot = () => ev(`!!document.getElementById('notifDot')`);

try {
  // ================= Student: bell, dashboard widget, notifications page =================
  await login(STUDENT);
  let e0 = page.consoleErrors.length;
  await page.waitFor(`document.querySelectorAll('#notifMenuList .notif-item').length > 0`, 10000);
  const summary = (await api('GET', '/notifications/summary/')).data;
  const menu = await ev(`[...document.querySelectorAll('#notifMenuList .notif-item')].map(a => a.innerText).join(' | ')`);
  check('bell: real notifications (announcement, grade, message) and the unread dot',
    /posted a new announcement/.test(menu) && /was graded: 92\/100/.test(menu) && /sent you a message/.test(menu) && await dot() === (summary.unread > 0), menu);
  check('bell: links are pages of this area only', await ev(`[...document.querySelectorAll('#notifMenuList .notif-item')].every(a => /^[a-z0-9-]+\\.html(\\?[a-zA-Z]+=\\d+(&[a-zA-Z]+=\\d+)*)?(#[a-z0-9-]+)?$/.test(a.getAttribute('href')))`));
  await page.waitFor(`document.querySelectorAll('#notifList .list-row').length > 0`, 8000);
  const widget = await ev(`({ rows: document.querySelectorAll('#notifList .list-row').length, badge: document.getElementById('notifNew').innerText, hidden: document.getElementById('notifNew').classList.contains('d-none') })`);
  check('dashboard widget: latest 4 + real "N new" badge', widget.rows === 4 && widget.badge === `${summary.unread} new` && !widget.hidden, JSON.stringify(widget));

  await click('#notifMenuList ~ div a');  // "View all"
  await page.waitFor(`location.pathname.endsWith('/student/notifications.html') && document.querySelectorAll('#notifPageList [data-notif]').length > 0`, 10000);
  const all = (await api('GET', '/notifications/?pageSize=50')).data;
  check('notifications page: every notification, newest first, count shown', (await text('#tableInfo')).includes(`of ${all.count}`) && (await ev(`document.querySelectorAll('#notifPageList [data-notif]').length`)) === Math.min(15, all.count), await text('#tableInfo'));
  const ann = all.results.find(n => n.type === 'announcement' && !n.isRead && n.detail === 'Live Q&A session this Thursday');
  await click(`#notifPageList [data-notif="${ann.id}"]`);
  await page.waitFor(`document.querySelector('#detailModal.show') && document.getElementById('detailTitle').innerText === 'Live Q&A session this Thursday'`, 8000);
  const annBody = await text('#detailBody');
  check('announcement opens in the page: title, Important, author, course, text', annBody.includes('Important') && annBody.includes('Dr. Amina Yusuf') && annBody.includes('Bring your questions'), annBody);
  await sleep(500);
  check('opening it marks the notification read', (await api('GET', '/notifications/?pageSize=50')).data.results.find(n => n.id === ann.id).isRead);
  await click('#detailModal .btn-close'); await sleep(500);

  // conversation with the instructor
  await page.waitFor(`document.querySelectorAll('#conversationList [data-with]').length > 0`, 6000);
  check('messages card: conversation with the instructor, unread badge', (await text('#conversationList')).includes('Dr. Amina Yusuf') && (await text('#msgUnread')) === '1 new', await text('#conversationList'));
  await click('#conversationList [data-with]');
  await page.waitFor(`document.querySelector('#detailModal.show') && document.getElementById('detailBody').innerText.includes('README')`, 8000);
  const conv = await text('#detailBody');
  check('conversation: both messages, mine marked "You"', conv.includes('Your portfolio project') && conv.includes('You') && conv.includes('I will add the README'), conv);
  await fill('#replyBody', `Quick question about the README format ${stamp}`);
  await click('#replyForm [type=submit]');
  await waitToast('Your message has been sent.');
  await page.waitFor(`document.getElementById('detailBody').innerText.includes(${JSON.stringify(stamp)})`, 8000);
  const sent = (await api('GET', `/messages/`)).data[0];
  check('reply sent: "Re:" subject, conversation updated, unread cleared', sent.latest.subject === 'Re: Your portfolio project' && sent.latest.mine && sent.unread === 0, JSON.stringify(sent.latest));
  await click('#detailModal .btn-close'); await sleep(500);
  await click('#pageMarkAll');
  await waitToast('All notifications marked as read.');
  await sleep(600);
  check('mark all as read: server count 0, dot gone, no unread rows', (await api('GET', '/notifications/summary/')).data.unread === 0 && !(await dot()) && (await ev(`[...document.querySelectorAll('#notifPageList [data-read="0"]')].length`)) === 0);
  check('student pages: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // ================= Student: lesson Q&A =================
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/student/learning.html?course=1&lesson=9#qa`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#qaList [data-thread]').length === 3`, 10000);
  const qa = await text('#qaList');
  check('Q&A: the lesson\'s 3 questions, instructor answer badge, tab opened from #qa',
    (await text('#qaCount')) === '3' && qa.includes('align-items') && qa.includes('Instructor') && await ev(`document.getElementById('tabQa').classList.contains('active')`), qa.slice(0, 200));
  await fill('#qaText', `<img src=x onerror="window.__xss=1"> How do I center a div with Grid? ${stamp}`);
  await click('#qaForm [type=submit]');
  await waitToast('Your question was posted.');
  await page.waitFor(`document.getElementById('qaCount').innerText === '4'`, 6000);
  check('ask: new question on top, HTML shown as text (no script ran)', (await text('#qaList [data-thread]')).includes('<img src=x') && !(await ev('window.__xss')), await text('#qaList [data-thread]'));
  await fill('#qaText', `This one will be deleted ${stamp}`);
  await click('#qaForm [type=submit]');
  await page.waitFor(`document.getElementById('qaCount').innerText === '5'`, 6000);
  await click('#qaList [data-thread] [data-del-thread]');
  await confirmModal();
  await page.waitFor(`document.getElementById('qaCount').innerText === '4'`, 6000);
  check('delete own question', !(await text('#qaList')).includes('This one will be deleted'));
  const bashirThread = `[...document.querySelectorAll('#qaList [data-thread]')].find(t => t.innerText.includes('Flexbox or Grid'))`;
  const likesBefore = +(await ev(`${bashirThread}.querySelector('[data-like]').innerText`));
  await ev(`(${bashirThread}.querySelector('[data-like]').click(), true)`);
  await page.waitFor(`${bashirThread}.querySelector('[data-like]').getAttribute('aria-pressed') === 'true'`, 6000);
  check('like: count +1, shown as liked', +(await ev(`${bashirThread}.querySelector('[data-like]').innerText`)) === likesBefore + 1);
  await ev(`(${bashirThread}.querySelector('[data-reply-open]').click(), true)`);
  await ev(`(() => { const ta = ${bashirThread}.querySelector('[data-reply-form] textarea'); ta.value = 'Grid for the page, Flexbox inside components.'; return true; })()`);
  await ev(`(${bashirThread}.querySelector('[data-reply-form] [type=submit]').click(), true)`);
  await waitToast('Your reply was posted.');
  await page.waitFor(`${bashirThread}.innerText.includes('Grid for the page')`, 6000);
  check('reply under another student\'s question', (await ev(`${bashirThread}.innerText`)).includes('1 reply'));
  check('Q&A: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));

  // privacy as a student
  const mine = new Set(all.results.map(n => n.id));
  const foreign = Array.from({ length: 80 }, (_, i) => i + 1).find(id => !mine.has(id));
  check('privacy: another user\'s notification id is 404', (await api('POST', `/notifications/${foreign}/read/`)).status === 404);
  const classmates = await api('GET', '/messages/with/10/');  // Fartun, another student
  check('privacy: student-to-student conversation is 404', classmates.status === 404, classmates.raw);
  check('privacy: instructor-only endpoints are 403 for students', (await api('GET', '/qa/questions/')).status === 403 && (await api('GET', '/manage/announcements/')).status === 403);
  await logout();

  // ================= Instructor =================
  await login(INSTRUCTOR);
  e0 = page.consoleErrors.length;
  const unanswered = (await api('GET', '/qa/questions/summary/')).data.unanswered;
  await page.waitFor(`document.querySelector('#qaAttention .title').innerText.startsWith('${unanswered} unanswered')`, 8000).catch(() => {});
  check('dashboard: real unanswered-question count linking to the Q&A page', (await text('#qaAttention .title')).startsWith(`${unanswered} unanswered`) && (await ev(`document.getElementById('qaAttention').getAttribute('href')`)) === 'questions.html', `${unanswered} / ${await text('#qaAttention .title')}`);
  await page.waitFor(`document.querySelectorAll('#notifMenuList .notif-item').length > 0`, 8000);
  check('bell: the student\'s question and reply message arrived', /asked a question in/.test(await text('#notifMenuList')) && /sent you a message/.test(await text('#notifMenuList')), await text('#notifMenuList'));

  // Q&A page
  await page.goto(`${base}/instructor/questions.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#qaManageList [data-thread]').length > 0`, 10000);
  const xssThread = `[...document.querySelectorAll('#qaManageList [data-thread]')].find(t => t.innerText.includes(${JSON.stringify(stamp)}))`;
  check('Q&A page: unanswered questions with course and lesson', !!(await ev(`!!${xssThread}`)) && (await ev(`${xssThread}.innerText`)).includes('Flexbox Layouts in Practice') && (await ev(`${xssThread}.innerText`)).includes('Unanswered') && !(await ev('window.__xss')));
  await ev(`(${xssThread}.querySelector('[data-reply-open]').click(), true)`);
  await ev(`(() => { const ta = ${xssThread}.querySelector('[data-reply-form] textarea'); ta.value = 'Use display:grid and place-items:center on the parent.'; return true; })()`);
  await ev(`(${xssThread}.querySelector('[data-reply-form] [type=submit]').click(), true)`);
  await waitToast('Your reply was posted.');
  await page.waitFor(`${xssThread}.innerText.includes('Answered')`, 6000);
  check('instructor answer: marked Answered with the Instructor badge', (await ev(`${xssThread}.innerText`)).includes('Instructor'));
  check('unanswered count went down by one', (await api('GET', '/qa/questions/summary/')).data.unanswered === unanswered - 1);

  // Announcements
  await page.goto(`${base}/instructor/announcements.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#annList article').length >= 4 && document.querySelectorAll('#annCourse option').length > 2`, 10000);
  const annList = await text('#annList');
  check('announcements: real list with reads, scheduled one marked', annList.includes('Live Q&A session this Thursday') && /1 reads? of 5/.test(annList) && annList.includes('Scheduled') && annList.includes('Publishes'), annList.slice(0, 400));
  check('course list = my published courses + "All my courses"; schedule = concrete times', (await ev(`[...document.querySelectorAll('#annCourse option')].map(o => o.text).join('|')`)).includes('All my courses')
    && (await ev(`document.querySelectorAll('#annSchedule optgroup[label="Schedule for later"] option').length`)) === 4);
  await click('#annForm [type=submit]');
  await waitToast('Please fix the highlighted fields');
  check('empty form refused in the page', (await ev(`document.getElementById('annForm').classList.contains('was-validated')`)));
  await fill('#annCourse', '1');
  await fill('#annTitle', `Room change ${stamp}`);
  await fill('#annBody', 'This week the live session moves to room B12. Same time as usual, see you there.');
  await fill('#annPriority', 'Important');
  await click('#annForm [type=submit]');
  await waitToast('has been published to students');
  await page.waitFor(`document.getElementById('annList').innerText.includes(${JSON.stringify(`Room change ${stamp}`)})`, 6000);
  const fresh1 = await ev(`[...document.querySelectorAll('#annList article')].find(a => a.innerText.includes(${JSON.stringify(`Room change ${stamp}`)}))?.innerText || ''`);
  check('publish now: listed with Important, email and its 5 recipients', fresh1.includes('Important') && fresh1.includes('email') && fresh1.includes('of 5'), fresh1);
  await fill('#annCourse', 'all');
  await fill('#annTitle', `Scheduled note ${stamp}`);
  await fill('#annBody', 'A scheduled message that students must not see before its time.');
  await ev(`(document.getElementById('annSchedule').selectedIndex = 1, document.getElementById('annSchedule').dispatchEvent(new Event('change')), true)`);
  await click('#annForm [type=submit]');
  await waitToast('Your announcement will be published');
  const managed = (await api('GET', '/manage/announcements/')).data;
  const sched = managed.find(a => a.title === `Scheduled note ${stamp}`);
  check('schedule: stored as an exact future instant for all my courses', sched && sched.scheduled && sched.allCourses && new Date(sched.publishAt) > new Date(Date.now() + 3600e3), JSON.stringify(sched));

  // Students + message modal
  await page.goto(`${base}/instructor/students.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#studentTable tr[data-enrollment]').length > 0`, 10000);
  const roster = (await api('GET', '/messages/recipients/')).data;
  check('students: real enrolled students of my courses', (await text('#studentTable')).includes('Fartun Mohamud') && (await text('#tableInfo')).includes(`of ${roster.length}`) && roster.every(r => r.course.id !== 2), await text('#tableInfo'));
  await fill('#studentSearch', 'fartun');
  await sleep(300);
  await click('#studentTable tr[data-enrollment] [data-act=message]');
  await page.waitFor(`document.querySelector('#messageModal.show')`, 6000);
  check('message modal: recipient filled in', (await ev(`document.getElementById('msgTo').value`)).startsWith('Fartun Mohamud <fartun.m@mail.so>'));
  await fill('#msgSubject', `Portfolio feedback ${stamp}`);
  await fill('#msgBody', 'Your dark mode toggle is a nice touch. Please also test the mobile menu.');
  await click('#messageModal [type=submit]');
  await waitToast('Your message to Fartun Mohamud has been sent.');
  const fartunId = roster.find(r => r.student.email === 'fartun.m@mail.so').student.id;
  check('message stored in the conversation', (await api('GET', `/messages/with/${fartunId}/`)).data.messages.some(m => m.subject === `Portfolio feedback ${stamp}` && m.mine));

  // Instructor notifications page: reply to the student
  await page.goto(`${base}/instructor/notifications.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#conversationList [data-with]').length >= 2`, 10000);
  check('instructor notifications page: question + message notifications, conversations listed',
    /asked a question in/.test(await text('#notifPageList')) && (await text('#conversationList')).includes('Abdirahman Ali'), await text('#conversationList'));
  check('instructor pages: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  const scheduledId = sched.id;
  await logout();

  // ================= Another instructor =================
  await login(OTHER_INSTRUCTOR);
  check('other instructor: cannot delete Amina\'s announcement (404)', (await api('DELETE', `/manage/announcements/${scheduledId}/`)).status === 404);
  check('other instructor: does not see Amina\'s questions', !(await api('GET', '/qa/questions/')).raw.includes(stamp));
  check('other instructor: cannot open Amina\'s students\' conversations', (await api('GET', `/messages/with/${fartunId}/`)).status === 404);
  await logout();

  // ================= Student again: new announcement, scheduled one hidden =================
  await login(STUDENT);
  e0 = page.consoleErrors.length;
  await page.waitFor(`document.querySelectorAll('#notifMenuList .notif-item').length > 0`, 8000);
  const fresh = await ev(`[...document.querySelectorAll('#notifMenuList .notif-item.unread')].find(a => a.innerText.includes(${JSON.stringify(`Room change ${stamp}`)}))?.getAttribute('href') || ''`);
  check('new announcement reached the student (unread, dot on)', /^notifications\.html\?announcement=\d+$/.test(fresh) && await dot(), fresh);
  await page.goto(`${base}/student/${fresh}`, { settle: 1500 });
  await page.waitFor(`document.querySelector('#detailModal.show') && document.getElementById('detailTitle').innerText.includes(${JSON.stringify(stamp)})`, 8000);
  check('notification link opens the announcement directly', (await text('#detailBody')).includes('room B12'));
  const visible = (await api('GET', '/learn/announcements/')).raw;
  check('scheduled announcement not visible yet', !visible.includes(`Scheduled note ${stamp}`) && (await api('GET', `/learn/announcements/${scheduledId}/`)).status === 404);
  check('the student got no notification for the scheduled one', !(await api('GET', '/notifications/?pageSize=50')).raw.includes(`Scheduled note ${stamp}`));
  check('student (2): no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();

  // ================= Instructor deletes the scheduled announcement =================
  await login(INSTRUCTOR);
  await page.goto(`${base}/instructor/announcements.html`, { settle: 1500 });
  await page.waitFor(`!!document.querySelector('#annList [data-del="${scheduledId}"]')`, 8000);
  await click(`#annList [data-del="${scheduledId}"]`);
  await confirmModal();
  await waitToast('Announcement deleted.');
  check('delete announcement', !(await api('GET', '/manage/announcements/')).raw.includes(`Scheduled note ${stamp}`));
  await logout();

  // ================= Admin =================
  await login(ADMIN);
  e0 = page.consoleErrors.length;
  await page.goto(`${base}/admin/notifications.html`, { settle: 1500 });
  await page.waitFor(`document.querySelectorAll('#notifPageList [data-notif]').length > 0`, 8000);
  check('admin: courses waiting for review, no messages card', /submitted a course for review/.test(await text('#notifPageList')) && !(await ev(`!!document.getElementById('conversationList')`)));
  check('admin: no unexpected console errors', unexpected(e0).length === 0, unexpected(e0).join(' | '));
  await logout();
  check('logout: notifications API answers 401', (await api('GET', '/notifications/')).status === 401);
  await page.goto(`${base}/student/notifications.html`, { settle: 1200 });
  await page.waitFor(`location.pathname === '/login.html'`, 6000).catch(() => {});
  check('logout: the notifications page redirects to login', (await ev('location.pathname')) === '/login.html');
} catch (err) {
  check('scenario completed without exceptions', false, err.message);
} finally {
  page.close();
  browser.close();
}
const failed = results.filter(r => !r.ok);
console.log(JSON.stringify({ passed: results.length - failed.length, failed: failed.length, results }, null, 1));
process.exit(failed.length ? 1 : 0);
