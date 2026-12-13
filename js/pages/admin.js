/* ==========================================================================
   Administrator pages — selected by <body data-page="...">
   Phase 11: users, instructor applications, the course approval queue (new courses and
   changes to published courses), the catalog, categories, platform settings and the audit
   log come from /api/v1/admin/ and /api/v1/manage/. The server checks the admin role on
   every request; every server text is escaped. Reports stay prototype data until Phase 13.
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
  const pages = { dashboard, users, courses, reports, settings, 'audit-log': auditLog };
  pages[document.body.dataset.page]?.();
  LMS.lang.apply();
});

const STATUS_LABEL = { active: 'Active', pending: 'Pending', suspended: 'Suspended' };
const userTone = { active: 'success', pending: 'warning', suspended: 'danger' };
const roleTone = { student: 'primary', instructor: 'success', admin: 'navy' };
const roleBadge = (u) => `<span class="badge-soft tone-${roleTone[u.role] || 'primary'}">${LMS.esc(u.roleLabel || u.role)}</span>`;
const userStatus = (u) => LMS.ui.status(STATUS_LABEL[u.status] || LMS.esc(u.status), userTone[u.status] || 'muted');
const toastError = (err, title = 'Not saved') => LMS.ui.toast(LMS.esc(err.message), err.status === 409 ? 'warning' : 'error', title);
const loadingRow = (cols, text) => `<tr><td colspan="${cols}" class="text-center text-muted small py-4"><span class="spinner-border spinner-border-sm me-2" aria-hidden="true"></span>${text}</td></tr>`;
const pagerHtml = (page, pages) =>
  `<li class="page-item ${page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page - 1}" aria-label="Previous"><i class="bi bi-chevron-left"></i></a></li>` +
  Array.from({ length: pages }, (_, i) => `<li class="page-item ${page === i + 1 ? 'active' : ''}"><a class="page-link" href="#" data-p="${i + 1}">${i + 1}</a></li>`).join('') +
  `<li class="page-item ${page === pages ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${page + 1}" aria-label="Next"><i class="bi bi-chevron-right"></i></a></li>`;
/** Forget server errors shown by LMS.forms.showErrors when a modal is opened again (they block submitting). */
const clearErrors = (form) => form.querySelectorAll('input, select, textarea').forEach(el => {
  el.setCustomValidity('');
  const feedback = el.parentElement.querySelector('.invalid-feedback');
  if (feedback?.dataset.original !== undefined) feedback.textContent = feedback.dataset.original;
});
const debounce = (fn, ms = 300) => { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; };
const refreshQueueBadge = () => LMS.api.getQueueSummary().then(r => {
  const b = document.querySelector('[data-live-badge="courses"]');
  if (b) { b.textContent = r.count; b.classList.toggle('d-none', !r.count); }
}).catch(() => {});

/** Approve a queued item: a new course, or the changes proposed for a published course (U43).
 *  When the live course changed after the changes were made, the admin decides whether to overwrite it. */
async function approveItem(item, force = false) {
  if (item.kind === 'course') return LMS.api.decideCourse(item.courseId, 'approve');
  try {
    return await LMS.api.decideRevision(item.revisionId, 'approve', force ? { force: true } : {});
  } catch (err) {
    const found = err.data?.conflicts || [];
    if (err.status !== 409 || !found.length || force) throw err;
    const ok = await LMS.ui.confirm({ title: 'The live course changed', confirmText: 'Approve anyway', variant: 'warning', icon: 'bi-exclamation-triangle',
      message: `${found.map(c => LMS.esc(c.label)).join(', ')} changed after the instructor made these edits. Approving replaces the current live version.` });
    return ok ? approveItem(item, true) : null;
  }
}
const approvedText = (item) => item.kind === 'course' ? `“${LMS.esc(item.title)}” is now published.` : `The changes to “${LMS.esc(item.title)}” are now live.`;

/* ---- Dashboard ------------------------------------------------------------ */
function dashboard() {
  const $ = (id) => document.getElementById(id);
  // Phase 13: daily active users (signed in or studied that day, platform time) and real health checks
  const loadActivity = () => LMS.api.getAdminDashboard().then(d => {
    LMS.charts.line($('dauChart'), { labels: d.dailyActiveUsers.map(x => LMS.fmtDate(x.date, { month: 'short', day: 'numeric' })),
      values: d.dailyActiveUsers.map(x => x.users), unit: ' active users' });
  }).catch(() => { $('dauChart').innerHTML = LMS.ui.error(loadActivity); });
  const HEALTH = {
    operational: ['success', 'Operational'], degraded: ['warning', 'Degraded'], down: ['danger', 'Down'],
    external: ['muted', 'External'], not_configured: ['warning', 'Not configured']
  };
  const HEALTH_ICON = { api: 'bi-server', database: 'bi-database', video: 'bi-camera-video', email: 'bi-envelope' };
  $('healthUpdated').textContent = 'Checking…';
  const loadHealth = () => LMS.api.getHealth().then(h => {
    $('healthList').innerHTML = h.checks.map(c => {
      const [tone, label] = HEALTH[c.status] || ['muted', c.status];
      return `<div class="list-row" data-health="${LMS.esc(c.key)}"><span class="icon-box sm tone-${tone}"><i class="bi ${HEALTH_ICON[c.key] || 'bi-activity'}"></i></span><div class="flex-grow-1"><div class="title">${LMS.esc(c.name)}</div><div class="sub">${LMS.esc(c.detail)}</div></div>${LMS.ui.status(LMS.esc(label), tone)}</div>`;
    }).join('');
    $('healthUpdated').textContent = `Updated ${new Date().toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}`;
  }).catch(() => { $('healthList').innerHTML = LMS.ui.error(loadHealth); $('healthUpdated').textContent = ''; });

  const recent = $('recentUsers'), list = $('pendingList');
  let queue = [];
  recent.innerHTML = loadingRow(4, 'Loading…');

  const loadStats = () => Promise.all([LMS.api.getUserSummary(), LMS.api.getAdminCourses({ status: 'published', pageSize: 1 })])
    .then(([u, c]) => {
      $('statUsers').textContent = LMS.fmt(u.all);
      $('statUsersNote').innerHTML = `<i class="bi bi-shield-check"></i>${LMS.fmt(u.admin)} administrator${u.admin === 1 ? '' : 's'}`;
      $('statStudents').textContent = LMS.fmt(u.student);
      $('statStudentsNote').innerHTML = `<i class="bi bi-pie-chart"></i>${u.all ? Math.round(u.student / u.all * 100) : 0}% of all users`;
      $('statInstructors').textContent = LMS.fmt(u.instructor);
      $('statInstructorsNote').textContent = `${LMS.fmt(u.pendingInstructors)} awaiting approval`;
      $('statCourses').textContent = LMS.fmt(c.count);
    }).catch(() => {});
  const loadUsers = () => LMS.api.getUsers({ pageSize: 6, ordering: '-joined' }).then(page => {
    recent.innerHTML = page.results.map(u => `<tr>
      <td><div class="user-cell">${LMS.ui.avatar(u.name, 'sm', u.color)}<div><div class="name">${LMS.esc(u.name)}</div><div class="email">${LMS.esc(u.email)}</div></div></div></td>
      <td>${roleBadge(u)}</td>
      <td class="hide-mobile small text-muted">${LMS.fmtDate(u.joined)}</td>
      <td>${userStatus(u)}</td></tr>`).join('') || `<tr><td colspan="4" class="text-center text-muted small py-4">No users yet.</td></tr>`;
  }).catch(() => { recent.innerHTML = `<tr><td colspan="4">${LMS.ui.error(loadUsers)}</td></tr>`; });
  const loadQueue = () => LMS.api.getQueue().then(items => {
    queue = items;
    $('statCoursesNote').textContent = `${LMS.fmt(items.length)} pending review`;
    list.innerHTML = items.length ? items.slice(0, 5).map((c, i) => `<div class="list-row" data-i="${i}">
        <span class="icon-box sm tone-primary"><i class="bi ${LMS.esc(c.category?.icon || c.icon)}"></i></span>
        <div class="flex-grow-1 min-w-0"><div class="title text-truncate">${LMS.esc(c.title)}</div><div class="sub">${LMS.esc(c.instructor?.name || '')} · ${c.kind === 'revision' ? 'Changes to a published course' : `${LMS.fmt(c.lessons)} lessons`}</div></div>
        <div class="d-flex gap-1"><button class="btn btn-success btn-icon btn-sm" data-approve aria-label="Approve"><i class="bi bi-check-lg"></i></button>
        <a href="courses.html" class="btn btn-light btn-icon btn-sm" aria-label="Review details"><i class="bi bi-eye"></i></a></div></div>`).join('')
      : LMS.ui.empty({ icon: 'bi-check2-all', title: 'Queue is empty', text: 'All submitted courses have been reviewed.' });
  }).catch(() => { list.innerHTML = LMS.ui.error(loadQueue); });

  LMS.ready.then(() => { loadStats(); loadUsers(); loadQueue(); loadActivity(); loadHealth(); });
  list.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-approve]')) return;
    const item = queue[+e.target.closest('[data-i]').dataset.i];
    const what = item.kind === 'course' ? `“${LMS.esc(item.title)}” will be published in the course catalog.` : `The changes to “${LMS.esc(item.title)}” will go live.`;
    if (!await LMS.ui.confirm({ title: 'Approve and publish?', message: what, confirmText: 'Approve', variant: 'success', icon: 'bi-check2-circle' })) return;
    try {
      if (await approveItem(item)) LMS.ui.toast(approvedText(item), 'success', 'Approved');
    } catch (err) { toastError(err, 'Not approved'); }
    loadQueue(); loadStats(); refreshQueueBadge();
  });
}

