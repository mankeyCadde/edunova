/* ==========================================================================
   Instructor course builder (Create / Edit course)
   Steps: 1 basics · 2 modules & lessons · 3 quiz builder · 4 assignment · 5 review
   Phase 6: steps 1, 2 and 5 are saved through /api/v1/manage/ (draft created on leaving step 1,
   curriculum saved atomically on leaving step 2, autosave while editing).
   Phase 8: step 3 edits one quiz per module ("Attach to module" chooses which module's quiz is shown);
   it autosaves when complete and is saved on leaving the step.
   Phase 9: step 4 edits one assignment per module the same way ("Module" chooses which module's
   assignment is shown). Settings without a field in this form (late work, attempts, submission type,
   completion rule, attachments) are kept as set through the API (owner decision U61, Phase 14).
   ========================================================================== */
document.addEventListener('DOMContentLoaded', () => {
  const $ = (id) => document.getElementById(id);
  const editId = /^\d+$/.test(LMS.qs('edit') || '') ? LMS.qs('edit') : null;
  const typeIcon = { video: 'bi-play-circle', reading: 'bi-file-text', quiz: 'bi-patch-question', assignment: 'bi-clipboard-check' };
  const colors = ['c-blue', 'c-indigo', 'c-teal', 'c-emerald', 'c-amber', 'c-rose', 'c-violet', 'c-slate', 'c-sky', 'c-orange'];

  const state = {
    courseId: null, status: 'draft', revision: null, thumbFile: null, removeThumb: false,
    color: 'c-blue', icon: 'bi-code-slash', image: null,
    objectives: [''],
    modules: [{ title: 'Introduction', lessons: [] }],
    questions: [{ q: '', options: ['', '', '', ''], answer: null }],
    quizzes: [],  // saved quizzes of this course (summaries from the server)
    assignments: [],  // saved assignments of this course (summaries from the server)
    rubric: [{ name: 'Functionality', points: 40 }, { name: 'Code quality', points: 30 }, { name: 'Design & responsiveness', points: 30 }]
  };

  const quizForm = { id: null, module: 0, lessonId: null, dirty: false, rev: 0 };  // the quiz shown in step 3
  const asForm = { id: null, module: 0, lessonId: null, dirty: false, rev: 0, due: '' };  // the assignment in step 4

  // ---- Select options (real categories) --------------------------------------
  const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const defaultDue = () => { const d = new Date(); d.setDate(d.getDate() + 14); return isoDay(d); };
  $('asDue').value = defaultDue();
  $('asDue').min = isoDay(new Date());

  // ---- API helpers ---------------------------------------------------------------
  const api = (method, path, body) => LMS.http.request(method, `/manage${path}`, body);
  // Server field errors as readable lines ("Question 2: Mark exactly one choice as correct.").
  const messagesOf = (v) => typeof v === 'string' ? [v] : Array.isArray(v) ? v.flatMap(messagesOf)
    : v && typeof v === 'object' ? Object.values(v).flatMap(messagesOf) : [];
  const quizErrorLines = (errors = {}) => {
    const lines = [];
    const q = errors.questions;
    if (Array.isArray(q)) lines.push(...messagesOf(q));
    else if (q && typeof q === 'object') Object.entries(q).forEach(([i, v]) => messagesOf(v).forEach(m => lines.push(`Question ${+i + 1}: ${m}`)));
    ['title', 'passMark', 'timeLimitMinutes', 'module', 'lesson', 'instructions', 'dueDate', 'points', 'rubric',
      'allowedFileTypes', 'maxFileSizeMb'].forEach(k => messagesOf(errors[k]).forEach(m => lines.push(m)));
    return lines.slice(0, 4);
  };
  const apiError = (err, title = 'Not saved') => {
    const checklist = err.errors?.checklist ? `<br>${err.errors.checklist.map(LMS.esc).join('<br>')}` : '';
    const quizLines = quizErrorLines(err.errors);
    const extra = quizLines.length ? `<br>${quizLines.map(LMS.esc).join('<br>')}` : '';
    LMS.ui.toast(LMS.esc(err.message) + checklist + extra, err.status === 409 ? 'warning' : 'error', title);
  };
  const setSaved = (text, icon = 'bi-cloud-check') => { $('autosave').innerHTML = `<i class="bi ${icon} me-1"></i>${text}`; };

  function basicsPayload() {
    return {
      title: $('cTitle').value.trim(), subtitle: $('cSubtitle').value.trim(), category: $('cCategory').value,
      level: $('cLevel').value, language: $('cLang').value, price: +$('cPrice').value || 0,
      color: state.color, icon: state.icon, objectives: state.objectives.filter(o => o.trim()),
      requirements: $('cReq').value.split('\n').map(r => r.trim()).filter(Boolean)
    };
  }
  // Saves run one at a time (autosave and "Next" can never race each other).
  let saveChain = Promise.resolve();
  const queued = (fn) => { const run = saveChain.catch(() => {}).then(fn); saveChain = run; return run; };

  const saveBasics = () => queued(saveBasicsNow);
  async function saveBasicsNow() {
    if (!state.courseId) {
      const course = await api('POST', '/courses/', basicsPayload());
      state.courseId = course.id; state.status = course.status;
      history.replaceState(null, '', `?edit=${course.id}${location.hash}`);
      $('pageTitle').textContent = 'Edit course'; $('bcMode').textContent = 'Edit course';
    } else {
      const course = await api('PATCH', `/courses/${state.courseId}/`, basicsPayload());
      state.status = course.status; state.revision = course.revision || null;
    }
    await saveThumbnailNow();
  }
  const saveThumbnail = () => queued(saveThumbnailNow);
  async function saveThumbnailNow() {
    if (!state.courseId) return;
    if (state.thumbFile) {
      const form = new FormData();
      form.append('file', state.thumbFile);
      const res = await fetch(`${LMS.config.apiBase}/manage/courses/${state.courseId}/thumbnail/`, {
        method: 'POST', body: form, credentials: 'same-origin', headers: { 'X-CSRFToken': LMS.http.csrfToken() }
      });
      const data = await res.json().catch(() => ({}));
      state.thumbFile = null;
      if (!res.ok) { state.image = null; renderThumb(); throw Object.assign(new Error(data.errors?.file?.[0] || data.detail || 'Upload failed'), { status: res.status, errors: data.errors || {} }); }
      state.image = data.thumbnailUrl; state.revision = data.revision || null; renderThumb();
    } else if (state.removeThumb) {
      state.revision = (await api('DELETE', `/courses/${state.courseId}/thumbnail/`)).revision || null;
      state.removeThumb = false;
    }
  }
  const curriculumPayload = () => ({ modules: state.modules.map(m => ({
    id: m.id ?? null, title: m.title.trim(),
    lessons: m.lessons.map(l => ({ id: l.id ?? null, title: l.title, type: l.type, duration: l.dur, isPreview: !!l.preview, videoUrl: l.videoUrl || '' }))
  })) });
  function applyCurriculum(curriculum) {
    state.modules = curriculum.map(m => ({ id: m.id, title: m.title, lessons: m.lessons.map(l => ({
      id: l.id, title: l.title, type: l.type, dur: l.duration, preview: l.isPreview, videoUrl: l.videoUrl,
      resources: l.resources || [] })) }));
  }
  const saveCurriculum = () => queued(saveCurriculumNow);
  async function saveCurriculumNow() {
    if (!state.courseId) return;
    // Remember exactly which module/lesson objects were sent. The user may keep editing while the
    // request is in flight, so the response only gives ids to those objects: it never replaces the
    // page's current list (replacing it would silently drop anything added meanwhile).
    const sent = state.modules.map(m => ({ ref: m, lessons: m.lessons.slice() }));
    const course = await api('PUT', `/courses/${state.courseId}/curriculum/`, curriculumPayload());
    state.revision = course.revision || null;  // published course: new items stay id-less until approved (U43)
    course.curriculum.forEach((m, i) => {
      if (!sent[i]) return;
      sent[i].ref.id = m.id;
      m.lessons.forEach((l, j) => { if (sent[i].lessons[j]) sent[i].lessons[j].id = l.id; });
    });
  }

  async function loadCourse(id) {
    const c = await api('GET', `/courses/${id}/`);
    state.courseId = c.id; state.status = c.status; state.revision = c.revision || null;
    $('pageTitle').textContent = 'Edit course'; $('bcMode').textContent = 'Edit course';
    document.title = 'Edit Course — EduNova Instructor';
    $('cTitle').value = c.title; $('cSubtitle').value = c.subtitle;
    $('cCategory').value = c.category; $('cLevel').value = c.level; $('cLang').value = c.language; $('cPrice').value = c.price;
    $('cReq').value = (c.requirements || []).join('\n');
    state.color = c.color; state.icon = c.icon; state.image = c.thumbnailUrl;
    if ([...$('cIcon').options].some(o => o.value === c.icon)) $('cIcon').value = c.icon;
    state.objectives = c.objectives.length ? [...c.objectives] : [''];
    applyCurriculum(c.curriculum);
    if (c.status === 'pending') LMS.ui.toast('This course is waiting for review. Withdraw it from review before editing.', 'warning', 'In review');
    // U43 (Phase 11): a published course stays live while it is edited. Small fixes go live at once;
    // bigger changes are kept as a proposal that an administrator approves.
    else if (c.revision?.status === 'pending') LMS.ui.toast('Your changes to this course are waiting for review. Withdraw them from the course list before editing.', 'warning', 'Changes in review');
    else if (c.revision?.status === 'rejected') LMS.ui.toast(`Changes requested: ${LMS.esc(c.revision.reason)}. ${LMS.esc(c.revision.message)}`, 'warning', 'Changes requested');
    else if (c.status === 'published') LMS.ui.toast('This course is live. Small fixes are published right away; other changes are sent for review and students keep the current version until they are approved.', 'info', 'Editing a published course');
    if (c.status === 'published') $('publishBtn').innerHTML = '<i class="bi bi-send-check me-1"></i>Submit changes for review';
    markColor(); renderThumb(); renderObjectives(); renderModules();
  }

  // ---- Autosave indicator ---------------------------------------------------
  // Saves to the server once the course exists (step 1 or 2 edits); quiz/assignment steps are not stored yet.
  let saveT;
  const touched = (e) => {
    if (!state.courseId || step > 4) return;
    if (step === 3) {
      if (e?.target?.id === 'qzModule') return;  // switching modules is handled below
      quizForm.dirty = true; quizForm.rev++;
    }
    if (step === 4) {
      if (e?.target?.id === 'asModule') return;
      asForm.dirty = true; asForm.rev++;
    }
    $('autosave').innerHTML = '<span class="spinner-border spinner-border-sm me-1" aria-hidden="true"></span>Saving…';
    clearTimeout(saveT);
    saveT = setTimeout(async () => {
      if (step === 1 && !$('basicsForm').checkValidity()) { setSaved('Unsaved changes', 'bi-exclamation-circle'); return; }
      if (step === 2 && validators[2]()) { setSaved('Unsaved changes', 'bi-exclamation-circle'); return; }
      if (step === 3 && (validators[3]() || quizIsBlank())) { setSaved(quizIsBlank() ? 'All changes saved' : 'Unsaved changes', quizIsBlank() ? 'bi-cloud-check' : 'bi-exclamation-circle'); return; }
      if (step === 4 && (assignmentIsBlank() || validators[4]({ quiet: true }))) { setSaved(assignmentIsBlank() ? 'All changes saved' : 'Unsaved changes', assignmentIsBlank() ? 'bi-cloud-check' : 'bi-exclamation-circle'); return; }
      try { await (step === 1 ? saveBasics() : step === 2 ? saveCurriculum() : step === 3 ? saveQuiz() : saveAssignment()); setSaved('All changes saved'); }
      catch (err) { setSaved('Not saved', 'bi-exclamation-triangle'); if (err.status !== 400 || step >= 3) apiError(err); }
    }, 1000);
  };
  document.querySelector('.dash-content').addEventListener('input', touched);

  // ---- Step 1: thumbnail & objectives --------------------------------------
  function renderThumb() {
    const title = $('cTitle').value || 'Your course title';
    const cat = LMS.catalogCategory($('cCategory').value);
    $('thumbPreview').innerHTML = state.image
      ? `<div class="thumb" style="background:center/cover url('${state.image}')"></div>`
      : `<div class="thumb ${state.color}"><i class="bi ${state.icon}"></i>${cat ? `<span class="thumb-label">${LMS.esc(cat.name)}</span>` : ''}</div>`;
    $('thumbPreview').insertAdjacentHTML('beforeend', `<div class="fw-semibold small mt-2 text-truncate">${LMS.esc(title)}</div>`);
  }
  $('colorPicker').innerHTML = colors.map(c => `<button type="button" class="${c} rounded-circle border-0" style="width:28px;height:28px;outline-offset:2px" data-color="${c}" aria-label="${c.slice(2)}"></button>`).join('');
  const markColor = () => document.querySelectorAll('[data-color]').forEach(b => { b.style.outline = b.dataset.color === state.color ? '2px solid var(--el-text)' : 'none'; });
  $('colorPicker').addEventListener('click', (e) => { const b = e.target.closest('[data-color]'); if (!b) return; state.color = b.dataset.color; if (state.image) state.removeThumb = true; state.image = null; state.thumbFile = null; markColor(); renderThumb(); touched(); });
  $('cIcon').addEventListener('change', () => { state.icon = $('cIcon').value; renderThumb(); });
  ['cTitle', 'cCategory'].forEach(id => $(id).addEventListener('input', renderThumb));
  // The server validates and re-encodes the image (JPEG/PNG/WebP, at least 320x180, max 5 MB).
  $('thumbUpload').addEventListener('change', async (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    state.thumbFile = f; state.removeThumb = false; state.image = URL.createObjectURL(f); renderThumb();
    if (!state.courseId) { LMS.ui.toast('The image will be uploaded when the course draft is saved.', 'info', 'Thumbnail'); return; }
    try { await saveThumbnail(); LMS.ui.toast('Thumbnail uploaded.', 'success'); } catch (err) { apiError(err, 'Image not accepted'); }
  });

  function renderObjectives() {
    $('objectiveList').innerHTML = state.objectives.map((o, i) => `
      <div class="input-group mb-2"><span class="input-group-text"><i class="bi bi-check2"></i></span>
        <input class="form-control" data-obj="${i}" value="${LMS.esc(o)}" placeholder="e.g. Build responsive layouts with CSS Grid" aria-label="Objective ${i + 1}">
        <button type="button" class="btn btn-light border" data-del-obj="${i}" aria-label="Remove objective" ${state.objectives.length === 1 ? 'disabled' : ''}><i class="bi bi-x-lg"></i></button></div>`).join('');
  }
  $('objectiveList').addEventListener('input', (e) => { if (e.target.dataset.obj) state.objectives[+e.target.dataset.obj] = e.target.value; });
  $('objectiveList').addEventListener('click', (e) => { const b = e.target.closest('[data-del-obj]'); if (b) { state.objectives.splice(+b.dataset.delObj, 1); renderObjectives(); } });
  $('addObjective').addEventListener('click', () => { state.objectives.push(''); renderObjectives(); [...$('objectiveList').querySelectorAll('input')].pop().focus(); });

  // ---- Step 2: modules & lessons --------------------------------------------
  const lessonModal = new bootstrap.Modal($('lessonModal'));
  let editing = null; // { m, l }

  function moduleOptions() {
    const opts = state.modules.map((m, i) => `<option value="${i}">Module ${i + 1}: ${LMS.esc(m.title || 'Untitled')}</option>`).join('');
    $('qzModule').innerHTML = opts; $('asModule').innerHTML = opts;
    $('qzModule').value = String(Math.min(quizForm.module, Math.max(0, state.modules.length - 1)));
    $('asModule').value = String(Math.min(asForm.module, Math.max(0, state.modules.length - 1)));
  }

  function renderModules() {
    const lessons = state.modules.reduce((n, m) => n + m.lessons.length, 0);
    $('curriculumStats').textContent = `${state.modules.length} module${state.modules.length === 1 ? '' : 's'} · ${lessons} lesson${lessons === 1 ? '' : 's'}`;
    $('moduleList').innerHTML = state.modules.map((m, mi) => `
      <div class="builder-module" data-m="${mi}">
        <div class="builder-module-head">
          <i class="bi bi-grip-vertical drag-handle" aria-hidden="true"></i>
          <span class="badge text-bg-primary">Module ${mi + 1}</span>
          <input class="form-control form-control-sm fw-semibold" data-module-title="${mi}" value="${LMS.esc(m.title)}" placeholder="Module title" aria-label="Module ${mi + 1} title">
          <div class="d-flex gap-1">
            <button class="btn btn-light btn-icon btn-sm" data-mod-act="up" ${mi === 0 ? 'disabled' : ''} aria-label="Move module up"><i class="bi bi-arrow-up"></i></button>
            <button class="btn btn-light btn-icon btn-sm" data-mod-act="down" ${mi === state.modules.length - 1 ? 'disabled' : ''} aria-label="Move module down"><i class="bi bi-arrow-down"></i></button>
            <button class="btn btn-light btn-icon btn-sm text-danger" data-mod-act="delete" aria-label="Delete module"><i class="bi bi-trash"></i></button>
          </div>
        </div>
        ${m.lessons.length ? m.lessons.map((l, li) => `
          <div class="builder-lesson" data-l="${li}">
            <i class="bi ${typeIcon[l.type]} text-primary"></i>
            <span class="flex-grow-1 min-w-0 text-truncate">${LMS.esc(l.title)} ${l.preview ? '<span class="badge-soft level-beginner ms-1">Preview</span>' : ''}</span>
            <span class="small text-muted hide-mobile">${LMS.esc(l.dur)}</span>
            <div class="d-flex gap-1">
              <button class="btn btn-link btn-sm p-1 text-muted" data-les-act="up" ${li === 0 ? 'disabled' : ''} aria-label="Move lesson up"><i class="bi bi-chevron-up"></i></button>
              <button class="btn btn-link btn-sm p-1 text-muted" data-les-act="down" ${li === m.lessons.length - 1 ? 'disabled' : ''} aria-label="Move lesson down"><i class="bi bi-chevron-down"></i></button>
              <button class="btn btn-link btn-sm p-1 text-muted" data-les-act="edit" aria-label="Edit lesson"><i class="bi bi-pencil"></i></button>
              <button class="btn btn-link btn-sm p-1 text-danger" data-les-act="delete" aria-label="Delete lesson"><i class="bi bi-trash"></i></button>
            </div>
          </div>`).join('') : '<div class="p-3 small text-muted text-center">No lessons yet — add your first lesson.</div>'}
        <div class="p-2 border-top"><button class="btn btn-link btn-sm" data-add-lesson="${mi}"><i class="bi bi-plus-circle me-1"></i>Add lesson</button></div>
      </div>`).join('') || LMS.ui.empty({ icon: 'bi-diagram-3', title: 'No modules yet', text: 'Courses are organised into modules. Add your first module to get started.' });
    moduleOptions();
  }

  const swap = (arr, i, j) => { [arr[i], arr[j]] = [arr[j], arr[i]]; };
  $('moduleList').addEventListener('input', (e) => { const i = e.target.dataset.moduleTitle; if (i !== undefined) { state.modules[+i].title = e.target.value; moduleOptions(); } });
  $('moduleList').addEventListener('click', async (e) => {
    const modEl = e.target.closest('[data-m]'); if (!modEl) return;
    const mi = +modEl.dataset.m;
    const add = e.target.closest('[data-add-lesson]');
    const ma = e.target.closest('[data-mod-act]');
    const la = e.target.closest('[data-les-act]');
    if (add) { openLesson(mi, null); return; }
    if (ma) {
      const act = ma.dataset.modAct;
      if (act === 'up') swap(state.modules, mi, mi - 1);
      if (act === 'down') swap(state.modules, mi, mi + 1);
      if (act === 'delete') {
        const m = state.modules[mi];
        if (m.lessons.length && !await LMS.ui.confirm({ title: 'Delete module?', message: `“${LMS.esc(m.title)}” and its ${m.lessons.length} lesson(s) will be removed.`, confirmText: 'Delete module' })) return;
        state.modules.splice(mi, 1);
        LMS.ui.toast('Module deleted.', 'info');
      }
      renderModules(); touched(); return;
    }
    if (la) {
      const li = +la.closest('[data-l]').dataset.l, list = state.modules[mi].lessons, act = la.dataset.lesAct;
      if (act === 'up') swap(list, li, li - 1);
      if (act === 'down') swap(list, li, li + 1);
      if (act === 'edit') { openLesson(mi, li); return; }
      if (act === 'delete') {
        if (!await LMS.ui.confirm({ title: 'Delete lesson?', message: `“${LMS.esc(list[li].title)}” will be removed from this module.`, confirmText: 'Delete' })) return;
        list.splice(li, 1);
      }
      renderModules(); touched();
    }
  });
  $('addModule').addEventListener('click', () => {
    state.modules.push({ title: '', lessons: [] });
    renderModules(); touched();
    const inputs = $('moduleList').querySelectorAll('[data-module-title]');
    inputs[inputs.length - 1].focus();
  });

  function openLesson(m, l) {
    editing = { m, l };
    const form = $('lessonForm');
    form.classList.remove('was-validated');
    const les = l === null ? { title: '', type: 'video', dur: '', preview: false, videoUrl: '' } : state.modules[m].lessons[l];
    $('lessonModalTitle').textContent = l === null ? `Add lesson to Module ${m + 1}` : 'Edit lesson';
    $('lsTitle').value = les.title; $('lsType').value = les.type; $('lsDur').value = les.dur; $('lsPreview').checked = les.preview;
    $('lsVideo').value = les.videoUrl || '';
    $('lsVideoWrap').classList.toggle('d-none', les.type !== 'video');
    materials.open(les);
    lessonModal.show();
    setTimeout(() => $('lsTitle').focus(), 300);
  }
  // Approved video providers only (U33): YouTube and Vimeo https links. The server applies the exact rules.
  const APPROVED_VIDEO = /^https:\/\/(?:(?:www\.|m\.)?youtube\.com\/(?:watch\?|embed\/|shorts\/|live\/)|youtu\.be\/|www\.youtube-nocookie\.com\/embed\/|(?:www\.)?vimeo\.com\/\d|player\.vimeo\.com\/video\/\d)/;
  $('lsType').addEventListener('change', () => $('lsVideoWrap').classList.toggle('d-none', $('lsType').value !== 'video'));
  $('lsVideoWrap').querySelector('input[type="file"]')?.addEventListener('change', (e) => {
    e.target.value = '';
    LMS.ui.toast('Video files are not uploaded to EduNova. Paste a YouTube or Vimeo link (https://…) instead.', 'info', 'Video link');
  });
  $('lessonForm').addEventListener('submit', (e) => {
    e.preventDefault();
    const form = e.target;
    form.classList.add('was-validated');
    if (!form.checkValidity()) return;
    const video = $('lsType').value === 'video' ? $('lsVideo').value.trim() : '';
    if (video && !APPROVED_VIDEO.test(video)) {  // same rule as the server (U33); the server re-checks
      LMS.ui.toast('Use an https link to a YouTube or Vimeo video (e.g. https://www.youtube.com/watch?v=… or https://vimeo.com/…).', 'error', 'Video link not supported');
      $('lsVideo').focus();
      return;
    }
    const previous = editing.l === null ? {} : state.modules[editing.m].lessons[editing.l];
    const les = { id: previous.id, title: $('lsTitle').value.trim(), type: $('lsType').value, dur: $('lsDur').value.trim(),
      preview: $('lsPreview').checked, videoUrl: $('lsType').value === 'video' ? $('lsVideo').value.trim() : '',
      resources: previous.resources || [] };
    if (editing.l === null) state.modules[editing.m].lessons.push(les); else state.modules[editing.m].lessons[editing.l] = les;
    lessonModal.hide(); renderModules(); touched();
    LMS.ui.toast(editing.l === null ? 'Lesson added.' : 'Lesson updated.', 'success');
  });

  // ---- Lesson materials (Phase 14, U44) ----------------------------------------
  // Files and https links students can open from the lesson. Each change is saved at once through
  // /manage/lessons/{id}/resources/ and /manage/resources/{id}/, so the lesson must be saved first.
  // On a published course, additions and removals wait in the course's open changes until an
  // administrator approves them (U43); renaming and reordering are small fixes that go live at once.
  const materials = (() => {
    const MAX_BYTES = 25 * 1024 * 1024, PER_LESSON = 20;
    const ACCEPT = '.pdf,.zip,.docx,.pptx,.xlsx,.txt,.md,.csv,.json,.html,.css,.js,.py,.sql,.png,.jpg,.jpeg,.webp';
    const kindIcon = { pdf: ['bi-filetype-pdf', 'danger'], zip: ['bi-file-earmark-zip', 'primary'], html: ['bi-filetype-html', 'success'],
      link: ['bi-link-45deg', 'warning'], other: ['bi-file-earmark', 'primary'] };
    const sizeFmt = (b) => b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round((b || 0) / 1024))} KB`;
    const box = document.createElement('div');
    box.className = 'mt-3 pt-3 border-top';
    box.innerHTML = `
      <div class="d-flex justify-content-between align-items-center mb-2">
        <span class="form-label mb-0">Learning materials</span><span class="small-xs text-muted" data-mat-count></span>
      </div>
      <div class="d-grid gap-2" data-mat-list></div>
      <div class="d-none mt-2" data-mat-linkform>
        <div class="row g-2">
          <div class="col-sm-5"><input class="form-control form-control-sm" data-mat-title maxlength="150" placeholder="Title" aria-label="Link title"></div>
          <div class="col-sm-7"><input class="form-control form-control-sm" data-mat-url type="url" maxlength="500" placeholder="https://…" aria-label="Link address"></div>
        </div>
        <div class="d-flex gap-2 mt-2">
          <button type="button" class="btn btn-primary btn-sm" data-mat="save-link">Add link</button>
          <button type="button" class="btn btn-light btn-sm" data-mat="cancel-link">Cancel</button>
        </div>
      </div>
      <div class="d-flex flex-wrap gap-2 mt-2" data-mat-actions>
        <button type="button" class="btn btn-light btn-sm" data-mat="upload"><i class="bi bi-upload me-1"></i>Upload file</button>
        <button type="button" class="btn btn-light btn-sm" data-mat="link"><i class="bi bi-link-45deg me-1"></i>Add link</button>
        <input type="file" class="d-none" accept="${ACCEPT}" aria-label="Upload a learning material" data-mat-file>
      </div>
      <div class="small-xs text-muted mt-2" data-mat-hint></div>`;
    $('lessonForm').querySelector('.modal-body').appendChild(box);
    const q = (sel) => box.querySelector(sel);
    let lesson = null, busy = false;

    const live = () => (lesson?.resources || []).filter(r => r.id != null);
    function render() {
      const list = lesson?.resources || [];
      const saved = !!lesson?.id && !!state.courseId;
      const review = state.status === 'published';
      q('[data-mat-count]').textContent = saved ? `${list.length} / ${PER_LESSON}` : '';
      q('[data-mat-actions]').querySelectorAll('button').forEach(b => { b.disabled = !saved || busy || list.length >= PER_LESSON; });
      q('[data-mat-hint]').textContent = !saved
        ? (review && state.courseId && lesson && !lesson.id && lesson.title
          ? 'Materials can be added once this new lesson is approved.' : 'Save the lesson first, then add materials.')
        : `PDF, ZIP, Office, text/code files and images, up to 25 MB each.${review ? ' New and removed materials go live once an administrator approves your changes.' : ''}`;
      const ids = live().map(r => r.id);
      q('[data-mat-list]').innerHTML = list.length ? list.map((r, i) => {
        const [icon, tone] = kindIcon[r.kind] || kindIcon.other;
        const ext = r.kind === 'other' && /\.([a-z0-9]{1,5})$/i.test(r.originalName || '') ? r.originalName.split('.').pop() : r.kind;
        const meta = r.kind === 'link' ? 'External resource' : `${LMS.esc((ext || 'file').toUpperCase())} · ${sizeFmt(r.sizeBytes)}`;
        const pos = ids.indexOf(r.id);
        let badge = '', buttons;
        if (r.pending) {
          badge = '<span class="badge-soft tone-warning ms-1">Awaiting approval</span>';
          buttons = `<button type="button" class="btn btn-light btn-sm" data-mat-act="withdraw" title="Withdraw this proposal" aria-label="Withdraw ${LMS.esc(r.title)}"><i class="bi bi-arrow-counterclockwise"></i></button>`;
        } else if (r.pendingRemoval) {
          badge = '<span class="badge-soft tone-danger ms-1">Removal awaiting approval</span>';
          buttons = `<button type="button" class="btn btn-light btn-sm" data-mat-act="keep" title="Keep this material" aria-label="Keep ${LMS.esc(r.title)}"><i class="bi bi-arrow-counterclockwise"></i></button>`;
        } else {
          buttons = `
            <button type="button" class="btn btn-link btn-sm p-1 text-muted" data-mat-act="up" ${pos <= 0 ? 'disabled' : ''} aria-label="Move ${LMS.esc(r.title)} up"><i class="bi bi-chevron-up"></i></button>
            <button type="button" class="btn btn-link btn-sm p-1 text-muted" data-mat-act="down" ${pos === ids.length - 1 ? 'disabled' : ''} aria-label="Move ${LMS.esc(r.title)} down"><i class="bi bi-chevron-down"></i></button>
            <button type="button" class="btn btn-link btn-sm p-1 text-muted" data-mat-act="rename" aria-label="Rename ${LMS.esc(r.title)}"><i class="bi bi-pencil"></i></button>
            <button type="button" class="btn btn-link btn-sm p-1 text-danger" data-mat-act="delete" aria-label="Delete ${LMS.esc(r.title)}"><i class="bi bi-trash"></i></button>`;
        }
        return `<div class="material-item" data-mat-i="${i}"><span class="icon-box sm tone-${tone}"><i class="bi ${icon}"></i></span>
          <div class="flex-grow-1 min-w-0"><div class="fw-semibold small text-truncate" data-mat-name>${LMS.esc(r.title)}${badge}</div><div class="small-xs text-muted">${meta}</div></div>
          <div class="d-flex gap-1">${buttons}</div></div>`;
      }).join('') : '<div class="small text-muted">No materials yet.</div>';
    }
    // The server's list (the working copy, with proposals, on a published course).
    async function reload() {
      const c = await api('GET', `/courses/${state.courseId}/`);
      state.revision = c.revision || null;
      for (const m of c.curriculum) for (const l of m.lessons) if (l.id === lesson.id) lesson.resources = l.resources || [];
      render();
    }
    async function run(work, done) {
      if (busy) return;
      busy = true; render();
      let ok = false;
      try {
        const res = await work();
        if (res?.review) LMS.ui.toast(LMS.esc(res.detail), 'info', 'Sent for review');
        else if (done) LMS.ui.toast(done, 'success');
        ok = true;
      } catch (err) { apiError(err, 'Material not saved'); }
      busy = false;
      try { await reload(); } catch { render(); }
      return ok;
    }
    // A confirmation on top of the lesson window: close the lesson window, ask, then bring it back.
    const askAside = (opts) => new Promise(resolve => {
      $('lessonModal').addEventListener('hidden.bs.modal', async () => {
        const ok = await LMS.ui.confirm(opts);
        lessonModal.show(); resolve(ok);
      }, { once: true });
      lessonModal.hide();
    });
    function rename(row, r) {
      const name = row.querySelector('[data-mat-name]');
      name.innerHTML = `<input class="form-control form-control-sm" maxlength="150" value="${LMS.esc(r.title)}" aria-label="Material title">`;
      const input = name.querySelector('input');
      let finished = false;
      const finish = (save) => {
        if (finished) return; finished = true;
        const title = input.value.trim();
        if (!save || !title || title === r.title) { render(); return; }
        run(() => api('PATCH', `/resources/${r.id}/`, { title }), 'Material renamed.');
      };
      input.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); finish(true); }  // never submits the lesson form
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
      });
      input.addEventListener('blur', () => finish(true));
      input.focus(); input.select();
    }
    async function move(r, by) {
      const order = live().map(x => x.id);
      const i = order.indexOf(r.id), j = i + by;
      if (i < 0 || j < 0 || j >= order.length) return;
      [order[i], order[j]] = [order[j], order[i]];
      await run(async () => {
        const byId = Object.fromEntries(live().map(x => [x.id, x]));
        for (const [n, id] of order.entries()) if (byId[id].order !== n) await api('PATCH', `/resources/${id}/`, { order: n });
      });
    }

    box.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-mat], [data-mat-act]');
      if (!btn || !lesson) return;
      const act = btn.dataset.mat || btn.dataset.matAct;
      if (act === 'upload') { q('[data-mat-file]').click(); return; }
      if (act === 'link') { q('[data-mat-linkform]').classList.remove('d-none'); q('[data-mat-title]').focus(); return; }
      if (act === 'cancel-link') { q('[data-mat-linkform]').classList.add('d-none'); q('[data-mat-title]').value = ''; q('[data-mat-url]').value = ''; return; }
      if (act === 'save-link') {
        const title = q('[data-mat-title]').value.trim(), url = q('[data-mat-url]').value.trim();
        if (!title) { LMS.ui.toast('Enter a title for the link.', 'error', 'Link not added'); q('[data-mat-title]').focus(); return; }
        if (!/^https:\/\/[^\s/]+\.[^\s]+$/.test(url)) { LMS.ui.toast('Use a full https:// address.', 'error', 'Link not added'); q('[data-mat-url]').focus(); return; }
        if (!await run(() => api('POST', `/lessons/${lesson.id}/resources/`, { title, url }), 'Link added.')) return;
        q('[data-mat-linkform]').classList.add('d-none'); q('[data-mat-title]').value = ''; q('[data-mat-url]').value = '';
        return;
      }
      const r = lesson.resources[+btn.closest('[data-mat-i]').dataset.matI];
      if (!r) return;
      if (act === 'up' || act === 'down') { await move(r, act === 'up' ? -1 : 1); return; }
      if (act === 'rename') { rename(btn.closest('[data-mat-i]'), r); return; }
      if (act === 'withdraw') { await run(() => api('DELETE', `/courses/${state.courseId}/pending-materials/?key=${encodeURIComponent(r.key)}`), 'Proposed material withdrawn.'); return; }
      if (act === 'keep') { await run(() => api('DELETE', `/courses/${state.courseId}/pending-materials/?resource=${r.id}`), 'The material stays.'); return; }
      if (act === 'delete') {
        const ok = await askAside({ title: 'Delete material?', message: `“${LMS.esc(r.title)}” will be removed from this lesson.`, confirmText: 'Delete' });
        if (ok) await run(() => api('DELETE', `/resources/${r.id}/`), 'Material deleted.');
      }
    });
    q('[data-mat-linkform]').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); q('[data-mat="save-link"]').click(); }  // not the lesson form's submit
    });
    q('[data-mat-file]').addEventListener('change', async (e) => {
      const file = e.target.files[0];
      e.target.value = '';
      if (!file || !lesson) return;
      if (file.size > MAX_BYTES) { LMS.ui.toast('Files can be at most 25 MB.', 'error', 'File too large'); return; }
      await run(() => LMS.http.upload(`/manage/lessons/${lesson.id}/resources/`, file), 'File uploaded.');
    });
    // The materials editor never feeds the course autosave (it saves on its own).
    box.addEventListener('input', (e) => e.stopPropagation());

    return {
      open(les) {
        lesson = les;
        q('[data-mat-linkform]').classList.add('d-none'); q('[data-mat-title]').value = ''; q('[data-mat-url]').value = '';
        render();
      }
    };
  })();

  // ---- Step 3: quiz builder -------------------------------------------------
  function renderQuestions() {
    $('questionList').innerHTML = state.questions.map((q, qi) => `
      <div class="question-builder" data-q="${qi}">
        <div class="d-flex justify-content-between align-items-center mb-3">
          <span class="fw-bold">Question ${qi + 1}</span>
          <div class="d-flex gap-1">
            <button class="btn btn-light btn-sm" data-q-act="duplicate" type="button"><i class="bi bi-copy"></i><span class="d-none d-sm-inline ms-1">Duplicate</span></button>
            <button class="btn btn-light btn-icon btn-sm text-danger" data-q-act="delete" type="button" aria-label="Delete question" ${state.questions.length === 1 ? 'disabled' : ''}><i class="bi bi-trash"></i></button>
          </div>
        </div>
        <textarea class="form-control mb-3" rows="2" data-q-text placeholder="Type your question…" aria-label="Question ${qi + 1} text">${LMS.esc(q.q)}</textarea>
        <div class="small text-muted mb-2">Options — select the correct answer</div>
        ${q.options.map((o, oi) => `
          <div class="option-row">
            <input class="form-check-input mt-0 flex-shrink-0" type="radio" name="correct-${qi}" data-correct="${oi}" ${q.answer === oi ? 'checked' : ''} aria-label="Mark option ${'ABCD'[oi]} correct">
            <span class="fw-semibold small text-muted" style="width:16px">${'ABCD'[oi]}</span>
            <input class="form-control form-control-sm ${q.answer === oi ? 'border-success' : ''}" data-opt="${oi}" value="${LMS.esc(o)}" placeholder="Option ${'ABCD'[oi]}" aria-label="Option ${'ABCD'[oi]}">
          </div>`).join('')}
      </div>`).join('');
  }
  $('questionList').addEventListener('input', (e) => {
    const qEl = e.target.closest('[data-q]'); if (!qEl) return;
    const q = state.questions[+qEl.dataset.q];
    if (e.target.hasAttribute('data-q-text')) q.q = e.target.value;
    if (e.target.dataset.opt !== undefined) q.options[+e.target.dataset.opt] = e.target.value;
  });
  $('questionList').addEventListener('change', (e) => {
    const qEl = e.target.closest('[data-q]');
    if (qEl && e.target.dataset.correct !== undefined) { state.questions[+qEl.dataset.q].answer = +e.target.dataset.correct; renderQuestions(); touched(); }
  });
  $('questionList').addEventListener('click', (e) => {
    const b = e.target.closest('[data-q-act]'); if (!b) return;
    const qi = +b.closest('[data-q]').dataset.q;
    if (b.dataset.qAct === 'delete') state.questions.splice(qi, 1);
    else {
      const copy = JSON.parse(JSON.stringify(state.questions[qi]));
      delete copy.id;  // a duplicate is a new question
      state.questions.splice(qi + 1, 0, copy);
    }
    renderQuestions(); touched();
  });
  $('addQuestion').addEventListener('click', () => {
    state.questions.push({ q: '', options: ['', '', '', ''], answer: null });
    renderQuestions(); touched();
    [...$('questionList').querySelectorAll('[data-q-text]')].pop().focus();
  });

  // Saving quizzes (Phase 8). One quiz per module in this form; past student attempts are never
  // changed by edits (the server grades every attempt with the questions it started with).
  function quizIsBlank() {
    return !quizForm.id && state.questions.every(q => !q.q.trim() && q.options.every(o => !o.trim()));
  }
  function fillQuizForm(detail, mi) {
    quizForm.id = detail?.id ?? null; quizForm.module = mi; quizForm.lessonId = detail?.lessonId ?? null;
    quizForm.dirty = false; quizForm.rev = 0;
    $('qzTitle').value = detail ? detail.title : `Module ${mi + 1} Quiz`;
    $('qzTime').value = detail ? (detail.timeLimitMinutes ?? '') : 10;
    $('qzPass').value = detail ? detail.passMark : 70;
    $('qzShuffle').checked = detail ? detail.shuffleQuestions : true;
    $('qzShow').checked = detail ? detail.showAnswers : true;
    state.questions = detail ? detail.questions.map(q => ({
      id: q.id, q: q.text, type: q.type, explanation: q.explanation, points: q.points,
      options: [0, 1, 2, 3].map(i => q.choices[i]?.text || ''),
      answer: q.choices.findIndex(c => c.isCorrect)
    })) : [{ q: '', options: ['', '', '', ''], answer: null }];
    $('qzModule').value = String(mi);
    renderQuestions();
  }
  async function loadQuizzes() {
    if (!state.courseId) return;
    state.quizzes = await api('GET', `/courses/${state.courseId}/quizzes/`);
  }
  async function openModuleQuiz(mi) {
    const moduleId = state.modules[mi]?.id;
    const saved = moduleId ? state.quizzes.find(q => q.moduleId === moduleId) : null;
    fillQuizForm(saved ? await api('GET', `/quizzes/${saved.id}/`) : null, mi);
  }
  function quizPayload() {
    const module = state.modules[quizForm.module];
    const taken = new Set(state.quizzes.filter(q => q.id !== quizForm.id).map(q => q.lessonId).filter(Boolean));
    // The quiz is linked to the module's quiz lesson (its own, or the first free one), so that lesson
    // opens the quiz and is completed by passing it.
    const quizLessons = module.lessons.filter(l => l.type === 'quiz' && l.id && !taken.has(l.id));
    const lesson = quizLessons.find(l => l.id === quizForm.lessonId) || quizLessons[0] || null;
    return {
      title: $('qzTitle').value.trim(), module: module.id ?? null, lesson: lesson ? lesson.id : null,
      timeLimitMinutes: $('qzTime').value ? +$('qzTime').value : null, passMark: +$('qzPass').value,
      shuffleQuestions: $('qzShuffle').checked, showAnswers: $('qzShow').checked,
      questions: state.questions.map(q => {
        const opts = q.options.map((t, i) => ({ t: t.trim(), i })).filter(o => o.t);
        const trueFalse = opts.length === 2 && opts.map(o => o.t.toLowerCase()).sort().join() === 'false,true';
        const out = { text: q.q.trim(), type: trueFalse ? 'true_false' : 'multiple_choice',
          choices: opts.map(o => ({ text: o.t, isCorrect: o.i === q.answer })) };
        if (q.id) out.id = q.id;
        if (q.explanation !== undefined) out.explanation = q.explanation;  // values set outside this form are kept
        if (q.points !== undefined) out.points = q.points;
        return out;
      })
    };
  }
  const saveQuiz = () => queued(saveQuizNow);
  async function saveQuizNow() {
    if (!state.courseId || !quizForm.dirty || quizIsBlank()) return;
    const err = validators[3]();
    if (err) throw Object.assign(new Error(err), { status: 400, errors: {} });
    const rev = quizForm.rev, sent = state.questions.slice();
    const detail = quizForm.id
      ? await api('PATCH', `/quizzes/${quizForm.id}/`, quizPayload())
      : await api('POST', `/courses/${state.courseId}/quizzes/`, quizPayload());
    quizForm.id = detail.id; quizForm.lessonId = detail.lessonId;
    detail.questions.forEach((q, i) => { if (sent[i]) sent[i].id = q.id; });  // never replaces later edits
    if (quizForm.rev === rev) quizForm.dirty = false;
    await loadQuizzes();
  }
  $('qzModule').addEventListener('change', async (e) => {
    const to = +e.target.value;
    if (quizForm.dirty && !quizIsBlank()) {
      const err = validators[3]();
      if (err) {
        if (!await LMS.ui.confirm({ title: 'Discard quiz changes?', message: `This quiz is not complete yet: ${LMS.esc(err)}`, confirmText: 'Discard changes' })) { e.target.value = quizForm.module; return; }
      } else {
        try { await saveQuiz(); setSaved('All changes saved'); } catch (error) { apiError(error); e.target.value = quizForm.module; return; }
      }
    }
    try { await openModuleQuiz(to); } catch (error) { apiError(error, 'Quiz not loaded'); }
  });
  async function enterQuizStep() {
    if (!state.courseId || quizForm.dirty) return;
    try { await loadQuizzes(); await openModuleQuiz(Math.min(quizForm.module, state.modules.length - 1)); }
    catch (err) { apiError(err, 'Quizzes not loaded'); }
  }

  // ---- Step 4: rubric -------------------------------------------------------
  function renderRubric() {
    $('rubricList').innerHTML = state.rubric.map((r, i) => `
      <div class="d-flex gap-2 mb-2">
        <input class="form-control form-control-sm" data-rub-name="${i}" value="${LMS.esc(r.name)}" placeholder="Criterion" aria-label="Criterion ${i + 1}">
        <input type="number" class="form-control form-control-sm" style="width:100px" data-rub-pts="${i}" value="${r.points}" min="0" aria-label="Points">
        <button type="button" class="btn btn-light btn-icon btn-sm" data-rub-del="${i}" aria-label="Remove criterion"><i class="bi bi-x-lg"></i></button>
      </div>`).join('');
    updateRubricTotal();
  }
  const updateRubricTotal = () => {
    const t = state.rubric.reduce((n, r) => n + (+r.points || 0), 0), pts = +$('asPoints').value;
    $('rubricTotal').innerHTML = `Total: <strong class="${t === pts ? 'text-success' : 'text-danger'}">${t}</strong> / ${pts} points`;
  };
  $('rubricList').addEventListener('input', (e) => {
    if (e.target.dataset.rubName !== undefined) state.rubric[+e.target.dataset.rubName].name = e.target.value;
    if (e.target.dataset.rubPts !== undefined) { state.rubric[+e.target.dataset.rubPts].points = +e.target.value; updateRubricTotal(); }
  });
  $('rubricList').addEventListener('click', (e) => { const b = e.target.closest('[data-rub-del]'); if (b) { state.rubric.splice(+b.dataset.rubDel, 1); renderRubric(); touched(); } });
  $('addCriterion').addEventListener('click', () => { state.rubric.push({ name: '', points: 0 }); renderRubric(); });
  $('asPoints').addEventListener('input', updateRubricTotal);

  // Saving assignments (Phase 9). One assignment per module in this form; submissions keep what they
  // were submitted against (the server freezes points, deadline, penalty and rubric per attempt).
  const FILE_TYPES = { ftZip: 'zip', ftPdf: 'pdf', ftCode: 'code', ftImg: 'images', ftDoc: 'documents' };
  const DEFAULT_RUBRIC = () => [{ name: 'Functionality', points: 40 }, { name: 'Code quality', points: 30 }, { name: 'Design & responsiveness', points: 30 }];
  function assignmentIsBlank() {
    return !asForm.id && !$('asTitle').value.trim() && !$('asInstr').value.trim();
  }
  function fillAssignmentForm(detail, mi) {
    asForm.id = detail?.id ?? null; asForm.module = mi; asForm.lessonId = detail?.lessonId ?? null;
    asForm.dirty = false; asForm.rev = 0;
    $('asTitle').value = detail ? detail.title : '';
    $('asInstr').value = detail ? detail.instructions : '';
    $('asDue').value = detail?.dueAt ? isoDay(new Date(detail.dueAt)) : defaultDue();
    asForm.due = $('asDue').value;
    $('asPoints').value = detail ? detail.points : 100;
    $('asSize').value = `${detail ? detail.maxFileSizeMb : 25} MB`;
    Object.entries(FILE_TYPES).forEach(([id, t]) => { $(id).checked = detail ? detail.allowedFileTypes.includes(t) : ['zip', 'pdf'].includes(t); });
    state.rubric = detail ? detail.rubric.map(c => ({ name: c.name, points: c.maxPoints })) : DEFAULT_RUBRIC();
    $('asModule').value = String(mi);
    $('assignForm').classList.remove('was-validated');
    renderRubric();
  }
  async function loadAssignments() {
    if (!state.courseId) return;
    state.assignments = await api('GET', `/courses/${state.courseId}/assignments/`);
  }
  async function openModuleAssignment(mi) {
    const moduleId = state.modules[mi]?.id;
    // The form edits one assignment per module: the one linked to a lesson first (more can exist via the API).
    const inModule = moduleId ? state.assignments.filter(a => a.moduleId === moduleId) : [];
    const saved = inModule.find(a => a.lessonId) || inModule[0] || null;
    fillAssignmentForm(saved ? await api('GET', `/assignments/${saved.id}/`) : null, mi);
  }
  function assignmentPayload() {
    const module = state.modules[asForm.module];
    const taken = new Set(state.assignments.filter(a => a.id !== asForm.id).map(a => a.lessonId).filter(Boolean));
    // Linked to the module's assignment lesson (its own, or the first free one): that lesson opens the
    // assignment and is completed by submitting it.
    const lessons = module.lessons.filter(l => l.type === 'assignment' && l.id && !taken.has(l.id));
    const lesson = lessons.find(l => l.id === asForm.lessonId) || lessons[0] || null;
    const payload = {
      title: $('asTitle').value.trim(), instructions: $('asInstr').value.trim(), module: module.id ?? null,
      lesson: lesson ? lesson.id : null, points: +$('asPoints').value, maxFileSizeMb: parseInt($('asSize').value, 10),
      allowedFileTypes: Object.entries(FILE_TYPES).filter(([id]) => $(id).checked).map(([, t]) => t),
      rubric: state.rubric.filter(r => r.name.trim() || +r.points).map(r => ({ name: r.name.trim(), maxPoints: +r.points }))
    };
    if (!asForm.id || $('asDue').value !== asForm.due) payload.dueDate = $('asDue').value;  // an untouched old date is kept
    return payload;
  }
  const saveAssignment = () => queued(saveAssignmentNow);
  async function saveAssignmentNow() {
    if (!state.courseId || !asForm.dirty || assignmentIsBlank()) return;
    const err = validators[4]();
    if (err) throw Object.assign(new Error(err), { status: 400, errors: {} });
    const rev = asForm.rev, payload = assignmentPayload();
    const detail = asForm.id
      ? await api('PATCH', `/assignments/${asForm.id}/`, payload)
      : await api('POST', `/courses/${state.courseId}/assignments/`, payload);
    asForm.id = detail.id; asForm.lessonId = detail.lessonId;
    if (payload.dueDate) asForm.due = payload.dueDate;
    if (asForm.rev === rev) asForm.dirty = false;
    await loadAssignments();
  }
  $('asModule').addEventListener('change', async (e) => {
    const to = +e.target.value;
    if (asForm.dirty && !assignmentIsBlank()) {
      const err = validators[4]();
      if (err) {
        if (!await LMS.ui.confirm({ title: 'Discard assignment changes?', message: `This assignment is not complete yet: ${LMS.esc(err)}`, confirmText: 'Discard changes' })) { e.target.value = asForm.module; return; }
      } else {
        try { await saveAssignment(); setSaved('All changes saved'); } catch (error) { apiError(error); e.target.value = asForm.module; return; }
      }
    }
    try { await openModuleAssignment(to); } catch (error) { apiError(error, 'Assignment not loaded'); }
  });
  async function enterAssignmentStep() {
    if (!state.courseId || asForm.dirty) return;
    try { await loadAssignments(); await openModuleAssignment(Math.min(asForm.module, state.modules.length - 1)); }
    catch (err) { apiError(err, 'Assignments not loaded'); }
  }

  // ---- Step navigation & validation ----------------------------------------
  let step = 1;
  const validators = {
    1: () => {
      const f = $('basicsForm'); f.classList.add('was-validated');
      if (!f.checkValidity()) return 'Please complete the required course information.';
      if (!state.objectives.some(o => o.trim())) return 'Add at least one learning objective.';
    },
    2: () => {
      if (!state.modules.length) return 'Add at least one module.';
      const bad = state.modules.findIndex(m => !m.title.trim() || !m.lessons.length);
      if (bad > -1) return `Module ${bad + 1} needs a title and at least one lesson.`;
    },
    // Step 3 is optional: an untouched empty quiz form is simply not saved. Step 4: Phase 9.
    3: () => {
      if (quizIsBlank()) return;
      if ($('qzTitle').value.trim().length < 3) return 'Give the quiz a title (at least 3 characters).';
      const pass = +$('qzPass').value, time = $('qzTime').value;
      if (!Number.isInteger(pass) || pass < 1 || pass > 100) return 'The pass mark must be between 1 and 100%.';
      if (time !== '' && (!Number.isInteger(+time) || +time < 1 || +time > 300)) return 'The time limit must be 1–300 minutes (leave it empty for no limit).';
      if (!state.modules[quizForm.module]?.id) return 'Save the curriculum first (step 2).';
      const bad = state.questions.findIndex(q => !q.q.trim() || q.options.filter(o => o.trim()).length < 2 || q.answer === null || !q.options[q.answer]?.trim());
      if (bad > -1) return `Question ${bad + 1}: add the question, at least two options and mark the correct (non-empty) answer.`;
    },
    // Step 4 is optional as well: an untouched empty assignment form is not saved.
    4: ({ quiet = false } = {}) => {
      if (assignmentIsBlank()) return;
      const f = $('assignForm');
      if (!quiet) f.classList.add('was-validated');
      const dueChanged = !asForm.id || $('asDue').value !== asForm.due;  // an existing past date may stay
      $('asDue').setCustomValidity($('asDue').value && dueChanged && $('asDue').value < isoDay(new Date()) ? 'past' : '');
      if (!f.checkValidity()) return 'Please complete the assignment details.';
      if (!Object.keys(FILE_TYPES).some(id => $(id).checked)) return 'Choose at least one allowed file type.';
      const rubric = state.rubric.filter(r => r.name.trim() || +r.points);
      if (rubric.some(r => !r.name.trim() || !(+r.points >= 1))) return 'Every rubric criterion needs a name and at least 1 point.';
      const total = rubric.reduce((n, r) => n + +r.points, 0);
      if (rubric.length && total !== +$('asPoints').value) return `The rubric adds up to ${total} points; it must equal the assignment's ${+$('asPoints').value} points.`;
      if (!state.modules[asForm.module]?.id) return 'Save the curriculum first (step 2).';
    }
  };
  const done = new Set();

  function go(to) {
    step = to;
    document.querySelectorAll('.step-pane').forEach(p => p.classList.toggle('d-none', +p.dataset.pane !== step));
    document.querySelectorAll('#stepper .step').forEach(s => {
      const n = +s.dataset.step;
      s.classList.toggle('active', n === step);
      s.classList.toggle('done', done.has(n) && n !== step);
      s.querySelector('.num').innerHTML = done.has(n) && n !== step ? '<i class="bi bi-check"></i>' : n;
    });
    $('prevStep').style.visibility = step === 1 ? 'hidden' : 'visible';
    $('nextStep').classList.toggle('d-none', step === 5);
    if (step === 3) enterQuizStep();
    if (step === 4) enterAssignmentStep();
    if (step === 5) renderReview();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }
  const BLOCKING = new Set([1, 2, 3, 4]);  // steps whose data is saved to the server
  async function next(to) {
    for (let s = step; s < to; s++) {
      const err = BLOCKING.has(s) ? validators[s]?.() : undefined;
      if (err) { if (s !== step) go(s); LMS.ui.toast(err, 'error', 'Missing information'); return; }
      done.add(s);
    }
    const btn = $('nextStep');
    clearTimeout(saveT);  // a pending autosave is replaced by this explicit save
    try {
      LMS.ui.loading(btn, true, 'Saving...');
      if (step <= 1 && to > 1) await saveBasics();
      if (step <= 2 && to > 2) await saveCurriculum();
      if (step === 3 && to > 3) await saveQuiz();
      if (step === 4 && to > 4) await saveAssignment();
      setSaved('All changes saved');
    } catch (err) {
      apiError(err);
      LMS.forms.showErrors($('basicsForm'), err, { title: '#cTitle', subtitle: '#cSubtitle', category: '#cCategory', level: '#cLevel', price: '#cPrice', language: '#cLang' });
      return;
    } finally { LMS.ui.loading(btn, false); }
    go(to);
  }
  $('nextStep').addEventListener('click', () => next(step + 1));
  $('prevStep').addEventListener('click', () => go(step - 1));
  $('stepper').addEventListener('click', (e) => { const s = e.target.closest('[data-step]'); if (!s) return; const to = +s.dataset.step; to < step ? go(to) : next(to); });

  // ---- Step 5: review & publish ---------------------------------------------
  function renderReview() {
    const cat = LMS.catalogCategory($('cCategory').value);
    const lessons = state.modules.reduce((n, m) => n + m.lessons.length, 0);
    $('reviewSummary').innerHTML = `
      <div class="d-flex flex-wrap gap-4 mb-4">
        <div style="width:220px">${state.image ? `<div class="thumb" style="background:center/cover url('${state.image}')"></div>` : `<div class="thumb ${state.color}"><i class="bi ${state.icon}"></i></div>`}</div>
        <div class="flex-grow-1" style="min-width:220px">
          <h4 class="mb-2">${LMS.esc($('cTitle').value)}</h4>
          <p class="text-muted">${LMS.esc($('cSubtitle').value)}</p>
          <div class="d-flex flex-wrap gap-2">${cat ? `<span class="badge-soft tone-primary">${LMS.esc(cat.name)}</span>` : ''}${$('cLevel').value ? LMS.ui.level($('cLevel').value) : ''}<span class="badge-soft tone-muted">${$('cLang').value}</span><span class="badge-soft tone-success">${+$('cPrice').value ? '$' + $('cPrice').value : 'Free'}</span></div>
        </div>
      </div>
      <div class="row g-3 mb-4">
        <div class="col-6 col-md-3"><div class="kpi-mini"><div class="v">${state.modules.length}</div><div class="l">Modules</div></div></div>
        <div class="col-6 col-md-3"><div class="kpi-mini"><div class="v">${lessons}</div><div class="l">Lessons</div></div></div>
        <div class="col-6 col-md-3"><div class="kpi-mini"><div class="v">${state.quizzes.reduce((n, q) => n + (q.questionCount || 0), 0)}</div><div class="l">Quiz questions</div></div></div>
        <div class="col-6 col-md-3"><div class="kpi-mini"><div class="v">${state.assignments.length}</div><div class="l">Assignment${state.assignments.length === 1 ? '' : 's'}</div></div></div>
      </div>
      <h6>Learning objectives</h6>
      <ul class="check-list mb-4">${state.objectives.filter(o => o.trim()).map(o => `<li>${LMS.esc(o)}</li>`).join('')}</ul>
      <h6>Curriculum</h6>
      ${state.modules.map((m, i) => `<div class="small mb-1"><strong>Module ${i + 1}: ${LMS.esc(m.title)}</strong> <span class="text-muted">· ${m.lessons.length} lessons</span></div>`).join('')}`;

    // null = informational only: quizzes and assignments are optional.
    const quizCount = state.quizzes.length, asCount = state.assignments.length;
    const checks = [
      ['Course information complete', !validators[1]()],
      ['At least one module with lessons', !validators[2]()],
      [quizCount ? `${quizCount} quiz${quizCount === 1 ? '' : 'zes'} saved` : 'No quizzes yet (optional)', quizCount ? true : null],
      [asCount ? `${asCount} assignment${asCount === 1 ? '' : 's'} saved` : 'No assignments yet (optional)', asCount ? true : null],
      ['Thumbnail selected', true]
    ];
    $('checklist').innerHTML = checks.map(([t, ok]) => `<li class="d-flex gap-2 mb-2 small"><i class="bi ${ok === null ? 'bi-info-circle-fill text-muted' : ok ? 'bi-check-circle-fill text-success' : 'bi-x-circle-fill text-danger'}"></i>${t}</li>`).join('');
    $('publishBtn').disabled = checks.some(c => c[1] === false);
    if (!renderReview.fresh && state.courseId) {  // refresh the quiz counts once, then re-render
      renderReview.fresh = true;
      Promise.all([loadQuizzes(), loadAssignments()]).then(() => { if (step === 5) renderReview(); }).catch(() => {}).finally(() => { renderReview.fresh = false; });
    }
  }
  $('publishBtn').addEventListener('click', async (e) => {
    const live = state.status === 'published';
    const ok = await LMS.ui.confirm(live
      ? { title: 'Submit changes for review?', message: 'An administrator will review your changes. Students keep the current version until they are approved.', confirmText: 'Submit', variant: 'primary', icon: 'bi-send-check' }
      : { title: 'Submit for approval?', message: 'An administrator will review your course. You will be notified once it is published.', confirmText: 'Submit', variant: 'primary', icon: 'bi-send-check' });
    if (!ok) return;
    const btn = e.target.closest('button');
    LMS.ui.loading(btn, true, 'Submitting...');
    try {
      await saveBasics(); await saveCurriculum(); await saveQuiz(); await saveAssignment();
      if (live && !state.revision) {  // only small fixes: they are already live
        LMS.ui.toast('Your edits are saved and already live. None of them needs review.', 'success', 'Saved');
        setTimeout(() => { location.href = 'courses.html'; }, 1000);
        return;
      }
      const course = await api('POST', `/courses/${state.courseId}/submit/`);
      LMS.ui.toast(live ? (course.revision?.status === 'pending' ? 'Your changes were submitted for review.' : 'Your changes are now live.')
        : course.status === 'published' ? 'Your course is now published.' : 'Your course was submitted for review.', 'success', 'Submitted');
      setTimeout(() => { location.href = 'courses.html'; }, 1000);
    } catch (err) { LMS.ui.loading(btn, false); apiError(err, 'Not submitted'); }
  });
  $('draftBtn').addEventListener('click', async (e) => {
    if (validators[1]()) { LMS.ui.toast('Complete the course information first.', 'error', 'Missing information'); go(1); return; }
    const btn = e.target.closest('button');
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      await saveBasics();
      if (!validators[2]()) await saveCurriculum();
      if (!validators[3]()) await saveQuiz();
      if (!validators[4]({ quiet: true })) await saveAssignment();
      setSaved('All changes saved');
      LMS.ui.toast(state.status === 'published'
        ? (state.revision ? 'Saved. Small fixes are live; the other changes wait until you submit them for review.' : 'Saved. Your edits are live.')
        : 'Draft saved. You can continue editing any time.', 'info', state.status === 'published' ? 'Saved' : 'Draft saved');
    } catch (err) { apiError(err); } finally { LMS.ui.loading(btn, false); }
  });

  // ---- Init -------------------------------------------------------------------
  markColor(); renderThumb(); renderObjectives(); renderModules(); renderQuestions(); renderRubric();
  const hashStep = /^#step-(\d)$/.exec(location.hash);
  go(hashStep ? Math.min(5, +hashStep[1]) : 1);
  LMS.ready.then(async () => {
    $('cCategory').insertAdjacentHTML('beforeend', LMS.catalog.categories.map(c => `<option value="${LMS.esc(c.id)}">${LMS.esc(c.name)}</option>`).join(''));
    if (!editId) return;
    try { await loadCourse(editId); }
    catch (err) {
      LMS.ui.toast(err.status === 404 ? 'This course was not found, or it belongs to another instructor.' : LMS.esc(err.message), 'error', 'Cannot open course');
      setTimeout(() => { location.href = 'courses.html'; }, 1600);
    }
  });
});
