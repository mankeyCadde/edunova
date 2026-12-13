/* Learning interface (Phase 7): real curriculum, lesson content, progress, notes and bookmarks from the API.
   learning.html?course=<id>&lesson=<id>   (no course: resume the most recently used enrollment)
   Phase 8: "Take module quiz" opens the quiz of the lesson (or of its module); a lesson that holds a quiz
   is completed by passing that quiz. */
document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const typeIcon = { video: 'bi-play-circle', reading: 'bi-file-text', quiz: 'bi-patch-question', assignment: 'bi-clipboard-check' };
  const kindIcon = { pdf: ['bi-filetype-pdf', 'danger'], zip: ['bi-file-earmark-zip', 'primary'], html: ['bi-filetype-html', 'success'],
    link: ['bi-link-45deg', 'warning'], other: ['bi-file-earmark', 'primary'] };
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  const sizeFmt = (b) => b >= 1048576 ? `${(b / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(b / 1024))} KB`;
  const main = document.querySelector('.learn-main');
  const nav = $('curriculumNav');

  // Never show the prototype's sample lesson while loading.
  $('lessonTitle').textContent = 'Loading lesson…';
  $('bcLesson').textContent = 'Lesson';
  $('moduleLabel').textContent = '';
  $('lessonTitle').nextElementSibling.textContent = '';
  $('noteCount').textContent = '0';
  $('qaCount').textContent = '0';
  document.querySelector('#tabOverview p').textContent = '';
  document.querySelector('#tabOverview .check-list').innerHTML = '';
  document.querySelector('#tabMaterials .d-grid').innerHTML = '';
  nav.innerHTML = '<div class="p-4 text-muted small">Loading course content…</div>';

  const fail = ({ icon = 'bi-exclamation-circle', title, text, action = '' }) => {
    main.innerHTML = `<div class="el-card">${LMS.ui.empty({ icon, title, text, action })}</div>`;
    nav.innerHTML = '';
    document.querySelector('.learn-aside-head').classList.add('d-none');
  };

  await LMS.ready;
  let courseId = LMS.qs('course');
  if (!courseId) {  // "Continue Learning" in the sidebar: most recently used course
    try {
      const list = (await LMS.api.getEnrollments()).filter(e => e.available);
      if (!list.length) {
        fail({ icon: 'bi-journal-x', title: 'No courses yet', text: 'Enroll in a course and it will open here.', action: '<a href="../courses.html" class="btn btn-primary">Browse courses</a>' });
        return;
      }
      courseId = String(list[0].course.id);
      history.replaceState(null, '', `?course=${courseId}`);
    } catch { fail({ title: 'Something went wrong', text: 'We could not load your courses. Please reload the page.' }); return; }
  }
  if (!/^\d+$/.test(courseId)) { fail({ title: 'Course not found', text: 'This link is not valid.' }); return; }

  let data;
  try {
    data = await LMS.api.getLearnCourse(courseId);
  } catch (err) {
    if (err.status === 403) {
      fail({ icon: 'bi-lock', title: 'You are not enrolled in this course', text: 'Enroll to open its lessons.', action: `<a href="../course-details.html?id=${courseId}" class="btn btn-primary">View course</a>` });
    } else if (err.status === 404) {
      fail({ icon: 'bi-eye-slash', title: 'This course is not available', text: 'It may have been unpublished by its instructor. Your progress is kept.', action: '<a href="my-courses.html" class="btn btn-primary">My courses</a>' });
    } else {
      fail({ title: 'Something went wrong', text: err.message || 'Please reload the page.' });
    }
    return;
  }

  const { course, enrollment } = data;
  const flat = [];
  data.curriculum.forEach((m, mi) => m.lessons.forEach((l, li) => flat.push({ ...l, mi, li })));
  if (!flat.length) { fail({ icon: 'bi-diagram-3', title: 'No lessons yet', text: 'The instructor has not added lessons to this course yet.' }); return; }

  document.title = `Learning — ${course.title} — ${LMS.config.brand}`;
  const bcCourse = $('bcLesson').previousElementSibling.querySelector('a');
  bcCourse.textContent = course.title;
  bcCourse.href = `../course-details.html?id=${course.id}`;
  $('lessonTitle').nextElementSibling.textContent = `${course.title} · ${course.instructorName}`;

  let current = -1, lesson = null;
  const quizLink = document.querySelector('#tabOverview a[href="quiz.html"]');
  const quizzesReady = LMS.api.getCourseQuizzes(course.id).catch(() => []);
  let quizzes = [];
  const lessonQuiz = (l) => quizzes.find(q => q.lessonId === l.id);
  // Assignments (Phase 9): an assignment lesson links to its assignment and completes by submitting it.
  const assignmentsReady = LMS.api.getCourseAssignments(course.id).catch(() => []);
  let assignmentList = [];
  const lessonAssignment = (l) => assignmentList.find(a => a.lessonId === l.id);
  function updateQuizLink() {
    const moduleId = data.curriculum[flat[current].mi].id;
    const assignment = !lessonQuiz(lesson) && lessonAssignment(lesson);
    if (assignment) {
      quizLink.classList.remove('d-none');
      quizLink.href = `assignments.html?id=${encodeURIComponent(assignment.id)}`;
      const label = assignment.status === 'graded' ? 'View feedback' : assignment.status === 'submitted' ? 'View submission' : 'Open assignment';
      quizLink.innerHTML = `<i class="bi bi-clipboard-check me-1"></i>${label}`;
      return;
    }
    const quiz = lessonQuiz(lesson) || quizzes.find(q => q.moduleId === moduleId);
    quizLink.classList.toggle('d-none', !quiz);
    if (!quiz) return;
    quizLink.href = `quiz.html?quiz=${encodeURIComponent(quiz.id)}`;
    const label = quiz.passed ? 'Review quiz' : quiz.lessonId === lesson.id ? 'Take quiz' : 'Take module quiz';
    quizLink.innerHTML = `<i class="bi bi-patch-question me-1"></i>${label}`;
  }

  function renderNav() {
    const done = flat.filter(l => l.completed).length, total = flat.length;
    nav.innerHTML = data.curriculum.map((m, mi) => {
      const open = flat[current]?.mi === mi;
      return `<div class="module-block">
        <button class="module-toggle ${open ? '' : 'collapsed'}" data-bs-toggle="collapse" data-bs-target="#lm${mi}" aria-expanded="${open}">
          <span><span class="module-title">Module ${mi + 1}: ${LMS.esc(m.title)}</span><small>${m.lessons.filter(l => l.completed).length}/${m.lessons.length} completed</small></span>
          <i class="bi bi-chevron-down"></i>
        </button>
        <div class="collapse ${open ? 'show' : ''}" id="lm${mi}">
          ${m.lessons.map(l => {
            const idx = flat.findIndex(f => f.id === l.id);
            return `<div class="lesson-link ${l.completed ? 'done' : ''} ${idx === current ? 'active' : ''}" data-idx="${idx}" role="button" tabindex="0" aria-current="${idx === current}">
              <i class="bi ${l.completed ? 'bi-check-circle-fill' : typeIcon[l.type] || 'bi-file-text'} ls-icon"></i>
              <span>${LMS.esc(l.title)}</span><span class="dur">${LMS.esc(l.duration)}</span></div>`;
          }).join('')}
        </div></div>`;
    }).join('');
    // the server's percentage (it stays 100 for a completed course)
    const pct = enrollment.progress;
    $('progressText').textContent = `${done} of ${total} lessons`;
    $('progressPct').textContent = pct + '%';
    const bar = $('courseProgressBar');
    bar.setAttribute('aria-valuenow', pct);
    bar.querySelector('.progress-bar').style.width = pct + '%';
  }

  // ---- Player: YouTube / Vimeo embeds driven by the existing controls (postMessage APIs) -----------
  const screen = document.querySelector('#player .video-screen');
  const screenDefault = screen.innerHTML;
  const fill = document.querySelector('#videoProgress .fill');
  const controls = ['ctrlPlay', 'ctrlBack', 'speed', 'ctrlCc'].map($);
  const player = { frame: null, provider: null, time: 0, duration: 0, playing: false, ended: false };

  const updateTime = () => {
    const d = player.duration || 0;
    $('timeLabel').textContent = `${fmt(player.time)} / ${fmt(d)}`;
    $('noteTime').textContent = fmt(player.time);
    fill.style.width = (d ? Math.min(100, player.time / d * 100) : 0) + '%';
    $('videoProgress').setAttribute('aria-valuenow', d ? Math.round(player.time / d * 100) : 0);
  };
  const setPlayIcon = () => { document.querySelector('#ctrlPlay i').className = player.playing ? 'bi bi-pause-fill' : 'bi bi-play-fill'; };
  const send = (yt, vimeo) => {
    if (!player.frame?.contentWindow) return;
    const target = LMS.ui.EMBED_ORIGINS[player.provider];
    const msg = player.provider === 'youtube' ? { event: 'command', func: yt[0], args: yt[1] || [] } : vimeo;
    player.frame.contentWindow.postMessage(JSON.stringify(msg), target);
  };
  const play = (on) => send([on ? 'playVideo' : 'pauseVideo'], { method: on ? 'play' : 'pause' });
  const seek = (s) => {
    player.time = Math.max(0, Math.min(player.duration || s, s)); updateTime();
    send(['seekTo', [player.time, true]], { method: 'setCurrentTime', value: player.time });
  };

  window.addEventListener('message', (e) => {
    // Only the embedded provider frame, from its exact origin, is listened to.
    if (!player.frame || e.source !== player.frame.contentWindow || e.origin !== LMS.ui.EMBED_ORIGINS[player.provider]) return;
    let msg;
    try { msg = typeof e.data === 'string' ? JSON.parse(e.data) : e.data; } catch { return; }
    if (!msg || typeof msg !== 'object') return;
    if (player.provider === 'youtube') {
      const info = msg.info && typeof msg.info === 'object' ? msg.info : {};
      if (Number.isFinite(info.duration) && info.duration > 0) player.duration = info.duration;
      if (Number.isFinite(info.currentTime)) player.time = info.currentTime;
      const state = msg.event === 'onStateChange' ? msg.info : info.playerState;
      if (Number.isInteger(state)) { player.playing = state === 1; if (state === 0) onEnded(); }
    } else {
      if (msg.event === 'ready') ['timeupdate', 'play', 'pause', 'ended'].forEach(v => send(null, { method: 'addEventListener', value: v }));
      const d = msg.data && typeof msg.data === 'object' ? msg.data : {};
      if (Number.isFinite(d.duration) && d.duration > 0) player.duration = d.duration;
      if (Number.isFinite(d.seconds)) player.time = d.seconds;
      if (msg.event === 'play') player.playing = true;
      if (msg.event === 'pause') player.playing = false;
      if (msg.event === 'ended') { player.playing = false; onEnded(); }
    }
    setPlayIcon(); updateTime();
  });

  function mountPlayer(l) {
    player.frame = null; player.provider = null; player.playing = false; player.ended = false;
    player.time = l.positionSeconds || 0; player.duration = l.durationSeconds || 0;
    const iframe = l.type === 'video' ? LMS.ui.videoEmbed(l.video, l.title, 'position:absolute;inset:0;width:100%;height:100%;border:0') : '';
    if (iframe) {
      screen.innerHTML = iframe;
      player.frame = screen.querySelector('iframe');
      player.provider = l.video.provider;
      player.frame.addEventListener('load', () => {
        if (player.provider === 'youtube') player.frame.contentWindow.postMessage(JSON.stringify({ event: 'listening', id: 'edunova', channel: 'widget' }), LMS.ui.EMBED_ORIGINS.youtube);
        else send(null, { method: 'addEventListener', value: 'timeupdate' });
      });
    } else {
      screen.innerHTML = screenDefault;
      $('playBtn').classList.add('d-none');
      $('videoCaption').textContent = l.type === 'video' ? 'No video has been added to this lesson yet.'
        : `This is a ${l.type} lesson — open the Overview tab below`;
    }
    controls.forEach(c => { c.disabled = !iframe; });
    setPlayIcon(); updateTime();
  }

  $('ctrlPlay').addEventListener('click', () => { if (player.frame) { player.playing = !player.playing; play(player.playing); setPlayIcon(); } });
  $('ctrlBack').addEventListener('click', () => { if (player.frame) seek(player.time - 10); });
  $('videoProgress').addEventListener('click', (e) => {
    if (!player.frame || !player.duration) return;
    const r = e.currentTarget.getBoundingClientRect();
    seek(Math.round((e.clientX - r.left) / r.width * player.duration));
  });
  $('speed').addEventListener('change', (e) => send(['setPlaybackRate', [Number(e.target.value)]], { method: 'setPlaybackRate', value: Number(e.target.value) }));
  $('ctrlCc').addEventListener('click', () => LMS.ui.toast('Captions are provided by the video player when the instructor has added them.', 'info', 'Captions'));
  $('ctrlFull').addEventListener('click', () => {
    const p = $('player');
    document.fullscreenElement ? document.exitFullscreen() : p.requestFullscreen?.();
  });

  // ---- Progress heartbeat (resume position + study time) ------------------------------------------------
  let lastBeat = Date.now();
  const beat = (force = false) => {
    if (!lesson || (!force && document.visibilityState !== 'visible')) return;
    const watched = Math.min(120, Math.round((Date.now() - lastBeat) / 1000));
    lastBeat = Date.now();
    const body = { watchedSeconds: document.visibilityState === 'visible' ? watched : 0 };
    if (player.frame) body.positionSeconds = Math.floor(player.time);
    LMS.api.saveProgress(lesson.id, body).catch(() => {});
  };
  setInterval(beat, 30000);
  document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') lastBeat = Date.now(); else beat(true); });

  // ---- Lesson loading -------------------------------------------------------------------------------------
  async function load(idx, { push = true } = {}) {
    idx = Math.max(0, Math.min(flat.length - 1, idx));
    if (lesson && idx !== current) beat(true);
    current = idx;
    renderNav();
    let l;
    try {
      l = await LMS.api.getLesson(flat[idx].id);
    } catch (err) {
      LMS.ui.toast(err.message || 'This lesson could not be loaded.', 'danger', 'Lesson');
      return;
    }
    quizzes = await quizzesReady;
    assignmentList = await assignmentsReady;
    if (current !== idx) return;  // the student already clicked another lesson
    lesson = l;
    lastBeat = Date.now();
    if (push) history.replaceState(null, '', `?course=${course.id}&lesson=${l.id}`);
    $('lessonTitle').textContent = l.title;
    $('bcLesson').textContent = l.title;
    $('moduleLabel').textContent = `Module ${flat[idx].mi + 1} · Lesson ${flat[idx].li + 1} · ${l.type[0].toUpperCase() + l.type.slice(1)}`;
    $('prevLesson').disabled = !l.previousLessonId;
    $('nextLesson').disabled = !l.nextLessonId;
    mountPlayer(l);
    renderOverview(l);
    renderMaterials(l.resources);
    renderNotes();
    loadQa(l.id);
    updateQuizLink();
    updateComplete();
    updateBookmark();
    if (l.type === 'assignment' && !l.completed && lessonAssignment(l)) {
      LMS.ui.toast(`This lesson is an assignment. Use “Open assignment” below to submit your work — ${lessonAssignment(l).completionRule === 'pass' ? 'a passing grade completes' : 'submitting it completes'} the lesson.`, 'info', 'Assignment lesson');
    }
    if (l.type === 'quiz' && !l.completed) {
      LMS.ui.toast(lessonQuiz(l) ? 'This lesson is a quiz. Use “Take quiz” below to start it — passing it completes the lesson.'
        : 'The instructor has not published the questions for this quiz yet.', 'info', 'Quiz lesson');
    }
  }

  function renderOverview(l) {
    const pane = $('tabOverview');
    const paragraphs = (l.body || '').split(/\n\s*\n/).filter(p => p.trim());
    pane.querySelector('p').innerHTML = paragraphs.length ? paragraphs.map(p => LMS.esc(p)).join('<br><br>')
      : 'The instructor has not added a description for this lesson yet.';
    const takeaways = pane.querySelector('.check-list');
    takeaways.innerHTML = (l.keyTakeaways || []).map(t => `<li>${LMS.esc(t)}</li>`).join('');
    takeaways.previousElementSibling.classList.toggle('d-none', !(l.keyTakeaways || []).length);
  }

  function renderMaterials(list) {
    const box = document.querySelector('#tabMaterials .d-grid');
    box.innerHTML = list.length ? list.map(r => {
      const [icon, tone] = kindIcon[r.kind] || kindIcon.other;
      const name = r.originalName || r.title;
      if (r.isLink) {
        const safe = /^https:\/\//.test(r.url || '');
        return `<div class="material-item"><span class="icon-box sm tone-${tone}"><i class="bi ${icon}"></i></span><div class="flex-grow-1"><div class="fw-semibold small">${LMS.esc(r.title)}</div><div class="small-xs text-muted">External resource</div></div>${safe ? `<a class="btn btn-light btn-sm" href="${LMS.esc(r.url)}" target="_blank" rel="noopener noreferrer" aria-label="Open link"><i class="bi bi-box-arrow-up-right"></i></a>` : ''}</div>`;
      }
      const safe = /^\/api\/v1\/learn\/resources\/\d+\/download\/$/.test(r.downloadUrl || '');
      return `<div class="material-item"><span class="icon-box sm tone-${tone}"><i class="bi ${icon}"></i></span><div class="flex-grow-1"><div class="fw-semibold small">${LMS.esc(r.title)}</div><div class="small-xs text-muted">${LMS.esc((r.kind === 'other' && /\.([a-z0-9]{1,5})$/i.test(name) ? name.split('.').pop() : r.kind).toUpperCase())} · ${sizeFmt(r.sizeBytes)}</div></div>${safe ? `<a class="btn btn-light btn-sm" href="${r.downloadUrl}" download="${LMS.esc(name)}" aria-label="Download ${LMS.esc(name)}"><i class="bi bi-download"></i></a>` : ''}</div>`;
    }).join('') : LMS.ui.empty({ icon: 'bi-folder2-open', title: 'No materials', text: 'This lesson has no downloadable materials.' });
  }

  function updateComplete() {
    const mc = $('markComplete');
    const byQuiz = !lesson.completed && !!lessonQuiz(lesson);  // completed by passing its quiz (U56)
    const byAssignment = !lesson.completed && !byQuiz && lessonAssignment(lesson);  // by submitting / passing it (Phase 9)
    mc.disabled = byQuiz || !!byAssignment;
    mc.innerHTML = lesson.completed ? '<i class="bi bi-check2-all me-1"></i>Completed'
      : byQuiz ? '<i class="bi bi-patch-question me-1"></i>Pass the quiz to complete'
        : byAssignment ? `<i class="bi bi-clipboard-check me-1"></i>${byAssignment.completionRule === 'pass' ? 'Pass the assignment to complete' : 'Submit the assignment to complete'}`
          : '<i class="bi bi-check2-circle me-1"></i>Mark as complete';
    mc.classList.toggle('btn-success', !lesson.completed);
    mc.classList.toggle('btn-light', lesson.completed);
  }

  async function complete(auto = false) {
    if (!lesson || lesson.completed) return;
    try {
      const res = await LMS.api.completeLesson(lesson.id);
      lesson.completed = true;
      flat[current].completed = true;
      data.curriculum[flat[current].mi].lessons[flat[current].li].completed = true;
      Object.assign(enrollment, res.enrollment);
      updateComplete(); renderNav();
      if (res.courseCompleted) LMS.ui.toast('You completed every lesson of this course. Congratulations!', 'success', 'Course completed');
      else LMS.ui.toast(auto ? 'Video finished — lesson marked as complete.' : 'Lesson marked as complete. Great work!', 'success', 'Progress saved');
    } catch (err) {
      LMS.ui.toast(LMS.esc(err.message || 'Progress could not be saved.'), err.status === 409 ? 'info' : 'danger', 'Progress');
    }
  }
  function onEnded() { if (!player.ended) { player.ended = true; complete(true); } }

  nav.addEventListener('click', (e) => { const el = e.target.closest('[data-idx]'); if (el) load(+el.dataset.idx); });
  nav.addEventListener('keydown', (e) => { const el = e.target.closest('[data-idx]'); if (el && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); load(+el.dataset.idx); } });
  $('prevLesson').addEventListener('click', () => load(current - 1));
  $('nextLesson').addEventListener('click', () => load(current + 1));
  $('markComplete').addEventListener('click', () => complete());

  // ---- Bookmark lesson ------------------------------------------------------------------------------------
  function updateBookmark() {
    const b = $('lessonBookmark');
    b.querySelector('i').className = lesson.bookmarked ? 'bi bi-bookmark-fill text-primary' : 'bi bi-bookmark';
    b.setAttribute('aria-pressed', lesson.bookmarked);
  }
  $('lessonBookmark').addEventListener('click', async () => {
    if (!lesson) return;
    const on = !lesson.bookmarked;
    try {
      await LMS.api.setLessonBookmark(lesson.id, on);
      lesson.bookmarked = on; updateBookmark();
      LMS.ui.toast(on ? 'Lesson bookmarked. Find it under Bookmarks.' : 'Lesson removed from bookmarks.', on ? 'success' : 'info', 'Bookmarks');
    } catch (err) { LMS.ui.toast(err.message || 'Could not update the bookmark.', 'danger', 'Bookmarks'); }
  });

  // ---- Notes (private to the student, linked to the video time) ---------------------------------------------
  function renderNotes() {
    const notes = lesson.notes;
    $('noteCount').textContent = notes.length;
    $('noteList').innerHTML = notes.length ? notes.map(n => `
      <div class="note-item d-flex gap-2"><div class="flex-grow-1"><span class="ts"><i class="bi bi-clock me-1"></i>${fmt(n.timestampSeconds)}</span><div>${LMS.esc(n.text)}</div></div>
      <button class="btn btn-link btn-sm text-muted p-0" data-del-note="${n.id}" aria-label="Delete note"><i class="bi bi-trash"></i></button></div>`).join('')
      : LMS.ui.empty({ icon: 'bi-journal-text', title: 'No notes yet', text: 'Notes you take while watching appear here, linked to the video time.' });
  }
  $('noteForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const ta = $('noteText');
    if (!ta.value.trim() || !lesson) return;
    try {
      const note = await LMS.api.addNote(lesson.id, { timestampSeconds: Math.floor(player.time), text: ta.value.trim() });
      lesson.notes = [...lesson.notes, note].sort((a, b) => a.timestampSeconds - b.timestampSeconds);
      ta.value = ''; renderNotes();
      LMS.ui.toast('Note saved.', 'success');
    } catch (err) { LMS.ui.toast(err.errors?.text?.[0] || err.message || 'The note could not be saved.', 'danger', 'Notes'); }
  });
  $('noteList').addEventListener('click', async (e) => {
    const b = e.target.closest('[data-del-note]'); if (!b) return;
    if (!await LMS.ui.confirm({ title: 'Delete this note?', message: 'This note will be permanently removed.', confirmText: 'Delete' })) return;
    try {
      await LMS.api.deleteNote(b.dataset.delNote);
      lesson.notes = lesson.notes.filter(n => String(n.id) !== b.dataset.delNote);
      renderNotes();
    } catch (err) { LMS.ui.toast(err.message || 'The note could not be deleted.', 'danger', 'Notes'); }
  });

  // ---- Q&A (Phase 10): this lesson's questions from the course's students and instructor --------------------------
  let threads = [], qaLesson = null;
  const renderQa = () => {
    $('qaCount').textContent = threads.length;
    $('qaList').innerHTML = threads.length ? threads.map(t => LMS.qa.thread(t)).join('')
      : LMS.ui.empty({ icon: 'bi-chat-square-text', title: 'No questions yet', text: 'Be the first to ask about this lesson.' });
  };
  async function loadQa(lessonId) {
    qaLesson = lessonId;
    $('qaList').innerHTML = '<div class="small text-muted">Loading questions…</div>';
    try {
      const rows = await LMS.api.getLessonThreads(lessonId);
      if (qaLesson !== lessonId) return;
      threads = rows;
      renderQa();
    } catch (err) {
      if (qaLesson !== lessonId) return;
      threads = [];
      $('qaCount').textContent = '0';
      $('qaList').innerHTML = err.status === 403
        ? LMS.ui.empty({ icon: 'bi-chat-square-text', title: 'Q&A is not available', text: LMS.esc(err.message) })
        : LMS.ui.error(() => loadQa(lessonId));
    }
  }
  LMS.qa.bind($('qaList'), (thread, id) => {
    threads = thread ? threads.map(t => String(t.id) === String(id) ? thread : t) : threads.filter(t => String(t.id) !== String(id));
    renderQa();
  });
  $('qaForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const ta = $('qaText'), text = ta.value.trim();
    if (text.length < 5) { LMS.ui.toast('Write at least 5 characters.', 'error', 'Question'); return; }
    const btn = $('qaForm').querySelector('[type=submit]');
    LMS.ui.loading(btn, true, 'Posting...');
    try {
      threads = [await LMS.api.askQuestion(lesson.id, text), ...threads];
      ta.value = ''; renderQa();
      LMS.ui.toast('Your question was posted. The instructor will be notified.', 'success', 'Question posted');
    } catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Question not posted'); }
    finally { LMS.ui.loading(btn, false); }
  });
  if (location.hash === '#qa') {  // a "replied to your question" notification
    bootstrap.Tab.getOrCreateInstance(document.querySelector('[data-bs-target="#tabQa"]')).show();
  }
  const me = LMS.session.user;
  if (me) {
    const av = document.querySelector('#qaForm .avatar');
    av.textContent = LMS.initials(me.name);
    av.style.background = me.color || LMS.colorFor(me.name);
  }

  // Start at ?lesson= (if it belongs to this course), else the resume point.
  const wanted = Number(LMS.qs('lesson'));
  const start = flat.findIndex(l => l.id === wanted);
  load(start > -1 ? start : Math.max(0, flat.findIndex(l => l.id === enrollment.resumeLessonId)));
});