/* ---- Users & instructors ------------------------------------------------- */
function users() {
  const $ = (id) => document.getElementById(id);
  const tbody = $('userTable'), search = $('userSearch'), statusFilter = $('statusFilter'), pager = $('tablePager'), info = $('tableInfo');
  const PAGE_SIZE = 8;
  let rows = [], page = 1, role = '';

  const rowHtml = (u) => `<tr data-id="${u.id}">
      <td><div class="user-cell">${LMS.ui.avatar(u.name, 'sm', u.color)}<div><div class="name">${LMS.esc(u.name)}${u.isMe ? ' <span class="small text-muted">(you)</span>' : ''}</div><div class="email">${LMS.esc(u.email)}</div></div></div></td>
      <td>${roleBadge(u)}</td>
      <td class="hide-mobile small">${LMS.fmt(u.courses)}</td>
      <td class="hide-mobile small text-muted">${LMS.fmtDate(u.joined)}</td>
      <td>${userStatus(u)}</td>
      <td class="text-end"><div class="dropdown">
        <button class="btn btn-light btn-icon btn-sm" data-bs-toggle="dropdown" aria-label="User actions"><i class="bi bi-three-dots"></i></button>
        <ul class="dropdown-menu dropdown-menu-end">
          <li><button class="dropdown-item" data-act="edit"><i class="bi bi-pencil me-2"></i>Edit user</button></li>
          <li><button class="dropdown-item" data-act="reset" ${u.status === 'suspended' ? 'disabled' : ''}><i class="bi bi-key me-2"></i>Send password reset</button></li>
          ${u.status === 'suspended' ? '<li><button class="dropdown-item" data-act="activate"><i class="bi bi-check-circle me-2"></i>Reactivate</button></li>'
            : `<li><button class="dropdown-item" data-act="suspend" ${u.isMe ? 'disabled' : ''}><i class="bi bi-slash-circle me-2"></i>Suspend</button></li>`}
          <li><hr class="dropdown-divider"></li>
          <li><button class="dropdown-item text-danger" data-act="delete" ${u.role === 'admin' || u.isMe ? 'disabled' : ''}><i class="bi bi-trash me-2"></i>Delete</button></li>
        </ul></div></td></tr>`;

  async function load(p = page) {
    page = p;
    tbody.innerHTML = loadingRow(6, 'Loading users…');
    const params = { page, pageSize: PAGE_SIZE, ordering: '-joined' };
    if (role) params.role = role;
    if (statusFilter.value) params.status = statusFilter.value.toLowerCase();
    if (search.value.trim()) params.search = search.value.trim();
    try {
      const data = await LMS.api.getUsers(params);
      rows = data.results;
      const pages = Math.max(1, Math.ceil(data.count / PAGE_SIZE));
      if (page > pages) return load(pages);
      tbody.innerHTML = rows.length ? rows.map(rowHtml).join('')
        : `<tr><td colspan="6">${LMS.ui.empty({ icon: 'bi-search', title: 'No users found', text: 'Try a different search or filter.' })}</td></tr>`;
      info.textContent = data.count ? `Showing ${(page - 1) * PAGE_SIZE + 1}–${Math.min(page * PAGE_SIZE, data.count)} of ${data.count}` : '';
      pager.innerHTML = data.count > PAGE_SIZE ? pagerHtml(page, pages) : '';
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.error(() => load())}</td></tr>`;
      if (err.status === 403) LMS.ui.toast(LMS.esc(err.message), 'error', 'No access');
    }
  }
  pager.addEventListener('click', (e) => {
    const a = e.target.closest('[data-p]'); if (!a) return;
    e.preventDefault();
    if (!a.parentElement.classList.contains('disabled')) load(+a.dataset.p);
  });
  search.addEventListener('input', debounce(() => load(1)));
  statusFilter.addEventListener('change', () => load(1));
  $('roleTabs').addEventListener('click', (e) => {
    const b = e.target.closest('[data-role-tab]'); if (!b) return;
    document.querySelectorAll('#roleTabs .nav-link').forEach(x => x.classList.toggle('active', x === b));
    role = b.dataset.roleTab.toLowerCase();
    load(1);
  });

  // Instructor applications
  const box = $('pendingInstructors');
  box.classList.add('d-none');
  let applications = [];
  const loadApplications = () => LMS.api.getApplications().then(list => {
    applications = list;
    box.classList.toggle('d-none', !list.length);
    box.innerHTML = `<div class="el-card-header"><div><h5>Instructor applications</h5><span class="small text-muted">${list.length} waiting for approval</span></div></div>
      <div class="el-card-body pt-3">${list.map(u => {
        const about = [u.expertise, u.yearsExperience != null ? `${u.yearsExperience} yrs experience` : ''].filter(Boolean).map(LMS.esc).join(', ');
        return `<div class="list-row" data-id="${u.id}">${LMS.ui.avatar(u.name, '', u.color)}
        <div class="flex-grow-1"><div class="title">${LMS.esc(u.name)}</div><div class="sub">${LMS.esc(u.email)} · Applied ${LMS.fmtDate(u.appliedAt)}${about ? ` · ${about}` : ''}</div>${u.headline ? `<div class="sub">${LMS.esc(u.headline)}</div>` : ''}</div>
        <button class="btn btn-light btn-sm" data-inst="decline">Decline</button><button class="btn btn-success btn-sm" data-inst="approve">Approve</button></div>`;
      }).join('')}</div>`;
  }).catch(() => box.classList.add('d-none'));
  box.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-inst]'); if (!b) return;
    const u = applications.find(x => x.id === +b.closest('[data-id]').dataset.id);
    try {
      if (b.dataset.inst === 'approve') {
        await LMS.api.decideApplication(u.id, 'approve');
        LMS.ui.toast(`${LMS.esc(u.name)} can now create courses.`, 'success', 'Instructor approved');
      } else if (await LMS.ui.confirm({ title: 'Decline application?', message: `${LMS.esc(u.name)} will be notified that their application was not approved. Their account stays open as a student account.`, confirmText: 'Decline' })) {
        await LMS.api.decideApplication(u.id, 'decline', {});
        LMS.ui.toast('Application declined.', 'info');
      } else return;
    } catch (err) { toastError(err, 'Not saved'); }
    loadApplications(); load();
  });

  // Add / edit modal
  const modal = new bootstrap.Modal('#userModal');
  const form = $('userForm');
  const fields = { name: '#uName', email: '#uEmail', role: '#uRole', status: '#uStatus' };
  let editing = null;
  const open = (u) => {
    editing = u || null;
    form.reset(); form.classList.remove('was-validated'); clearErrors(form);
    $('userModalTitle').textContent = u ? 'Edit user' : 'Add user';
    $('userSubmit').textContent = u ? 'Save changes' : 'Add user';
    $('inviteWrap').classList.toggle('d-none', !!u);
    form.uRole.disabled = form.uStatus.disabled = !!u?.isMe;  // the server also refuses changing your own role or status
    if (u) { form.uName.value = u.name; form.uEmail.value = u.email; form.uRole.value = u.role.charAt(0).toUpperCase() + u.role.slice(1); form.uStatus.value = STATUS_LABEL[u.status]; }
    modal.show();
  };
  $('addUserBtn').addEventListener('click', () => open());
  form.onValid = async () => {
    const btn = $('userSubmit');
    const data = { name: form.uName.value.trim(), email: form.uEmail.value.trim() };
    if (!editing?.isMe) Object.assign(data, { role: form.uRole.value.toLowerCase(), status: form.uStatus.value.toLowerCase() });
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      if (editing) {
        await LMS.api.updateUser(editing.id, data);
        LMS.ui.toast('User updated.', 'success', 'Saved');
      } else {
        await LMS.api.createUser({ ...data, invite: form.uInvite.checked });
        LMS.ui.toast(`${LMS.esc(data.name)} was added${form.uInvite.checked ? ' and invited by email' : ''}.`, 'success', 'User added');
      }
      modal.hide(); load(editing ? page : 1); loadApplications();
    } catch (err) {
      const shown = LMS.forms.showErrors(form, err, fields);
      if (!shown) toastError(err);
    } finally { LMS.ui.loading(btn, false); }
  };

  tbody.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-act]'); if (!b || b.disabled) return;
    const u = rows.find(x => x.id === +b.closest('tr').dataset.id);
    try {
      switch (b.dataset.act) {
        case 'edit': open(u); break;
        case 'reset':
          await LMS.api.sendUserReset(u.id);
          LMS.ui.toast(`A password reset link was sent to ${LMS.esc(u.email)}.`, 'info', 'Email sent');
          break;
        case 'activate':
          await LMS.api.updateUser(u.id, { status: 'active' });
          LMS.ui.toast(`${LMS.esc(u.name)} has been reactivated.`, 'success'); load(); loadApplications();
          break;
        case 'suspend':
          if (await LMS.ui.confirm({ title: 'Suspend user?', message: `${LMS.esc(u.name)} will be logged out and will not be able to log in until reactivated.`, confirmText: 'Suspend', icon: 'bi-slash-circle' })) {
            await LMS.api.updateUser(u.id, { status: 'suspended' });
            LMS.ui.toast(`${LMS.esc(u.name)} has been suspended.`, 'warning', 'User suspended'); load(); loadApplications();
          }
          break;
        case 'delete':
          if (await LMS.ui.confirm({ title: 'Delete user?', message: `${LMS.esc(u.name)}'s account will be deleted. If they have course history (enrollments, submissions, messages), it is kept and the account is anonymised instead. This cannot be undone.`, confirmText: 'Delete user', icon: 'bi-trash' })) {
            const res = await LMS.api.deleteUser(u.id);
            LMS.ui.toast(res.result === 'anonymised' ? 'The account was anonymised; course history was kept.' : 'User deleted.', 'success');
            load(); loadApplications();
          }
          break;
      }
    } catch (err) { toastError(err, 'Action not possible'); }
  });

  LMS.ready.then(() => {
    load(1); loadApplications();
    if (location.hash === '#add') open();
  });
}

