/* ==========================================================================
   Instructor pages — selected by <body data-page="...">
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
  const pages = { dashboard, courses, students, assignments, announcements, analytics, questions, profile };
  pages[document.body.dataset.page]?.();
  LMS.lang.apply();
});

const letter = (g) => g >= 90 ? 'A' : g >= 80 ? 'B' : g >= 70 ? 'C' : g >= 60 ? 'D' : 'F';

/* ---- Dashboard ------------------------------------------------------------ */
function dashboard() {
  // Phase 10: the real number of unanswered Q&A questions (the rest of this page is Phase 13).
  const qaRow = document.getElementById('qaAttention');
  if (qaRow) {
    qaRow.href = 'questions.html';
    qaRow.querySelector('.title').textContent = 'Unanswered questions';  // no prototype number while loading
    Promise.resolve(LMS.ready).then(() => LMS.api.getQuestionSummary()).then(({ unanswered }) => {
      qaRow.querySelector('.title').textContent = `${unanswered} unanswered question${unanswered === 1 ? '' : 's'}`;
    }).catch(() => { qaRow.querySelector('.title').textContent = 'Unanswered questions'; });
  }
  // Phase 13: everything else from /instructor/dashboard/ (own courses only)
  const $ = (id) => document.getElementById(id);
  ['statCourses', 'statStudents', 'statRating', 'statCompletion'].forEach(id => { $(id).textContent = '—'; });
  const trendSub = (id, text, value) => {
    const el = $(id);
    if (value == null) { el.className = 'small text-muted'; el.textContent = text; return; }
    el.className = `trend ${value >= 0 ? 'up' : 'down'}`;
    el.innerHTML = `<i class="bi bi-arrow-${value >= 0 ? 'up' : 'down'}-short"></i>${LMS.esc(text)}`;
  };
  const plural = (n, word) => `${LMS.fmt(n)} ${word}${n === 1 ? '' : 's'}`;
  const feedText = {
    enrolled: (a) => [`bi-person-plus`, 'primary', `<strong>${LMS.esc(a.who)}</strong> enrolled in ${LMS.esc(a.what)}`],
    completed: (a) => [`bi-patch-check`, 'success', `<strong>${LMS.esc(a.who)}</strong> completed ${LMS.esc(a.what)}`],
    submitted: (a) => [`bi-upload`, 'warning', `<strong>${LMS.esc(a.who)}</strong> submitted <em>${LMS.esc(a.what)}</em>`],
    reviewed: (a) => [`bi-star`, 'success', `<strong>${LMS.esc(a.who)}</strong> left a ${LMS.esc(a.rating)}★ review on ${LMS.esc(a.what)}`],
    asked: (a) => [`bi-chat-dots`, 'primary', `<strong>${LMS.esc(a.who)}</strong> asked a question in “${LMS.esc(a.what)}”`]
  };
  const render = (d) => {
    $('welcomeTitle').lastChild.textContent = `, ${d.firstName || d.displayName} 👋`;
    const by = d.courses.byStatus, drafts = (by.draft || 0) + (by.pending || 0) + (by.rejected || 0);
    $('statCourses').textContent = LMS.fmt(d.courses.total);
    $('statCoursesSub').textContent = `${LMS.fmt(by.published || 0)} published · ${plural(drafts, 'draft')}${by.archived ? ` · ${LMS.fmt(by.archived)} archived` : ''}`;
    $('statStudents').textContent = LMS.fmt(d.students);
    trendSub('statStudentsSub', d.growthPercent == null ? `${LMS.fmt(d.newThisMonth)} new this month` : `${d.growthPercent}% this month`,
      d.growthPercent == null ? null : d.growthPercent);
    $('statRating').textContent = d.rating == null ? '—' : d.rating.toFixed(2);
    $('statRatingSub').textContent = d.reviews ? `from ${plural(d.reviews, 'review')}` : 'No reviews yet';
    $('statCompletion').textContent = `${d.completionRate}%`;
    trendSub('statCompletionSub', d.completionChange == null ? `${plural(d.enrollments, 'enrollment')}` : `${Math.abs(d.completionChange)} pts vs last month`,
      d.completionChange);

    LMS.charts.line($('enrollChart'), { labels: d.enrollmentsPerMonth.map(m => LMS.fmtDate(m.month, { month: 'short' })),
      values: d.enrollmentsPerMonth.map(m => m.count), unit: ' students' });

    const att = d.attention;
    $('gradeAttention').querySelector('.title').textContent = `${plural(att.toGrade, 'submission')} to grade`;
    $('gradeAttention').querySelector('.sub').textContent = att.oldestSubmissionAt ? `Oldest: ${LMS.timeAgo(att.oldestSubmissionAt)}` : 'All caught up';
    $('approvalAttention').querySelector('.title').textContent = `${att.awaitingApproval} course${att.awaitingApproval === 1 ? '' : 's'} awaiting approval`;
    $('approvalAttention').querySelector('.sub').textContent = att.awaitingTitles.join(', ') || 'Nothing in review';
    $('inactiveAttention').querySelector('.title').textContent = `${plural(att.inactiveStudents, 'inactive student')}`;

    $('perfTable').innerHTML = d.performance.length ? d.performance.map(c => {
      const thumb = LMS.ui.thumbImage({ thumbnailUrl: c.thumbnailUrl });
      return `<tr>
      <td><div class="d-flex align-items-center gap-3"><div class="thumb sm ${LMS.esc(c.color)}" style="width:52px${thumb}">${thumb ? '' : `<i class="bi ${LMS.esc(c.icon)}"></i>`}</div><span class="fw-semibold small text-truncate" style="max-width:260px">${LMS.esc(c.title)}</span></div></td>
      <td class="small">${LMS.fmt(c.students)}</td>
      <td style="min-width:130px">${c.completion != null ? `<div class="d-flex align-items-center gap-2"><div class="progress flex-grow-1" role="progressbar" aria-label="Completion" aria-valuenow="${c.completion}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar" style="width:${c.completion}%"></div></div><span class="small">${c.completion}%</span></div>` : '<span class="small text-muted">—</span>'}</td>
      <td class="small">${c.rating != null ? `<i class="bi bi-star-fill text-warning me-1"></i>${c.rating.toFixed(1)}` : '—'}</td>
      <td>${LMS.ui.status(STATUS_LABEL[c.status] || LMS.esc(c.status), STATUS_TONE[c.status] || 'muted')}</td></tr>`;
    }).join('') : `<tr><td colspan="5">${LMS.ui.empty({ icon: 'bi-collection-play', title: 'No courses yet', text: 'Create your first course to see its performance here.', action: '<a href="create-course.html" class="btn btn-primary btn-sm">Create course</a>' })}</td></tr>`;

    $('activityFeed').innerHTML = d.activity.length ? d.activity.map(a => {
      const [icon, tone, html] = feedText[a.type](a);
      return `<div class="list-row"><span class="icon-box sm tone-${tone}"><i class="bi ${icon}"></i></span><div><div class="small">${html}</div><div class="sub">${LMS.esc(LMS.timeAgo(a.at))}</div></div></div>`;
    }).join('') : LMS.ui.empty({ icon: 'bi-activity', title: 'No activity yet', text: 'Enrollments, submissions and reviews will appear here.' });

    LMS.charts.hbars($('progressDist'), d.progressDistribution.map(b => ({ label: b.label, value: b.count })), { format: v => LMS.fmt(v) });
  };
  const load = () => LMS.api.getInstructorDashboard().then(render)
    .catch(() => { $('perfTable').innerHTML = `<tr><td colspan="5">${LMS.ui.error(load)}</td></tr>`; });
  Promise.resolve(LMS.ready).then(load);
}

