/* ==========================================================================
   EduNova LMS — Quiz page (Phase 8)
   quiz.html                       → the student's quizzes (from enrolled courses)
   quiz.html?quiz=<id>             → intro → questions (timer, navigator, flags) → results (score, review)
   quiz.html?quiz=<id>&attempt=<id> → a finished attempt's result (or resume a running one)
   Questions come from the attempt's frozen snapshot on the server. Correct answers and explanations
   arrive only after submitting, and only when the instructor allows it. Answers autosave; the
   deadline is the server's (a slow or sleeping tab can't extend it).
   ========================================================================== */
document.addEventListener('DOMContentLoaded', async () => {
  const $ = (id) => document.getElementById(id);
  const LETTERS = 'ABCD';
  const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
  const show = (id) => ['quizIntro', 'quizRun', 'quizResult'].forEach(s => $(s).classList.toggle('d-none', s !== id));
  // Server text is plain text: escape it; `backticks` become <code> spans (the only formatting).
  const rich = (s) => LMS.esc(s).replace(/`([^`]+)`/g, '<code>$1</code>');
  const num = (n) => String(Math.round(Number(n) * 100) / 100);
  const intro = $('quizIntro');

  // Never show the prototype's sample quiz while loading.
  ['quizTitle', 'runTitle', 'bcQuiz'].forEach(id => { $(id).textContent = 'Quiz'; });
  $('quizSubtitle').textContent = 'Loading…';
  ['infoQuestions', 'infoTime', 'infoPass', 'infoAttempts'].forEach(id => { $(id).textContent = '—'; });
  $('startQuiz').disabled = true;

  const fail = ({ icon = 'bi-exclamation-circle', title, text, action = '' }) => {
    show('quizIntro');
    intro.innerHTML = LMS.ui.empty({ icon, title, text, action });
  };
  const failFor = (err) => {
    if (err.status === 403) fail({ icon: 'bi-lock', title: 'You are not enrolled in this course', text: 'Enroll in the course to take its quizzes.', action: '<a href="my-courses.html" class="btn btn-primary">My courses</a>' });
    else if (err.status === 404) fail({ icon: 'bi-patch-question', title: 'Quiz not found', text: 'This quiz is not available. It may have been removed by the instructor.', action: '<a href="quiz.html" class="btn btn-primary">My quizzes</a>' });
    else fail({ title: 'Something went wrong', text: LMS.esc(err.message || 'Please reload the page.') });
  };

  await LMS.ready;
  const quizId = LMS.qs('quiz');
  const attemptParam = LMS.qs('attempt');
  if (!quizId) { renderList(); return; }
  if (!/^\d+$/.test(quizId) || (attemptParam && !/^\d+$/.test(attemptParam))) { fail({ title: 'Quiz not found', text: 'This link is not valid.' }); return; }

  let quiz = null;        // intro data
  let attempt = null;     // running attempt
  let answers = [], flags = [], idx = 0, timer = null, deadline = null, clockOffset = 0, finishing = false, warned = false;

  // ---- My quizzes (no ?quiz=) -----------------------------------------------------------------------------------
  async function renderList() {
    document.title = `Quizzes — ${LMS.config.brand}`;
    $('bcCourse').closest('li').classList.add('d-none');
    $('bcQuiz').textContent = 'Quizzes';
    let rows;
    try { rows = await LMS.api.getMyQuizzes(); } catch (err) { failFor(err); return; }
    const state = (q) => {
      if (q.openAttemptId) return [LMS.ui.status('In progress', 'warning'), 'Resume'];
      if (q.passed) return [LMS.ui.status('Passed', 'success'), 'Review'];
      if (q.attemptsUsed) return [LMS.ui.status('Not passed', 'danger'), q.attemptsLeft === 0 || q.availability !== 'open' ? 'Review' : 'Retake'];
      if (q.availability === 'closed') return [LMS.ui.status('Closed', 'muted'), 'View'];
      if (q.availability === 'not_yet') return [LMS.ui.status('Opens soon', 'muted'), 'View'];
      return [LMS.ui.status('Not started', 'primary'), 'Start'];
    };
    intro.innerHTML = `
      <span class="icon-box lg tone-primary mb-3"><i class="bi bi-patch-question"></i></span>
      <h1 class="h3 mb-2">My quizzes</h1>
      <p class="text-muted mb-4">Quizzes from the courses you are enrolled in.</p>
      ${rows.length ? rows.map(q => {
        const [badge, label] = state(q);
        const where = [q.moduleNumber ? `Module ${q.moduleNumber}` : '', LMS.esc(q.course.title)].filter(Boolean).join(' · ');
        const best = q.bestScore !== null ? ` · Best ${num(q.bestScore)}%` : '';
        return `<div class="list-row">
          <span class="icon-box sm tone-${q.passed ? 'success' : 'primary'}"><i class="bi bi-patch-question"></i></span>
          <div class="flex-grow-1 min-w-0"><div class="title text-truncate">${LMS.esc(q.title)}</div>
            <div class="sub">${where} · ${q.questionCount} question${q.questionCount === 1 ? '' : 's'}${best}</div></div>
          ${badge}
          <a href="quiz.html?quiz=${q.id}" class="btn btn-light btn-sm">${label}</a>
        </div>`;
      }).join('') : LMS.ui.empty({ icon: 'bi-patch-question', title: 'No quizzes yet', text: 'Quizzes from your courses will appear here.', action: '<a href="my-courses.html" class="btn btn-primary">My courses</a>' })}`;
  }

  // ---- Intro ------------------------------------------------------------------------------------------------------
  function learningLink(courseId, lessonId) {
    return `learning.html?course=${encodeURIComponent(courseId)}${lessonId ? `&lesson=${encodeURIComponent(lessonId)}` : ''}`;
  }

  function renderIntro() {
    document.title = `Quiz: ${quiz.title} — ${LMS.config.brand}`;
    $('bcCourse').textContent = quiz.course.title;
    $('bcCourse').href = learningLink(quiz.course.id, quiz.lessonId);
    $('continueCourse').href = learningLink(quiz.course.id, quiz.lessonId);
    ['quizTitle', 'runTitle', 'bcQuiz'].forEach(id => { $(id).textContent = quiz.title; });
    $('quizSubtitle').textContent = [quiz.moduleNumber ? `Module ${quiz.moduleNumber}` : '', quiz.course.title].filter(Boolean).join(' · ');
    $('infoQuestions').textContent = quiz.questionCount;
    $('infoTime').textContent = quiz.timeLimitMinutes ? `${quiz.timeLimitMinutes} min` : 'No limit';
    $('infoPass').textContent = `${quiz.passMark}%`;
    $('infoAttempts').textContent = quiz.attemptsLeft === null ? 'Unlimited' : quiz.attemptsLeft;
    $('timerRule').textContent = quiz.timeLimitMinutes
      ? 'The quiz is submitted automatically when the timer reaches zero.'
      : 'There is no time limit. Your answers are saved as you go.';
    const list = $('timerRule').parentElement;
    list.querySelector('[data-quiz-description]')?.remove();
    if (quiz.description) list.insertAdjacentHTML('afterbegin', `<li data-quiz-description>${LMS.esc(quiz.description)}</li>`);

    const btn = $('startQuiz');
    const last = quiz.attempts.find(a => a.status !== 'in_progress');
    btn.disabled = false;
    btn.dataset.action = 'start';
    if (quiz.openAttemptId) btn.innerHTML = '<i class="bi bi-play-fill me-1"></i>Resume quiz';
    else if (quiz.canStart) btn.innerHTML = `<i class="bi bi-${quiz.attemptsUsed ? 'arrow-repeat' : 'play-fill'} me-1"></i>${quiz.attemptsUsed ? 'Retake quiz' : 'Start quiz'}`;
    else if (last) { btn.dataset.action = 'result'; btn.innerHTML = '<i class="bi bi-clipboard-data me-1"></i>View your result'; }
    else {
      btn.disabled = true;
      btn.innerHTML = quiz.availability === 'not_yet' && quiz.availableFrom
        ? `<i class="bi bi-clock me-1"></i>Opens ${LMS.esc(LMS.fmtDate(quiz.availableFrom))}`
        : '<i class="bi bi-lock me-1"></i>This quiz is closed';
    }
    intro.querySelector('[data-quiz-history]')?.remove();
    if (last) {
      const note = quiz.attemptsLeft === 0 ? ' You have used all your attempts.' : quiz.availability === 'closed' ? ' This quiz is closed.' : '';
      btn.insertAdjacentHTML('afterend', `<p class="small text-muted mt-3 mb-0" data-quiz-history>Best score ${num(quiz.bestScore)}% · ${quiz.passed ? 'Passed' : 'Not passed yet'} · ${quiz.attemptsUsed} attempt${quiz.attemptsUsed === 1 ? '' : 's'} used.${note}</p>`);
    }
  }

  async function loadQuiz() {
    quiz = await LMS.api.getQuiz(quizId);
    renderIntro();
  }

  // ---- Running an attempt ----------------------------------------------------------------------------------------------
  async function begin() {
    const btn = $('startQuiz');
    LMS.ui.loading(btn, true, 'Starting…');
    let a;
    try { a = await LMS.api.startQuizAttempt(quizId); } catch (err) {
      LMS.ui.loading(btn, false);  // restore first: loadQuiz() then sets the button's real state
      LMS.ui.toast(LMS.esc(err.message || 'The quiz could not be started.'), err.status === 409 ? 'warning' : 'error', 'Quiz');
      try { await loadQuiz(); } catch { /* keep the current screen */ }
      return;
    }
    LMS.ui.loading(btn, false);
    if (a.status === 'in_progress') run(a); else showResult(a, false);
  }

  function run(a) {
    attempt = a; finishing = false; warned = false;
    answers = a.answers.map(x => x.selected);
    flags = a.answers.map(x => x.flagged);
    idx = Math.max(0, answers.findIndex(x => x === null));
    clockOffset = Date.parse(a.serverNow) - Date.now();
    deadline = a.deadlineAt ? Date.parse(a.deadlineAt) : null;
    history.replaceState(null, '', `?quiz=${quizId}&attempt=${a.id}`);
    $('runTitle').textContent = a.quizTitle;
    show('quizRun');
    clearInterval(timer);
    if (deadline) { timer = setInterval(tick, 1000); tick(); } else { $('timerText').textContent = 'No limit'; $('timer').classList.remove('warning'); }
    render();
  }

  function tick() {
    const remaining = Math.max(0, Math.ceil((deadline - (Date.now() + clockOffset)) / 1000));
    $('timerText').textContent = fmt(remaining);
    $('timer').classList.toggle('warning', remaining <= 60);
    if (remaining <= 60 && remaining > 0 && !warned) { warned = true; LMS.ui.toast('One minute remaining!', 'warning', 'Hurry up'); }
    if (remaining <= 0) {
      clearInterval(timer);
      LMS.ui.toast('Time is up — your quiz was submitted automatically.', 'warning', 'Time up');
      finish();
    }
  }

  function render() {
    const total = attempt.questions.length;
    const item = attempt.questions[idx];
    $('qCounter').textContent = `Question ${idx + 1} of ${total}`;
    $('questionText').innerHTML = `<span class="text-primary me-1">${idx + 1}.</span> ${rich(item.text)}`;
    $('options').innerHTML = item.choices.map((o, i) => `
      <div class="answer-option ${answers[idx] === i ? 'selected' : ''}" role="radio" tabindex="0" aria-checked="${answers[idx] === i}" data-opt="${i}">
        <span class="letter">${LETTERS[i]}</span><span>${rich(o)}</span>
      </div>`).join('');
    const answered = answers.filter(a => a !== null).length;
    $('quizProgress').querySelector('.progress-bar').style.width = (answered / total * 100) + '%';
    $('quizProgress').setAttribute('aria-valuenow', Math.round(answered / total * 100));
    $('prevQ').disabled = idx === 0;
    $('nextQ').innerHTML = idx === total - 1 ? 'Review &amp; submit<i class="bi bi-check2 ms-1"></i>' : 'Next<i class="bi bi-chevron-right ms-1"></i>';
    $('flagBtn').classList.toggle('btn-warning', flags[idx]);
    $('flagBtn').classList.toggle('btn-light', !flags[idx]);
    $('flagBtn').setAttribute('aria-pressed', flags[idx]);
    $('qNav').innerHTML = attempt.questions.map((_, i) =>
      `<button class="${answers[i] !== null ? 'answered' : ''} ${i === idx ? 'current' : ''} ${flags[i] ? 'flagged' : ''}" data-go="${i}" aria-label="Question ${i + 1}${answers[i] !== null ? ', answered' : ''}${flags[i] ? ', flagged' : ''}">${i + 1}</button>`).join('');
  }

  // Autosave: changed positions are sent together, one request at a time.
  const pending = new Set();
  let saveT = null, saving = Promise.resolve();
  function queueSave(position) {
    pending.add(position);
    clearTimeout(saveT);
    saveT = setTimeout(flush, 400);
  }
  function flush() {
    clearTimeout(saveT);
    if (!pending.size || !attempt || finishing) return saving;
    const batch = [...pending].map(p => ({ position: p, selected: answers[p], flagged: flags[p] }));
    pending.clear();
    const id = attempt.id;
    saving = saving.then(() => LMS.api.saveQuizAnswers(id, batch)).catch(async (err) => {
      if (err.status === 409) {  // time is up or already submitted elsewhere: show the stored result
        clearInterval(timer);
        LMS.ui.toast(LMS.esc(err.message), 'warning', 'Quiz');
        try { showResult(await LMS.api.getQuizAttempt(id), false); } catch { /* stay */ }
      } else {
        batch.forEach(b => pending.add(b.position));  // retried with the next change or on submit
        LMS.ui.toast('Your last answer could not be saved yet. It will be sent again.', 'warning', 'Connection');
      }
    });
    return saving;
  }

  function select(i) { if (finishing) return; answers[idx] = i; render(); queueSave(idx); }

  $('options').addEventListener('click', (e) => { const o = e.target.closest('[data-opt]'); if (o) select(+o.dataset.opt); });
  $('options').addEventListener('keydown', (e) => {
    const o = e.target.closest('[data-opt]');
    if (o && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); select(+o.dataset.opt); }
  });
  document.addEventListener('keydown', (e) => {
    if (!attempt || $('quizRun').classList.contains('d-none') || e.target.matches('input, textarea')) return;
    const n = 'abcd'.indexOf(e.key.toLowerCase());
    if (n > -1 && n < attempt.questions[idx].choices.length) select(n);
    if (e.key === 'ArrowRight' && idx < attempt.questions.length - 1) { idx++; render(); }
    if (e.key === 'ArrowLeft' && idx > 0) { idx--; render(); }
  });
  $('qNav').addEventListener('click', (e) => { const b = e.target.closest('[data-go]'); if (b) { idx = +b.dataset.go; render(); } });
  $('prevQ').addEventListener('click', () => { if (idx > 0) { idx--; render(); } });
  $('nextQ').addEventListener('click', () => { if (idx < attempt.questions.length - 1) { idx++; render(); } else submit(); });
  $('flagBtn').addEventListener('click', () => { flags[idx] = !flags[idx]; render(); queueSave(idx); });
  $('submitQuiz').addEventListener('click', submit);
  $('startQuiz').addEventListener('click', () => {
    if ($('startQuiz').dataset.action === 'result') {
      const last = quiz.attempts.find(a => a.status !== 'in_progress');
      if (last) openAttempt(last.id);
    } else begin();
  });
  $('retakeQuiz').addEventListener('click', begin);

  async function submit() {
    const unanswered = answers.filter(a => a === null).length;
    const ok = await LMS.ui.confirm({
      title: 'Submit your quiz?',
      message: unanswered ? `You have <strong>${unanswered}</strong> unanswered question${unanswered > 1 ? 's' : ''}. Unanswered questions are marked incorrect.` : 'You have answered all questions. You cannot change your answers after submitting.',
      confirmText: 'Submit quiz', variant: unanswered ? 'danger' : 'primary', icon: 'bi-send'
    });
    if (ok) finish();
  }

  async function finish() {
    if (finishing || !attempt) return;
    finishing = true;
    clearInterval(timer);
    clearTimeout(saveT);
    pending.clear();
    const btn = $('submitQuiz');
    LMS.ui.loading(btn, true, 'Submitting…');
    try {
      await saving.catch(() => {});
      const all = answers.map((selected, position) => ({ position, selected, flagged: flags[position] }));
      const result = await LMS.api.submitQuizAttempt(attempt.id, all);
      showResult(result, true);
    } catch (err) {
      finishing = false;
      if (deadline) timer = setInterval(tick, 1000);
      LMS.ui.toast(LMS.esc(err.message || 'The quiz could not be submitted.') + ' Please try again.', 'error', 'Not submitted');
    } finally { LMS.ui.loading(btn, false); }
  }

  // ---- Results ------------------------------------------------------------------------------------------------------
  async function openAttempt(id) {
    try {
      const a = await LMS.api.getQuizAttempt(id);
      if (a.status === 'in_progress') run(a); else showResult(a, false);
    } catch (err) { failFor(err); }
  }

  function showResult(a, justSubmitted) {
    attempt = null; finishing = false;
    clearInterval(timer);
    const r = a.result;
    history.replaceState(null, '', `?quiz=${quizId}&attempt=${a.id}`);
    show('quizResult');
    window.scrollTo({ top: 0, behavior: 'smooth' });

    const pct = Math.round(r.scorePercent);
    const ring = $('scoreRing');
    ring.style.setProperty('--p', 0);
    let p = 0;
    const anim = setInterval(() => { p = Math.min(pct, p + 2); ring.style.setProperty('--p', p); $('scorePct').textContent = p + '%'; if (p >= pct) clearInterval(anim); }, 16);
    ring.style.background = `conic-gradient(${r.passed ? 'var(--el-success)' : 'var(--el-danger)'} calc(var(--p) * 1%), var(--el-surface-2) 0)`;

    const scored = `You scored <strong>${r.correctCount}/${a.totalQuestions}</strong>${r.pointsPossible !== a.totalQuestions ? ` (${r.pointsEarned}/${r.pointsPossible} points, ${num(r.scorePercent)}%)` : ` (${num(r.scorePercent)}%)`}.`;
    const late = r.expired ? ' Time ran out, so the answers saved before the deadline were scored.' : '';
    $('resultTitle').textContent = r.passed ? 'Congratulations, you passed! 🎉' : 'Not quite — keep practising';
    $('resultText').innerHTML = r.passed
      ? `${scored} The passing score is ${a.passMark}%.${late} Your result has been saved to your progress.`
      : `${scored} You need ${a.passMark}% to pass.${late} ${a.reviewAvailable ? 'Review the explanations below and try again.' : ''}`;
    $('rCorrect').textContent = r.correctCount;
    $('rWrong').textContent = r.incorrectCount;
    $('rTime').textContent = fmt(r.timeTakenSeconds || 0);

    const retake = $('retakeQuiz');
    retake.disabled = !r.canRetake;
    retake.innerHTML = r.canRetake ? '<i class="bi bi-arrow-repeat me-1"></i>Retake quiz'
      : `<i class="bi bi-lock me-1"></i>${r.attemptsLeft === 0 ? 'No attempts left' : 'Retake not available'}`;
    $('continueCourse').href = learningLink(a.courseId, a.lessonId);

    if (a.reviewAvailable) {
      $('reviewTitle').textContent = 'Review your answers';
      $('reviewList').innerHTML = a.review.map((item) => {
        const sel = item.selected, right = item.isCorrect;
        return `<div class="review-item el-card">
          <div class="d-flex justify-content-between gap-3 mb-3"><strong>${item.position + 1}. ${rich(item.text)}</strong>
            ${right ? LMS.ui.status('Correct', 'success') : LMS.ui.status(sel === null ? 'Unanswered' : 'Incorrect', 'danger')}</div>
          ${item.choices.map((o, j) => `<div class="answer-option ${j === item.correctIndex ? 'correct' : j === sel ? 'wrong' : ''}" style="cursor:default">
            <span class="letter">${LETTERS[j]}</span><span class="flex-grow-1">${rich(o)}</span>
            ${j === item.correctIndex ? '<i class="bi bi-check-circle-fill text-success"></i>' : j === sel ? '<i class="bi bi-x-circle-fill text-danger"></i>' : ''}</div>`).join('')}
          ${item.explanation ? `<div class="feedback-box small mt-2"><strong><i class="bi bi-lightbulb me-1"></i>Explanation:</strong> ${rich(item.explanation)}</div>` : ''}
        </div>`;
      }).join('');
    } else {
      $('reviewTitle').textContent = 'Answer review';
      $('reviewList').innerHTML = `<div class="el-card">${LMS.ui.empty({ icon: 'bi-eye-slash', title: 'Answers are not shown for this quiz', text: 'Your instructor has chosen not to show the correct answers. Your score is saved.' })}</div>`;
    }
    if (justSubmitted) LMS.ui.toast(`Quiz submitted. You scored ${num(r.scorePercent)}%.`, r.passed ? 'success' : 'warning', 'Quiz complete');
    loadQuiz().catch(() => {});  // refresh attempts left / best score for the intro (not shown now)
  }

  // ---- Start ------------------------------------------------------------------------------------------------------------
  try { await loadQuiz(); } catch (err) {
    if (!attemptParam) { failFor(err); return; }
  }
  if (attemptParam) openAttempt(attemptParam); else show('quizIntro');
});