/* ---- Courses, approvals & categories ---------------------------------------- */
const COURSE_STATUS = { published: 'Published', draft: 'Draft', pending: 'In review', rejected: 'Changes requested', archived: 'Archived' };
const REVISION_THUMB = /^\/api\/v1\/manage\/courses\/\d+\/revision-thumbnail\/$/;
const shownValue = (v) => v == null || v === '' ? '<span class="text-muted">—</span>'
  : Array.isArray(v) ? (v.length ? v.map(x => `• ${LMS.esc(x)}`).join('<br>') : '<span class="text-muted">—</span>')
  : LMS.esc(v);

/** Read-only review of a queued item, built like LMS.ui.confirm. Resolves 'approve', 'reject' or null. */
function reviewModal(r) {
  return new Promise(resolve => {
    const el = document.createElement('div');
    el.className = 'modal fade';
    el.tabIndex = -1;
    el.id = 'reviewModal';
    const meta = `${LMS.esc(r.instructor?.name || '')} · ${LMS.esc(r.category?.name || '')} · ${LMS.esc(r.level)} · ${r.price ? '$' + r.price : 'Free'}`;
    const curriculum = (r.curriculum || []).map((m, i) => `<div class="small fw-semibold mt-2">Module ${i + 1}: ${LMS.esc(m.title)}</div>
        ${m.lessons.map(l => `<div class="small text-muted ps-3">• ${LMS.esc(l.title)} <span class="small-xs">(${LMS.esc(l.type)}${l.duration ? ', ' + LMS.esc(l.duration) : ''}${l.isPreview ? ', preview' : ''})</span></div>`).join('')}`).join('')
      || '<div class="small text-muted">No modules.</div>';
    let body;
    if (r.kind === 'revision') {
      const conflicts = r.conflicts?.length ? `<div class="alert alert-warning small"><i class="bi bi-exclamation-triangle me-1"></i>Changed on the live course after these edits were made: ${r.conflicts.map(c => LMS.esc(c.label)).join(', ')}.</div>` : '';
      const fields = (r.fields || []).map(f => `<tr><td class="small fw-semibold">${LMS.esc(f.label)}</td>
          <td class="small">${shownValue(f.before)}</td>
          <td class="small">${f.field === 'thumbnail' ? (REVISION_THUMB.test(f.after || '') ? `<a href="${f.after}" target="_blank" rel="noopener">View new image</a>` : 'Image removed') : shownValue(f.after)}</td></tr>`).join('');
      const lessons = (r.curriculumChanges || []).map(c => `<div class="small"><span class="badge-soft tone-${c.change === 'added' ? 'success' : c.change === 'removed' ? 'danger' : 'warning'} me-1">${LMS.esc(c.change)}</span>${LMS.esc(c.what)}: ${LMS.esc(c.title)}${c.detail ? ` <span class="text-muted">— ${LMS.esc(c.detail)}</span>` : ''}</div>`).join('');
      body = `${conflicts}<p class="small text-muted mb-3">Proposed changes to a published course. Students keep seeing the current version until you approve.</p>
        ${fields ? `<div class="table-responsive"><table class="table table-sm"><thead><tr><th>Field</th><th>Now</th><th>Proposed</th></tr></thead><tbody>${fields}</tbody></table></div>` : ''}
        ${lessons ? `<h6 class="mt-3">Curriculum changes</h6>${lessons}` : ''}`;
    } else {
      body = `${r.subtitle ? `<p class="mb-2">${LMS.esc(r.subtitle)}</p>` : ''}
        ${r.description ? `<p class="small text-muted" style="white-space:pre-line">${LMS.esc(r.description)}</p>` : ''}
        ${r.objectives?.length ? `<h6 class="mt-3">What students will learn</h6><div class="small">${shownValue(r.objectives)}</div>` : ''}
        ${r.requirements?.length ? `<h6 class="mt-3">Requirements</h6><div class="small">${shownValue(r.requirements)}</div>` : ''}
        <h6 class="mt-3">Curriculum</h6>${curriculum}`;
    }
    el.innerHTML = `<div class="modal-dialog modal-dialog-centered modal-dialog-scrollable modal-lg"><div class="modal-content">
        <div class="modal-header"><div><h5 class="modal-title">${LMS.esc(r.title)}</h5><div class="small text-muted">${meta}</div></div><button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>
        <div class="modal-body">${body}</div>
        <div class="modal-footer"><button class="btn btn-light" data-bs-dismiss="modal">Close</button>
          <button class="btn btn-outline-danger" data-decide="reject">Reject</button><button class="btn btn-success" data-decide="approve">Approve</button></div>
      </div></div>`;
    document.body.appendChild(el);
    const modal = new bootstrap.Modal(el);
    let choice = null;
    el.addEventListener('click', (e) => { const b = e.target.closest('[data-decide]'); if (b) { choice = b.dataset.decide; modal.hide(); } });
    el.addEventListener('hidden.bs.modal', () => { el.remove(); resolve(choice); });
    modal.show();
  });
}