/* ---- Course management (Phase 6: real data from /api/v1/manage/courses/) ------------------------------ */
const STATUS_LABEL = { published: 'Published', draft: 'Draft', pending: 'In review', rejected: 'Changes requested', archived: 'Archived' };
const STATUS_TONE = { published: 'success', draft: 'muted', pending: 'warning', rejected: 'danger', archived: 'muted' };
// Changes proposed for a published course (U43, Phase 11): shown under the course's own status.
const REVISION_NOTE = { draft: 'Unsubmitted changes', pending: 'Changes in review', rejected: 'Changes requested' };
const toastError = (err, title = 'Not saved') => LMS.ui.toast(LMS.esc(err.message), err.status === 409 ? 'warning' : 'error', title);

function courses() {
  const tbody = document.getElementById('courseTable');
  const edCat = document.getElementById('edCategory');
  const modal = new bootstrap.Modal('#editModal');
  let rows = [];
  let table = null;
  let current = null;

  const rowHtml = (c) => `<tr data-id="${c.id}">
      <td><div class="d-flex align-items-center gap-3"><div class="thumb sm ${LMS.esc(c.color)}" style="width:64px${LMS.ui.thumbImage(c)}"><i class="bi ${LMS.esc(c.icon)}"></i></div>
        <div class="min-w-0"><div class="fw-semibold small text-truncate" style="max-width:300px">${LMS.esc(c.title)}</div><div class="small-xs text-muted">${LMS.esc(c.categoryName)} · ${LMS.esc(c.level)} · ${c.price ? '$' + c.price : 'Free'}</div></div></div></td>
      <td class="hide-mobile small">${LMS.fmt(c.modules)}</td>
      <td class="small">${LMS.fmt(c.students)}</td>
      <td class="hide-mobile small">${c.rating != null ? `<i class="bi bi-star-fill text-warning me-1"></i>${LMS.ui.ratingText(c.rating)}` : '—'}</td>
      <td><span ${c.status === 'rejected' && c.lastDecision ? `title="${LMS.esc(c.lastDecision.reason + ': ' + c.lastDecision.message)}"` : ''}>${LMS.ui.status(c.statusText, STATUS_TONE[c.status])}</span>${c.revision && REVISION_NOTE[c.revision.status] ? `<div class="small-xs ${c.revision.status === 'rejected' ? 'text-danger' : 'text-muted'} mt-1" ${c.revision.status === 'rejected' ? `title="${LMS.esc(c.revision.reason + ': ' + c.revision.message)}"` : ''}>${REVISION_NOTE[c.revision.status]}</div>` : ''}</td>
      <td class="text-end"><div class="dropdown">
        <button class="btn btn-light btn-icon btn-sm" data-bs-toggle="dropdown" aria-label="Course actions"><i class="bi bi-three-dots"></i></button>
        <ul class="dropdown-menu dropdown-menu-end">
          <li><button class="dropdown-item" data-act="edit"><i class="bi bi-pencil me-2"></i>Edit details</button></li>
          <li><a class="dropdown-item" href="create-course.html?edit=${c.id}"><i class="bi bi-diagram-3 me-2"></i>Modules &amp; lessons</a></li>
          <li><a class="dropdown-item" href="../course-details.html?id=${c.id}"><i class="bi bi-eye me-2"></i>Preview</a></li>
          <li><button class="dropdown-item" data-act="duplicate"><i class="bi bi-copy me-2"></i>Duplicate</button></li>
          ${c.revision?.status === 'pending' ? '<li><button class="dropdown-item" data-act="withdraw-changes"><i class="bi bi-arrow-counterclockwise me-2"></i>Withdraw changes</button></li>' : ''}
          ${c.revision && c.revision.status !== 'pending' ? '<li><button class="dropdown-item" data-act="submit-changes"><i class="bi bi-send-check me-2"></i>Submit changes for review</button></li><li><button class="dropdown-item" data-act="discard-changes"><i class="bi bi-x-circle me-2"></i>Discard changes</button></li>' : ''}
          ${c.status === 'published' ? '<li><button class="dropdown-item" data-act="unpublish"><i class="bi bi-eye-slash me-2"></i>Unpublish</button></li>' : ''}
          <li><hr class="dropdown-divider"></li>
          <li><button class="dropdown-item text-danger" data-act="delete"><i class="bi bi-trash me-2"></i>Delete</button></li>
        </ul></div></td></tr>`;

  const load = () => LMS.http.get('/manage/courses/?pageSize=100').then(page => {
    rows = page.results.map(c => ({ ...c, statusText: STATUS_LABEL[c.status] || c.status }));
    if (table) table.refresh();
    else table = LMS.table.create({
      rows: () => rows, tbody, search: document.getElementById('courseSearch'),
      filters: [{ el: document.getElementById('statusFilter'), key: 'statusText' }],
      info: document.getElementById('tableInfo'), pager: document.getElementById('tablePager'), pageSize: 6,
      render: rowHtml
    });
  }).catch(err => {
    tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.error(load)}</td></tr>`;
    if (err.status === 403) LMS.ui.toast(LMS.esc(err.message), 'error', 'No access');
  });
  tbody.innerHTML = '<tr><td colspan="6" class="text-center text-muted small py-4"><span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>Loading your courses…</td></tr>';
  LMS.ready.then(() => {
    edCat.innerHTML = LMS.catalog.categories.map(c => `<option value="${LMS.esc(c.id)}">${LMS.esc(c.name)}</option>`).join('');
    load();
  });

  tbody.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const c = rows.find(x => x.id === +b.closest('tr').dataset.id);
    const act = (path, body) => LMS.http.post(`/manage/courses/${c.id}/${path}/`, body);
    try {
      switch (b.dataset.act) {
        case 'edit': {
          current = await LMS.http.get(`/manage/courses/${c.id}/`);
          document.getElementById('edTitle').value = current.title;
          edCat.value = current.category;
          document.getElementById('edLevel').value = current.level;
          document.getElementById('edPrice').value = current.price;
          document.getElementById('edStatus').value = current.status === 'published' ? 'Published' : 'Draft';
          document.getElementById('edDesc').value = current.subtitle || '';
          document.getElementById('edModules').innerHTML = current.curriculum.length ? current.curriculum.map((m, mi) => `
            <div class="d-flex align-items-center gap-2 py-2 border-bottom small"><i class="bi bi-folder2 text-primary"></i><strong>Module ${mi + 1}:</strong> ${LMS.esc(m.title)}<span class="ms-auto text-muted">${m.lessons.length} lessons</span></div>`).join('')
            : '<div class="small text-muted py-2">No modules yet. Use "Modules &amp; lessons" to build the curriculum.</div>';
          document.getElementById('editForm').classList.remove('was-validated');
          modal.show();
          break;
        }
        case 'submit-changes':
          await act('submit');
          await load(); LMS.ui.toast('Your changes were submitted for review. Students keep the current version until they are approved.', 'success', 'Submitted');
          break;
        case 'withdraw-changes':
          await act('withdraw');
          await load(); LMS.ui.toast('Your changes were withdrawn from review. You can keep editing them.', 'info');
          break;
        case 'discard-changes':
          if (await LMS.ui.confirm({ title: 'Discard changes?', message: `Your unpublished changes to “${LMS.esc(c.title)}” will be deleted. The live course stays as it is.`, confirmText: 'Discard', icon: 'bi-x-circle' })) {
            await act('discard'); await load(); LMS.ui.toast('Changes discarded.', 'info');
          }
          break;
        case 'duplicate':
          await act('duplicate');
          await load(); LMS.ui.toast('Course duplicated as a draft.', 'success');
          break;
        case 'unpublish':
          if (await LMS.ui.confirm({ title: 'Unpublish course?', message: `“${LMS.esc(c.title)}” will be hidden from the catalog. Enrolled students keep access.`, confirmText: 'Unpublish', variant: 'primary', icon: 'bi-eye-slash' })) {
            await act('unpublish'); await load(); LMS.ui.toast('Course unpublished.', 'info');
          }
          break;
        case 'delete':
          if (await LMS.ui.confirm({ title: 'Delete this course?', message: `“${LMS.esc(c.title)}” and all its lessons and materials will be permanently deleted.`, confirmText: 'Delete course', icon: 'bi-trash' })) {
            await LMS.http.request('DELETE', `/manage/courses/${c.id}/`);
            await load(); LMS.ui.toast('Course deleted.', 'success');
          }
          break;
      }
    } catch (err) { toastError(err, 'Action not possible'); }
  });

  document.getElementById('editForm').onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      const saved = await LMS.http.patch(`/manage/courses/${current.id}/`, {
        title: document.getElementById('edTitle').value.trim(), category: edCat.value,
        level: document.getElementById('edLevel').value, price: +document.getElementById('edPrice').value,
        subtitle: document.getElementById('edDesc').value.trim()
      });
      const wanted = document.getElementById('edStatus').value;
      let note = current.status === 'published' && saved.revision && saved.revision.status !== 'pending'
        ? 'Saved. Small fixes are live; the other changes wait until you submit them for review.' : 'Course details updated.';
      if (wanted === 'Draft' && current.status === 'published') {
        await LMS.http.post(`/manage/courses/${current.id}/unpublish/`);
        note = 'Course details updated and the course was unpublished.';
      } else if (wanted === 'Published' && ['draft', 'rejected'].includes(current.status)) {
        // Publishing always goes through review (or straight live when approval is switched off).
        const res = await LMS.http.post(`/manage/courses/${current.id}/submit/`);
        note = res.status === 'published' ? 'Course details updated and published.' : 'Course details updated and submitted for review.';
      }
      modal.hide(); await load();
      LMS.ui.toast(note, 'success', 'Saved');
    } catch (err) {
      const shown = LMS.forms.showErrors(form, err, { title: '#edTitle', category: '#edCategory', level: '#edLevel', price: '#edPrice', subtitle: '#edDesc' });
      const checklist = err.errors?.checklist ? `<br>${err.errors.checklist.map(LMS.esc).join('<br>')}` : '';
      LMS.ui.toast(LMS.esc(err.message) + checklist, err.status === 409 ? 'warning' : 'error', shown ? 'Check the form' : 'Not saved');
    } finally { LMS.ui.loading(btn, false); }
  };
}

/* ---- Students ------------------------------------------------------------- */
function students() {
  // One row per enrollment in my courses (Phase 13: /instructor/students/ with the §4.10 final grade,
  // KPI tiles, per-student detail and a server-built CSV; messaging as in Phase 10).
  let rows = [];
  const filter = document.getElementById('courseFilter');
  const tbody = document.getElementById('studentTable');
  const table = LMS.table.create({
    rows: () => rows,
    tbody, search: document.getElementById('studentSearch'),
    filters: [{ el: filter, key: 'courseId' }],
    info: document.getElementById('tableInfo'), pager: document.getElementById('tablePager'), pageSize: 6,
    render: (r) => `<tr data-enrollment="${r.enrollmentId}">
      <td><div class="user-cell">${LMS.ui.avatar(r.name, 'sm', r.student.avatarColor)}<div><div class="name">${LMS.esc(r.name)}</div><div class="email">${LMS.esc(r.email)}</div></div></div></td>
      <td class="hide-mobile small text-truncate" style="max-width:220px">${LMS.esc(r.course.title)}</td>
      <td style="min-width:130px"><div class="d-flex align-items-center gap-2"><div class="progress flex-grow-1" role="progressbar" aria-label="Progress" aria-valuenow="${r.progress}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar ${r.progress === 100 ? 'bg-success' : ''}" style="width:${r.progress}%"></div></div><span class="small">${r.progress}%</span></div></td>
      <td>${r.grade == null ? '<span class="small text-muted">—</span>' : `<span class="fw-semibold small ${r.grade < 70 ? 'text-danger' : ''}">${r.grade}% (${LMS.esc(r.letter)})</span>`}</td>
      <td class="hide-mobile small text-muted">${r.lastActiveAt ? LMS.timeAgo(r.lastActiveAt) : 'Not started'}</td>
      <td class="text-end text-nowrap"><button class="btn btn-light btn-sm btn-icon" data-act="view" aria-label="View student"><i class="bi bi-eye"></i></button>
        <button class="btn btn-light btn-sm btn-icon" data-act="message" aria-label="Message student"><i class="bi bi-envelope"></i></button></td></tr>`
  });
  const load = async () => {
    try {
      const data = await LMS.api.getInstructorStudents();
      const k = data.summary;
      document.getElementById('statEnrolled').textContent = LMS.fmt(k.enrolled);
      document.getElementById('statActive').textContent = LMS.fmt(k.activeThisWeek);
      document.getElementById('statGrade').textContent = k.averageGrade == null ? '—' : `${k.averageGrade}%`;
      document.getElementById('statRisk').textContent = LMS.fmt(k.atRisk);
      // name/email/courseId at the top level so the shared table search and course filter can use them
      rows = data.results.map(r => ({ ...r, name: r.student.name, email: r.student.email, courseId: r.course.id }));
      const courses = [...new Map(rows.map(r => [r.course.id, r.course.title])).entries()];
      filter.innerHTML = '<option value="">All courses</option>' + courses.map(([id, title]) => `<option value="${id}">${LMS.esc(title)}</option>`).join('');
      table.refresh();
      if (!rows.length) tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.empty({ icon: 'bi-people', title: 'No students yet', text: 'Students who enroll in your published courses appear here.' })}</td></tr>`;
    } catch { tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.error(load)}</td></tr>`; }
  };
  ['statEnrolled', 'statActive', 'statGrade', 'statRisk'].forEach(id => { document.getElementById(id).textContent = '—'; });
  tbody.innerHTML = '<tr><td colspan="6" class="text-muted small p-3">Loading students…</td></tr>';
  Promise.resolve(LMS.ready).then(load);

  let recipient = null;
  const msgForm = document.querySelector('#messageModal form');
  tbody.addEventListener('click', (e) => {
    const b = e.target.closest('[data-act]'); if (!b) return;
    const r = rows.find(x => String(x.enrollmentId) === b.closest('tr').dataset.enrollment);
    if (!r) return;
    if (b.dataset.act === 'message') {
      recipient = r;
      msgForm.reset(); msgForm.classList.remove('was-validated');
      document.getElementById('msgTo').value = r.name + ' <' + r.email + '>';  // .value: plain text
      bootstrap.Modal.getOrCreateInstance('#messageModal').show();
      return;
    }
    const statusText = { 'not-started': 'Not started', 'in-progress': 'In progress', completed: 'Completed' }[r.status] || r.status;
    const body = document.getElementById('studentModalBody');
    body.innerHTML = `
      <div class="d-flex align-items-center gap-3 mb-4">${LMS.ui.avatar(r.name, 'lg', r.student.avatarColor)}<div><h5 class="mb-0">${LMS.esc(r.name)}</h5><div class="small text-muted">${LMS.esc(r.email)}</div></div></div>
      <div class="row g-2 mb-4">
        <div class="col-4"><div class="kpi-mini text-center"><div class="v">${r.progress}%</div><div class="l">Progress</div></div></div>
        <div class="col-4"><div class="kpi-mini text-center"><div class="v">${r.grade == null ? '—' : `${r.grade}%`}</div><div class="l">Grade</div></div></div>
        <div class="col-4"><div class="kpi-mini text-center"><div class="v">${LMS.esc(statusText)}</div><div class="l">Status</div></div></div>
      </div>
      <h6>Enrollment</h6>
      <div class="list-row"><span class="icon-box sm tone-primary"><i class="bi bi-journal-bookmark"></i></span><div><div class="title">${LMS.esc(r.course.title)}</div><div class="sub">Enrolled ${LMS.esc(LMS.fmtDate(r.enrolledAt))}</div></div></div>
      <div class="list-row"><span class="icon-box sm tone-success"><i class="bi bi-clock-history"></i></span><div><div class="title">Last active</div><div class="sub">${r.lastActiveAt ? LMS.timeAgo(r.lastActiveAt) : 'Not started yet'}</div></div></div>
      <div id="studentGrades"><div class="small text-muted mt-3">Loading grades…</div></div>`;
    bootstrap.Modal.getOrCreateInstance('#studentModal').show();
    // Per-item scores (Phase 13): effective score per quiz/assignment, overrides marked
    LMS.api.getInstructorStudent(r.enrollmentId).then(d => {
      const box = document.getElementById('studentGrades');
      if (!box) return;
      box.innerHTML = `<h6 class="mt-4">Grades</h6>` + (d.items.length ? d.items.map(i => `
        <div class="list-row"><span class="icon-box sm tone-${i.type === 'quiz' ? 'warning' : 'primary'}"><i class="bi ${i.type === 'quiz' ? 'bi-patch-question' : 'bi-clipboard-check'}"></i></span>
          <div class="flex-grow-1"><div class="title">${LMS.esc(i.title)}</div><div class="sub">${i.type === 'quiz' ? 'Quiz · best attempt' : 'Assignment · latest grade'}${i.overridden ? ' · adjusted in the gradebook' : ''}</div></div>
          <span class="fw-semibold small">${i.score == null ? '—' : `${i.score}%`}</span></div>`).join('')
        : '<div class="small text-muted">This course has no quizzes or assignments.</div>')
        + `<div class="small text-muted mt-2">${d.lessonsCompleted} of ${d.course.lessons} lessons completed</div>`;
    }).catch(() => { const box = document.getElementById('studentGrades'); if (box) box.innerHTML = ''; });
  });
  msgForm.onValid = async () => {
    const btn = msgForm.querySelector('[type=submit]');
    LMS.ui.loading(btn, true, 'Sending...');
    try {
      await LMS.api.sendMessage({ recipient: recipient.student.id, subject: document.getElementById('msgSubject').value.trim(),
        body: document.getElementById('msgBody').value.trim() });
      bootstrap.Modal.getInstance('#messageModal')?.hide();
      LMS.ui.toast(`Your message to ${LMS.esc(recipient.name)} has been sent.`, 'success', 'Message sent');
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Message not sent'); }
    finally { LMS.ui.loading(btn, false); }
  };
  document.getElementById('exportCsv').addEventListener('click', () => {
    // Server-built CSV (Phase 13): UTF-8 with BOM, formula-safe, grade included; follows the course filter.
    LMS.api.download(`/instructor/students/export.csv${filter.value ? `?course=${encodeURIComponent(filter.value)}` : ''}`, 'students.csv');
    LMS.ui.toast('students.csv has been downloaded.', 'success', 'Export complete');
  });
}

/* ---- Assignment review (Phase 9) & gradebook (prototype until Phase 13) ------------ */
function assignments() {
  // Submissions to review (Phase 9: /api/v1/manage/submissions/ — only courses this user manages; drafts never listed)
  let subs = [];
  const tone = { 'Needs review': 'warning', Late: 'danger', Graded: 'success', 'Resubmission requested': 'primary' };
  const tbody = document.getElementById('subTable');
  const DOWNLOAD = /^\/api\/v1\/manage\/submission-files\/\d+\/download\/$/;
  const sizeFmt = (b) => b > 1048576 ? (b / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(b / 1024)) + ' KB';
  // Same 'YYYY-MM-DD HH:MM' (local time) format as the prototype's Submitted column
  const stamp = (iso) => { if (!iso) return '—'; const d = new Date(iso), p = (n) => String(n).padStart(2, '0'); return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`; };
  const when = (iso) => iso ? LMS.fmtDate(iso, { month: 'short', day: 'numeric', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—';
  const updateCount = () => {
    const n = subs.filter(s => s.status === 'submitted').length;
    document.getElementById('pendingCount').textContent = n;
    document.getElementById('pendingCount').classList.toggle('d-none', !n);
  };
  const table = LMS.table.create({
    rows: () => subs,
    tbody, search: document.getElementById('subSearch'),
    filters: [{ el: document.getElementById('subStatus'), key: 'reviewStatus' }],
    info: document.getElementById('tableInfo'), pager: document.getElementById('tablePager'), pageSize: 6,
    after: updateCount,
    render: (s) => `<tr data-id="${s.id}">
      <td><div class="user-cell">${LMS.ui.avatar(s.student.name, 'sm', s.student.avatarColor)}<span class="name">${LMS.esc(s.student.name)}</span></div></td>
      <td><div class="small fw-semibold">${LMS.esc(s.assignment.title)}</div><div class="small-xs text-muted">${LMS.esc(s.course.title)}${s.attemptNumber > 1 ? ` · attempt ${s.attemptNumber}` : ''}</div></td>
      <td class="hide-mobile small text-muted">${stamp(s.submittedAt)}</td>
      <td>${LMS.ui.status(LMS.esc(s.reviewStatus), tone[s.reviewStatus] || 'muted')}</td>
      <td class="small fw-semibold">${s.finalPercent !== null ? `${Number(s.finalPercent)}/100` : '—'}</td>
      <td class="text-end"><button class="btn btn-${s.status === 'submitted' ? 'primary' : 'light'} btn-sm" data-review>${s.status === 'submitted' ? 'Review' : 'View'}</button></td></tr>`
  });
  const load = async () => {
    tbody.innerHTML = '<tr><td colspan="6" class="text-muted small p-3">Loading submissions…</td></tr>';
    try { subs = await LMS.api.getSubmissions(); table.refresh(); }
    catch { tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.error(load)}</td></tr>`; }
  };

  const modal = new bootstrap.Modal('#reviewModal');
  const gradeInput = document.getElementById('rvGrade'), lateSelect = document.getElementById('rvLate');
  const form = document.getElementById('reviewForm');
  let current = null;
  const setLetter = () => { document.getElementById('rvLetter').value = gradeInput.value === '' ? '' : LMS.letterGrade(+gradeInput.value); };
  gradeInput.addEventListener('input', setLetter);

  function fill(s) {
    current = s;
    const canGrade = s.status === 'submitted' || s.status === 'graded';
    const history = s.history.map(h => `<div class="small-xs text-muted">${LMS.fmtDate(h.at)} · ${h.action === 'resubmission_requested' ? 'Resubmission requested' : h.action === 'regraded' ? 'Grade changed' : 'Graded'}${h.finalPercent !== null && h.action !== 'resubmission_requested' ? ` · ${Number(h.finalPercent)}%` : ''}${h.by ? ` · ${LMS.esc(h.by)}` : ''}</div>`).join('');
    document.getElementById('reviewMeta').innerHTML = `
      <div class="d-flex align-items-center gap-3 mb-3">${LMS.ui.avatar(s.student.name, '', s.student.avatarColor)}<div><div class="fw-semibold">${LMS.esc(s.student.name)}</div><div class="small text-muted">${LMS.esc(s.assignment.title)} · attempt ${s.attemptNumber} · submitted ${when(s.submittedAt)}</div></div>
      ${s.isLate ? '<span class="ms-auto">' + LMS.ui.status('Late', 'danger') + '</span>' : ''}</div>
      ${s.files.map(f => `<div class="file-item"><span class="icon-box sm tone-primary"><i class="bi bi-file-earmark-zip"></i></span><div class="flex-grow-1 min-w-0"><div class="small fw-semibold text-truncate">${LMS.esc(f.name)}</div><div class="small-xs text-muted">Submitted file · ${sizeFmt(f.sizeBytes)}</div></div>
        ${DOWNLOAD.test(f.downloadUrl) ? `<a class="btn btn-light btn-sm" href="${f.downloadUrl}" download="${LMS.esc(f.name)}"><i class="bi bi-download me-1"></i>Download</a>` : ''}</div>`).join('')}
      ${s.text ? `<div class="bg-soft rounded-3 p-3 mt-3 small"><strong>Student ${s.files.length ? 'comment' : 'answer'}:</strong> ${LMS.esc(s.text).replace(/\n/g, '<br>')}</div>` : ''}
      ${s.status === 'resubmission_requested' ? `<div class="alert alert-primary small mt-3 mb-0">Resubmission requested${s.resubmitUntil ? ` (due ${LMS.fmtDate(s.resubmitUntil)})` : ''}. Grade the student's new attempt when it arrives.</div>` : ''}
      ${s.status === 'withdrawn' ? '<div class="alert alert-secondary small mt-3 mb-0">The student withdrew this submission.</div>' : ''}
      ${history ? `<div class="mt-3">${history}</div>` : ''}`;
    gradeInput.value = s.grade ? Number(s.grade.scorePercent) : '';
    setLetter();
    // The late penalty is the assignment's, frozen at submission, applied once (U25); the grader may waive it.
    lateSelect.innerHTML = s.isLate
      ? `<option value="${s.latePenaltyIfLate}">−${s.latePenaltyIfLate}% (late, applied once)</option><option value="0">None (waived)</option>`
      : '<option value="0">None (submitted on time)</option>';
    lateSelect.value = s.isLate && !(s.grade && s.grade.latePenaltyPercent === 0) ? String(s.latePenaltyIfLate) : '0';
    lateSelect.disabled = !s.isLate;
    document.getElementById('rvFeedback').value = s.grade ? s.grade.feedback : '';
    [gradeInput, lateSelect, document.getElementById('rvFeedback'), document.getElementById('rvNotify')].forEach(el => { el.disabled = el === lateSelect ? (!s.isLate || !canGrade) : !canGrade; });
    form.querySelector('[type=submit]').disabled = !canGrade;
    document.getElementById('requestResubmit').disabled = !canGrade;
    form.classList.remove('was-validated');
  }

  tbody.addEventListener('click', async (e) => {
    const btn = e.target.closest('[data-review]');
    if (!btn) return;
    LMS.ui.loading(btn, true, '');
    try { fill(await LMS.api.getSubmission(btn.closest('tr').dataset.id)); modal.show(); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Submission not loaded'); }
    finally { LMS.ui.loading(btn, false); }
  });
  form.onValid = async () => {
    const btn = form.querySelector('[type=submit]');
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      const notify = document.getElementById('rvNotify').checked;
      const res = await LMS.api.gradeSubmission(current.id, {
        scorePercent: +gradeInput.value, feedback: document.getElementById('rvFeedback').value.trim(),
        waiveLatePenalty: current.isLate && lateSelect.value === '0', notify });
      modal.hide();
      const g = res.grade;
      LMS.ui.toast(`${LMS.esc(res.student.name)} received ${Number(g.finalPercent)}/100${g.latePenaltyPercent ? ` (after the ${g.latePenaltyPercent}% late penalty)` : ''}.${notify ? ' The student will be notified when notifications are available.' : ''}`, 'success', 'Grade saved');
      await load();
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 409 ? 'warning' : 'error', 'Grade not saved'); }
    finally { LMS.ui.loading(btn, false); }
  };
  document.getElementById('requestResubmit').addEventListener('click', async () => {
    const note = document.getElementById('rvFeedback').value.trim(), s = current;
    modal.hide();
    if (!await LMS.ui.confirm({ title: 'Request resubmission?', message: `${LMS.esc(s.student.name)} will be asked to revise and resubmit this assignment. They get one more attempt (default: 7 days, or until the due date if that is later).${note ? ' Your feedback text is sent as the note.' : ''}`, confirmText: 'Send request', variant: 'primary', icon: 'bi-arrow-repeat' })) return;
    try {
      await LMS.api.requestResubmission(s.id, { note, notify: document.getElementById('rvNotify').checked });
      LMS.ui.toast('Resubmission requested.', 'info');
      await load();
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 409 ? 'warning' : 'error', 'Not requested'); }
  });
  load();

  // Gradebook (editable): Phase 13, §4.10 — computed scores + instructor overrides; one course at a time
  const gbTitle = document.getElementById('gradebookTitle');
  const gbTable = document.getElementById('gradebook');
  const gbody = gbTable.querySelector('tbody');
  const saveBtn = document.getElementById('saveGrades');
  const courseSel = document.createElement('select');  // course picker next to "Save grades" (existing classes)
  courseSel.className = 'form-select form-select-sm';
  courseSel.style.width = 'auto';
  courseSel.style.maxWidth = '260px';
  courseSel.id = 'gradebookCourse';
  courseSel.setAttribute('aria-label', 'Course');
  const tools = document.createElement('div');
  tools.className = 'd-flex gap-2 align-items-center';
  saveBtn.replaceWith(tools);
  tools.append(courseSel, saveBtn);
  saveBtn.classList.add('text-nowrap');
  let gb = null;
  const fmtScore = (v) => v == null ? '' : String(+(+v).toFixed(2));
  const localFinal = (tr) => {  // preview while typing; the server's value is authoritative after saving
    const vals = (type) => [...tr.querySelectorAll(`input[data-t="${type}"]`)].filter(i => i.value !== '').map(i => +i.value);
    const mean = (a) => a.reduce((x, y) => x + y, 0) / a.length;
    const q = vals('quiz'), a = vals('assignment');
    if (!q.length && !a.length) return null;
    const value = q.length && a.length ? gb.weights.quiz * mean(q) + gb.weights.assignment * mean(a) : mean(q.length ? q : a);
    return Math.round(value + 1e-9);
  };
  const finalCell = (f, l) => f == null ? '—' : `${f} <span class="small text-muted fw-normal">(${LMS.esc(l || letter(f))})</span>`;
  const renderGb = () => {
    gbTitle.textContent = `Gradebook — ${gb.course.title}`;
    gbTable.querySelector('thead').innerHTML = `<tr><th>Student</th>${gb.items.map(i => `<th title="${i.type === 'quiz' ? 'Quiz · best attempt' : 'Assignment · latest grade'}">${LMS.esc(i.title)}</th>`).join('')}<th>Final</th></tr>`;
    if (!gb.rows.length) {
      gbody.innerHTML = `<tr><td colspan="${gb.items.length + 2}">${LMS.ui.empty({ icon: 'bi-people', title: 'No students yet', text: 'Students enrolled in this course appear here.' })}</td></tr>`;
      return;
    }
    gbody.innerHTML = gb.rows.map(r => `<tr data-e="${r.enrollmentId}"><td><div class="user-cell">${LMS.ui.avatar(r.student.name, 'sm', r.student.avatarColor)}<span class="name">${LMS.esc(r.student.name)}</span></div></td>
      ${r.cells.map(c => `<td><input type="number" class="form-control form-control-sm ${c.override != null ? 'border-primary' : ''}" style="width:80px" min="0" max="100" step="0.01" value="${fmtScore(c.effective)}" placeholder="—"
        data-t="${c.type}" data-i="${c.id}" data-orig="${fmtScore(c.effective)}" data-override="${c.override != null ? 1 : ''}"
        title="${c.override != null ? `Adjusted in the gradebook (computed: ${c.computed == null ? 'none' : fmtScore(c.computed)})` : (c.computed == null ? 'No score yet' : 'Computed score')}"
        aria-label="${LMS.esc(r.student.name)} — ${LMS.esc(gb.items.find(i => i.type === c.type && i.id === c.id)?.title || '')}"></td>`).join('')}
      <td class="fw-bold" data-final>${finalCell(r.final, r.letter)}</td></tr>`).join('');
    if (!gb.items.length) gbody.insertAdjacentHTML('afterbegin', `<tr><td colspan="2" class="small text-muted">This course has no quizzes or assignments yet.</td></tr>`);
  };
  const loadGb = (courseId) => {
    gbody.innerHTML = '<tr><td class="text-muted small p-3">Loading gradebook…</td></tr>';
    return LMS.api.getGradebook(courseId).then(data => { gb = data; renderGb(); })
      .catch(() => { gbody.innerHTML = `<tr><td>${LMS.ui.error(() => loadGb(courseId))}</td></tr>`; });
  };
  Promise.resolve(LMS.ready).then(() => LMS.api.getAdminCourses({ pageSize: 100 })).then(page => {
    // busiest course first, so the gradebook opens on one with students (?course= wins when given)
    const list = (page.results || page).filter(c => c.status === 'published' || c.status === 'archived')
      .sort((a, b) => (b.students || 0) - (a.students || 0));
    if (!list.length) {
      gbTitle.textContent = 'Gradebook';
      courseSel.classList.add('d-none'); saveBtn.disabled = true;
      gbTable.querySelector('thead').innerHTML = '';
      gbody.innerHTML = `<tr><td>${LMS.ui.empty({ icon: 'bi-journal-check', title: 'No published courses', text: 'The gradebook lists the students of your published courses.' })}</td></tr>`;
      return;
    }
    courseSel.innerHTML = list.map(c => `<option value="${c.id}">${LMS.esc(c.title)}</option>`).join('');
    const wanted = new URLSearchParams(location.search).get('course');
    if (wanted && list.some(c => String(c.id) === wanted)) courseSel.value = wanted;
    loadGb(courseSel.value);
  }).catch(() => { gbody.innerHTML = `<tr><td>${LMS.ui.error(() => location.reload())}</td></tr>`; });
  courseSel.addEventListener('change', () => loadGb(courseSel.value));
  gbody.addEventListener('input', (e) => {
    const t = e.target; if (!t.dataset.t) return;
    t.classList.toggle('is-invalid', t.value !== '' && (+t.value < 0 || +t.value > 100 || !/^\d{1,3}(\.\d{1,2})?$/.test(t.value)));
    const tr = t.closest('tr');
    tr.querySelector('[data-final]').innerHTML = finalCell(localFinal(tr));
  });
  saveBtn.addEventListener('click', async () => {
    if (!gb) return;
    if (gbody.querySelector('.is-invalid')) { LMS.ui.toast('Scores must be between 0 and 100 (at most 2 decimals).', 'error', 'Invalid score'); return; }
    const cells = [];
    let kept = 0;
    gbody.querySelectorAll('input[data-t]').forEach(i => {
      if (i.value === i.dataset.orig) return;
      const base = { enrollmentId: +i.closest('tr').dataset.e, type: i.dataset.t, id: +i.dataset.i };
      if (i.value === '') { if (i.dataset.override) cells.push({ ...base, score: null }); else kept++; return; }
      cells.push({ ...base, score: +i.value });
    });
    if (!cells.length) {
      LMS.ui.toast(kept ? 'Computed scores come from quiz attempts and graded submissions; enter a score to adjust one.' : 'There are no changes to save.', 'info', 'Nothing saved');
      renderGb(); return;
    }
    LMS.ui.loading(saveBtn, true, 'Saving...');
    try {
      const res = await LMS.api.saveGradebook(gb.course.id, { cells });
      gb = res; renderGb();
      const parts = [res.set ? `${res.set} score${res.set === 1 ? '' : 's'} adjusted` : '', res.cleared ? `${res.cleared} reset to the computed score` : ''].filter(Boolean);
      LMS.ui.toast(`${parts.join(', ') || 'No changes'}. Attempts and submissions are unchanged.`, 'success', 'Grades saved');
    } catch (err) { toastError(err, 'Grades not saved'); }
    finally { LMS.ui.loading(saveBtn, false); }
  });
}

/* ---- Announcements ---------------------------------------------------------- */
function announcements() {
  // Phase 10: /api/v1/manage/announcements/ — students of the chosen course(s) get a notification (and an
  // email when ticked) when the announcement is published; scheduled ones go out at their time.
  let list = [];
  const sel = document.getElementById('annCourse'), schedule = document.getElementById('annSchedule');
  const when = (iso) => LMS.fmtDate(iso, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' });
  // "Schedule for later": concrete times in this browser's time zone, sent as an exact instant (ISO, UTC).
  const at8 = (days) => { const d = new Date(); d.setDate(d.getDate() + days); d.setHours(8, 0, 0, 0); return d; };
  const monday = () => { const d = new Date(); const add = ((8 - d.getDay()) % 7) || 7; return at8(add); };
  const slots = [['Tomorrow', at8(1)], ['In 2 days', at8(2)], ['In 3 days', at8(3)], ['Next Monday', monday()]];
  schedule.innerHTML = '<option value="">Immediately</option><optgroup label="Schedule for later">' +
    slots.map(([label, d]) => `<option value="${d.toISOString()}">${label}, ${LMS.esc(d.toLocaleString('en-US', { weekday: 'short', month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }))}</option>`).join('') + '</optgroup>';

  const render = () => {
    document.getElementById('annCount').textContent = `${list.length} announcement${list.length === 1 ? '' : 's'}`;
    document.getElementById('annList').innerHTML = list.length ? list.map(a => `
      <article class="list-row align-items-start" data-id="${a.id}">
        <span class="icon-box sm tone-${a.priority === 'important' ? 'warning' : 'primary'}"><i class="bi bi-megaphone"></i></span>
        <div class="flex-grow-1 min-w-0">
          <div class="d-flex flex-wrap gap-2 align-items-center mb-1"><strong>${LMS.esc(a.title)}</strong>${a.priority === 'important' ? LMS.ui.status('Important', 'warning') : ''}${a.scheduled ? LMS.ui.status('Scheduled', 'primary') : ''}</div>
          <p class="small text-muted mb-2">${LMS.esc(a.body)}</p>
          <div class="small-xs text-muted">${a.allCourses ? 'All courses' : LMS.esc(a.course ? a.course.title : a.courses.map(c => c.title).join(', '))} · ${a.scheduled ? `Publishes ${LMS.esc(when(a.publishAt))}` : LMS.esc(when(a.publishAt))} · <i class="bi bi-eye"></i> ${LMS.fmt(a.readsCount || 0)} ${(a.readsCount || 0) === 1 ? 'read' : 'reads'}${a.scheduled ? '' : ` of ${LMS.fmt(a.recipientsCount)}`}${a.sendEmail ? ' · <i class="bi bi-envelope"></i> email' : ''}</div>
        </div>
        <button class="btn btn-link text-danger btn-sm" data-del="${a.id}" aria-label="Delete announcement"><i class="bi bi-trash"></i></button>
      </article>`).join('') : LMS.ui.empty({ icon: 'bi-megaphone', title: 'No announcements yet', text: 'Announcements you publish will appear here.' });
  };
  const load = async () => {
    try { list = await LMS.api.getManagedAnnouncements(); render(); }
    catch { document.getElementById('annList').innerHTML = LMS.ui.error(load); }
  };
  LMS.api.getAnnouncementCourses().then(courses => {
    sel.innerHTML = '<option value="">Select a course…</option>' + courses.map(c => `<option value="${c.id}">${LMS.esc(c.title)}</option>`).join('')
      + (courses.length ? '<option value="all">All my courses</option>' : '');
  }).catch(() => LMS.ui.toast('Your courses could not be loaded.', 'error', 'Announcements'));
  load();

  document.getElementById('annList').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-del]'); if (!b) return;
    if (!await LMS.ui.confirm({ title: 'Delete announcement?', message: 'Students will no longer see this announcement.', confirmText: 'Delete' })) return;
    try { await LMS.api.deleteAnnouncement(b.dataset.del); LMS.ui.toast('Announcement deleted.', 'info'); load(); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Not deleted'); }
  });
  document.getElementById('annForm').onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Publishing...');
    try {
      const a = await LMS.api.createAnnouncement({
        course: sel.value === 'all' ? null : +sel.value, title: form.annTitle.value.trim(), body: form.annBody.value.trim(),
        priority: form.annPriority.value.toLowerCase(), publishAt: schedule.value || null, sendEmail: form.annEmail.checked });
      form.reset(); form.classList.remove('was-validated');
      LMS.ui.toast(a.scheduled ? `Your announcement will be published ${LMS.esc(when(a.publishAt))}.`
        : `Your announcement has been published to students${a.sendEmail ? ' and is being emailed' : ''}.`, 'success', a.scheduled ? 'Scheduled' : 'Published');
      await load();
    } catch (err) {
      const first = Object.values(err.errors || {})[0];
      LMS.ui.toast(LMS.esc(first ? first[0] : err.message), err.status === 429 ? 'warning' : 'error', 'Not published');
    } finally { LMS.ui.loading(btn, false); }
  };
}

/* ---- Q&A (Phase 10, decision D8 page) --------------------------------------------- */
function questions() {
  const list = document.getElementById('qaManageList');
  const search = document.getElementById('qaSearch'), course = document.getElementById('qaCourse'), status = document.getElementById('qaStatus');
  let threads = [], timer = null, coursesFilled = false;
  const focus = LMS.qs('thread');
  const render = () => {
    list.innerHTML = threads.length ? threads.map(t => LMS.qa.thread(t, { context: true })).join('')
      : LMS.ui.empty({ icon: 'bi-chat-square-text', title: status.value ? 'No unanswered questions' : 'No questions yet', text: status.value ? 'You are all caught up.' : 'Questions your students ask on lesson pages appear here.' });
  };
  const load = async () => {
    list.innerHTML = '<div class="small text-muted">Loading questions…</div>';
    try {
      const params = { ...(course.value ? { course: course.value } : {}), ...(status.value ? { unanswered: 1 } : {}), ...(search.value.trim() ? { search: search.value.trim() } : {}) };
      threads = await LMS.api.getQuestions(params);
      if (!coursesFilled && !course.value && !status.value && !search.value) {
        coursesFilled = true;
        const courses = [...new Map(threads.map(t => [t.course.id, t.course.title])).entries()];
        course.innerHTML = '<option value="">All courses</option>' + courses.map(([id, title]) => `<option value="${id}">${LMS.esc(title)}</option>`).join('');
      }
      render();
      const target = focus && list.querySelector(`[data-thread="${CSS.escape(focus)}"]`);
      if (target) { target.scrollIntoView({ block: 'center' }); target.querySelector('[data-reply-form]').classList.remove('d-none'); }
    } catch (err) { list.innerHTML = err.status === 403 ? LMS.ui.empty({ icon: 'bi-chat-square-text', title: 'Q&A is turned off', text: LMS.esc(err.message) }) : LMS.ui.error(load); }
  };
  LMS.qa.bind(list, (thread, id) => {
    threads = thread ? threads.map(t => String(t.id) === String(id) ? thread : t) : threads.filter(t => String(t.id) !== String(id));
    render();
  });
  if (focus) status.value = '';  // opened from a notification: show the question even if it is answered
  // The first load (all questions) fills the course filter, then the chosen status applies.
  const first = status.value;
  status.value = '';
  load().then(() => { if (first) { status.value = first; load(); } });
  [course, status].forEach(el => el.addEventListener('change', load));
  search.addEventListener('input', () => { clearTimeout(timer); timer = setTimeout(load, 300); });
}

/* ---- Analytics ---------------------------------------------------------------- */
function analytics() {
  // Phase 13: /instructor/analytics/?course=&months= (own courses only). Revenue = real payments only (none
  // yet: $0, §4.9); simulated purchases are shown apart in the tile's tooltip, never added to revenue.
  const $ = (id) => document.getElementById(id);
  const courseSel = $('anCourse'), rangeSel = $('anRange');
  ['kEnroll', 'kCompletion', 'kWatch', 'kRevenue'].forEach(id => { $(id).textContent = '—'; });
  let coursesLoaded = false;
  const draw = (d) => {
    if (!coursesLoaded) {
      courseSel.innerHTML = '<option value="">All courses</option>' + d.courses.map(c => `<option value="${c.id}">${LMS.esc(c.title)}</option>`).join('');
      coursesLoaded = true;
    }
    $('kEnroll').textContent = LMS.fmt(d.newEnrollments);
    $('kCompletion').textContent = `${d.completionRate}%`;
    $('kWatch').textContent = d.avgWatchMinutes == null ? '—' : d.avgWatchMinutes >= 60 ? `${Math.floor(d.avgWatchMinutes / 60)}h ${d.avgWatchMinutes % 60}m` : `${d.avgWatchMinutes}m`;
    $('kRevenue').textContent = '$' + LMS.fmtK(d.revenue);
    $('kRevenue').title = `Real revenue from payments. Simulated purchases (not revenue): ${LMS.config.currency}${LMS.fmt(d.simulatedSales)} in ${d.simulatedSalesCount} enrollment${d.simulatedSalesCount === 1 ? '' : 's'}.`;
    LMS.charts.line($('anEnroll'), { labels: d.enrollmentsPerMonth.map(m => LMS.fmtDate(m.month, { month: 'short' })), values: d.enrollmentsPerMonth.map(m => m.count), unit: ' students' });
    const comp = $('anCompletion');
    if (d.completionByCourse.length) LMS.charts.hbars(comp, d.completionByCourse.map(c => ({ label: c.title.split(/[:&]/)[0].trim(), value: c.completion })), { format: v => v + '%' });
    else comp.innerHTML = LMS.ui.empty({ icon: 'bi-bar-chart', title: 'No published courses yet', text: 'Completion appears once students enroll.' });
    LMS.charts.bar($('anScores'), { labels: d.scoreDistribution.map(b => b.label), values: d.scoreDistribution.map(b => b.count), unit: ' attempts', format: v => LMS.fmt(v) });
    $('topLessons').innerHTML = d.topLessons.length ? d.topLessons.map(l => `<tr><td class="small fw-semibold">${LMS.esc(l.title)}</td><td class="small">${LMS.fmt(l.views)}</td>
      <td style="min-width:140px"><div class="d-flex align-items-center gap-2"><div class="progress flex-grow-1" role="progressbar" aria-label="Avg completion" aria-valuenow="${l.completion}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar" style="width:${l.completion}%"></div></div><span class="small">${l.completion}%</span></div></td></tr>`).join('')
      : `<tr><td colspan="3" class="small text-muted">No lesson views yet.</td></tr>`;
  };
  const load = () => {
    const params = { months: rangeSel.value };
    if (courseSel.value) params.course = courseSel.value;
    return LMS.api.getInstructorAnalytics(params).then(draw)
      .catch(() => { $('topLessons').innerHTML = `<tr><td colspan="3">${LMS.ui.error(load)}</td></tr>`; });
  };
  Promise.resolve(LMS.ready).then(load);
  courseSel.addEventListener('change', load);
  rangeSel.addEventListener('change', load);
}

/* ---- Profile & settings (Phase 14, D8 page; shared logic in js/dashboard.js) --------------------------------- */
function profile() { LMS.profilePage({ role: 'instructor' }); }
