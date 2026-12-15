/* ==========================================================================
   EduNova LMS — Dashboard shell & charts
   --------------------------------------------------------------------------
   Every dashboard page declares its role and page on <body>:
     <body class="dash-body" data-role="student" data-page="dashboard" data-root="../">
   and provides empty #sidebar and #topbar elements. This file renders the
   sidebar, top navigation (search, language, theme, notifications, profile)
   and offers lightweight SVG charts (no chart library needed).
   ========================================================================== */
window.LMS = window.LMS || {};

/* 1. Navigation config per role ------------------------------------------ */
LMS.nav = {
  student: [
    { section: 'side.main', label: 'Main', items: [
      { page: 'dashboard', href: 'dashboard.html', icon: 'bi-grid-1x2', key: 'side.dashboard', label: 'Dashboard' },
      { page: 'my-courses', href: 'my-courses.html', icon: 'bi-journal-bookmark', key: 'side.myCourses', label: 'My Courses' },
      { page: 'browse', href: '../courses.html', icon: 'bi-compass', key: 'side.browse', label: 'Browse Courses' } ] },
    { section: 'side.learning', label: 'Learning', items: [
      { page: 'learning', href: 'learning.html', icon: 'bi-play-circle', key: 'side.learn', label: 'Continue Learning' },
      { page: 'quiz', href: 'quiz.html', icon: 'bi-patch-question', key: 'side.quizzes', label: 'Quizzes' },
      { page: 'assignments', href: 'assignments.html', icon: 'bi-file-earmark-text', key: 'side.assignments', label: 'Assignments', badge: 'live' },
      { page: 'progress', href: 'progress.html', icon: 'bi-award', key: 'side.progress', label: 'Progress & Certificates' },
      { page: 'bookmarks', href: 'bookmarks.html', icon: 'bi-bookmark', key: 'side.bookmarks', label: 'Bookmarks' } ] },
    { section: 'side.account', label: 'Account', items: [
      { page: 'profile', href: 'profile.html', icon: 'bi-person-gear', key: 'side.profile', label: 'Profile & Settings' } ] }
  ],
  instructor: [
    { section: 'side.main', label: 'Main', items: [
      { page: 'dashboard', href: 'dashboard.html', icon: 'bi-grid-1x2', key: 'side.dashboard', label: 'Dashboard' },
      { page: 'courses', href: 'courses.html', icon: 'bi-collection-play', key: 'side.courses', label: 'Courses' },
      { page: 'create-course', href: 'create-course.html', icon: 'bi-plus-square', key: 'side.createCourse', label: 'Create Course' } ] },
    { section: 'side.teaching', label: 'Teaching', items: [
      { page: 'students', href: 'students.html', icon: 'bi-people', key: 'side.students', label: 'Students' },
      { page: 'assignments', href: 'assignments.html', icon: 'bi-clipboard-check', key: 'side.reviews', label: 'Assignments & Grades', badge: 'live' },
      { page: 'announcements', href: 'announcements.html', icon: 'bi-megaphone', key: 'side.announcements', label: 'Announcements' },
      { page: 'analytics', href: 'analytics.html', icon: 'bi-graph-up-arrow', key: 'side.analytics', label: 'Analytics' } ] }
  ],
  admin: [
    { section: 'side.main', label: 'Main', items: [
      { page: 'dashboard', href: 'dashboard.html', icon: 'bi-grid-1x2', key: 'side.dashboard', label: 'Dashboard' } ] },
    { section: 'side.management', label: 'Management', items: [
      { page: 'users', href: 'users.html', icon: 'bi-people', key: 'side.users', label: 'Users' },
      { page: 'courses', href: 'courses.html', icon: 'bi-collection', key: 'side.courseMgmt', label: 'Courses & Categories', badge: 'live' },
      { page: 'reports', href: 'reports.html', icon: 'bi-bar-chart', key: 'side.reports', label: 'Reports' } ] },
    { section: 'side.platform', label: 'Platform', items: [
      { page: 'settings', href: 'settings.html', icon: 'bi-gear', key: 'side.platformSettings', label: 'Platform Settings' },
      { page: 'audit-log', href: 'audit-log.html', icon: 'bi-journal-text', key: 'side.auditLog', label: 'Audit log' } ] }
  ]
};