function courses() {
  const $ = (id) => document.getElementById(id);
  // Approval queue: new courses and changes to published courses
  const grid = $('approvalGrid');
  let queue = [], rejecting = null;
  const renderQueue = () => {
    $('queueCount').textContent = queue.length;
    grid.innerHTML = queue.length ? queue.map((c, i) => `<div class="col-md-6 col-xl-4" data-i="${i}"><article class="el-card course-card">
        <div class="thumb ${LMS.esc(c.color)}" style="${LMS.ui.thumbImage(c).replace(/^;/, '')}"><i class="bi ${LMS.esc(c.icon)}"></i><span class="thumb-label">${LMS.esc(c.category?.name || '')}</span></div>
        <div class="course-body">
          <div class="mb-2">${c.kind === 'revision' ? LMS.ui.status('Changes to review', 'warning') : LMS.ui.status('Pending review', 'warning')}</div>
          <h3 class="course-title">${LMS.esc(c.title)}</h3>
          <div class="d-flex align-items-center gap-2 small text-muted mb-2">${LMS.ui.avatar(c.instructor?.name || '', 'sm', c.instructor?.color)}${LMS.esc(c.instructor?.name || '')}</div>
          <div class="course-meta mb-3">${c.kind === 'revision' ? `<span><i class="bi bi-pencil-square"></i>${c.changes.map(LMS.esc).join(', ') || 'Changes'}</span>` : `<span><i class="bi bi-play-circle"></i>${LMS.fmt(c.lessons)} lessons</span>`}<span><i class="bi bi-calendar"></i>Submitted ${c.submittedAt ? LMS.fmtDate(c.submittedAt, { month: 'short', day: 'numeric' }) : '—'}</span></div>
          <div class="d-flex gap-2 mt-auto">
            <button class="btn btn-light btn-sm flex-fill" data-q="preview"><i class="bi bi-eye me-1"></i>${c.kind === 'revision' ? 'Review' : 'Preview'}</button>
            <button class="btn btn-outline-danger btn-sm flex-fill" data-q="reject">Reject</button>
            <button class="btn btn-success btn-sm flex-fill" data-q="approve">Approve</button>
          </div>
        </div></article></div>`).join('')
      : `<div class="col-12"><div class="el-card">${LMS.ui.empty({ icon: 'bi-check2-all', title: 'No courses waiting', text: 'New courses and changes to published courses will appear here.' })}</div></div>`;
  };
  const loadQueue = () => LMS.api.getQueue().then(items => { queue = items; renderQueue(); refreshQueueBadge(); })
    .catch(() => { grid.innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.error(loadQueue)}</div></div>`; });

  const approve = async (item) => {
    try {
      if (await approveItem(item)) LMS.ui.toast(approvedText(item), 'success', item.kind === 'course' ? 'Course approved' : 'Changes approved');
    } catch (err) { toastError(err, 'Not approved'); }
    loadQueue(); loadAll();
  };
  const openReject = (item) => {
    rejecting = item;
    $('rejectCourse').textContent = `${item.kind === 'revision' ? 'Changes to' : 'Course'}: ${item.title} — by ${item.instructor?.name || ''}`;
    $('rejectForm').reset();
    $('rejectForm').classList.remove('was-validated'); clearErrors($('rejectForm'));
    bootstrap.Modal.getOrCreateInstance('#rejectModal').show();
  };
  grid.addEventListener('click', async (e) => {
    const b = e.target.closest('[data-q]'); if (!b) return;
    const item = queue[+b.closest('[data-i]').dataset.i];
    if (b.dataset.q === 'preview') {
      let review;
      try { review = await LMS.api.getCourseReview(item.courseId); } catch (err) { toastError(err, 'Not available'); return; }
      const choice = await reviewModal({ ...review, curriculumChanges: review.kind === 'revision' ? review.curriculum : null,
        curriculum: review.kind === 'revision' ? [] : review.curriculum });
      if (choice === 'approve') approve(item);
      else if (choice === 'reject') openReject(item);
      return;
    }
    if (b.dataset.q === 'approve') {
      const what = item.kind === 'course' ? `“${LMS.esc(item.title)}” will be visible in the public catalog.` : `The changes to “${LMS.esc(item.title)}” will go live for students.`;
      if (await LMS.ui.confirm({ title: 'Approve and publish?', message: what, confirmText: 'Approve', variant: 'success', icon: 'bi-check2-circle' })) approve(item);
      return;
    }
    openReject(item);
  });
  $('rejectForm').onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    const body = { reason: $('rjReason').value, message: $('rjNote').value.trim() };
    LMS.ui.loading(btn, true, 'Sending...');
    try {
      if (rejecting.kind === 'course') await LMS.api.decideCourse(rejecting.courseId, 'reject', body);
      else await LMS.api.decideRevision(rejecting.revisionId, 'reject', body);
      bootstrap.Modal.getInstance('#rejectModal').hide();
      LMS.ui.toast(`Feedback was sent to ${LMS.esc(rejecting.instructor?.name || 'the instructor')}.`, 'info', 'Changes requested');
      loadQueue(); loadAll();
    } catch (err) {
      if (!LMS.forms.showErrors(form, err, { reason: '#rjReason', message: '#rjNote' })) toastError(err, 'Not sent');
    } finally { LMS.ui.loading(btn, false); }
  };

  // All courses (every status except archived), filtered and paged in the browser
  const catFilter = $('catFilter'), tbody = $('allCourses');
  let all = [], table = null;
  const fetchAll = async () => {
    const out = [];
    for (let page = 1; ; page++) {
      const data = await LMS.api.getAdminCourses({ page, pageSize: 100 });
      out.push(...data.results.filter(c => c.status !== 'archived'));
      if (!data.next) return out;
    }
  };
  const courseRow = (c) => `<tr data-id="${c.id}">
      <td><div class="d-flex align-items-center gap-3"><div class="thumb sm ${LMS.esc(c.color)}" style="width:56px${LMS.ui.thumbImage(c)}"><i class="bi ${LMS.esc(c.icon)}"></i></div><div class="min-w-0"><div class="fw-semibold small text-truncate" style="max-width:280px">${LMS.esc(c.title)}</div><div class="small-xs text-muted">${LMS.esc(c.categoryName)} · ${LMS.esc(c.level)}${c.status !== 'published' ? ` · ${COURSE_STATUS[c.status] || LMS.esc(c.status)}` : ''}</div></div></div></td>
      <td class="hide-mobile small">${LMS.esc(c.instructorInfo?.name || '')}</td>
      <td class="small">${LMS.fmt(c.students)}</td>
      <td class="hide-mobile small">${c.rating != null ? `<i class="bi bi-star-fill text-warning me-1"></i>${LMS.ui.ratingText(c.rating)}` : '—'}</td>
      <td><div class="form-check form-switch m-0"><input class="form-check-input" type="checkbox" role="switch" data-feature ${c.featured ? 'checked' : ''} ${c.status !== 'published' ? 'disabled title="Only published courses can be featured"' : ''} aria-label="Featured on home page"></div></td>
      <td class="text-end text-nowrap"><a href="../course-details.html?id=${c.id}" class="btn btn-light btn-icon btn-sm" aria-label="View course"><i class="bi bi-eye"></i></a>
        <button class="btn btn-light btn-icon btn-sm text-danger" data-remove aria-label="Remove course"><i class="bi bi-trash"></i></button></td></tr>`;
  const loadAll = () => fetchAll().then(list => {
    all = list;
    if (table) table.refresh();
    else table = LMS.table.create({
      rows: () => all, tbody, search: $('courseSearch'),
      filters: [{ el: catFilter, key: 'category' }],
      info: $('tableInfo'), pager: $('tablePager'), pageSize: 7, render: courseRow
    });
  }).catch(() => { tbody.innerHTML = `<tr><td colspan="6">${LMS.ui.error(loadAll)}</td></tr>`; });
  tbody.addEventListener('change', async (e) => {
    if (!e.target.matches('[data-feature]')) return;
    const sw = e.target, c = all.find(x => x.id === +sw.closest('tr').dataset.id);
    try {
      await LMS.api.decideCourse(c.id, sw.checked ? 'feature' : 'unfeature');
      c.featured = sw.checked;
      LMS.ui.toast(`“${LMS.esc(c.title)}” ${c.featured ? 'will be featured' : 'is no longer featured'} on the home page.`, 'info', 'Featured courses');
    } catch (err) { sw.checked = !sw.checked; toastError(err); }
  });
  tbody.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-remove]')) return;
    const c = all.find(x => x.id === +e.target.closest('tr').dataset.id);
    const who = c.students ? ` ${LMS.fmt(c.students)} enrolled student${c.students === 1 ? '' : 's'} will be notified and keep their progress.` : '';
    if (!await LMS.ui.confirm({ title: 'Remove course?', message: `“${LMS.esc(c.title)}” will be archived and removed from the catalog.${who}`, confirmText: 'Remove course', icon: 'bi-trash' })) return;
    try {
      await LMS.api.decideCourse(c.id, 'archive');
      LMS.ui.toast('Course archived and removed from the catalog.', 'success');
      loadAll(); loadQueue(); loadCats();
    } catch (err) { toastError(err, 'Not removed'); }
  });

  // Categories
  let cats = [], editingCat = null;
  const catModal = new bootstrap.Modal('#catModal');
  const catForm = $('catForm');
  const renderCats = () => {
    $('categoryGrid').innerHTML = cats.map((c, i) => `
      <div class="col-sm-6 col-xl-3"><div class="el-card el-card-body h-100" data-i="${i}">
        <div class="d-flex justify-content-between align-items-start mb-3"><span class="icon-box tone-primary"><i class="bi ${LMS.esc(c.icon)}"></i></span>
          <div class="dropdown"><button class="btn btn-light btn-icon btn-sm" data-bs-toggle="dropdown" aria-label="Category actions"><i class="bi bi-three-dots"></i></button>
            <ul class="dropdown-menu dropdown-menu-end"><li><button class="dropdown-item" data-cat="edit"><i class="bi bi-pencil me-2"></i>Edit</button></li><li><button class="dropdown-item text-danger" data-cat="delete"><i class="bi bi-trash me-2"></i>Delete</button></li></ul></div></div>
        <h6 class="mb-1">${LMS.esc(c.name)}</h6><div class="small text-muted">${LMS.fmt(c.courses)} course${c.courses === 1 ? '' : 's'}</div>
      </div></div>`).join('');
    const chosen = catFilter.value;
    catFilter.innerHTML = '<option value="">All categories</option>' + cats.map(c => `<option value="${LMS.esc(c.id)}">${LMS.esc(c.name)}</option>`).join('');
    catFilter.value = chosen;
  };
  const loadCats = () => LMS.api.getAdminCategories().then(list => { cats = list; renderCats(); })
    .catch(() => { $('categoryGrid').innerHTML = `<div class="col-12"><div class="el-card">${LMS.ui.error(loadCats)}</div></div>`; });
  const ensureIcon = (icon) => {  // a category may use an icon that is not in the select yet
    if (icon && ![...catForm.catIcon.options].some(o => o.value === icon)) catForm.catIcon.add(new Option(icon, icon));
  };
  $('addCategory').addEventListener('click', () => {
    editingCat = null; catForm.reset(); catForm.classList.remove('was-validated'); clearErrors(catForm);
    $('catTitle').textContent = 'Add category'; catModal.show();
  });
  $('categoryGrid').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-cat]'); if (!b) return;
    const c = cats[+b.closest('[data-i]').dataset.i];
    if (b.dataset.cat === 'edit') {
      editingCat = c; catForm.classList.remove('was-validated'); clearErrors(catForm);
      catForm.catName.value = c.name; catForm.catNameSo.value = c.nameSo || ''; ensureIcon(c.icon); catForm.catIcon.value = c.icon;
      $('catTitle').textContent = 'Edit category'; catModal.show();
    } else if (c.courses > 0) {
      LMS.ui.toast(`“${LMS.esc(c.name)}” still has ${c.courses} course${c.courses === 1 ? '' : 's'}. Move them to another category first.`, 'error', 'Cannot delete');
    } else if (await LMS.ui.confirm({ title: 'Delete category?', message: `“${LMS.esc(c.name)}” will be removed.`, confirmText: 'Delete' })) {
      try { await LMS.api.deleteCategory(c.id); LMS.ui.toast('Category deleted.', 'success'); loadCats(); }
      catch (err) { toastError(err, 'Cannot delete'); }
    }
  });
  catForm.onValid = async (f) => {
    const btn = f.querySelector('[type="submit"]');
    const body = { name: f.catName.value.trim(), nameSo: f.catNameSo.value.trim(), icon: f.catIcon.value };
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      if (editingCat) await LMS.api.updateCategory(editingCat.id, body); else await LMS.api.createCategory(body);
      catModal.hide(); loadCats();
      LMS.ui.toast(editingCat ? 'Category updated.' : 'Category created.', 'success');
    } catch (err) {
      if (!LMS.forms.showErrors(f, err, { name: '#catName', nameSo: '#catNameSo', icon: '#catIcon' })) toastError(err);
    } finally { LMS.ui.loading(btn, false); }
  };

  LMS.ready.then(() => { loadQueue(); loadAll(); loadCats(); });
}

/* ---- Reports ----------------------------------------------------------------- */
function reports() {
  // Phase 13: /admin/reports/?months=. Revenue = real payments only (none yet → $0, §4.9); simulated
  // purchases are reported apart (tile tooltip, CSV column "Simulated sales (not revenue)").
  const $ = (id) => document.getElementById(id);
  ['rpUsers', 'rpEnroll', 'rpCerts', 'rpRevenue'].forEach(id => { $(id).textContent = '—'; });
  const money = (v) => '$' + LMS.fmtK(v);
  const draw = (d) => {
    const labels = d.perMonth.map(m => LMS.fmtDate(m.month, { month: 'short' }));
    $('rpUsers').textContent = LMS.fmt(d.totals.users);
    $('rpEnroll').textContent = LMS.fmt(d.totals.enrollments);
    $('rpCerts').textContent = LMS.fmt(d.totals.certificates);
    $('rpRevenue').textContent = money(d.totals.revenue);
    $('rpRevenue').title = `Real revenue from payments. Simulated purchases (not revenue): $${LMS.fmt(d.totals.simulatedSales)} in ${d.totals.simulatedSalesCount} enrollment${d.totals.simulatedSalesCount === 1 ? '' : 's'}.`;
    LMS.charts.line($('rpUserChart'), { labels, values: d.perMonth.map(m => m.users), unit: ' new users' });
    LMS.charts.bar($('rpRevenueChart'), { labels, values: d.perMonth.map(m => m.revenue), format: money });
    const cats = d.categories.filter(c => c.enrollments > 0);
    if (cats.length) LMS.charts.hbars($('rpCategories'), cats.map(c => ({ label: c.name, value: c.percent })), { format: v => v + '%' });
    else $('rpCategories').innerHTML = LMS.ui.empty({ icon: 'bi-pie-chart', title: 'No enrollments in this period' });
    $('rpTop').innerHTML = d.topCourses.length ? d.topCourses.map((c, i) => `<tr><td class="small text-muted">${i + 1}</td>
      <td><div class="fw-semibold small text-truncate" style="max-width:280px">${LMS.esc(c.title)}</div><div class="small-xs text-muted">${LMS.esc(c.instructor)}</div></td>
      <td class="small">${LMS.fmt(c.students)}</td><td class="hide-mobile small">${c.rating == null ? '—' : `<i class="bi bi-star-fill text-warning me-1"></i>${c.rating.toFixed(1)}`}</td>
      <td class="small fw-semibold" ${c.price ? `title="Simulated purchases (not revenue): $${LMS.fmt(c.simulatedSales)}"` : ''}>${c.price ? money(c.revenue) : 'Free'}</td></tr>`).join('')
      : `<tr><td colspan="5" class="small text-muted">No published courses yet.</td></tr>`;
  };
  const load = () => LMS.api.getReports($('rpRange').value).then(draw)
    .catch(() => { $('rpTop').innerHTML = `<tr><td colspan="5">${LMS.ui.error(load)}</td></tr>`; });
  LMS.ready.then(load);
  $('rpRange').addEventListener('change', load);
  $('rpCsv').addEventListener('click', () => {
    LMS.api.download(`/admin/reports/export.csv?months=${encodeURIComponent($('rpRange').value)}`, 'edunova-report.csv');
    LMS.ui.toast('edunova-report.csv has been downloaded.', 'success', 'Export complete');
  });
}


/* ---- Settings ------------------------------------------------------------------ */
/* Every control that has a server setting is loaded from and saved to /api/v1/admin/settings/
   (each change is audited on the server). Phase 14: logo upload, test email, clear cache and
   database backups (kept on the server, never downloadable). */
function settings() {
  const $ = (id) => document.getElementById(id);
  const byLabel = (label) => document.querySelector(`[aria-label="${label}"]`);
  const SWITCHES = {
    'Student sign-ups': 'allowStudentSignups', 'Instructor approval': 'instructorApprovalRequired',
    'Course approval': 'courseApprovalRequired', 'Auto certificates': 'autoIssueCertificates',
    'Q&A': 'qaEnabled', 'Login lockout': 'loginLockoutEnabled', 'Email verification': 'requireEmailVerification'
  };
  const NOT_YET = ['2FA for staff'];  // decision D6: shown off and locked (email verification exists since Phase 14)
  const NUMBERS = { 'Default pass mark': 'defaultPassMark', 'Late penalty': 'latePenaltyPercent', 'Minimum password length': 'minPasswordLength' };
  // The selects show the same labels as the server's choices; give each option the server's value.
  const OPTION_VALUES = {
    sTz: { 'Africa/Mogadishu (EAT, UTC+3)': 'Africa/Mogadishu', 'Africa/Nairobi (EAT, UTC+3)': 'Africa/Nairobi', 'UTC': 'UTC' },
    sCurrency: { 'USD ($)': 'USD', 'SOS (Sh.So.)': 'SOS', 'KES (KSh)': 'KES' }
  };
  Object.entries(OPTION_VALUES).forEach(([id, map]) => [...$(id).options].forEach(o => { o.value = map[o.text.trim()] || o.text; }));
  const timeout = byLabel('Session timeout');
  const TIMEOUTS = { '30 minutes': 30, '2 hours': 120, '8 hours': 480, '30 days': 43200 };
  [...timeout.options].forEach(o => { o.value = TIMEOUTS[o.text.trim()]; });
  const domains = byLabel('Allowed email domains');
  const mm = $('maintenance');
  let current = {};

  const controls = () => [...document.querySelectorAll('[data-setting]:not([data-setting="2FA for staff"]), #maintenance, #sName, #sEmail, #sLang, #sTz, #sCurrency, #sDesc, #smtpHost, #smtpPort, #smtpUser, #smtpFrom, [type="submit"]'),
    domains, timeout, ...Object.keys(NUMBERS).map(byLabel)];
  const fill = (s) => {
    current = s;
    $('sName').value = s.siteName; $('sEmail').value = s.supportEmail; $('sLang').value = s.defaultLanguage;
    $('sTz').value = s.timezone; $('sCurrency').value = s.currency; $('sDesc').value = s.seoDescription;
    document.querySelectorAll('[data-setting]').forEach(sw => {
      const key = SWITCHES[sw.dataset.setting];
      if (key) sw.checked = !!s[key];
    });
    Object.entries(NUMBERS).forEach(([label, key]) => { byLabel(label).value = s[key]; });
    domains.value = (s.allowedEmailDomains || []).join(', ');
    timeout.value = String(s.sessionTimeoutMinutes);
    $('smtpHost').value = s.smtpHost; $('smtpPort').value = s.smtpPort; $('smtpUser').value = s.smtpUsername; $('smtpFrom').value = s.smtpFromName;
    mm.checked = !!s.maintenanceMode;
  };
  /** Save some settings; on failure show the server's message and put the saved values back. */
  const save = async (body, success) => {
    try {
      fill(await LMS.api.saveSettings(body));
      if (success) LMS.ui.toast(success, 'success', 'Setting saved');
      return true;
    } catch (err) {
      const first = Object.values(err.errors || {})[0];
      LMS.ui.toast(LMS.esc([].concat(first || err.message)[0]), 'error', 'Not saved');
      fill(current);
      return false;
    }
  };

  // Not available yet: keep the controls visible, off and locked, with the reason.
  NOT_YET.forEach(name => {
    const sw = document.querySelector(`[data-setting="${name}"]`);
    sw.checked = false; sw.disabled = true; sw.title = 'Not available yet';
    sw.closest('.toggle-row').querySelector('.small.text-muted').textContent += ' Not available yet.';
  });
  byLabel('Minimum password length').min = 8;  // U22: the server minimum is 8 (range 8–32)
  // U25: the penalty is applied once per late submission (never per day, never again on regrading).
  byLabel('Late penalty').closest('.toggle-row').querySelector('.small.text-muted').textContent = 'Applied once to a late submission (not per day).';
  const verifyHint = document.querySelector('[data-setting="Email verification"]').closest('.toggle-row').querySelector('.small.text-muted');
  verifyHint.textContent = 'Students and instructors must confirm their email before logging in (administrators are never blocked).';

  // --- Phase 14: logo, test email, clear cache, backups -------------------------------------------------------------
  const logo = $('sLogo');
  logo.setAttribute('accept', 'image/jpeg,image/png,image/webp');
  const logoNote = document.createElement('div');
  logoNote.className = 'form-text';
  logo.parentElement.appendChild(logoNote);
  const renderLogo = (url) => {
    const safe = LMS.safeMedia(url);
    logoNote.innerHTML = safe ? `<span class="d-inline-block align-middle me-2 rounded" style="width:28px;height:28px;background:#fff center / contain no-repeat url('${safe}')"></span>Current logo · <a href="#" data-remove-logo>Remove</a>`
      : 'JPEG, PNG or WebP, up to 2 MB. Shown next to the platform name.';
  };
  logo.addEventListener('change', async () => {
    const f = logo.files[0]; logo.value = '';
    if (!f) return;
    try { const s = await LMS.api.uploadLogo(f); renderLogo(s.logoUrl); LMS.ui.toast('Logo updated. It appears on every page after reloading.', 'success', 'Setting saved'); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Logo not uploaded'); }
  });
  logoNote.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-remove-logo]')) return;
    e.preventDefault();
    try { await LMS.api.removeLogo(); renderLogo(null); LMS.ui.toast('Logo removed.', 'info', 'Setting saved'); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Logo not removed'); }
  });
  const action = (btn, call, busy) => btn.addEventListener('click', async () => {
    LMS.ui.loading(btn, true, busy);
    try { await call(); } finally { LMS.ui.loading(btn, false); }
  });
  action($('testEmail'), async () => {
    try { const r = await LMS.api.sendTestEmail(); LMS.ui.toast(LMS.esc(r.detail), r.mode === 'smtp' ? 'success' : 'info', 'Test email'); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Test email not sent'); }
  }, 'Sending...');
  action($('clearCache'), async () => {
    try { const r = await LMS.api.clearCache(); LMS.ui.toast(LMS.esc(r.detail), 'success', 'Cache cleared'); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Cache not cleared'); }
  }, 'Clearing...');
  const backupText = $('backupNow').closest('.toggle-row').querySelector('.small.text-muted');
  const fmtSize = (b) => b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`;
  const renderBackups = (d) => {
    if (!d.available) { backupText.textContent = 'Backups from this page work with SQLite only.'; $('backupNow').disabled = true; return; }
    backupText.textContent = d.last
      ? `Last backup: ${LMS.fmtDate(d.last.createdAt, { month: 'short', day: 'numeric', year: 'numeric', hour: 'numeric', minute: '2-digit' })} (${fmtSize(d.last.size)}). Kept on the server; the newest ${d.keep} are kept.`
      : 'No backup yet. Backups are kept on the server, never downloadable.';
  };
  const loadBackups = () => LMS.api.getBackups().then(renderBackups).catch(() => { backupText.textContent = 'Backup status could not be loaded.'; });
  action($('backupNow'), async () => {
    try { const r = await LMS.api.createBackup(); LMS.ui.toast(`${LMS.esc(r.backup.name)} (${fmtSize(r.backup.size)}) saved on the server.`, 'success', 'Backup created'); await loadBackups(); }
    catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Backup failed'); }
  }, 'Backing up...');

  controls().forEach(el => { el.disabled = true; });
  LMS.ready.then(() => LMS.api.getSettings()).then(s => {
    fill(s);
    renderLogo(s.logoUrl);
    loadBackups();
    controls().forEach(el => { el.disabled = false; });
  }).catch(err => LMS.ui.toast(LMS.esc(err.message), 'error', 'Settings not loaded'));

  document.querySelectorAll('[data-setting]').forEach(sw => {
    const key = SWITCHES[sw.dataset.setting];
    if (key) sw.addEventListener('change', () => save({ [key]: sw.checked }, `${LMS.esc(sw.dataset.setting)} ${sw.checked ? 'enabled' : 'disabled'}.`));
  });
  Object.entries(NUMBERS).forEach(([label, key]) => byLabel(label).addEventListener('change', (e) => {
    const n = Number(e.target.value);
    if (e.target.value === '' || !Number.isInteger(n)) { fill(current); LMS.ui.toast('Enter a whole number.', 'error', 'Not saved'); return; }
    save({ [key]: n }, `${LMS.esc(label)} set to ${n}${label === 'Minimum password length' ? ' characters' : '%'}.`);
  }));
  domains.addEventListener('change', () => {
    const list = domains.value.split(/[\s,;]+/).map(d => d.trim()).filter(Boolean);
    save({ allowedEmailDomains: list }, list.length ? 'Allowed email domains updated.' : 'Any email domain can sign up.');
  });
  timeout.addEventListener('change', () => save({ sessionTimeoutMinutes: +timeout.value }, `Session timeout set to ${LMS.esc(timeout.selectedOptions[0].text)}.`));
  $('sLang').addEventListener('change', (e) => save({ defaultLanguage: e.target.value }, `Default language set to ${LMS.esc(e.target.selectedOptions[0].text)}.`));

  const generalForm = $('sName').closest('form'), emailForm = $('smtpHost').closest('form');
  const submitForm = (form, body, fields, success) => async () => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      fill(await LMS.api.saveSettings(body()));
      LMS.ui.toast(success, 'success');
    } catch (err) {
      if (!LMS.forms.showErrors(form, err, fields)) LMS.ui.toast(LMS.esc(err.message), 'error', 'Not saved');
    } finally { LMS.ui.loading(btn, false); }
  };
  generalForm.onValid = submitForm(generalForm, () => ({
    siteName: $('sName').value.trim(), supportEmail: $('sEmail').value.trim(), defaultLanguage: $('sLang').value,
    timezone: $('sTz').value, currency: $('sCurrency').value, seoDescription: $('sDesc').value.trim()
  }), { siteName: '#sName', supportEmail: '#sEmail', seoDescription: '#sDesc' }, 'General settings saved.');
  emailForm.onValid = submitForm(emailForm, () => ({
    smtpHost: $('smtpHost').value.trim(), smtpPort: +$('smtpPort').value, smtpUsername: $('smtpUser').value.trim(), smtpFromName: $('smtpFrom').value.trim()
  }), { smtpHost: '#smtpHost', smtpPort: '#smtpPort', smtpUsername: '#smtpUser', smtpFromName: '#smtpFrom' }, 'Email settings saved.');

  mm.addEventListener('change', async () => {
    if (!mm.checked) {
      if (await save({ maintenanceMode: false })) LMS.ui.toast('Maintenance mode is off. The platform is live.', 'success');
      return;
    }
    const ok = await LMS.ui.confirm({ title: 'Enable maintenance mode?', message: 'Students and instructors will be logged out and see a maintenance page until you turn this off. Administrators keep access.', confirmText: 'Enable', icon: 'bi-tools' });
    if (!ok) { mm.checked = false; return; }
    if (await save({ maintenanceMode: true })) LMS.ui.toast('Maintenance mode is on. Only admins can access the platform.', 'warning', 'Maintenance mode');
  });
}

