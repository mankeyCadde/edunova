/* ==========================================================================
   Student pages — each page is selected by <body data-page="...">
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
  const pages = {
    'dashboard': dashboardPage,
    'my-courses': myCoursesPage,
    'assignments': assignmentsPage,
    'progress': progressPage,
    'bookmarks': bookmarksPage,
    'profile': profilePage
  };
  pages[document.body.dataset.page]?.();
  LMS.lang.apply();
});

/** A real enrollment row (Phase 7 API) -> the link that resumes it. */
const learnLink = (e) => `learning.html?course=${e.course.id}`;
const statusInfo = {
  'in-progress': ['In progress', 'primary'],
  'completed': ['Completed', 'success'],
  'not-started': ['Not started', 'muted']
};
const assignStatus = {
  pending: ['Pending', 'warning'],
  submitted: ['Submitted', 'primary'],
  graded: ['Graded', 'success'],
  late: ['Overdue', 'danger']
};

/* ---- Dashboard ---------------------------------------------------------- */
function dashboardPage() {
  document.getElementById('todayLabel').textContent = new Date().toLocaleDateString('en-US', { weekday: 'long', month: 'long', day: 'numeric' });

  // Continue learning + progress by course: the student's real enrollments (Phase 7)
  const continueList = document.getElementById('continueList');
  continueList.innerHTML = '<div class="p-3 text-muted small">Loading your courses…</div>';
  const loadEnrollments = () => LMS.api.getEnrollments().then(rows => {
    const active = rows.filter(e => e.status === 'in-progress' && e.available);
    continueList.innerHTML = active.length ? active.map(e => `
    <div class="list-row">
      <div class="thumb sm ${LMS.esc(e.course.color)}" style="width:96px${LMS.ui.thumbImage(e.course)}">${LMS.ui.thumbImage(e.course) ? '' : `<i class="bi ${LMS.esc(e.course.icon)}"></i>`}</div>
      <div class="flex-grow-1 min-w-0">
        <div class="title text-truncate">${LMS.esc(e.course.title)}</div>
        <div class="sub mb-2">Next: ${LMS.esc(e.lastLessonTitle || 'First lesson')} · ${LMS.timeAgo(e.lastAccessedAt)}</div>
        <div class="d-flex align-items-center gap-2"><div class="progress flex-grow-1" role="progressbar" aria-label="Progress" aria-valuenow="${e.progress}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar" style="width:${e.progress}%"></div></div><span class="small fw-semibold">${e.progress}%</span></div>
      </div>
      <a href="${learnLink(e)}" class="btn btn-primary btn-sm btn-icon" aria-label="Continue ${LMS.esc(e.course.title)}"><i class="bi bi-play-fill"></i></a>
    </div>`).join('') : LMS.ui.empty({ icon: 'bi-play-circle', title: 'Nothing in progress', text: 'Courses you have started appear here.', action: '<a href="my-courses.html" class="btn btn-primary btn-sm">My courses</a>' });
    LMS.charts.hbars(document.getElementById('progressBars'),
      rows.map(e => ({ label: e.course.title.split(/[:&]/)[0].trim(), value: e.progress })),
      { format: v => v + '%' });
  }).catch(() => { continueList.innerHTML = LMS.ui.error(loadEnrollments); });
  loadEnrollments();

  // Hero, profile card, KPIs, stat tiles, deadlines and activity (Phase 13: /learn/dashboard/)
  const $ = (id) => document.getElementById(id);
  ['kpiStreak', 'kpiCertificates', 'kpiXp', 'statEnrolled', 'statCompleted', 'statHours', 'statQuiz'].forEach(id => { $(id).textContent = '—'; });
  const setSub = (id, text, trend) => {  // keeps the existing trend markup: arrow icon + text
    const el = $(id);
    if (trend === undefined) { el.textContent = text; return; }
    el.className = `trend ${trend >= 0 ? 'up' : 'down'}`;
    el.innerHTML = `<i class="bi bi-arrow-${trend >= 0 ? 'up' : 'down'}-short"></i>${LMS.esc(text)}`;
  };
  const deadlineList = $('deadlineList');
  deadlineList.innerHTML = '<div class="p-3 text-muted small">Loading deadlines…</div>';
  let activity = { thisWeek: [], lastWeek: [] };
  const drawActivity = (key) => {
    const v = key === 'last' ? activity.lastWeek : activity.thisWeek, total = v.reduce((a, b) => a + b, 0);
    $('activityTotal').textContent = total.toFixed(1) + 'h';
    $('activityAvg').textContent = (total / 7).toFixed(1) + 'h';
    LMS.charts.bar($('activityChart'), { labels: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'], values: v, unit: ' h', format: x => x.toFixed(1) });
  };
  const renderDashboard = (d) => {
    const user = LMS.session.user;
    const h2 = $('welcomeTitle');
    h2.lastChild.textContent = `, ${d.firstName || (user?.name || '').split(' ')[0]}! 👋`;
    const streakText = d.studiedToday ? `You've studied today — your ${d.streak}-day streak is safe.`
      : d.streak ? `Study today to keep your ${d.streak}-day streak.` : 'Study today to start a new streak.';
    $('heroGoal').innerHTML = `You've completed <strong class="text-white">${d.goalPercent}%</strong> of your weekly goal (${LMS.esc(d.weekHours)} of ${LMS.esc(d.weeklyGoalHours)} h). ${LMS.esc(streakText)}`;
    $('heroRing').style.setProperty('--p', d.goalPercent);
    $('heroRing').querySelector('span').textContent = `${d.goalPercent}%`;
    if (d.resumeCourseId) $('resumeLink').href = `learning.html?course=${encodeURIComponent(d.resumeCourseId)}`;
    if (user) {
      $('profileName').textContent = user.name;
      $('profileAvatar').textContent = LMS.initials(user.name);
      $('profileAvatar').style.background = user.color || LMS.colorFor(user.name);
    }
    const program = [d.program, d.university].filter(Boolean).join(' · ');
    $('profileProgram').textContent = program;
    $('profileProgram').classList.toggle('d-none', !program);
    $('profileVerified').classList.toggle('d-none', !d.emailVerified);
    $('kpiStreak').textContent = LMS.fmt(d.streak);
    $('kpiCertificates').textContent = LMS.fmt(d.certificates);
    $('kpiXp').textContent = LMS.fmt(d.xp);
    $('statEnrolled').textContent = LMS.fmt(d.enrolled);
    setSub('statEnrolledSub', `${d.enrolledThisMonth} this month`, d.enrolledThisMonth > 0 ? 1 : 0);
    $('statCompleted').textContent = LMS.fmt(d.completed);
    setSub('statCompletedSub', `${d.completionRate}% completion rate`);
    $('statHours').textContent = `${d.totalHours}h`;
    setSub('statHoursSub', `${d.weekHours}h this week`, 1);
    $('statQuiz').textContent = d.quizAverage == null ? '—' : `${d.quizAverage}%`;
    if (d.quizAverage == null) { $('statQuizSub').className = 'small text-muted'; $('statQuizSub').textContent = 'No quizzes taken yet'; }
    else if (d.quizTrend == null) { $('statQuizSub').className = 'small text-muted'; $('statQuizSub').textContent = 'Best score per quiz'; }
    else setSub('statQuizSub', `${Math.abs(d.quizTrend)}% vs last month`, d.quizTrend);

    deadlineList.innerHTML = d.deadlines.length ? d.deadlines.map(x => {
      const due = new Date(x.dueAt), left = Math.ceil((due - Date.now()) / 86400000);
      const href = x.type === 'quiz' ? `learning.html?course=${encodeURIComponent(x.courseId)}` : `assignments.html?id=${encodeURIComponent(x.id)}`;
      const pill = x.status === 'quiz' ? LMS.ui.status('Quiz', 'muted')
        : x.status === 'submitted' ? LMS.ui.status('Submitted', 'primary')
          : left < 0 ? LMS.ui.status('Overdue', 'danger')
            : LMS.ui.status(left <= 3 ? `${left}d left` : `${left} days`, left <= 3 ? 'danger' : 'warning');
      return `<a href="${href}" class="list-row">
      <span class="date-chip"><span class="m">${due.toLocaleDateString('en-US', { month: 'short' })}</span><span class="d">${due.getDate()}</span></span>
      <div class="min-w-0 flex-grow-1"><div class="title text-truncate">${LMS.esc(x.title)}</div><div class="sub text-truncate">${LMS.esc(x.courseTitle)}</div></div>
      ${pill}</a>`;
    }).join('') : LMS.ui.empty({ icon: 'bi-calendar-check', title: 'No upcoming deadlines', text: 'Assignments and quizzes with a due date appear here.' });

    activity = d.activity;
    drawActivity($('activityRange').value);
  };
  const loadDashboard = () => LMS.api.getStudentDashboard().then(renderDashboard)
    .catch(() => { deadlineList.innerHTML = LMS.ui.error(loadDashboard); });
  Promise.resolve(LMS.ready).then(loadDashboard);
  $('activityRange').addEventListener('change', (e) => drawActivity(e.target.value));

  // Notifications (Phase 10: the latest four from the server; the badge counts the unread ones)
  const notifList = document.getElementById('notifList'), notifNew = document.getElementById('notifNew');
  const drawNotifications = async () => {
    try {
      const page = await LMS.api.getNotifications({ pageSize: 4 });
      notifNew.textContent = `${page.unread} new`;
      notifNew.classList.toggle('d-none', !page.unread);
      notifList.innerHTML = page.results.length ? page.results.map(n => `
        <a class="list-row text-reset" href="${LMS.notify.href(n)}"><span class="icon-box sm tone-${LMS.notify.tone(n)}"><i class="bi ${LMS.notify.icon(n)}"></i></span>
          <div class="flex-grow-1"><div class="small">${LMS.notify.text(n)}</div><div class="sub">${LMS.timeAgo(n.createdAt)}</div></div>
          ${n.isRead ? '' : '<span class="badge rounded-pill text-bg-primary" style="width:8px;height:8px;padding:0"><span class="visually-hidden">Unread</span></span>'}</a>`).join('')
        : LMS.ui.empty({ icon: 'bi-bell', title: 'No notifications yet', text: 'Grades, announcements and reminders will appear here.' });
    } catch { notifList.innerHTML = LMS.ui.error(drawNotifications); }
  };
  notifNew.classList.add('d-none');
  Promise.resolve(LMS.ready).then(drawNotifications);
  document.addEventListener('lms:notifications-read', drawNotifications);

  // Recommended (Phase 13): published courses the student is not enrolled in, related categories first
  const recommended = $('recommended');
  recommended.innerHTML = LMS.ui.skeletonCards(4, 'col-md-6 col-xl-3');
  LMS.api.getRecommended().then(list => {
    recommended.innerHTML = list.length ? list.map(c => `<div class="col-md-6 col-xl-3">${LMS.ui.courseCard(c)}</div>`).join('')
      : `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-compass', title: 'You are enrolled in every course', text: 'New courses will be recommended here.' })}</div></div>`;
  }).catch(() => { recommended.innerHTML = ''; });
}

/* ---- My courses (Phase 7: real enrollments) ------------------------------ */
function myCoursesPage() {
  const grid = document.getElementById('myCourseGrid');
  const search = document.getElementById('myCourseSearch');
  let status = 'all', data = [];
  const counts = (list) => {
    document.querySelector('[data-count="all"]').textContent = list.length;
    Object.keys(statusInfo).forEach(s => { document.querySelector(`[data-count="${s}"]`).textContent = list.filter(e => e.status === s).length; });
  };
  const render = () => {
    const q = search.value.trim().toLowerCase();
    const list = data.filter(e => (status === 'all' || e.status === status) && e.course.title.toLowerCase().includes(q));
    if (!list.length) {
      grid.innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-journal-x', title: 'No courses here', text: q ? 'No enrolled courses match your search.' : data.length ? 'You have no courses in this category yet.' : 'You are not enrolled in any course yet.', action: '<a href="../courses.html" class="btn btn-primary">Browse courses</a>' })}</div></div>`;
      return;
    }
    grid.innerHTML = list.map(e => {
      const c = e.course, [label, tone] = statusInfo[e.status];
      const action = !e.available ? '<button class="btn btn-light btn-sm flex-fill" disabled>Temporarily unavailable</button>'
        : e.status === 'completed' ? `<a href="progress.html" class="btn btn-light btn-sm flex-fill"><i class="bi bi-award me-1"></i>Certificate</a><a href="${learnLink(e)}" class="btn btn-light btn-sm btn-icon" aria-label="Review ${LMS.esc(c.title)}"><i class="bi bi-play-fill"></i></a>`
        : `<a href="${learnLink(e)}" class="btn btn-primary btn-sm flex-fill">${e.status === 'not-started' ? 'Start course' : 'Continue'}</a>`;
      return `<div class="col-md-6 col-xl-4"><article class="el-card hoverable course-card">
        ${LMS.ui.thumb(c, { bookmark: true })}
        <div class="course-body">
          <div class="d-flex justify-content-between align-items-center mb-2">${LMS.ui.status(label, tone)}<span class="small text-muted">${LMS.timeAgo(e.lastAccessedAt)}</span></div>
          <h3 class="course-title"><a href="../course-details.html?id=${c.id}">${LMS.esc(c.title)}</a></h3>
          <div class="small text-muted mb-3">${LMS.esc(c.instructorInfo.name)}</div>
          <div class="d-flex justify-content-between small mb-1"><span class="text-muted">${e.completedLessons}/${e.totalLessons} lessons</span><span class="fw-semibold">${e.progress}%</span></div>
          <div class="progress mb-3" role="progressbar" aria-label="Progress" aria-valuenow="${e.progress}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar ${e.progress === 100 ? 'bg-success' : ''}" style="width:${e.progress}%"></div></div>
          <div class="d-flex gap-2 mt-auto">${action}<a href="../course-details.html?id=${c.id}" class="btn btn-light btn-sm btn-icon" aria-label="Course info"><i class="bi bi-info-lg"></i></a></div>
        </div></article></div>`;
    }).join('');
  };
  document.getElementById('courseTabs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-status]'); if (!b) return;
    status = b.dataset.status;
    document.querySelectorAll('#courseTabs .nav-link').forEach(x => x.classList.toggle('active', x === b));
    render();
  });
  search.addEventListener('input', render);
  const load = () => {
    grid.innerHTML = LMS.ui.skeletonCards(3);
    LMS.api.getEnrollments().then(rows => { data = rows; counts(data); render(); })
      .catch(() => { grid.innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.error(load)}</div></div>`; });
  };
  load();
}

/* ---- Assignments (Phase 9: /api/v1/learn/assignments/) ---------------------------------------------------
   The student's own assignments: drafts are kept on the server (text + files), files are checked by the
   server (type, content, size) and stored privately; grades, feedback and the late penalty come from the
   server. Everything from the API is escaped. */
function assignmentsPage() {
  const listEl = document.getElementById('assignList');
  const detail = document.getElementById('assignDetail');
  const filter = document.getElementById('assignFilter');
  const sizeFmt = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
  const DOWNLOAD = /^\/api\/v1\/learn\/(submission-files|assignment-attachments)\/\d+\/download\/$/;
  const TYPE_LABEL = { zip: 'ZIP', pdf: 'PDF', code: 'code files', images: 'images', documents: 'Word documents' };
  let rows = [], selected = Number(LMS.qs('id')) || null, a = null, pending = [], composing = false;

  const dueText = (iso) => iso ? `Due ${LMS.fmtDate(iso, { month: 'short', day: 'numeric' })}` : 'No deadline';
  function timeLeft(iso) {
    if (!iso) return 'No deadline';
    const ms = new Date(iso) - new Date(), days = Math.floor(Math.abs(ms) / 86400000), hours = Math.floor(Math.abs(ms) / 3600000);
    const span = days >= 1 ? `${days} day${days === 1 ? '' : 's'}` : `${Math.max(1, hours)} hour${hours === 1 ? '' : 's'}`;
    return ms < 0 ? `Overdue by ${span}` : `${span} left`;
  }
  const fileRow = (f, removable, tone = 'primary', note = '') => `<div class="file-item"><span class="icon-box sm tone-${tone}"><i class="bi bi-file-earmark"></i></span>
      <div class="flex-grow-1 min-w-0"><div class="small fw-semibold text-truncate">${LMS.esc(f.name)}</div><div class="small-xs text-muted">${note}${sizeFmt(f.sizeBytes ?? f.size)}</div></div>
      ${removable}${f.downloadUrl && DOWNLOAD.test(f.downloadUrl) ? `<a class="btn btn-light btn-sm" href="${f.downloadUrl}" download="${LMS.esc(f.name)}" aria-label="Download ${LMS.esc(f.name)}"><i class="bi bi-download"></i></a>` : ''}</div>`;
  // Instructions: paragraphs, and "- " lines as a list (text only, escaped).
  const instructionsHtml = (text) => text.split(/\n\s*\n/).filter(p => p.trim()).map(block => {
    const lines = block.split('\n').filter(l => l.trim());
    return lines.every(l => /^\s*[-*•]\s+/.test(l))
      ? `<ul class="mb-2">${lines.map(l => `<li>${LMS.esc(l.replace(/^\s*[-*•]\s+/, ''))}</li>`).join('')}</ul>`
      : `<p class="mb-2">${lines.map(LMS.esc).join('<br>')}</p>`;
  }).join('');

  function renderList() {
    const items = rows.filter(r => filter.value === 'all' || r.status === filter.value);
    listEl.innerHTML = items.length ? items.map(r => {
      const [label, tone] = assignStatus[r.status];
      return `<button class="list-row w-100 text-start border-0 rounded-3 px-3 ${r.id === selected ? 'bg-soft' : 'bg-transparent'}" data-id="${r.id}" style="padding-top:.85rem;padding-bottom:.85rem">
        <span class="icon-box sm tone-${tone === 'muted' ? 'muted' : tone}"><i class="bi bi-file-earmark-text"></i></span>
        <span class="flex-grow-1 min-w-0"><span class="title d-block text-truncate">${LMS.esc(r.title)}</span><span class="sub">${dueText(r.deadlineAt)}</span></span>
        ${LMS.ui.status(label, tone)}</button>`;
    }).join('') : rows.length ? LMS.ui.empty({ icon: 'bi-clipboard-check', title: 'All clear!', text: 'No assignments with this status.' })
      : LMS.ui.empty({ icon: 'bi-clipboard-check', title: 'No assignments yet', text: 'Assignments from the courses you are enrolled in appear here.', action: '<a href="my-courses.html" class="btn btn-primary btn-sm">My courses</a>' });
  }

  function gradeHtml(sub) {
    const g = sub.grade, pts = (v) => Number.isInteger(v) ? v : Number(v).toFixed(1);
    const penalty = g.latePenaltyPercent ? `<div class="small text-muted">Score ${g.scorePercent}% − ${g.latePenaltyPercent}% late penalty (applied once) = ${g.finalPercent}%</div>` : '';
    return `<div class="d-flex flex-wrap align-items-center gap-4 mb-4">
        <div class="grade-circle">${pts(g.pointsAwarded)}<small>/ ${g.pointsPossible}</small></div>
        <div><div class="fw-bold fs-5">Grade: ${LMS.letterGrade(g.finalPercent)}</div><div class="small text-muted">Graded${g.gradedBy ? ` by ${LMS.esc(g.gradedBy)}` : ''} on ${LMS.fmtDate(g.gradedAt)} · attempt ${sub.attemptNumber}</div>${penalty}</div>
      </div>
      <h6 class="mb-2">Instructor feedback</h6>
      <div class="feedback-box mb-4">${g.feedback ? LMS.esc(g.feedback).replace(/\n/g, '<br>') : 'No written feedback.'}</div>
      ${g.rubric.length ? `<h6 class="mb-3">Rubric</h6>${g.rubric.map(r => `
        <div class="d-flex align-items-center gap-3 mb-2 small"><span style="width:180px">${LMS.esc(r.name)}</span><div class="progress flex-grow-1" role="progressbar" aria-label="${LMS.esc(r.name)}" aria-valuenow="${r.points}" aria-valuemin="0" aria-valuemax="${r.maxPoints}"><div class="progress-bar bg-success" style="width:${r.points / r.maxPoints * 100}%"></div></div><span class="fw-semibold" style="width:48px">${r.points}/${r.maxPoints}</span></div>`).join('')}` : ''}
      ${sub.files.map(f => fileRow(f, '', 'danger', 'Your submission · ')).join('')}
      ${sub.text ? `<div class="bg-soft rounded-3 p-3 mt-3 small"><strong>Your ${a.submissionType === 'file' ? 'comment' : 'answer'}:</strong> ${LMS.esc(sub.text).replace(/\n/g, '<br>')}</div>` : ''}`;
  }

  function formHtml() {
    const files = a.submissionType !== 'text';
    const label = a.submissionType === 'file' ? 'Comment for your instructor <span class="text-muted fw-normal">(optional)</span>'
      : a.submissionType === 'text' ? 'Your answer' : 'Your answer or comment <span class="text-muted fw-normal">(add text, files or both)</span>';
    const types = a.allowedFileTypes.map(t => TYPE_LABEL[t] || t).join(', ');
    const lateNote = a.willBeLate ? `<div class="alert alert-danger d-flex gap-2 small"><i class="bi bi-exclamation-triangle-fill"></i>This assignment is past its deadline. ${a.latePenaltyPercent ? `Late submissions receive a ${a.latePenaltyPercent}% penalty (applied once).` : 'Late submissions are accepted without a penalty.'}</div>` : '';
    const resub = a.statusNote ? `<div class="alert alert-warning d-flex gap-2 small"><i class="bi bi-arrow-repeat"></i><div>${LMS.esc(a.statusNote)}${a.submissions[0]?.resubmissionNote ? `<br><strong>Instructor note:</strong> ${LMS.esc(a.submissions[0].resubmissionNote)}` : ''}${a.deadlineAt ? `<br>Resubmit by ${LMS.fmtDate(a.deadlineAt)}.` : ''}</div></div>` : '';
    return `${resub}${lateNote}
        <h6 class="mb-3">Your submission</h6>
        ${files ? `<label class="dropzone d-block" id="dropzone" for="fileInput">
          <span class="icon-box tone-primary"><i class="bi bi-cloud-arrow-up"></i></span>
          <div class="fw-semibold">Drag &amp; drop files here, or <span class="text-primary">browse</span></div>
          <div class="small text-muted">${LMS.esc(types)} · max ${a.maxFileSizeMb} MB per file · up to ${a.maxFiles} files</div>
        </label>
        <input type="file" id="fileInput" class="d-none" multiple accept="${LMS.esc(a.allowedExtensions.join(','))}">
        <div id="fileList"></div>` : ''}
        <label for="subComment" class="form-label mt-4">${label}</label>
        <textarea class="form-control mb-4" id="subComment" rows="${a.submissionType === 'file' ? 3 : 8}" maxlength="20000" placeholder="${a.submissionType === 'file' ? 'Add any notes about your submission…' : 'Write your answer…'}">${LMS.esc(a.draft?.text || '')}</textarea>
        <div class="d-flex justify-content-end gap-2">${composing ? '<button class="btn btn-light" id="cancelCompose">Cancel</button>' : ''}<button class="btn btn-light" id="saveDraft">Save draft</button><button class="btn btn-primary" id="submitAssign"><i class="bi bi-send me-1"></i>Submit assignment</button></div>`;
  }

  function historyHtml(skipFirst) {
    const older = a.submissions.slice(skipFirst ? 1 : 0);
    if (!older.length) return '';
    const label = { submitted: 'Submitted', graded: 'Graded', resubmission_requested: 'Resubmission requested', withdrawn: 'Withdrawn' };
    return `<h6 class="mt-4 mb-2">Previous attempts</h6>${older.map(s => `<div class="file-item"><span class="icon-box sm tone-muted"><i class="bi bi-clock-history"></i></span>
      <div class="flex-grow-1 min-w-0"><div class="small fw-semibold">Attempt ${s.attemptNumber} · ${label[s.status] || s.status}${s.isLate ? ' · late' : ''}</div><div class="small-xs text-muted">${s.submittedAt ? `Submitted ${LMS.fmtDate(s.submittedAt)}` : ''}${s.grade ? ` · ${s.grade.finalPercent}%` : ''}</div></div></div>`).join('')}`;
  }

  function renderDetail() {
    if (!a) return;
    const [label, tone] = assignStatus[a.status];
    const latest = a.submissions.find(s => s.status !== 'withdrawn');
    const counting = a.submissions.find(s => s.grade && s.grade.gradedAt === a.grade?.gradedAt);
    let body = '', shownFirst = false;
    if (latest?.status === 'submitted' && !composing) {
      shownFirst = true;
      body = `
        <div class="alert alert-primary d-flex gap-2 small mb-4"><i class="bi bi-hourglass-split"></i>Submitted on ${LMS.fmtDate(latest.submittedAt, { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' })}${latest.isLate ? ' (late)' : ''} · Waiting for the instructor to grade your work.</div>
        ${latest.files.length ? `<h6 class="mb-2">Submitted files</h6>${latest.files.map(f => fileRow(f, '<i class="bi bi-check-circle-fill text-success"></i>')).join('')}` : ''}
        ${latest.text ? `<div class="bg-soft rounded-3 p-3 mt-3 small"><strong>Your ${a.submissionType === 'file' ? 'comment' : 'answer'}:</strong> ${LMS.esc(latest.text).replace(/\n/g, '<br>')}</div>` : ''}
        <div class="d-flex justify-content-end mt-4"><button class="btn btn-outline-danger" id="withdraw" data-sub="${latest.id}"><i class="bi bi-arrow-counterclockwise me-1"></i>Withdraw submission</button></div>`;
    } else if (a.status === 'graded' && counting && !composing) {
      shownFirst = counting === a.submissions[0];
      body = gradeHtml(counting) + (a.canSubmit ? `<div class="d-flex justify-content-end mt-4"><button class="btn btn-light" id="newAttempt"><i class="bi bi-arrow-repeat me-1"></i>Submit a new attempt (${a.attemptsLeft} left)</button></div>` : '');
    } else if (a.canSubmit) {
      body = formHtml();
    } else {
      body = `<div class="alert alert-danger d-flex gap-2 small"><i class="bi bi-lock-fill"></i>${LMS.esc(a.blockedReason)}</div>`;
    }
    const left = a.status === 'graded' || a.status === 'submitted' ? '—' : timeLeft(a.deadlineAt);
    detail.innerHTML = `
      <div class="el-card-header flex-wrap">
        <div class="min-w-0"><div class="small text-primary fw-semibold mb-1">${LMS.esc(a.course.title)}</div><h5>${LMS.esc(a.title)}</h5></div>
        ${LMS.ui.status(label, tone)}
      </div>
      <div class="el-card-body">
        <div class="row g-3 mb-4">
          <div class="col-6 col-md-3"><div class="kpi-mini"><div class="l">Deadline</div><div class="fw-bold small">${a.deadlineAt ? LMS.fmtDate(a.deadlineAt) : 'None'}</div></div></div>
          <div class="col-6 col-md-3"><div class="kpi-mini"><div class="l">Time left</div><div class="fw-bold small ${a.pastDue && a.status !== 'graded' && a.status !== 'submitted' ? 'text-danger' : ''}">${left}</div></div></div>
          <div class="col-6 col-md-3"><div class="kpi-mini"><div class="l">Points</div><div class="fw-bold small">${a.points}</div></div></div>
          <div class="col-6 col-md-3"><div class="kpi-mini"><div class="l">Attempts</div><div class="fw-bold small">${a.attemptsUsed} of ${a.maxAttempts}${a.attemptsUsed >= a.maxAttempts && a.attemptsLeft ? ' (+1)' : ''}</div></div></div>
        </div>
        <h6>Instructions</h6>
        <div class="text-muted mb-4" style="line-height:1.8">${instructionsHtml(a.instructions)}</div>
        ${a.attachments.length ? `<h6 class="mb-2">Attachments</h6><div class="mb-4">${a.attachments.map(f => fileRow(f, '', 'muted')).join('')}</div>` : ''}
        ${body}
        ${historyHtml(shownFirst)}
      </div>`;
    bindDetail();
  }

  function renderFiles() {
    const el = document.getElementById('fileList'); if (!el) return;
    const saved = (a.draft?.files || []).map(f => fileRow(f, `<button class="btn btn-link text-danger p-0" data-remove-saved="${f.id}" aria-label="Remove file"><i class="bi bi-x-circle"></i></button>`));
    const local = pending.map((f, i) => fileRow(f, `<button class="btn btn-link text-danger p-0" data-remove="${i}" aria-label="Remove file"><i class="bi bi-x-circle"></i></button>`));
    el.innerHTML = saved.concat(local).join('');
  }

  // Saves the text and uploads the files added since the last save. Returns false when something failed.
  async function saveDraft() {
    const text = document.getElementById('subComment')?.value;
    a = await LMS.api.saveAssignmentDraft(a.id, text);
    let ok = true;
    for (const f of pending.slice()) {
      try { await LMS.api.uploadSubmissionFile(a.draft.id, f); pending.splice(pending.indexOf(f), 1); }
      catch (err) { ok = false; pending.splice(pending.indexOf(f), 1); LMS.ui.toast(`“${LMS.esc(f.name)}”: ${LMS.esc(err.message)}`, 'error', 'File not accepted'); }
    }
    a = await LMS.api.getAssignment(a.id);
    return ok;
  }
  const showError = (err, title) => LMS.ui.toast(LMS.esc(err.message || 'Something went wrong.'), err.status === 409 ? 'warning' : 'error', title);
  async function refresh() {
    composing = false;
    rows = await LMS.api.getMyAssignments().catch(() => rows);
    renderList(); renderDetail();
  }

  function bindDetail() {
    const dz = document.getElementById('dropzone'), input = document.getElementById('fileInput');
    if (dz) {
      const add = (list) => {
        [...list].forEach(f => {
          const ext = (f.name.match(/\.[^.]+$/) || [''])[0].toLowerCase();
          if (!a.allowedExtensions.includes(ext)) LMS.ui.toast(`“${LMS.esc(f.name)}” is not an allowed file type.`, 'error', 'File type');
          else if (f.size > a.maxFileSizeMb * 1048576) LMS.ui.toast(`“${LMS.esc(f.name)}” is larger than ${a.maxFileSizeMb} MB.`, 'error', 'File too large');
          else if ((a.draft?.files.length || 0) + pending.length >= a.maxFiles) LMS.ui.toast(`You can attach at most ${a.maxFiles} files.`, 'error', 'Too many files');
          else pending.push(f);
        });
        renderFiles();
      };
      input.addEventListener('change', () => { add(input.files); input.value = ''; });
      ['dragenter', 'dragover'].forEach(ev => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add('dragover'); }));
      ['dragleave', 'drop'].forEach(ev => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove('dragover'); }));
      dz.addEventListener('drop', (e) => add(e.dataTransfer.files));
      document.getElementById('fileList').addEventListener('click', async (e) => {
        const local = e.target.closest('[data-remove]'), saved = e.target.closest('[data-remove-saved]');
        if (local) { pending.splice(+local.dataset.remove, 1); renderFiles(); }
        if (saved) {
          try { await LMS.api.removeSubmissionFile(saved.dataset.removeSaved); a.draft.files = a.draft.files.filter(f => String(f.id) !== saved.dataset.removeSaved); renderFiles(); }
          catch (err) { showError(err, 'File not removed'); }
        }
      });
      renderFiles();
    }
    document.getElementById('saveDraft')?.addEventListener('click', async (e) => {
      const btn = e.target.closest('button');
      LMS.ui.loading(btn, true, 'Saving...');
      try { if (await saveDraft()) LMS.ui.toast('Draft saved. You can come back and submit later.', 'info', 'Draft saved'); composing = true; renderDetail(); }
      catch (err) { LMS.ui.loading(btn, false); showError(err, 'Draft not saved'); }
    });
    document.getElementById('submitAssign')?.addEventListener('click', async (e) => {
      const text = document.getElementById('subComment').value.trim();
      const fileCount = (a.draft?.files.length || 0) + pending.length;
      if (a.submissionType === 'file' && !fileCount) { LMS.ui.toast('Please attach at least one file before submitting.', 'error', 'No files attached'); dz.classList.add('dragover'); setTimeout(() => dz.classList.remove('dragover'), 800); return; }
      if (a.submissionType === 'text' && !text) { LMS.ui.toast('Write your answer before submitting.', 'error', 'No answer'); return; }
      if (a.submissionType === 'text_and_file' && !text && !fileCount) { LMS.ui.toast('Write an answer or attach a file before submitting.', 'error', 'Nothing to submit'); return; }
      const what = fileCount ? `${fileCount} file${fileCount > 1 ? 's' : ''}` : 'your answer';
      const ok = await LMS.ui.confirm({ title: 'Submit assignment?', message: `You are submitting ${what} for “${LMS.esc(a.title)}”.${a.willBeLate && a.latePenaltyPercent ? ` It is late: a ${a.latePenaltyPercent}% penalty will be applied once.` : ''}`, confirmText: 'Submit', variant: 'primary', icon: 'bi-send' });
      if (!ok) return;
      const btn = e.target.closest('button');
      LMS.ui.loading(btn, true, 'Uploading...');
      try {
        if (!await saveDraft()) { composing = true; renderDetail(); return; }
        a = await LMS.api.submitAssignment(a.draft.id);
        LMS.ui.toast('Your assignment was submitted successfully.', 'success', 'Submitted');
        await refresh();
      } catch (err) { LMS.ui.loading(btn, false); showError(err, 'Not submitted'); }
    });
    document.getElementById('withdraw')?.addEventListener('click', async (e) => {
      const closed = a.pastDue && !a.acceptsLate;
      const ok = await LMS.ui.confirm({ title: 'Withdraw submission?', message: `Your files will be removed and the assignment will return to pending.${closed ? ' The deadline has passed and late work is not accepted, so you will not be able to submit again.' : ''}`, confirmText: 'Withdraw' });
      if (!ok) return;
      try { a = await LMS.api.withdrawSubmission(e.target.closest('button').dataset.sub); await refresh(); LMS.ui.toast('Submission withdrawn.', 'info'); }
      catch (err) { showError(err, 'Not withdrawn'); }
    });
    document.getElementById('newAttempt')?.addEventListener('click', () => { composing = true; renderDetail(); });
    document.getElementById('cancelCompose')?.addEventListener('click', () => { composing = false; pending = []; renderDetail(); });
  }

  async function open(id) {
    selected = id; pending = []; composing = false; renderList();
    detail.innerHTML = '<div class="el-card-body text-muted small">Loading assignment…</div>';
    try {
      a = await LMS.api.getAssignment(id);
      if (selected !== id) return;
      history.replaceState(null, '', `?id=${id}`);
      composing = !!a.draft && a.canSubmit && a.status !== 'pending' && a.status !== 'late';  // resume a draft for a new attempt
      renderDetail();
    } catch (err) {
      detail.innerHTML = err.status === 404 || err.status === 403
        ? LMS.ui.empty({ icon: 'bi-clipboard-x', title: 'Assignment not found', text: 'This assignment is not available to you.' })
        : LMS.ui.error(() => open(id));
    }
  }

  async function load() {
    listEl.innerHTML = '<div class="p-3 text-muted small">Loading assignments…</div>';
    try { rows = await LMS.api.getMyAssignments(); }
    catch { listEl.innerHTML = LMS.ui.error(load); detail.innerHTML = ''; return; }
    if (!rows.some(r => r.id === selected)) selected = rows[0]?.id || null;
    renderList();
    if (selected) open(selected);
    else detail.innerHTML = LMS.ui.empty({ icon: 'bi-clipboard-check', title: 'Nothing to show', text: 'Select an assignment to see its details.' });
  }

  listEl.addEventListener('click', (e) => { const b = e.target.closest('[data-id]'); if (b) open(+b.dataset.id); });
  filter.addEventListener('change', renderList);
  load();
}

/* ---- Progress & certificates (Phase 12: real records) ------------------- */
function progressPage() {
  const $ = (id) => document.getElementById(id);
  const esc = LMS.esc;
  const table = $('progressTable');
  const grid = $('certGrid');
  let certs = [];
  let current = null;  // certificate shown in the preview

  const setStat = (id, value, sub) => {
    $(id).textContent = value;
    const subEl = $(`${id}Sub`);
    const icon = subEl.querySelector('i');
    subEl.textContent = sub;
    if (icon) subEl.prepend(icon);
  };
  // A formal, landscape (A4 ratio) certificate. All sizes are in em on a font-size tied to the
  // certificate's own width, so the same markup scales from the grid thumbnail to the modal to a printed page.
  const qrSvg = (text) => {  // QR code of the verification link (qrcode-generator from the CDN; skipped if it failed to load)
    if (!window.qrcode || !text) return '';
    try {
      const qr = window.qrcode(0, 'M'); qr.addData(text); qr.make();
      const n = qr.getModuleCount(); let d = '';
      for (let r = 0; r < n; r++) for (let col = 0; col < n; col++) if (qr.isDark(r, col)) d += `M${col} ${r}h1v1h-1z`;
      return `<svg viewBox="-1 -1 ${n + 2} ${n + 2}" shape-rendering="crispEdges" aria-hidden="true"><rect x="-1" y="-1" width="${n + 2}" height="${n + 2}" fill="#fff"/><path d="${d}" fill="#12284a"/></svg>`;
    } catch { return ''; }
  };
  const sealSvg = (uid) => {
    const pts = [];
    for (let i = 0; i < 48; i++) { const a = (Math.PI * i) / 24, r = i % 2 ? 44 : 50; pts.push(`${(60 + r * Math.sin(a)).toFixed(2)},${(60 - r * Math.cos(a)).toFixed(2)}`); }
    return `<svg viewBox="0 0 120 150" aria-hidden="true">
      <defs>
        <linearGradient id="g${uid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#f7e08f"/><stop offset=".45" stop-color="#d4a73c"/><stop offset=".7" stop-color="#b07d1f"/><stop offset="1" stop-color="#f1d27a"/></linearGradient>
        <path id="p${uid}" d="M60,60 m-31,0 a31,31 0 1,1 62,0 a31,31 0 1,1 -62,0"/>
      </defs>
      <polygon points="38,92 26,146 41,136 52,149 60,100" fill="#12284a"/><polygon points="82,92 94,146 79,136 68,149 60,100" fill="#1d3d6b"/>
      <polygon points="${pts.join(' ')}" fill="url(#g${uid})" stroke="#9a6b14" stroke-width=".8"/>
      <circle cx="60" cy="60" r="38" fill="none" stroke="#fff6d5" stroke-width="1.2" opacity=".9"/>
      <circle cx="60" cy="60" r="24" fill="#12284a"/><circle cx="60" cy="60" r="21.5" fill="none" stroke="#d4a73c" stroke-width=".8"/>
      <text font-family="Cinzel, serif" font-size="7.4" font-weight="700" fill="#5c3d07" letter-spacing="1.6"><textPath href="#p${uid}" startOffset="0">★ CERTIFIED ★ ${esc(LMS.config.brand.toUpperCase())} ★ VERIFIED</textPath></text>
      <path d="M60 46l3.9 8 8.8 1.3-6.4 6.2 1.5 8.8L60 66.2l-7.8 4.1 1.5-8.8-6.4-6.2 8.8-1.3z" fill="#f1d27a"/>
    </svg>`;
  };
  const corner = '<svg viewBox="0 0 60 60" aria-hidden="true"><path d="M2 58V20Q2 2 20 2h38" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M9 58V24q0-15 15-15h34" fill="none" stroke="currentColor" stroke-width="1"/><path d="M16 30q0-14 14-14q-4 6-2 12q-6-2-12 2z" fill="currentColor"/><circle cx="9" cy="9" r="3.4" fill="currentColor"/></svg>';
  const certHtml = (c, big) => {
    const issued = LMS.fmtDate(c.issuedAt, { day: 'numeric', month: 'long', year: 'numeric' });
    const verify = c.verifyUrl || '';
    return `<div class="cert ${big ? 'cert-big' : ''} ${c.valid ? '' : 'cert-revoked'}" role="img" aria-label="Certificate of completion: ${esc(c.courseTitle)}, awarded to ${esc(c.studentName)}">
      <div class="cert-page"><div class="cert-frame">
        <span class="cert-corner tl">${corner}</span><span class="cert-corner tr">${corner}</span><span class="cert-corner bl">${corner}</span><span class="cert-corner br">${corner}</span>
        <i class="bi bi-mortarboard-fill cert-watermark" aria-hidden="true"></i>
        <div class="cert-body">
          <div class="cert-brand"><i class="bi bi-mortarboard-fill"></i>${esc(LMS.config.brand)}</div>
          <div class="cert-title">Certificate</div>
          <div class="cert-subtitle"><span></span>of Completion<span></span></div>
          <div class="cert-text">This is to certify that</div>
          <div class="cert-name">${esc(c.studentName)}</div>
          <div class="cert-text">has successfully completed all requirements of the course</div>
          <div class="cert-course">${esc(c.courseTitle)}</div>
          <div class="cert-text cert-small">comprising ${esc(c.hours)} hours of study, awarded on ${esc(issued)}</div>
          <div class="cert-footer">
            <div class="cert-sign"><div class="cert-script">${esc(c.instructorName || LMS.config.brand)}</div><div class="cert-line"></div><div class="cert-role">${esc(c.instructorName || '—')}<br>Course Instructor</div></div>
            <div class="cert-seal">${sealSvg(c.id)}</div>
            <div class="cert-sign"><div class="cert-date">${esc(issued)}</div><div class="cert-line"></div><div class="cert-role">${esc(LMS.config.brand)}<br>Date of Issue</div></div>
          </div>
        </div>
        <div class="cert-verify">
          <div class="cert-qr">${big ? qrSvg(verify) : ''}</div>
          <div><div>Certificate ID <strong>${esc(c.code)}</strong></div><div>Verify authenticity at ${esc(verify.replace(/^https?:\/\//, ''))}</div></div>
        </div>
        ${c.valid ? '' : '<div class="cert-stamp">Revoked</div>'}
      </div></div>
    </div>`;
  };
  const lockedHtml = (n) => `<div class="col-md-6 col-xl-4"><div class="certificate h-100 d-flex flex-column justify-content-center" style="opacity:.7"><span class="seal mb-3 mx-auto" style="background:var(--el-surface-2);color:var(--el-muted)"><i class="bi bi-lock"></i></span><div class="h6">${esc(n.title)}</div><div class="small text-muted">${n.progress}% complete — finish to unlock</div></div></div>`;

  const render = (d) => {
    setStat('statOverall', `${d.overallProgress}%`, `across ${d.coursesCount} course${d.coursesCount === 1 ? '' : 's'}`);
    setStat('statLessons', LMS.fmt(d.lessonsCompleted), `${d.lessonsThisWeek} this week`);
    setStat('statQuizzes', `${d.quizzesPassed}/${d.quizzesTaken}`, d.quizAverage == null ? 'No quizzes taken yet' : `${Math.round(d.quizAverage)}% average score`);
    setStat('statCertificates', String(d.certificates),
      d.nextCertificate ? `1 more at ${d.nextCertificate.progress}% → 100%` : d.certificates ? 'All courses certified' : 'Complete a course to earn one');

    LMS.charts.line($('weeklyChart'), {
      labels: d.weeklyHours.map(w => LMS.fmtDate(w.weekStart, { month: 'short', day: 'numeric' })),
      values: d.weeklyHours.map(w => w.hours), unit: ' h', format: v => v.toFixed(1)
    });

    // Earned badges first; locked ones fill the card up to its original four rows.
    const earned = d.achievements.filter(a => a.earned);
    const shown = earned.concat(d.achievements.filter(a => !a.earned).slice(0, Math.max(0, 4 - earned.length)));
    $('achievementList').innerHTML = shown.map(a => a.earned
      ? `<div class="list-row" data-achievement="${esc(a.code)}"><span class="icon-box sm tone-${esc(a.tone)}"><i class="bi ${esc(a.icon)}"></i></span><div><div class="title">${esc(a.title)}</div><div class="sub">${esc(a.detail || a.description)}</div></div></div>`
      : `<div class="list-row" data-achievement="${esc(a.code)}"><span class="icon-box sm tone-muted"><i class="bi bi-lock"></i></span><div><div class="title text-muted">${esc(a.title)}</div><div class="sub">${esc(a.description)}</div></div></div>`).join('');

    table.innerHTML = d.courses.length ? d.courses.map(e => {
      const [label, tone] = statusInfo[e.status] || statusInfo['not-started'];
      const thumb = LMS.ui.thumbImage(e);
      const action = e.certificateCode
        ? `<a href="#certGrid" class="btn btn-light btn-sm" data-cert-code="${esc(e.certificateCode)}">Certificate</a>`
        : `<a href="learning.html?course=${encodeURIComponent(e.courseId)}" class="btn btn-light btn-sm">Open</a>`;
      return `<tr>
      <td><div class="d-flex align-items-center gap-3"><div class="thumb sm ${esc(e.color)}" style="width:56px${thumb}">${thumb ? '' : `<i class="bi ${esc(e.icon)}"></i>`}</div><div class="min-w-0"><div class="fw-semibold small text-truncate" style="max-width:280px">${esc(e.title)}</div><div class="small-xs text-muted">${esc(e.instructor)}</div></div></div></td>
      <td style="min-width:160px"><div class="d-flex align-items-center gap-2"><div class="progress flex-grow-1" role="progressbar" aria-label="Progress" aria-valuenow="${e.progress}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar ${e.progress === 100 ? 'bg-success' : ''}" style="width:${e.progress}%"></div></div><span class="small fw-semibold">${e.progress}%</span></div></td>
      <td class="hide-mobile small text-muted">${esc(LMS.timeAgo(e.lastAccessedAt))}</td>
      <td>${LMS.ui.status(label, tone)}</td>
      <td class="text-end">${action}</td>
    </tr>`;
    }).join('') : `<tr><td colspan="5">${LMS.ui.empty({ icon: 'bi-journal', title: 'No courses yet', text: 'Enroll in a course to track your progress here.', action: '<a href="../courses.html" class="btn btn-primary btn-sm">Explore courses</a>' })}</td></tr>`;
  };

  const renderCerts = (next) => {
    grid.innerHTML = certs.map(c => `<div class="col-md-6 col-xl-4">${certHtml(c)}
      <div class="d-flex gap-2 mt-2"><button class="btn btn-light btn-sm flex-fill" data-cert="${c.id}"><i class="bi bi-eye me-1"></i>View</button><button class="btn btn-primary btn-sm flex-fill" data-cert="${c.id}" data-print="1"><i class="bi bi-download me-1"></i>Download</button></div></div>`).join('')
      + (next ? lockedHtml(next) : '')
      + (!certs.length && !next ? `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-award', title: 'No certificates yet', text: 'Finish a course to earn your first certificate.' })}</div></div>` : '');
  };

  const open = (cert, print) => {
    if (!cert) return;
    current = cert;
    $('certPreview').innerHTML = certHtml(cert, true);
    $('copyCertLink').disabled = !cert.valid;
    const modal = bootstrap.Modal.getOrCreateInstance('#certModal');
    if (print) $('certModal').addEventListener('shown.bs.modal', () => window.print(), { once: true });
    modal.show();
  };

  const load = () => {
    table.innerHTML = '<tr><td colspan="5" class="text-muted small">Loading your progress…</td></tr>';
    grid.innerHTML = LMS.ui.skeletonCards(2);
    Promise.all([LMS.api.getProgress(), LMS.api.getCertificates()]).then(([d, list]) => {
      certs = list;
      render(d);
      renderCerts(d.nextCertificate);
    }).catch(() => {
      table.innerHTML = `<tr><td colspan="5">${LMS.ui.error(load)}</td></tr>`;
      grid.innerHTML = '';
    });
  };

  grid.addEventListener('click', (e) => {
    const b = e.target.closest('[data-cert]'); if (!b) return;
    open(certs.find(c => c.id === +b.dataset.cert), !!b.dataset.print);
  });
  table.addEventListener('click', (e) => {
    const a = e.target.closest('[data-cert-code]'); if (!a) return;
    e.preventDefault();
    open(certs.find(c => c.code === a.dataset.certCode));
  });
  $('copyCertLink').addEventListener('click', async () => {
    if (!current) return;
    try {
      await navigator.clipboard.writeText(current.verifyUrl);
      LMS.ui.toast('Verification link copied to clipboard.', 'info', 'Link copied');
    } catch {
      LMS.ui.toast(current.verifyUrl, 'info', 'Verification link');
    }
  });
  load();
}

/* ---- Bookmarks ------------------------------------------------------------ */
function bookmarksPage() {
  const grid = document.getElementById('bookmarkGrid');
  const lessonBox = document.getElementById('lessonBookmarks');
  const typeIcon = { video: 'bi-play-circle', reading: 'bi-file-text', quiz: 'bi-patch-question', assignment: 'bi-clipboard-check' };
  const renderCourses = () => {
    grid.innerHTML = LMS.ui.skeletonCards(3);
    LMS.http.get('/learn/bookmarks/courses/').then(list => {
      grid.innerHTML = list.length ? list.map(c => `<div class="col-md-6 col-xl-4">${LMS.ui.courseCard(c)}</div>`).join('')
        : `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-bookmark', title: 'No saved courses', text: 'Tap the bookmark icon on any course to save it here for later.', action: '<a href="../courses.html" class="btn btn-primary">Explore courses</a>' })}</div></div>`;
      LMS.bookmarks.sync();
    }).catch(() => { grid.innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.error(renderCourses)}</div></div>`; });
  };
  const renderLessons = () => {
    LMS.api.getLessonBookmarks().then(list => {
      lessonBox.innerHTML = list.length ? list.map(b => `
        <div class="list-row"><span class="icon-box sm tone-primary"><i class="bi ${typeIcon[b.type] || 'bi-file-text'}"></i></span>
          <div class="flex-grow-1"><div class="title">${LMS.esc(b.title)}</div><div class="sub">${LMS.esc(b.courseTitle)}</div></div>
          <a href="learning.html?course=${b.courseId}&lesson=${b.lessonId}" class="btn btn-light btn-sm">Open lesson</a></div>`).join('')
        : LMS.ui.empty({ icon: 'bi-bookmark-star', title: 'No saved lessons', text: 'Use the bookmark button inside a lesson to save it here.' });
    }).catch(() => { lessonBox.innerHTML = LMS.ui.error(renderLessons); });
  };
  renderCourses();
  renderLessons();
  document.addEventListener('lms:bookmarks', renderCourses);
}

/* ---- Profile & settings (Phase 14: shared with the instructor page, js/dashboard.js) ---------------- */
function profilePage() { LMS.profilePage({ role: 'student' }); }
