/* Home page: categories, featured courses, instructors, testimonials, counters — from the API (Phase 5) */
document.addEventListener('DOMContentLoaded', () => {
  const $ = (id) => document.getElementById(id);
  const errorIn = (el, retry, col = 'col-12') => { el.innerHTML = `<div class="${col}"><div class="el-card">${LMS.ui.error(retry)}</div></div>`; };

  // Categories (real published-course counts)
  const renderCategories = (cats) => {
    $('categoryGrid').innerHTML = cats.length ? cats.map(c => `
    <div class="col-6 col-md-4 col-lg-3 reveal">
      <a href="courses.html?category=${encodeURIComponent(c.id)}" class="el-card hoverable category-card h-100">
        <span class="icon-box tone-primary"><i class="bi ${LMS.esc(c.icon)}"></i></span>
        <div><h6>${LMS.esc(c.name)}</h6><span class="small text-muted">${LMS.fmt(c.courses)} course${c.courses === 1 ? '' : 's'}</span></div>
      </a>
    </div>`).join('')
      : `<div class="col-12">${LMS.ui.empty({ icon: 'bi-grid', title: 'No categories yet', text: 'Course categories will appear here.' })}</div>`;
    LMS.initReveal();
  };
  const loadCategories = () => LMS.ready.then(() => {
    if (LMS.catalog.loaded) renderCategories(LMS.catalog.categories);
    else errorIn($('categoryGrid'), () => LMS.http.get('/categories/', { authRedirect: false })
      .then(cats => { LMS.catalog.categories = cats; LMS.catalog.loaded = true; renderCategories(cats); })
      .catch(() => errorIn($('categoryGrid'), loadCategories)));
  });
  loadCategories();

  // Featured courses: "All" = featured courses; a category tab = that category's most popular courses.
  const grid = $('featuredGrid');
  const cache = {};
  let current = 'all';
  const showCourses = (filter) => {
    current = filter;
    const params = filter === 'all' ? { featured: 'true', pageSize: 4 } : { category: filter, pageSize: 4 };
    const render = (list) => {
      if (filter !== current) return;  // a newer tab was chosen meanwhile
      grid.innerHTML = list.length ? list.map(c => `<div class="col-md-6 col-lg-3">${LMS.ui.courseCard(c)}</div>`).join('')
        : `<div class="col-12">${LMS.ui.empty({ icon: 'bi-journal-x', title: 'No courses yet', text: 'New courses in this category are coming soon.' })}</div>`;
    };
    if (cache[filter]) { render(cache[filter]); return; }
    grid.innerHTML = LMS.ui.skeletonCards(4, 'col-md-6 col-lg-3');
    LMS.api.getCourses(params)
      .then(page => { cache[filter] = page.results; render(page.results); })
      .catch(() => { if (filter === current) errorIn(grid, () => showCourses(filter)); });
  };
  showCourses('all');
  $('featuredTabs').addEventListener('click', (e) => {
    const btn = e.target.closest('[data-filter]');
    if (!btn) return;
    document.querySelectorAll('#featuredTabs .nav-link').forEach(b => b.classList.toggle('active', b === btn));
    showCourses(btn.dataset.filter);
  });

  // Instructors (most students first). Ratings come from course reviews (Phase 12): "—" until then.
  const loadInstructors = () => LMS.api.getInstructors(4).then(list => {
    $('instructorGrid').innerHTML = list.length ? list.map(i => `
    <div class="col-sm-6 col-lg-3 reveal">
      <div class="el-card hoverable instructor-card h-100">
        ${LMS.ui.avatar(i.name, 'xl', i.color)}
        <h5 class="mb-1 fs-6">${LMS.esc(i.name)}</h5>
        <p class="small text-muted mb-3">${LMS.esc(i.title)}</p>
        <div class="d-flex justify-content-center gap-3 small">
          <span><i class="bi bi-star-fill text-warning me-1"></i>${LMS.ui.ratingText(i.rating)}</span>
          <span class="text-muted"><i class="bi bi-people me-1"></i>${LMS.fmtK(i.students)}</span>
          <span class="text-muted"><i class="bi bi-play-circle me-1"></i>${LMS.fmt(i.courses)}</span>
        </div>
      </div>
    </div>`).join('') : `<div class="col-12">${LMS.ui.empty({ icon: 'bi-person-video3', title: 'No instructors yet', text: 'Instructors appear here once their first course is published.' })}</div>`;
    LMS.initReveal();
  }).catch(() => errorIn($('instructorGrid'), loadInstructors));
  loadInstructors();

  // Testimonials
  const loadTestimonials = () => LMS.api.getTestimonials().then(list => {
    $('testimonialGrid').innerHTML = list.map(t => `
    <div class="col-md-6 col-lg-4 reveal">
      <figure class="el-card testimonial-card m-0">
        <div class="d-flex justify-content-between mb-3"><i class="bi bi-quote quote-icon"></i>${LMS.ui.stars(t.rating)}</div>
        <blockquote class="mb-4">“${LMS.esc(t.text)}”</blockquote>
        <figcaption class="d-flex align-items-center gap-3">
          ${LMS.ui.avatar(t.name)}
          <div><div class="fw-semibold">${LMS.esc(t.name)}</div><div class="small text-muted">${LMS.esc(t.role)}</div></div>
        </figcaption>
      </figure>
    </div>`).join('') || `<div class="col-12">${LMS.ui.empty({ icon: 'bi-chat-quote', title: 'No testimonials yet', text: 'Stories from our students will appear here.' })}</div>`;
    LMS.initReveal();
  }).catch(() => errorIn($('testimonialGrid'), loadTestimonials));
  loadTestimonials();

  // Counters: real numbers from /stats/public/. Satisfaction needs course reviews (Phase 12): "—" until then.
  const counters = [...document.querySelectorAll('[data-count]')];
  const animate = (el) => {
    if (el.dataset.count === '') return;  // value not available: keep the "—"
    const target = +el.dataset.count, suffix = el.dataset.suffix || '', start = performance.now(), dur = 1400;
    const tick = (now) => {
      const p = Math.min((now - start) / dur, 1), eased = 1 - Math.pow(1 - p, 3);
      el.textContent = LMS.fmt(Math.round(target * eased)) + suffix;
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };
  const heroLearners = document.querySelector('.hero strong');  // "25,000+ active learners" in index.html
  if (heroLearners) heroLearners.textContent = '—';  // never flash the prototype's invented number
  const statsReady = LMS.api.getPublicStats().then(stats => {
    // Counter order in index.html: students, courses, instructors, satisfaction. Real counts get no "+".
    [stats.students, stats.courses, stats.instructors, null].forEach((value, i) => {
      const el = counters[i];
      if (!el) return;
      el.dataset.suffix = '';
      el.dataset.count = value == null ? '' : String(value);
      if (value == null) el.textContent = '—';
    });
    if (heroLearners) heroLearners.textContent = LMS.fmt(stats.students);
    // U37: real numbers instead of the prototype's invented claims.
    const plural = (n, word) => `${LMS.fmt(n)} ${word}${n === 1 ? '' : 's'}`;
    $('heroEyebrow').textContent = stats.newCoursesThisMonth > 0 ? `New: ${plural(stats.newCoursesThisMonth, 'course')} added this month`
      : stats.courses > 0 ? `${plural(stats.courses, 'course')} to explore` : 'Explore our courses';
    if (stats.freeCourses > 0) $('ctaText').textContent = `Create your free account today and get instant access to ${plural(stats.freeCourses, 'free course')}.`;
  }).catch(() => {
    counters.forEach(el => { el.dataset.count = ''; el.textContent = '—'; });  // never show invented numbers
  });
  const io = new IntersectionObserver((entries) => entries.forEach(en => {
    if (en.isIntersecting) { io.unobserve(en.target); statsReady.then(() => animate(en.target)); }
  }), { threshold: .5 });
  counters.forEach(c => io.observe(c));

  // Hero illustration: a real course (the first featured one) with its real facts. The progress bar
  // and the floating "streak"/"certificate" badges remain a decorative preview of the student UI.
  LMS.api.getCourses({ featured: 'true', pageSize: 2 }).then(async (page) => {
    const [course, second] = page.results;
    if (!course) return;
    const detail = await LMS.api.getCourse(course.id);
    const panel = document.querySelector('.hero-panel');
    const firstModule = detail.curriculum[0];
    const thumb = panel.querySelector('.thumb');
    thumb.classList.remove('c-blue'); thumb.classList.add(course.color);
    panel.querySelector('.thumb-label').textContent = course.categoryName;
    panel.querySelector('h6').textContent = course.title;
    panel.querySelector('h6 + .small').textContent = firstModule
      ? `Module 1 · ${firstModule.lessons[0]?.title || firstModule.title}` : course.categoryName;
    const tiles = panel.querySelectorAll('.kpi-mini .fw-bold');
    [LMS.fmt(course.lessons), `${course.hours}h`, LMS.fmt(detail.quizzes)].forEach((v, i) => { if (tiles[i]) tiles[i].textContent = v; });
    const cert = document.querySelector('.fc-1 .small-xs');
    if (cert && second) cert.textContent = second.title.split(':')[0];
  }).catch(() => { /* keep the neutral illustration */ });

  LMS.initReveal();
});