/* ---- Audit log (Phase 11, D8 page) ----------------------------------------------- */
function auditLog() {
  const $ = (id) => document.getElementById(id);
  const tbody = $('auditTable'), search = $('auditSearch'), outcome = $('auditOutcome'), pager = $('tablePager'), info = $('tableInfo');
  const PAGE_SIZE = 20;
  let rows = [], page = 1;
  const actionText = (a) => a.replace(/[._]/g, ' ').replace(/^\w/, ch => ch.toUpperCase());
  const rowHtml = (r, i) => `<tr data-i="${i}" style="cursor:pointer" title="Show details">
      <td class="small text-nowrap">${LMS.fmtDate(r.createdAt)}<div class="small-xs text-muted">${new Date(r.createdAt).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit' })}</div></td>
      <td class="small"><div class="text-truncate" style="max-width:220px">${LMS.esc(r.actorEmail || 'System')}</div>${r.actorRole ? `<div class="small-xs text-muted">${LMS.esc(r.actorRole)}</div>` : ''}</td>
      <td class="small">${LMS.esc(actionText(r.action))}</td>
      <td class="hide-mobile small"><div class="text-truncate" style="max-width:260px">${LMS.esc(r.targetRepr || r.targetType || '—')}</div></td>
      <td>${LMS.ui.status(r.outcome === 'success' ? 'Success' : 'Failure', r.outcome === 'success' ? 'success' : 'danger')}</td></tr>`;
  const detailHtml = (r) => `<tr class="audit-detail"><td colspan="5" class="small bg-light">
      <div><strong>Action:</strong> ${LMS.esc(r.action)}</div>
      ${r.targetType ? `<div><strong>Target:</strong> ${LMS.esc(r.targetType)} #${LMS.esc(r.targetId)}</div>` : ''}
      ${r.ipAddress ? `<div><strong>IP address:</strong> ${LMS.esc(r.ipAddress)}</div>` : ''}
      ${r.userAgent ? `<div class="text-truncate"><strong>Browser:</strong> ${LMS.esc(r.userAgent)}</div>` : ''}
      ${r.metadata && Object.keys(r.metadata).length ? `<pre class="small mb-0 mt-2" style="white-space:pre-wrap">${LMS.esc(JSON.stringify(r.metadata, null, 2))}</pre>` : ''}
    </td></tr>`;

  async function load(p = page) {
    page = p;
    tbody.innerHTML = loadingRow(5, 'Loading the audit log…');
    const params = { page, pageSize: PAGE_SIZE };
    if (outcome.value) params.outcome = outcome.value;
    if (search.value.trim()) params.search = search.value.trim();
    try {
      const data = await LMS.api.getAuditLog(params);
      rows = data.results;
      const pages = Math.max(1, Math.ceil(data.count / PAGE_SIZE));
      tbody.innerHTML = rows.length ? rows.map(rowHtml).join('')
        : `<tr><td colspan="5">${LMS.ui.empty({ icon: 'bi-journal-text', title: 'No entries found', text: 'Try a different search or filter.' })}</td></tr>`;
      info.textContent = data.count ? `Showing ${(page - 1) * PAGE_SIZE + 1}–${Math.min(page * PAGE_SIZE, data.count)} of ${LMS.fmt(data.count)}` : '';
      // Long logs: show the pages around the current one only.
      const shown = pages <= 7 ? pagerHtml(page, pages) : pagerHtml(page, pages).replace(/<li class="page-item [^"]*"><a class="page-link" href="#" data-p="(\d+)">\d+<\/a><\/li>/g,
        (m, n) => (Math.abs(+n - page) <= 2 || +n === 1 || +n === pages) ? m : '');
      pager.innerHTML = data.count > PAGE_SIZE ? shown : '';
    } catch (err) {
      tbody.innerHTML = `<tr><td colspan="5">${LMS.ui.error(() => load())}</td></tr>`;
      if (err.status === 403) LMS.ui.toast(LMS.esc(err.message), 'error', 'No access');
    }
  }
  tbody.addEventListener('click', (e) => {
    const tr = e.target.closest('tr[data-i]'); if (!tr) return;
    const next = tr.nextElementSibling;
    if (next?.classList.contains('audit-detail')) { next.remove(); return; }
    tr.insertAdjacentHTML('afterend', detailHtml(rows[+tr.dataset.i]));
  });
  pager.addEventListener('click', (e) => {
    const a = e.target.closest('[data-p]'); if (!a) return;
    e.preventDefault();
    if (!a.parentElement.classList.contains('disabled')) load(+a.dataset.p);
  });
  search.addEventListener('input', debounce(() => load(1)));
  outcome.addEventListener('change', () => load(1));
  LMS.ready.then(() => load(1));
}