/* 2. Shell rendering ----------------------------------------------------- */
LMS.shell = {
  role() { return document.body.dataset.role || 'student'; },
  user() { return LMS.data.currentUser[this.role()]; },

  sidebar() {
    const page = document.body.dataset.page;
    const role = this.role();
    const user = this.user();
    const nav = LMS.nav[role].map(group => `
      <div class="sidebar-section" data-i18n="${group.section}">${group.label}</div>
      ${group.items.map(it => `<a href="${it.href}" class="sidebar-link ${it.page === page ? 'active' : ''}" ${it.page === page ? 'aria-current="page"' : ''}>
          <i class="bi ${it.icon}"></i><span data-i18n="${it.key}">${it.label}</span>
          ${it.badge === 'live' ? `<span class="badge rounded-pill text-bg-${role === 'admin' ? 'warning' : 'primary'} d-none" data-live-badge="${it.page}"></span>`
            : it.badge ? `<span class="badge rounded-pill text-bg-${role === 'admin' ? 'warning' : 'primary'}">${it.badge}</span>` : ''}
        </a>`).join('')}`).join('');
    // Phase 13: the student streak and the admin system status come from the server (filled by livePromo());
    // the card stays hidden until then so no invented number is ever shown.
    const promo = role === 'student'
      ? `<div class="upgrade-card mb-3 d-none" data-promo="streak"><strong><i class="bi bi-fire text-warning me-1"></i><span data-promo-title></span></strong><span data-promo-text></span></div>`
      : role === 'instructor'
        ? `<div class="upgrade-card mb-3"><strong><i class="bi bi-lightbulb text-warning me-1"></i>Teaching tip</strong>A short quiz at the end of every module helps students check what they have learned.</div>`
        : `<div class="upgrade-card mb-3 d-none" data-promo="health"><strong><i class="bi bi-hdd-stack text-warning me-1"></i><span data-promo-title>System status</span></strong><span data-promo-text></span></div>`;
    return `
      <div class="sidebar-header">
        <a href="../index.html" class="brand">${LMS.ui.brand()}</a>
        <button class="btn btn-light btn-icon btn-sm d-lg-none" data-sidebar-close aria-label="Close menu"><i class="bi bi-x-lg"></i></button>
      </div>
      <nav class="sidebar-nav" aria-label="Dashboard navigation">${nav}</nav>
      <div class="sidebar-footer">
        ${promo}
        <div class="d-flex align-items-center gap-2">
          ${LMS.ui.avatar(user.name, 'sm', user.color, user.photo)}
          <div class="min-w-0 flex-grow-1"><div class="fw-semibold small text-truncate">${LMS.esc(user.name)}</div><div class="small-xs text-muted">${LMS.esc(user.role)}</div></div>
          <button class="btn btn-light btn-icon btn-sm" data-logout aria-label="Log out" title="Log out"><i class="bi bi-box-arrow-right"></i></button>
        </div>
      </div>`;
  },

  topbar() {
    const user = this.user();
    const role = this.role();
    // Notifications are loaded from the server after the shell is drawn (Phase 10): see liveNotifications().
    const profileHref = role === 'admin' ? 'settings.html' : 'profile.html';  // instructors: own page since Phase 14
    return `
      <button class="topbar-btn ${document.body.classList.contains('learn-mode') ? '' : 'd-lg-none'}" data-sidebar-open aria-label="Open menu"><i class="bi bi-list"></i></button>
      <div class="topbar-search" role="search">
        <i class="bi bi-search"></i>
        <input type="search" class="form-control" id="globalSearch" placeholder="Search courses, lessons..." data-i18n-placeholder="common.search" autocomplete="off" aria-label="Search">
        <kbd class="d-none d-xl-inline">/</kbd>
        <div class="search-results" id="searchResults" role="listbox"></div>
      </div>
      <div class="topbar-actions">
        ${LMS.ui.langSelect()}
        <button class="topbar-btn" data-theme-toggle aria-label="Toggle dark mode"><i class="bi bi-moon-stars"></i></button>
        <div class="dropdown">
          <button class="topbar-btn" data-bs-toggle="dropdown" data-bs-auto-close="outside" aria-expanded="false" aria-label="Notifications">
            <i class="bi bi-bell"></i>
          </button>
          <div class="dropdown-menu dropdown-menu-end notif-menu">
            <div class="notif-head"><strong data-i18n="common.notifications">Notifications</strong>
              <button class="btn btn-link btn-sm p-0" id="markAllRead" data-i18n="common.markAllRead">Mark all as read</button></div>
            <div style="max-height:340px;overflow-y:auto" id="notifMenuList"></div>
            <div class="text-center p-2"><a href="notifications.html" class="small fw-semibold" data-i18n="common.viewAll">View all</a></div>
          </div>
        </div>
        <div class="dropdown">
          <button class="profile-toggle" data-bs-toggle="dropdown" aria-expanded="false" aria-label="Account menu">
            ${LMS.ui.avatar(user.name, 'sm', user.color, user.photo)}
            <span class="profile-meta text-start d-none d-md-block"><span class="d-block fw-semibold small lh-sm">${LMS.esc(user.name)}</span><span class="small-xs text-muted">${LMS.esc(user.role)}</span></span>
            <i class="bi bi-chevron-down small text-muted d-none d-md-inline"></i>
          </button>
          <ul class="dropdown-menu dropdown-menu-end" style="min-width:230px">
            <li class="px-3 py-2"><div class="fw-semibold">${LMS.esc(user.name)}</div><div class="small text-muted">${LMS.esc(user.email)}</div></li>
            <li><hr class="dropdown-divider"></li>
            <li><a class="dropdown-item" href="${profileHref}"><i class="bi bi-person me-2"></i><span data-i18n="common.profile">My Profile</span></a></li>
            <li><a class="dropdown-item" href="${profileHref}${role === 'student' ? '#settings' : ''}"><i class="bi bi-gear me-2"></i><span data-i18n="common.settings">Settings</span></a></li>
            <li><a class="dropdown-item" href="#"><i class="bi bi-question-circle me-2"></i><span data-i18n="common.help">Help Center</span></a></li>
            ${LMS.session.authenticated ? '' : `<li><hr class="dropdown-divider"></li>
            <li><h6 class="dropdown-header">Switch demo role</h6></li>
            ${['student', 'instructor', 'admin'].filter(r => r !== role).map(r => `<li><a class="dropdown-item" href="../${r}/dashboard.html"><i class="bi bi-arrow-left-right me-2"></i>${r[0].toUpperCase() + r.slice(1)} view</a></li>`).join('')}`}
            <li><hr class="dropdown-divider"></li>
            <li><a class="dropdown-item text-danger" href="#" data-logout><i class="bi bi-box-arrow-right me-2"></i><span data-i18n="auth.logout">Log out</span></a></li>
          </ul>
        </div>
      </div>`;
  },

  footer() {
    return `<span>&copy; ${new Date().getFullYear()} ${LMS.config.brand} Learning Management System</span><span>v1.0 · Front-end prototype</span>`;
  },

  initSearch() {
    const input = document.getElementById('globalSearch');
    const box = document.getElementById('searchResults');
    if (!input) return;
    const pages = LMS.nav[this.role()].flatMap(g => g.items);
    let seq = 0, timer;
    const draw = (q, courses) => {
      const pg = pages.filter(p => p.label.toLowerCase().includes(q)).slice(0, 3);
      let html = '';
      if (pg.length) html += '<div class="small-xs text-muted fw-semibold px-2 pt-1 pb-1">PAGES</div>' + pg.map(p => `<a href="${p.href}"><i class="bi ${p.icon} text-muted"></i>${p.label}</a>`).join('');
      if (courses === null) html += '<div class="small-xs text-muted px-2 pt-2 pb-1">Searching courses…</div>';
      else if (courses.length) html += '<div class="small-xs text-muted fw-semibold px-2 pt-2 pb-1">COURSES</div>' + courses.map(c => `<a href="../course-details.html?id=${encodeURIComponent(c.id)}"><span class="thumb sm ${LMS.esc(c.color)}" style="width:44px"><i class="bi ${LMS.esc(c.icon)}"></i></span><span class="text-truncate">${LMS.esc(c.title)}</span></a>`).join('');
      box.innerHTML = html || `<div class="p-3 text-center small text-muted"><i class="bi bi-search d-block fs-4 mb-1"></i>No results for “${LMS.esc(input.value)}”</div>`;
      box.classList.add('show');
    };
    // Pages match instantly; courses come from the catalog API (debounced; stale answers ignored).
    const render = () => {
      const q = input.value.trim().toLowerCase();
      clearTimeout(timer);
      if (!q) { box.classList.remove('show'); return; }
      const mine = ++seq;
      draw(q, null);
      timer = setTimeout(() => {
        LMS.api.getCourses({ search: q, pageSize: 5 })
          .then(page => { if (mine === seq) draw(q, page.results); })
          .catch(() => { if (mine === seq) draw(q, []); });
      }, 250);
    };
    input.addEventListener('input', render);
    input.addEventListener('focus', render);
    document.addEventListener('click', (e) => { if (!e.target.closest('.topbar-search')) box.classList.remove('show'); });
    document.addEventListener('keydown', (e) => {
      if (e.key === '/' && !e.target.matches('input, textarea, select')) { e.preventDefault(); input.focus(); }
      if (e.key === 'Escape') { box.classList.remove('show'); document.body.classList.remove('sidebar-open'); }
    });
  },

  /** Sidebar counts from the server: assignments to do / submissions to review (Phase 9),
   *  courses and changes waiting for approval (admin, Phase 11). Hidden at 0. */
  liveBadges() {
    const badge = document.querySelector('[data-live-badge="assignments"], [data-live-badge="courses"]');
    if (!badge) return;
    const role = this.role();
    const fetchCount = role === 'student' ? () => LMS.api.getAssignmentSummary().then(r => r.todo)
      : role === 'instructor' ? () => LMS.api.getSubmissionSummary().then(r => r.needsReview)
      : role === 'admin' ? () => LMS.api.getQueueSummary().then(r => r.count) : null;
    if (!fetchCount) return;
    Promise.resolve(LMS.ready).then(fetchCount).then(n => {
      badge.textContent = n;
      badge.classList.toggle('d-none', !n);
    }).catch(() => {});
  },

  /** Topbar bell (Phase 10): the latest notifications, the unread dot, mark one / all as read. */
  async liveNotifications() {
    const list = document.getElementById('notifMenuList');
    if (!list) return;
    const bell = list.closest('.dropdown').querySelector('.topbar-btn');
    const setDot = (unread) => {
      const dot = document.getElementById('notifDot');
      if (unread && !dot) bell.insertAdjacentHTML('beforeend', '<span class="dot" id="notifDot"></span>');
      if (!unread && dot) dot.remove();
    };
    try {
      await LMS.ready;
      const page = await LMS.api.getNotifications({ pageSize: 8 });
      list.innerHTML = page.results.length ? page.results.map(n => `
        <a href="${LMS.notify.href(n)}" class="notif-item ${n.isRead ? '' : 'unread'}" data-notif="${n.id}">
          <span class="icon-box sm tone-${LMS.notify.tone(n)}"><i class="bi ${LMS.notify.icon(n)}"></i></span>
          <span><span class="d-block mb-1">${LMS.notify.text(n)}</span><small>${LMS.timeAgo(n.createdAt)}</small></span>
        </a>`).join('') : '<div class="p-3 small text-muted text-center">No notifications yet.</div>';
      setDot(page.unread);
    } catch { list.innerHTML = '<div class="p-3 small text-muted text-center">Notifications could not be loaded.</div>'; }
    list.addEventListener('click', (e) => {
      const item = e.target.closest('[data-notif]');
      if (item && item.classList.contains('unread')) LMS.api.readNotification(item.dataset.notif).catch(() => {});
    });
    this.setDot = setDot;
  },

  init() {
    const sb = document.getElementById('sidebar');
    const tb = document.getElementById('topbar');
    const ft = document.getElementById('dash-footer');
    if (!sb || !tb) return;
    sb.innerHTML = this.sidebar();
    this.liveBadges();
    tb.innerHTML = this.topbar();
    if (ft) ft.innerHTML = this.footer();
    if (!document.querySelector('.sidebar-backdrop')) {
      const bd = document.createElement('div');
      bd.className = 'sidebar-backdrop';
      bd.setAttribute('data-sidebar-close', '');
      document.body.appendChild(bd);
    }
    document.addEventListener('click', async (e) => {
      if (e.target.closest('[data-sidebar-open]')) document.body.classList.add('sidebar-open');
      if (e.target.closest('[data-sidebar-close]')) document.body.classList.remove('sidebar-open');
      if (e.target.closest('[data-logout]')) {
        e.preventDefault();
        const ok = await LMS.ui.confirm({ title: 'Log out?', message: 'You will need to sign in again to access your dashboard.', confirmText: 'Log out', variant: 'primary', icon: 'bi-box-arrow-right' });
        if (ok) {
          await LMS.api.logout().catch(() => {});  // ends the server-side session
          location.href = '../login.html';
        }
      }
    });
    document.getElementById('markAllRead')?.addEventListener('click', async () => {
      try { await LMS.api.readAllNotifications(); }
      catch (err) { LMS.ui.toast(LMS.esc(err.message), 'error', 'Notifications'); return; }
      document.querySelectorAll('.notif-item.unread').forEach(n => n.classList.remove('unread'));
      document.getElementById('notifDot')?.remove();
      document.dispatchEvent(new CustomEvent('lms:notifications-read'));
      LMS.ui.toast('All notifications marked as read.', 'info', 'Notifications');
    });
    this.liveNotifications();
    this.livePromo();
    this.initSearch();
  },

  /** Sidebar card with real data (Phase 13): the student's streak, or the admin's system status. */
  async livePromo() {
    const card = document.querySelector('[data-promo]');
    if (!card) return;
    await LMS.ready;
    const set = (title, text) => {
      if (title !== null) card.querySelector('[data-promo-title]').textContent = title;
      card.querySelector('[data-promo-text]').textContent = text;
      card.classList.remove('d-none');
    };
    try {
      if (card.dataset.promo === 'streak' && LMS.session.user?.role === 'student') {
        const { streak, studiedToday } = await LMS.api.getStreak();
        if (!streak) set('Start a streak', 'Study today to start a new learning streak.');
        else set(`${streak}-day streak!`, studiedToday ? 'You studied today. Keep it up.' : 'Study today to keep it going.');
      } else if (card.dataset.promo === 'health' && LMS.session.user?.role === 'admin') {
        const { status } = await LMS.api.getHealth();
        set(null, { operational: 'All services operational', degraded: 'Some services need attention', down: 'A service is down' }[status] || 'Status unknown');
      }
    } catch { /* the card stays hidden */ }
  }
};

