/* Course details page — renders the course from ?id= using the API (Phase 5) */
document.addEventListener('DOMContentLoaded', () => {
  const $ = (id) => document.getElementById(id);
  const typeIcon = { video: 'bi-play-circle', reading: 'bi-file-text', quiz: 'bi-patch-question', assignment: 'bi-clipboard-check' };
  const STATUS_LABELS = { draft: 'Draft', pending: 'In review', rejected: 'Changes requested', archived: 'Archived' };
  const id = LMS.qs('id');
  const notFound = () => { location.replace('404.html'); };
  $('ratingBig').textContent = '—';  // never flash the prototype's sample rating

  if (!/^\d+$/.test(id || '')) { notFound(); return; }

  const load = () => LMS.api.getCourse(id).then(render).catch(err => {
    if (err.status === 404) { notFound(); return; }  // unknown, unpublished or not visible to this user
    $('courseTitle').textContent = 'This course could not be loaded';
    $('courseDesc').textContent = '';
    $('enrollCard').innerHTML = `<div class="p-3">${LMS.ui.error(load)}</div>`;
  });
  load();

  function render(c) {
    const inst = c.instructorInfo;
    const lessons = c.curriculum.flatMap(m => m.lessons);
    const updated = c.updated ? `Updated ${LMS.fmtDate(c.updated, { month: 'long', year: 'numeric' })}` : '';

    document.title = `${c.title} — ${LMS.config.brand}`;
    const bc = $('bcCategory');
    bc.textContent = c.categoryName; bc.href = `courses.html?category=${encodeURIComponent(c.category)}`;
    $('courseTitle').textContent = c.title;
    $('courseDesc').textContent = c.description;
    $('heroBadges').innerHTML = `${LMS.ui.level(c.level)}${c.rating >= 4.8 ? '<span class="badge-soft" style="background:rgba(245,158,11,.18);color:#FBBF24"><i class="bi bi-trophy"></i>Bestseller</span>' : ''}${
      c.status && c.status !== 'published' ? `<span class="badge-soft" style="background:rgba(245,158,11,.18);color:#FBBF24"><i class="bi bi-eye-slash"></i>${LMS.esc(STATUS_LABELS[c.status] || c.status)} — only visible to you</span>` : ''}`;
    $('heroMeta').innerHTML = `
    <span class="meta-item"><span class="rating-value text-warning">${LMS.ui.ratingText(c.rating)}</span>${LMS.ui.stars(c.rating)} (${LMS.fmt(c.reviews)} review${c.reviews === 1 ? '' : 's'})</span>
    <span class="meta-item"><i class="bi bi-people"></i>${LMS.fmt(c.students)} student${c.students === 1 ? '' : 's'}</span>
    <span class="meta-item">${LMS.ui.avatar(inst.name, 'sm', inst.color)} Created by <strong class="text-white">${LMS.esc(inst.name)}</strong></span>
    ${updated ? `<span class="meta-item"><i class="bi bi-arrow-repeat"></i>${updated}</span>` : ''}`;

    // What you'll learn / requirements / description
    $('objectives').innerHTML = c.objectives.map(o => `<li class="col pe-3">${LMS.esc(o)}</li>`).join('');
    $('requirementsList').innerHTML = (c.requirements.length ? c.requirements : ['No special requirements.'])
      .map(r => `<li>${LMS.esc(r)}</li>`).join('');
    const paragraphs = (c.longDescription || c.description).split(/\n\s*\n/).filter(p => p.trim());
    $('longDesc').innerHTML = paragraphs.map((p, i) => `<p${i === paragraphs.length - 1 ? ' class="mb-0"' : ''}>${LMS.esc(p)}</p>`).join('');

    // Curriculum outline (titles only: lesson content is never part of this response)
    $('curriculumSummary').textContent = `${c.curriculum.length} module${c.curriculum.length === 1 ? '' : 's'} · ${lessons.length} lesson${lessons.length === 1 ? '' : 's'} · ${c.hours}h total length`;
    $('curriculum').innerHTML = c.curriculum.length ? c.curriculum.map((m, i) => `
    <div class="accordion-item">
      <h2 class="accordion-header"><button class="accordion-button ${i ? 'collapsed' : ''}" type="button" data-bs-toggle="collapse" data-bs-target="#mod${i}" aria-expanded="${!i}">
        <span class="fw-semibold">Module ${i + 1}: ${LMS.esc(m.title)}</span><span class="ms-auto me-3 small text-muted fw-normal">${m.lessons.length} lesson${m.lessons.length === 1 ? '' : 's'}</span></button></h2>
      <div id="mod${i}" class="accordion-collapse collapse ${i ? '' : 'show'}"><div class="accordion-body py-2">
        ${m.lessons.map(l => `<div class="curriculum-item"><i class="bi ${typeIcon[l.type] || 'bi-file-text'} text-muted"></i><span class="flex-grow-1">${LMS.esc(l.title)}</span>
          ${l.isPreview ? `<a href="#" class="small fw-semibold" data-preview="${l.id}">Preview</a>` : '<i class="bi bi-lock small text-muted"></i>'}<span class="small text-muted" style="width:52px;text-align:right">${LMS.esc(l.duration)}</span></div>`).join('')}
      </div></div>
    </div>`).join('') : LMS.ui.empty({ icon: 'bi-diagram-3', title: 'Curriculum coming soon', text: 'The instructor has not published any lessons yet.' });

    // Instructor (bio/expertise from the profile; no invented claims)
    const about = inst.bio || (inst.expertise ? `Areas of expertise: ${inst.expertise}.` : '');
    $('instructorBox').innerHTML = `
    <h4 class="mb-4">Your instructor</h4>
    <div class="d-flex gap-3 align-items-start flex-wrap flex-sm-nowrap">
      ${LMS.ui.avatar(inst.name, 'xl', inst.color)}
      <div>
        <h5 class="mb-1">${LMS.esc(inst.name)}</h5>
        <p class="text-primary fw-semibold small mb-2">${LMS.esc(inst.title)}</p>
        <div class="d-flex flex-wrap gap-3 small text-muted mb-3">
          <span><i class="bi bi-star-fill text-warning me-1"></i>${LMS.ui.ratingText(inst.rating)} rating</span>
          <span><i class="bi bi-people me-1"></i>${LMS.fmt(inst.students)} student${inst.students === 1 ? '' : 's'}</span>
          <span><i class="bi bi-play-circle me-1"></i>${LMS.fmt(inst.courses)} course${inst.courses === 1 ? '' : 's'}</span>
        </div>
        ${about ? `<p class="text-muted mb-0">${LMS.esc(about)}</p>` : ''}
      </div>
    </div>`;

    // Reviews (Phase 12): real summary, list and the enrolled student's own review
    loadReviews(c.id);

    // Enroll card (real price only; paid courses are simulated purchases: no payment, D5/§4.9)
    $('enrollCard').innerHTML = `
    ${LMS.ui.thumb(c, { bookmark: true })}
    <div class="p-3">
      <div class="d-flex align-items-center gap-2 mb-3">${c.price === 0 ? '<span class="h3 mb-0 text-success fw-bold">Free</span>' : `<span class="h3 mb-0 fw-bold">${LMS.config.currency}${c.price}</span>`}</div>
      <button class="btn btn-primary btn-lg w-100 mb-2" id="enrollBtn"><i class="bi bi-lightning-charge me-1"></i>Enroll now</button>
      <button class="btn btn-light w-100 mb-3" data-bookmark="${c.id}"><i class="bi ${LMS.bookmarks.has(c.id) ? 'bi-bookmark-fill' : 'bi-bookmark'}"></i> <span>Save for later</span></button>
      <h6 class="mb-2">This course includes</h6>
      <ul class="list-unstyled mb-3">
        <li><span><i class="bi bi-clock me-2"></i>Duration</span><span class="fw-semibold">${c.hours} hours</span></li>
        <li><span><i class="bi bi-play-btn me-2"></i>Lessons</span><span class="fw-semibold">${LMS.fmt(c.lessons)}</span></li>
        <li><span><i class="bi bi-bar-chart me-2"></i>Level</span><span class="fw-semibold">${LMS.esc(c.level)}</span></li>
        <li><span><i class="bi bi-translate me-2"></i>Language</span><span class="fw-semibold">${LMS.esc(c.language)}</span></li>
        <li><span><i class="bi bi-patch-question me-2"></i>Quizzes</span><span class="fw-semibold">${LMS.fmt(c.quizzes)}</span></li>
        <li class="border-0"><span><i class="bi bi-award me-2"></i>Certificate</span><span class="fw-semibold">Yes</span></li>
      </ul>
      <div class="d-flex justify-content-center gap-2">
        <button class="btn btn-light btn-sm" id="shareBtn"><i class="bi bi-share me-1"></i>Share</button>
        <button class="btn btn-light btn-sm" id="giftBtn"><i class="bi bi-gift me-1"></i>Gift course</button>
      </div>
    </div>`;
    const enrollBtn = $('enrollBtn');
    const learnUrl = `student/learning.html?course=${c.id}`;
    let enrolled = false;
    const showEnrolled = (e) => {
      enrolled = true;
      const label = e.status === 'completed' ? 'Review course' : e.status === 'not-started' ? 'Start learning' : 'Continue learning';
      enrollBtn.innerHTML = `<i class="bi bi-play-circle me-1"></i>${label}`;
    };
    LMS.ready.then((s) => {
      if (s.user?.role !== 'student') return;
      LMS.api.getEnrollments({ course: c.id }).then(list => { if (list[0]) showEnrolled(list[0]); }).catch(() => {});
    });
    enrollBtn.addEventListener('click', async () => {
      await LMS.ready;
      const user = LMS.session.user;
      if (enrolled) { location.href = learnUrl; return; }
      if (!user) {
        LMS.ui.toast('Please log in with a student account to enroll.', 'info', 'Log in to enroll');
        setTimeout(() => { location.href = `login.html?next=${encodeURIComponent(location.pathname + location.search)}`; }, 900);
        return;
      }
      if (user.role !== 'student') { LMS.ui.toast('Only student accounts can enroll in courses.', 'info', 'Students only'); return; }
      if (c.price > 0 && !await LMS.ui.confirm({
        title: 'Simulated purchase', variant: 'primary', icon: 'bi-bag-check', confirmText: 'Enroll (no payment)',
        message: `Payments are not connected yet, so no money is charged. Your enrollment is recorded as a simulated purchase of ${LMS.esc(LMS.config.currency)}${LMS.esc(c.price)}.`
      })) return;
      LMS.ui.loading(enrollBtn, true, 'Enrolling...');
      try {
        await LMS.api.enroll(c.id, c.price);
        LMS.ui.toast('You are enrolled. Opening the first lesson…', 'success', 'Enrolled');
        setTimeout(() => { location.href = learnUrl; }, 700);
      } catch (err) {
        LMS.ui.loading(enrollBtn, false);
        if (err.status === 409 && /already enrolled/i.test(err.message)) { location.href = learnUrl; return; }
        LMS.ui.toast(err.message || 'Enrollment failed. Please try again.', 'danger', 'Could not enroll');
      }
    });
    $('shareBtn').addEventListener('click', () => {
      navigator.clipboard?.writeText(location.href);
      LMS.ui.toast('Course link copied to clipboard.', 'info', 'Link copied');
    });
    $('giftBtn').addEventListener('click', () => LMS.ui.toast('Gifting will be available once payments are connected.', 'info', 'Coming soon'));

    // Related courses
    LMS.api.getRelatedCourses(c.id).then(list => {
      $('relatedGrid').innerHTML = list.length ? list.map(x => `<div class="col-md-6 col-lg-4">${LMS.ui.courseCard(x)}</div>`).join('')
        : `<div class="col-12">${LMS.ui.empty({ icon: 'bi-collection', title: 'No related courses yet', text: 'Browse the catalog for more courses.' })}</div>`;
    }).catch(() => { $('relatedGrid').innerHTML = ''; });
  }

  /* ---- Reviews (Phase 12) ------------------------------------------------ */
  const reviewState = { courseId: null, page: 1, rows: [], data: null, editing: false, rating: 0 };
  const starPicker = (value) => [1, 2, 3, 4, 5].map(n => `<button type="button" class="btn btn-link p-0 text-warning fs-5" data-star="${n}" aria-label="${n} star${n === 1 ? '' : 's'}" aria-pressed="${n <= value}"><i class="bi ${n <= value ? 'bi-star-fill' : 'bi-star'}"></i></button>`).join('');
  const reviewRow = (r, own) => `
    <div class="d-flex gap-3 py-3 border-top" data-review="${r.id}">
      ${LMS.ui.avatar(r.name, '', r.color)}
      <div class="flex-grow-1 min-w-0">
        <div class="d-flex align-items-center gap-2 flex-wrap"><strong>${LMS.esc(r.name)}</strong>${LMS.ui.stars(r.rating)}<span class="small text-muted">${LMS.esc(LMS.timeAgo(r.createdAt))}${r.updatedAt && new Date(r.updatedAt) - new Date(r.createdAt) > 60000 ? ' · edited' : ''}</span></div>
        ${r.comment ? `<p class="text-muted mb-0 mt-1">${LMS.esc(r.comment).replace(/\n/g, '<br>')}</p>` : ''}
        ${own ? `<div class="d-flex gap-2 mt-2"><button class="btn btn-light btn-sm" id="editReviewBtn"><i class="bi bi-pencil me-1"></i>Edit</button><button class="btn btn-light btn-sm text-danger" id="deleteReviewBtn"><i class="bi bi-trash me-1"></i>Delete</button></div>` : ''}
      </div>
    </div>`;
  const reviewForm = (mine) => `
    <form class="border-top py-3" id="reviewForm" novalidate>
      <h6 class="mb-2">${mine ? 'Edit your review' : 'Rate this course'}</h6>
      <div class="d-flex gap-1 mb-2" id="reviewStars" role="group" aria-label="Your rating">${starPicker(reviewState.rating)}</div>
      <label class="form-label small text-muted" for="reviewComment">Your review (optional)</label>
      <textarea class="form-control mb-2" id="reviewComment" rows="3" maxlength="2000" placeholder="What did you like? What could be better?">${LMS.esc(mine?.comment || '')}</textarea>
      <div class="d-flex gap-2">
        <button type="submit" class="btn btn-primary btn-sm" id="reviewSubmit">${mine ? 'Save review' : 'Post review'}</button>
        ${mine ? '<button type="button" class="btn btn-light btn-sm" id="reviewCancel">Cancel</button>' : ''}
      </div>
    </form>`;

  function renderReviewSummary(d) {
    $('ratingBig').textContent = LMS.ui.ratingText(d.average);
    $('ratingStars').innerHTML = LMS.ui.stars(d.average);
    $('ratingBars').innerHTML = d.distribution.map(b => `
    <div class="d-flex align-items-center gap-2 mb-2 small"><span style="width:52px">${b.stars} <i class="bi bi-star-fill text-warning"></i></span>
      <div class="progress flex-grow-1" style="height:8px" role="progressbar" aria-label="${b.stars} star reviews" aria-valuenow="${b.percent}" aria-valuemin="0" aria-valuemax="100"><div class="progress-bar" style="width:${b.percent}%;background:var(--el-warning)"></div></div><span class="text-muted" style="width:36px">${b.percent}%</span></div>`).join('');
  }

  function renderReviews() {
    const d = reviewState.data;
    const mine = d.mine;
    const others = reviewState.rows.filter(r => !r.mine);
    let top = '';
    if (mine && reviewState.editing) top = reviewForm(mine);
    else if (mine) top = reviewRow(mine, true);
    else if (d.canReview) top = reviewForm(null);
    const list = others.map(r => reviewRow(r, false)).join('');
    const more = d.next ? '<button class="btn btn-light btn-sm w-100 mt-2" id="moreReviews">Show more reviews</button>' : '';
    $('reviewList').innerHTML = (top || list) ? top + list + more
      : LMS.ui.empty({ icon: 'bi-chat-square-text', title: 'No reviews yet', text: 'Reviews from enrolled students will appear here.' });
  }

  function loadReviews(courseId, page = 1) {
    reviewState.courseId = courseId;
    return LMS.api.getReviews(courseId, page).then(d => {
      reviewState.page = page;
      reviewState.rows = page === 1 ? d.results : reviewState.rows.concat(d.results);
      reviewState.data = d;
      renderReviewSummary(d);
      renderReviews();
    }).catch(() => {
      if (page === 1) $('reviewList').innerHTML = LMS.ui.error(() => loadReviews(courseId));
      else LMS.ui.toast('More reviews could not be loaded.', 'error', 'Reviews');
    });
  }

  $('reviewList').addEventListener('click', async (e) => {
    const star = e.target.closest('[data-star]');
    if (star) {
      reviewState.rating = +star.dataset.star;
      $('reviewStars').innerHTML = starPicker(reviewState.rating);
      $('reviewStars').querySelector(`[data-star="${reviewState.rating}"]`).focus();
      return;
    }
    if (e.target.closest('#moreReviews')) { loadReviews(reviewState.courseId, reviewState.page + 1); return; }
    if (e.target.closest('#editReviewBtn')) {
      reviewState.editing = true; reviewState.rating = reviewState.data.mine.rating; renderReviews(); $('reviewComment').focus(); return;
    }
    if (e.target.closest('#reviewCancel')) { reviewState.editing = false; renderReviews(); return; }
    if (e.target.closest('#deleteReviewBtn')) {
      if (!await LMS.ui.confirm({ title: 'Delete your review?', message: 'Your rating and comment will be removed from this course.', confirmText: 'Delete' })) return;
      try {
        await LMS.api.deleteReview(reviewState.courseId);
        LMS.ui.toast('Your review was deleted.', 'success', 'Review deleted');
        reviewState.rating = 0;
        loadReviews(reviewState.courseId);
      } catch (err) { LMS.ui.toast(err.message || 'The review could not be deleted.', 'error', 'Review'); }
    }
  });
  $('reviewList').addEventListener('submit', async (e) => {
    if (e.target.id !== 'reviewForm') return;
    e.preventDefault();
    if (!reviewState.rating) { LMS.ui.toast('Choose a rating from 1 to 5 stars.', 'error', 'Rating required'); return; }
    const btn = $('reviewSubmit');
    const body = { rating: reviewState.rating, comment: $('reviewComment').value.trim() };
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      if (reviewState.data.mine) await LMS.api.updateReview(reviewState.courseId, body);
      else await LMS.api.createReview(reviewState.courseId, body);
      LMS.ui.toast('Thank you! Your review is published.', 'success', 'Review saved');
      reviewState.editing = false;
      loadReviews(reviewState.courseId);
    } catch (err) {
      LMS.ui.loading(btn, false);
      const field = err.errors?.rating?.[0] || err.errors?.comment?.[0];
      LMS.ui.toast(field || err.message || 'The review could not be saved.', 'error', 'Review');
    }
  });

  // Curriculum controls (delegated: the accordion is rendered after loading)
  let expanded = false;
  $('expandAll').addEventListener('click', (e) => {
    expanded = !expanded;
    document.querySelectorAll('#curriculum .accordion-collapse').forEach(el => bootstrap.Collapse.getOrCreateInstance(el, { toggle: false })[expanded ? 'show' : 'hide']());
    e.target.textContent = expanded ? 'Collapse all' : 'Expand all';
  });
  // Free-preview lessons (explicitly marked by the instructor) open for everyone, no login needed.
  document.addEventListener('click', async (e) => {
    const link = e.target.closest('[data-preview]');
    if (!link) return;
    e.preventDefault();
    try {
      showPreview(await LMS.api.getLesson(link.dataset.preview, { authRedirect: false }));
    } catch (err) {
      LMS.ui.toast(err.message || 'This preview could not be loaded.', 'danger', 'Preview');
    }
  });

  function showPreview(lesson) {
    const video = LMS.ui.videoEmbed(lesson.video, lesson.title, 'border:0');
    const paragraphs = (lesson.body || '').split(/\n\s*\n/).filter(p => p.trim()).map(p => `<p class="text-muted">${LMS.esc(p)}</p>`).join('');
    const el = document.createElement('div');
    el.className = 'modal fade';
    el.tabIndex = -1;
    el.setAttribute('aria-label', `Preview: ${lesson.title}`);
    el.innerHTML = `<div class="modal-dialog modal-lg modal-dialog-centered"><div class="modal-content">
      <div class="modal-header"><div><span class="small text-primary fw-semibold">Free preview</span><h5 class="modal-title">${LMS.esc(lesson.title)}</h5></div>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Close"></button></div>
      <div class="modal-body">
        ${video ? `<div class="ratio ratio-16x9 mb-3 rounded-3 overflow-hidden bg-dark">${video}</div>` : ''}
        ${paragraphs || (video ? '' : LMS.ui.empty({ icon: 'bi-file-text', title: 'Preview', text: 'This lesson has no preview content yet.' }))}
      </div></div></div>`;
    document.body.appendChild(el);
    const modal = new bootstrap.Modal(el);
    el.addEventListener('hidden.bs.modal', () => el.remove());  // also stops the video
    modal.show();
  }
});