/* Notifications (Phase 10): server text is always escaped; links must be pages of this area. */
LMS.notify = {
  LINK: /^[a-z0-9][a-z0-9-]*\.html(?:\?[a-zA-Z]+=\d+(?:&[a-zA-Z]+=\d+)*)?(?:#[a-z0-9-]+)?$/,
  ICONS: /^bi-[a-z0-9-]+$/,
  TONES: ['primary', 'success', 'warning', 'danger', 'info'],
  href(n) { return n.link && this.LINK.test(n.link) ? n.link : 'notifications.html'; },
  icon(n) { return this.ICONS.test(n.icon || '') ? n.icon : 'bi-bell'; },
  tone(n) { return this.TONES.includes(n.tone) ? n.tone : 'primary'; },
  text(n) {
    const strong = (v) => v ? `<strong>${LMS.esc(v)}</strong>` : '';
    return [strong(n.actorName), LMS.esc(n.message), strong(n.targetTitle), LMS.esc(n.detail)].filter(Boolean).join(' ');
  }
};

/* Lesson Q&A (Phase 10), shared by the learning page and instructor/questions.html. The markup is the
   prototype's .qa-item / reply block; every server text is escaped. */
LMS.qa = {
  when: (iso) => LMS.timeAgo(iso),
  reply(r) {
    return `<div class="d-flex gap-2 mt-3 p-3 rounded-3 bg-soft" data-reply="${r.id}">${LMS.ui.avatar(r.author.name, 'sm', r.author.avatarColor)}<div class="flex-grow-1 min-w-0">
      <div class="small"><strong>${LMS.esc(r.author.name)}</strong>${r.isInstructor ? ' <span class="badge-soft level-beginner ms-1">Instructor</span>' : ''} <span class="text-muted">· ${this.when(r.createdAt)}</span>
        ${r.canDelete ? '<button class="btn btn-link btn-sm p-0 ms-2 text-danger" data-del-reply aria-label="Delete reply"><i class="bi bi-trash"></i></button>' : ''}</div>
      <div class="small">${LMS.esc(r.body).replace(/\n/g, '<br>')}</div></div></div>`;
  },
  thread(t, { context = false } = {}) {
    const n = t.repliesCount;
    return `<div class="qa-item" data-thread="${t.id}">${LMS.ui.avatar(t.author.name, 'sm', t.author.avatarColor)}
      <div class="flex-grow-1 min-w-0">
        <div class="small"><strong>${LMS.esc(t.author.name)}</strong> <span class="text-muted">· ${this.when(t.createdAt)}${context ? ` · ${LMS.esc(t.course.title)} · ${LMS.esc(t.lesson.title)}` : ''}</span>
          ${context ? (t.answered ? LMS.ui.status('Answered', 'success') : LMS.ui.status('Unanswered', 'warning')) : ''}</div>
        <p class="mb-2">${LMS.esc(t.body).replace(/\n/g, '<br>')}</p>
        <div class="d-flex gap-3 small"><button class="btn btn-link btn-sm p-0 ${t.likedByMe ? '' : 'text-muted'}" data-like aria-pressed="${t.likedByMe}" aria-label="Helpful"><i class="bi bi-hand-thumbs-up${t.likedByMe ? '-fill' : ''} me-1"></i>${t.likesCount}</button>
          <span class="text-muted"><i class="bi bi-chat me-1"></i>${n} repl${n === 1 ? 'y' : 'ies'}</span>
          <button class="btn btn-link btn-sm p-0 text-muted" data-reply-open>Reply</button>
          ${t.canDelete ? '<button class="btn btn-link btn-sm p-0 text-danger" data-del-thread>Delete</button>' : ''}</div>
        ${t.replies.map(r => this.reply(r)).join('')}
        <form class="mt-3 d-none" data-reply-form novalidate><textarea class="form-control mb-2" rows="2" required minlength="5" maxlength="3000" placeholder="Write a reply…" aria-label="Reply"></textarea>
          <div class="d-flex justify-content-end gap-2"><button type="button" class="btn btn-light btn-sm" data-reply-cancel>Cancel</button><button class="btn btn-primary btn-sm" type="submit">Post reply</button></div></form>
      </div></div>`;
  },
  /** Likes, replies and deletes inside `container`; `changed(thread|null, id)` redraws after each change. */
  bind(container, changed) {
    const idOf = (el) => el.closest('[data-thread]').dataset.thread;
    container.addEventListener('click', async (e) => {
      const like = e.target.closest('[data-like]'), open = e.target.closest('[data-reply-open]'),
        cancel = e.target.closest('[data-reply-cancel]'), delT = e.target.closest('[data-del-thread]'), delR = e.target.closest('[data-del-reply]');
      try {
        if (like) {
          like.disabled = true;
          await LMS.api.likeThread(idOf(like), like.getAttribute('aria-pressed') !== 'true');
          changed(await LMS.api.getThread(idOf(like)), idOf(like));
        } else if (open || cancel) {
          const form = (open || cancel).closest('.qa-item').querySelector('[data-reply-form]');
          form.classList.toggle('d-none', !!cancel);
          if (open) form.querySelector('textarea').focus();
        } else if (delT || delR) {
          if (!await LMS.ui.confirm({ title: delT ? 'Delete this question?' : 'Delete this reply?', message: 'It will be removed for everyone.', confirmText: 'Delete' })) return;
          const id = idOf(delT || delR);
          if (delT) { await LMS.api.deleteThread(id); changed(null, id); }
          else { await LMS.api.deleteReply(delR.closest('[data-reply]').dataset.reply); changed(await LMS.api.getThread(id), id); }
          LMS.ui.toast(delT ? 'Question deleted.' : 'Reply deleted.', 'info', 'Q&A');
        }
      } catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Q&A'); if (like) like.disabled = false; }
    });
    container.addEventListener('submit', async (e) => {
      const form = e.target.closest('[data-reply-form]');
      if (!form) return;
      e.preventDefault();
      const ta = form.querySelector('textarea'), text = ta.value.trim();
      if (text.length < 5) { ta.classList.add('is-invalid'); LMS.ui.toast('Write at least 5 characters.', 'error', 'Reply'); return; }
      ta.classList.remove('is-invalid');
      const btn = form.querySelector('[type=submit]');
      LMS.ui.loading(btn, true, 'Posting...');
      try { const id = idOf(form); changed(await LMS.api.replyToThread(id, text), id); LMS.ui.toast('Your reply was posted.', 'success', 'Q&A'); }
      catch (err) { LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', 'Reply not posted'); LMS.ui.loading(btn, false); }
    });
  }
};

/* 3. Charts (SVG, responsive, with hover tooltips) ----------------------- */
LMS.charts = {
  _niceMax(v) {
    if (!(v > 0)) return 4;  // all-zero series (e.g. no completions yet): flat line, whole-number ticks, no NaN
    if (Number.isInteger(v) && v <= 40) return Math.ceil(v / 4) * 4;  // small counts: 4 whole-number ticks (no 0,1,2,2,3)
    const p = Math.pow(10, Math.floor(Math.log10(v || 1)));
    return Math.ceil(v / p * 2) / 2 * p;
  },
  _table(labels, values, fmt) {
    return `<table class="visually-hidden"><thead><tr><th>Label</th><th>Value</th></tr></thead><tbody>${labels.map((l, i) => `<tr><td>${l}</td><td>${fmt(values[i])}</td></tr>`).join('')}</tbody></table>`;
  },
  _mount(el, draw) {
    // Redraws on resize; a chart re-rendered with new data replaces its draw function
    el._draw = draw;
    draw();
    if (el._observed) return;
    el._observed = true;
    let w = el.clientWidth;
    new ResizeObserver(() => { if (Math.abs(el.clientWidth - w) > 4) { w = el.clientWidth; el._draw(); } }).observe(el);
  },

  /** Vertical bar chart: single series, brand blue. */
  bar(el, { labels, values, height = 240, format = v => v, unit = '' }) {
    const draw = () => {
      const W = Math.max(el.clientWidth, 280), H = height, pl = 36, pr = 8, pt = 12, pb = 28;
      const max = this._niceMax(Math.max(...values));
      const cw = (W - pl - pr) / values.length;
      const bw = Math.min(36, cw * 0.55);
      const y = v => pt + (H - pt - pb) * (1 - v / max);
      let grid = '';
      for (let i = 0; i <= 4; i++) {
        const v = max / 4 * i, yy = y(v);
        grid += `<line class="grid-line" x1="${pl}" x2="${W - pr}" y1="${yy}" y2="${yy}"/><text class="axis-label" x="${pl - 8}" y="${yy + 4}" text-anchor="end">${+v.toFixed(1)}</text>`;
      }
      const bars = values.map((v, i) => {
        const x = pl + cw * i + (cw - bw) / 2, top = y(v), h = Math.max(H - pb - top, 0), r = Math.min(4, h);
        const path = `M${x},${H - pb} V${top + r} Q${x},${top} ${x + r},${top} H${x + bw - r} Q${x + bw},${top} ${x + bw},${top + r} V${H - pb} Z`;
        return `<path class="bar" d="${path}" data-i="${i}"/>
          <rect class="bar-hit" x="${pl + cw * i}" y="${pt}" width="${cw}" height="${H - pt - pb}" data-i="${i}"/>
          <text class="axis-label" x="${pl + cw * i + cw / 2}" y="${H - 8}" text-anchor="middle">${labels[i]}</text>`;
      }).join('');
      el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Bar chart">${grid}${bars}</svg><div class="chart-tooltip"></div>${this._table(labels, values, format)}`;
      const tip = el.querySelector('.chart-tooltip');
      el.querySelectorAll('.bar-hit').forEach(hit => {
        hit.addEventListener('mouseenter', () => {
          const i = +hit.dataset.i;
          el.querySelectorAll('.bar').forEach(b => b.classList.toggle('dim', +b.dataset.i !== i));
          tip.innerHTML = `<span>${labels[i]}</span><strong>${format(values[i])}${unit}</strong>`;
          tip.style.left = (pl + cw * i + cw / 2) + 'px';
          tip.style.top = y(values[i]) + 'px';
          tip.classList.add('show');
        });
        hit.addEventListener('mouseleave', () => { tip.classList.remove('show'); el.querySelectorAll('.bar').forEach(b => b.classList.remove('dim')); });
      });
    };
    this._mount(el, draw);
  },

  /** Line/area chart: single series with crosshair tooltip. */
  line(el, { labels, values, height = 260, format = v => LMS.fmt(v), unit = '' }) {
    const draw = () => {
      const W = Math.max(el.clientWidth, 280), H = height, pl = 44, pr = 12, pt = 14, pb = 28;
      const max = this._niceMax(Math.max(...values));
      const step = (W - pl - pr) / (values.length - 1);
      const x = i => pl + step * i;
      const y = v => pt + (H - pt - pb) * (1 - v / max);
      let grid = '';
      for (let i = 0; i <= 4; i++) {
        const v = max / 4 * i, yy = y(v);
        grid += `<line class="grid-line" x1="${pl}" x2="${W - pr}" y1="${yy}" y2="${yy}"/><text class="axis-label" x="${pl - 8}" y="${yy + 4}" text-anchor="end">${LMS.fmtK(Math.round(v))}</text>`;
      }
      const every = Math.ceil(labels.length / Math.floor((W - pl) / 56));
      const xl = labels.map((l, i) => i % every === 0 ? `<text class="axis-label" x="${x(i)}" y="${H - 8}" text-anchor="middle">${l}</text>` : '').join('');
      const pts = values.map((v, i) => `${x(i)},${y(v)}`);
      const line = `M${pts.join(' L')}`;
      const area = `${line} L${x(values.length - 1)},${H - pb} L${pl},${H - pb} Z`;
      el.innerHTML = `<svg width="${W}" height="${H}" role="img" aria-label="Line chart">${grid}${xl}
        <path class="area" d="${area}"/><path class="line" d="${line}"/>
        <line class="crosshair" y1="${pt}" y2="${H - pb}" style="display:none"/>
        <circle class="marker" r="5" style="display:none"/>
        <rect x="${pl}" y="${pt}" width="${W - pl - pr}" height="${H - pt - pb}" fill="transparent" class="hit"/></svg>
        <div class="chart-tooltip"></div>${this._table(labels, values, format)}`;
      const svg = el.querySelector('svg'), tip = el.querySelector('.chart-tooltip');
      const ch = el.querySelector('.crosshair'), mk = el.querySelector('.marker');
      const hit = el.querySelector('.hit');
      hit.addEventListener('mousemove', (e) => {
        const rect = svg.getBoundingClientRect();
        const i = Math.max(0, Math.min(values.length - 1, Math.round((e.clientX - rect.left - pl) / step)));
        ch.setAttribute('x1', x(i)); ch.setAttribute('x2', x(i)); ch.style.display = '';
        mk.setAttribute('cx', x(i)); mk.setAttribute('cy', y(values[i])); mk.style.display = '';
        tip.innerHTML = `<span>${labels[i]}</span><strong>${format(values[i])}${unit}</strong>`;
        tip.style.left = x(i) + 'px'; tip.style.top = y(values[i]) + 'px';
        tip.classList.add('show');
      });
      hit.addEventListener('mouseleave', () => { ch.style.display = 'none'; mk.style.display = 'none'; tip.classList.remove('show'); });
    };
    this._mount(el, draw);
  },

  /** Horizontal bars as HTML (ranked categories). */
  hbars(el, rows, { format = v => LMS.fmt(v) } = {}) {
    const max = Math.max(...rows.map(r => r.value)) || 1;
    // Labels are course titles and category names typed by people: always escaped (U138).
    el.innerHTML = rows.map(r => `<div class="hbar-row" title="${LMS.esc(r.label)}: ${format(r.value)}">
        <span class="text-truncate">${LMS.esc(r.label)}</span>
        <div class="hbar-track"><div class="hbar-fill" style="width:${(r.value / max * 100).toFixed(1)}%"></div></div>
        <span class="text-end fw-semibold">${format(r.value)}</span></div>`).join('');
  }
};

/* 4. Shared table helpers (search + filter + pagination) ----------------- */
LMS.table = {
  /**
   * Render a client-side filtered, paginated table.
   * opts: { rows, tbody, render(row), search, filters: [{el, key}], pageSize, info, pager, empty }
   */
  create(opts) {
    const state = { page: 1 };
    const run = () => {
      const q = (opts.search?.value || '').trim().toLowerCase();
      let rows = opts.rows().filter(r => !q || JSON.stringify(r).toLowerCase().includes(q));
      (opts.filters || []).forEach(f => { if (f.el.value) rows = rows.filter(r => String(r[f.key]) === f.el.value); });
      const size = opts.pageSize || 8;
      const pages = Math.max(1, Math.ceil(rows.length / size));
      state.page = Math.min(state.page, pages);
      const slice = rows.slice((state.page - 1) * size, state.page * size);
      opts.tbody.innerHTML = slice.length ? slice.map(opts.render).join('')
        : `<tr><td colspan="20">${LMS.ui.empty({ icon: 'bi-search', title: 'No matching results', text: 'Try a different search term or clear the filters.' })}</td></tr>`;
      if (opts.info) opts.info.textContent = rows.length ? `Showing ${(state.page - 1) * size + 1}–${(state.page - 1) * size + slice.length} of ${rows.length}` : 'No results';
      if (opts.pager) {
        opts.pager.innerHTML = `<li class="page-item ${state.page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${state.page - 1}" aria-label="Previous"><i class="bi bi-chevron-left"></i></a></li>` +
          Array.from({ length: pages }, (_, i) => `<li class="page-item ${state.page === i + 1 ? 'active' : ''}"><a class="page-link" href="#" data-p="${i + 1}">${i + 1}</a></li>`).join('') +
          `<li class="page-item ${state.page === pages ? 'disabled' : ''}"><a class="page-link" href="#" data-p="${state.page + 1}" aria-label="Next"><i class="bi bi-chevron-right"></i></a></li>`;
      }
      opts.after?.();
    };
    opts.search?.addEventListener('input', () => { state.page = 1; run(); });
    (opts.filters || []).forEach(f => f.el.addEventListener('change', () => { state.page = 1; run(); }));
    opts.pager?.addEventListener('click', (e) => {
      const a = e.target.closest('[data-p]'); if (!a) return;
      e.preventDefault(); state.page = +a.dataset.p; run();
    });
    run();
    return { refresh: run };
  }
};

document.addEventListener('DOMContentLoaded', () => {
  // Render the shell once the signed-in user is known (sidebar/topbar show the real account).
  LMS.ready.finally(() => {
    LMS.shell.init();
    LMS.theme.set(LMS.theme.get());
    LMS.lang.apply();
  });
});

/* Profile & settings pages (Phase 14): student/profile.html and instructor/profile.html share this.
   Everything is read from and saved to the server; personal values are always escaped. */
LMS.ui.askPassword = ({ title, message = '', confirmText = 'Confirm', variant = 'primary', icon = 'bi-shield-lock' } = {}) =>
  new Promise(resolve => {
    const el = document.createElement('div');
    el.className = 'modal fade';
    el.tabIndex = -1;
    el.innerHTML = `<div class="modal-dialog modal-dialog-centered" style="max-width:420px"><div class="modal-content">
        <form class="modal-body p-4 text-center" novalidate>
          <span class="icon-box lg tone-${variant === 'danger' ? 'danger' : 'primary'} mb-3"><i class="bi ${icon}"></i></span>
          <h5 class="mb-2">${title}</h5><p class="text-muted mb-3">${message}</p>
          <input type="password" class="form-control mb-4" required autocomplete="current-password" placeholder="Current password" aria-label="Current password">
          <div class="d-flex gap-2 justify-content-center">
            <button type="button" class="btn btn-light flex-fill" data-bs-dismiss="modal">Cancel</button>
            <button type="submit" class="btn btn-${variant} flex-fill">${confirmText}</button>
          </div>
        </form></div></div>`;
    document.body.appendChild(el);
    const modal = new bootstrap.Modal(el);
    const input = el.querySelector('input');
    let value = null;
    el.querySelector('form').addEventListener('submit', (e) => {
      e.preventDefault();
      if (!input.value) { input.classList.add('is-invalid'); input.focus(); return; }
      value = input.value; modal.hide();
    });
    el.addEventListener('shown.bs.modal', () => input.focus());
    el.addEventListener('hidden.bs.modal', () => { el.remove(); resolve(value); });
    modal.show();
  });

LMS.profilePage = async ({ role }) => {
  const $ = (id) => document.getElementById(id);
  const byLabel = (label) => document.querySelector(`#pane-settings [aria-label="${label}"], #pane-notifications [aria-label="${label}"]`);
  const toastError = (err, title) => LMS.ui.toast(LMS.esc(err.message), err.status === 429 ? 'warning' : 'error', title);
  if (location.hash === '#settings') bootstrap.Tab.getOrCreateInstance(document.querySelector('[data-bs-target="#pane-settings"]')).show();

  const card = $('avatarPreview').closest('.el-card');
  const nameEl = card.querySelector('h2'), emailEl = card.querySelector('p');
  const counts = card.querySelectorAll('strong');
  const profileForm = $('pfFirst').closest('form'), pwForm = $('curPw').closest('form');
  const bio = $('pfBio'), bioCount = $('bioCount');
  const program = $('pfMajor');
  let me = null;

  // Email status under the email field: confirmed, or a link to (re)send the confirmation.
  const emailNote = document.createElement('div');
  emailNote.className = 'form-text';
  $('pfEmail').parentElement.appendChild(emailNote);

  const renderCard = () => {
    const av = $('avatarPreview');
    const photo = LMS.safeMedia(me.avatarUrl);
    av.textContent = photo ? '' : LMS.initials(me.name);
    av.style.background = photo ? `center / cover no-repeat url('${photo}')` : (me.color || LMS.colorFor(me.name));
    nameEl.textContent = me.name;
    emailEl.textContent = me.email;
    let remove = card.querySelector('[data-remove-photo]');
    if (photo && !remove) {
      emailEl.insertAdjacentHTML('beforebegin', '<button type="button" class="btn btn-link btn-sm p-0 mb-1" data-remove-photo>Remove photo</button>');
    } else if (!photo && remove) remove.remove();
    emailNote.innerHTML = me.emailVerified ? '<i class="bi bi-patch-check-fill text-success me-1"></i>Email confirmed.'
      : '<i class="bi bi-exclamation-circle text-warning me-1"></i>Not confirmed yet. <a href="#" data-resend>Send confirmation link</a>';
  };
  const fill = () => {
    $('pfFirst').value = me.firstName; $('pfLast').value = me.lastName; $('pfEmail').value = me.email;
    $('pfPhone').value = me.phone || ''; bio.value = me.bio || '';
    if ($('pfUni')) $('pfUni').value = me.university || '';
    if (program) {
      if (!program.querySelector('option[value=""]')) program.insertAdjacentHTML('afterbegin', '<option value="">Select your program</option>');
      [...program.options].forEach(o => { if (o.value !== '') o.value = o.text; });
      if (me.program && ![...program.options].some(o => o.value === me.program)) program.add(new Option(me.program, me.program));
      program.value = me.program || '';
    }
    if (me.instructor) {
      $('pfHeadline').value = me.instructor.headline || ''; $('pfExpertise').value = me.instructor.expertise || '';
      $('pfYears').value = me.instructor.yearsExperience ?? '';
    }
    bioCount.textContent = bio.value.length;
    renderCard();
  };
  bio.addEventListener('input', () => { bioCount.textContent = bio.value.length; });

  try { await LMS.ready; me = await LMS.api.me(); fill(); }
  catch (err) { toastError(err, 'Profile not loaded'); return; }

  // Counts on the card: real numbers only.
  (role === 'student'
    ? LMS.api.getStudentDashboard().then(d => [d.enrolled, d.certificates])
    : LMS.api.getInstructorDashboard().then(d => [d.courses.total, d.students])
  ).then(([a, b]) => { counts[0].textContent = LMS.fmt(a); counts[1].textContent = LMS.fmt(b); })
    .catch(() => { counts.forEach(c => { c.textContent = '—'; }); });

  const syncShell = () => {  // name/photo in the sidebar and topbar, updated in place
    LMS.data.currentUser[me.role] = { ...LMS.data.currentUser[me.role], name: me.name, email: me.email, photo: me.avatarUrl };
    document.querySelectorAll('#sidebar .sidebar-footer .avatar, #topbar .profile-toggle .avatar')
      .forEach(a => { a.outerHTML = LMS.ui.avatar(me.name, 'sm', me.color, me.avatarUrl); });
    document.querySelectorAll('#sidebar .sidebar-footer .fw-semibold, #topbar .profile-meta .fw-semibold, #topbar .dropdown-menu .px-3 .fw-semibold')
      .forEach(el => { el.textContent = me.name; });
  };

  // --- Personal info ------------------------------------------------------------------------------------------------
  const FIELDS = { firstName: '#pfFirst', lastName: '#pfLast', phone: '#pfPhone', university: '#pfUni', program: '#pfMajor',
    bio: '#pfBio', headline: '#pfHeadline', expertise: '#pfExpertise', yearsExperience: '#pfYears', newEmail: '#pfEmail' };
  profileForm.addEventListener('reset', (e) => { e.preventDefault(); fill(); profileForm.classList.remove('was-validated'); });
  profileForm.onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    const body = { firstName: $('pfFirst').value.trim(), lastName: $('pfLast').value.trim(), phone: $('pfPhone').value.trim(), bio: bio.value.trim() };
    if ($('pfUni')) body.university = $('pfUni').value.trim();
    if (program) body.program = program.value;
    if (me.instructor) {
      body.headline = $('pfHeadline').value.trim(); body.expertise = $('pfExpertise').value.trim();
      body.yearsExperience = $('pfYears').value === '' ? null : Number($('pfYears').value);
    }
    const newEmail = $('pfEmail').value.trim().toLowerCase();
    LMS.ui.loading(btn, true, 'Saving...');
    try {
      me = await LMS.api.updateMe(body);
      fill(); syncShell();
      LMS.ui.toast('Your profile has been updated.', 'success', 'Profile saved');
    } catch (err) {
      LMS.ui.loading(btn, false);
      if (!LMS.forms.showErrors(form, err, FIELDS)) toastError(err, 'Not saved');
      return;
    }
    LMS.ui.loading(btn, false);
    if (newEmail && newEmail !== me.email) {
      const password = await LMS.ui.askPassword({ title: 'Confirm your email change',
        message: `We will send a confirmation link to <strong>${LMS.esc(newEmail)}</strong>. Enter your password to continue.`, confirmText: 'Send link' });
      if (!password) { $('pfEmail').value = me.email; return; }
      try {
        const res = await LMS.api.changeEmail({ newEmail, currentPassword: password });
        LMS.ui.toast(LMS.esc(res.detail), 'info', 'Check your inbox');
      } catch (err) {
        const first = err.errors?.newEmail || err.errors?.currentPassword;
        LMS.ui.toast(LMS.esc(first ? [].concat(first)[0] : err.message), 'error', 'Email not changed');
      }
      $('pfEmail').value = me.email;
    }
  };
  card.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-remove-photo]')) return;
    try { me = await LMS.api.removeAvatar(); renderCard(); syncShell(); LMS.ui.toast('Profile photo removed.', 'info'); }
    catch (err) { toastError(err, 'Photo not removed'); }
  });
  emailNote.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-resend]')) return;
    e.preventDefault();
    try { const res = await LMS.api.resendConfirmation(); LMS.ui.toast(LMS.esc(res.detail), 'info', 'Check your inbox'); }
    catch (err) { toastError(err, 'Not sent'); }
  });

  // --- Photo ------------------------------------------------------------------------------------------------------------
  $('avatarInput').setAttribute('accept', 'image/jpeg,image/png,image/webp');
  $('avatarInput').addEventListener('change', async (e) => {
    const f = e.target.files[0]; e.target.value = '';
    if (!f) return;
    if (f.size > 5 * 1024 * 1024) { LMS.ui.toast('The photo is larger than 5 MB.', 'error', 'Photo not uploaded'); return; }
    try { me = await LMS.api.uploadAvatar(f); renderCard(); syncShell(); LMS.ui.toast('Profile photo updated.', 'success'); }
    catch (err) { toastError(err, 'Photo not uploaded'); }
  });

  // --- Security -----------------------------------------------------------------------------------------------------------
  $('newPw').setAttribute('maxlength', '128');
  pwForm.onValid = async (form) => {
    const btn = form.querySelector('[type="submit"]');
    LMS.ui.loading(btn, true, 'Updating...');
    try {
      const res = await LMS.api.changePassword({ currentPassword: $('curPw').value, newPassword: $('newPw').value, newPasswordConfirm: $('newPw2').value });
      form.reset(); form.classList.remove('was-validated');
      form.querySelectorAll('.strength-meter span').forEach(s => { s.className = ''; });
      LMS.ui.toast(LMS.esc(res.detail), 'success', 'Password changed');
    } catch (err) {
      if (!LMS.forms.showErrors(form, err, { currentPassword: '#curPw', newPassword: '#newPw', newPasswordConfirm: '#newPw2' })) toastError(err, 'Password not changed');
    } finally { LMS.ui.loading(btn, false); }
  };
  $('deleteAccount').addEventListener('click', async () => {
    const password = await LMS.ui.askPassword({ title: 'Delete your account?', variant: 'danger', icon: 'bi-trash', confirmText: 'Delete account',
      message: 'Your personal details are removed and you are signed out. If you have course activity, it stays as an anonymous record. This cannot be undone.' });
    if (!password) return;
    try {
      const res = await LMS.api.deleteAccount({ currentPassword: password });
      LMS.ui.toast(LMS.esc(res.detail), 'info', 'Account deleted');
      setTimeout(() => { location.href = `${LMS.root()}index.html`; }, 1500);
    } catch (err) {
      const first = err.errors?.currentPassword;
      LMS.ui.toast(LMS.esc(first ? [].concat(first)[0] : err.message), err.status === 409 ? 'warning' : 'error', 'Account not deleted');
    }
  });

  // --- Preferences and notifications (saved as soon as they change) ---------------------------------------------------
  const NOT_YET = ['Autoplay next lesson', 'Video quality', 'Recommendations and offers'];  // no feature behind them yet
  const SWITCHES = { 'Assignment deadlines': 'notifyDeadlines', 'Grades and feedback': 'notifyGrades',
    'Course announcements': 'notifyAnnouncements', 'Q&A replies': 'notifyQaReplies' };
  const goal = byLabel('Weekly goal in hours');
  NOT_YET.forEach(label => {
    const el = byLabel(label); if (!el) return;
    if (el.type === 'checkbox') el.checked = false;
    el.disabled = true; el.title = 'Not available yet';
    el.removeAttribute('data-toast');
    el.closest('.toggle-row').querySelector('.small.text-muted').textContent += ' Not available yet.';
  });
  document.querySelectorAll('#pane-notifications [data-toast]').forEach(sw => sw.removeAttribute('data-toast'));
  const savePref = async (body, message) => {
    try { await LMS.api.savePreferences(body); LMS.ui.toast(message, 'success', 'Preference saved'); return true; }
    catch (err) { toastError(err, 'Not saved'); return false; }
  };
  try {
    const prefs = await LMS.api.getPreferences();
    Object.entries(SWITCHES).forEach(([label, key]) => {
      const sw = byLabel(label); if (!sw) return;
      sw.checked = !!prefs[key];
      sw.addEventListener('change', async () => {
        if (!await savePref({ [key]: sw.checked }, `${label} ${sw.checked ? 'on' : 'off'}.`)) sw.checked = !sw.checked;
      });
    });
    if (goal) {
      goal.value = prefs.weeklyGoalHours;
      goal.addEventListener('change', async () => {
        const n = Number(goal.value);
        if (!Number.isInteger(n) || n < 1 || n > 60) { LMS.ui.toast('Choose a whole number of hours from 1 to 60.', 'error', 'Not saved'); goal.value = prefs.weeklyGoalHours; return; }
        if (await savePref({ weeklyGoalHours: n }, `Weekly goal set to ${n} hours.`)) prefs.weeklyGoalHours = n; else goal.value = prefs.weeklyGoalHours;
      });
    }
  } catch (err) { toastError(err, 'Preferences not loaded'); }
  // Language and dark mode are applied at once and remembered on the account by main.js (LMS.site.save).
  const lang = byLabel('Language');
  if (lang) lang.addEventListener('change', () => LMS.ui.toast('Language saved to your account.', 'success', 'Preference saved'));
  const dark = byLabel('Dark mode');
  if (dark) dark.addEventListener('change', () => LMS.ui.toast(`Dark mode ${dark.checked ? 'on' : 'off'}.`, 'success', 'Preference saved'));
};
