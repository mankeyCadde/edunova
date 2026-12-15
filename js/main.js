/* ==========================================================================
   EduNova LMS — Core JavaScript (loaded on every page)
   --------------------------------------------------------------------------
   1. Helpers & data access (LMS.api — swap for real fetch() calls later)
   2. UI components (course cards, avatars, badges, skeletons, empty states)
   3. Toasts & confirmation modals
   4. Theme (dark mode) & language
   5. Public navbar & footer components
   6. Form validation
   7. Bookmarks
   8. Init
   ========================================================================== */
window.LMS = window.LMS || {};

/* 1. Helpers ------------------------------------------------------------- */
LMS.root = () => document.body.dataset.root || '';
LMS.esc = (s) => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
LMS.fmt = (n) => Number(n).toLocaleString('en-US');
LMS.fmtK = (n) => n >= 1000 ? (n / 1000).toFixed(n >= 10000 ? 0 : 1).replace(/\.0$/, '') + 'k' : String(n);
LMS.fmtDate = (d, opts = { month: 'short', day: 'numeric', year: 'numeric' }) => new Date(d + (String(d).length === 10 ? 'T00:00:00' : '')).toLocaleDateString('en-US', opts);
/** "2 hours ago" / "Yesterday" / "3 weeks ago" from an ISO date-time ('—' when missing). */
LMS.timeAgo = (iso) => {
  if (!iso) return '—';
  const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
  const n = (v, unit) => `${v} ${unit}${v === 1 ? '' : 's'} ago`;
  if (s < 60) return 'Just now';
  if (s < 3600) return n(Math.floor(s / 60), 'minute');
  if (s < 86400) return n(Math.floor(s / 3600), 'hour');
  const d = Math.floor(s / 86400);
  if (d === 1) return 'Yesterday';
  if (d < 7) return n(d, 'day');
  if (d < 30) return n(Math.floor(d / 7), 'week');
  if (d < 365) return n(Math.floor(d / 30), 'month');
  return n(Math.floor(d / 365), 'year');
};
/** Letter grade for a percentage (the same scale on the student and instructor pages). */
LMS.letterGrade = (p) => p == null ? '' : p >= 93 ? 'A' : p >= 90 ? 'A-' : p >= 87 ? 'B+' : p >= 83 ? 'B' : p >= 80 ? 'B-'
  : p >= 77 ? 'C+' : p >= 73 ? 'C' : p >= 70 ? 'C-' : p >= 60 ? 'D' : 'F';
LMS.daysUntil = (d) => Math.ceil((new Date(d + 'T23:59:59') - new Date()) / 86400000);
LMS.qs = (name) => new URLSearchParams(location.search).get(name);
LMS.getCourse = (id) => LMS.data.courses.find(c => c.id === Number(id));
LMS.getInstructor = (id) => LMS.data.instructors.find(i => i.id === Number(id));
LMS.getCategory = (id) => LMS.data.categories.find(c => c.id === id);
LMS.initials = (name) => name.replace(/^Dr\.\s*/, '').split(' ').map(p => p[0]).slice(0, 2).join('').toUpperCase();
LMS.colorFor = (name) => {
  const palette = ['#2563EB', '#4F46E5', '#0D9488', '#E11D48', '#D97706', '#7C3AED', '#0284C7', '#334155', '#059669', '#EA580C'];
  let h = 0; for (const ch of name) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return palette[h % palette.length];
};

/**
 * Data access layer. Every page reads data through these functions.
 * They return Promises so switching to a real backend is a one-line change:
 *   getCourses: () => fetch(`${LMS.config.apiBase}/courses`).then(r => r.json())
 */
const delay = (v, ms = 450) => new Promise(res => setTimeout(() => res(v), ms));

/**
 * HTTP client for the Django API (same origin, session cookie + CSRF).
 * Errors are thrown as Error objects with .status, .errors (field -> messages) and .data.
 */
LMS.http = {
  csrfToken() {
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : '';
  },
  async request(method, path, body, { authRedirect = true } = {}) {
    const opts = { method, credentials: 'same-origin', headers: { Accept: 'application/json' } };
    if (method !== 'GET') {
      if (!this.csrfToken()) await fetch(`${LMS.config.apiBase}/auth/csrf/`, { credentials: 'same-origin' });
      opts.headers['X-CSRFToken'] = this.csrfToken();  // read every time: Django rotates it at login
    }
    if (body !== undefined) { opts.headers['Content-Type'] = 'application/json'; opts.body = JSON.stringify(body); }
    let res;
    try { res = await fetch(`${LMS.config.apiBase}${path}`, opts); }
    catch { throw Object.assign(new Error('Network error. Check your connection and try again.'), { status: 0, errors: {} }); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      // Session ended (logged out elsewhere, suspended…) while on a dashboard: back to login.
      if (res.status === 401 && authRedirect && document.body.classList.contains('dash-body')) {
        location.href = `${LMS.root()}login.html?next=${encodeURIComponent(location.pathname + location.search)}`;
      }
      throw Object.assign(new Error(data.detail || `Request failed (${res.status})`), { status: res.status, errors: data.errors || {}, data });
    }
    return data;
  },
  get(path, opts) { return this.request('GET', path, undefined, opts); },
  post(path, body, opts) { return this.request('POST', path, body ?? {}, opts); },
  patch(path, body, opts) { return this.request('PATCH', path, body, opts); },
  put(path, body, opts) { return this.request('PUT', path, body ?? {}, opts); },
  del(path, opts) { return this.request('DELETE', path, undefined, opts); },
  /** One file as multipart form data (field "file"); errors are shaped like request()'s. */
  async upload(path, file) {
    if (!this.csrfToken()) await fetch(`${LMS.config.apiBase}/auth/csrf/`, { credentials: 'same-origin' });
    const form = new FormData();
    form.append('file', file);
    let res;
    try {
      res = await fetch(`${LMS.config.apiBase}${path}`, { method: 'POST', body: form, credentials: 'same-origin',
        headers: { Accept: 'application/json', 'X-CSRFToken': this.csrfToken() } });
    } catch { throw Object.assign(new Error('Network error. Check your connection and try again.'), { status: 0, errors: {} }); }
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw Object.assign(new Error(data.errors?.file?.[0] || data.detail || `Upload failed (${res.status})`), { status: res.status, errors: data.errors || {}, data });
    return data;
  }
};

/** Only follow same-origin paths returned by the server (defence in depth for redirects). */
LMS.safePath = (p, fallback = `${LMS.root()}index.html`) =>
  (typeof p === 'string' && p.startsWith('/') && !p.startsWith('//') && !p.includes('\\')) ? p : fallback;

/** Signed-in user (filled by LMS.boot()). */
LMS.session = { authenticated: false, user: null };
/** Real catalog data shared by the public pages (Phase 5). Kept apart from LMS.data, which still
 *  feeds the dashboards' prototype data until their own phases. */
LMS.catalog = { categories: [], loaded: false };
LMS.boot = async () => {
  const loadSession = async () => {
    try {
      const s = await LMS.http.get('/auth/session/', { authRedirect: false });
      LMS.session = { authenticated: !!s.authenticated, user: s.user || null };
      if (s.user) {
        // Same shape as the prototype's LMS.data.currentUser, so the dashboard shell keeps working.
        LMS.data.currentUser[s.user.role] = { name: s.user.name, email: s.user.email, role: s.user.roleLabel, color: s.user.color, photo: s.user.avatarUrl };
      }
      LMS.site.apply(s.site, s.user);
    } catch { /* server unreachable: pages still render */ }
  };
  const loadCategories = async () => {
    try { LMS.catalog.categories = await LMS.http.get('/categories/', { authRedirect: false }); LMS.catalog.loaded = true; }
    catch { LMS.catalog.categories = []; }
  };
  await Promise.all([loadSession(), loadCategories()]);
  await LMS.bookmarks.load();  // a student's saved courses (Phase 7)
  return LMS.session;
};
/** Platform branding and the account's theme/language (Phase 14), applied once the session is known. */
LMS.site = {
  logoUrl: '',
  apply(site, user) {
    if (site) {
      if (site.name) LMS.config.brand = site.name;
      this.logoUrl = LMS.safeMedia(site.logoUrl);
      // A visitor who never picked a language gets the platform default.
      if (!localStorage.getItem('el-lang') && site.defaultLanguage && site.defaultLanguage !== 'en') localStorage.setItem('el-lang', site.defaultLanguage);
    }
    const prefs = user && user.preferences;
    if (prefs) {  // the account's choice wins on every device
      if (prefs.theme && prefs.theme !== LMS.theme.get()) LMS.theme.set(prefs.theme, false);
      if (prefs.language && prefs.language !== LMS.lang.current()) localStorage.setItem('el-lang', prefs.language);
    }
    document.querySelectorAll('.brand').forEach(el => { if (el.querySelector('.brand-mark')) el.innerHTML = LMS.ui.brand(); });
    if (document.readyState !== 'loading') LMS.lang.apply();
  },
  /** Remember a theme/language change on the account (signed-in users only; failures are harmless). */
  save(body) { if (LMS.session.authenticated) LMS.api.savePreferences(body).catch(() => {}); }
};
/** Category by id (slug) from the real catalog. */
LMS.catalogCategory = (id) => LMS.catalog.categories.find(c => c.id === id);
LMS.ready = LMS.boot();

LMS.api = {
  // Public catalog (Phase 5). params: { search, category: [..], level: [..], minRating, featured, sort, page, pageSize }
  getCourses: (params = {}) => {
    const q = new URLSearchParams();
    Object.entries(params).forEach(([k, v]) => {
      if (v === undefined || v === null || v === '') return;
      [].concat(v).forEach(item => q.append(k, item));
    });
    return LMS.http.get(`/courses/${q.toString() ? `?${q}` : ''}`, { authRedirect: false });
  },
  getCourse: (id) => LMS.http.get(`/courses/${encodeURIComponent(id)}/`, { authRedirect: false }),
  getRelatedCourses: (id) => LMS.http.get(`/courses/${encodeURIComponent(id)}/related/`, { authRedirect: false }),
  getInstructors: (top) => LMS.http.get(`/instructors/${top ? `?top=${top}` : ''}`, { authRedirect: false }),
  getTestimonials: () => LMS.http.get('/testimonials/', { authRedirect: false }),
  getPublicStats: () => LMS.http.get('/stats/public/', { authRedirect: false }),
  // Learning (Phase 7): enrolled student's own data only
  getEnrollments: (params = {}) => LMS.http.get(`/learn/enrollments/${params.course ? `?course=${encodeURIComponent(params.course)}` : ''}`),
  enroll: (courseId) => LMS.http.post(`/learn/courses/${encodeURIComponent(courseId)}/enroll/`, {}),  // free (U137)
  getLearnCourse: (courseId) => LMS.http.get(`/learn/courses/${encodeURIComponent(courseId)}/`),
  getLesson: (id, opts) => LMS.http.get(`/learn/lessons/${encodeURIComponent(id)}/`, opts),
  completeLesson: (id) => LMS.http.post(`/learn/lessons/${encodeURIComponent(id)}/complete/`),
  saveProgress: (id, body) => LMS.http.post(`/learn/lessons/${encodeURIComponent(id)}/progress/`, body),
  addNote: (lessonId, body) => LMS.http.post(`/learn/lessons/${encodeURIComponent(lessonId)}/notes/`, body),
  deleteNote: (id) => LMS.http.del(`/learn/notes/${encodeURIComponent(id)}/`),
  getLessonBookmarks: () => LMS.http.get('/learn/bookmarks/lessons/'),
  setLessonBookmark: (id, on) => LMS.http[on ? 'put' : 'del'](`/learn/bookmarks/lessons/${encodeURIComponent(id)}/`),
  // Quizzes (Phase 8): the student's own quizzes and attempts (answers only after submitting)
  getMyQuizzes: () => LMS.http.get('/learn/quizzes/'),
  getCourseQuizzes: (courseId) => LMS.http.get(`/learn/courses/${encodeURIComponent(courseId)}/quizzes/`),
  getQuiz: (id) => LMS.http.get(`/learn/quizzes/${encodeURIComponent(id)}/`),
  startQuizAttempt: (quizId) => LMS.http.post(`/learn/quizzes/${encodeURIComponent(quizId)}/attempts/`),
  getQuizAttempt: (id) => LMS.http.get(`/learn/attempts/${encodeURIComponent(id)}/`),
  saveQuizAnswers: (id, answers) => LMS.http.patch(`/learn/attempts/${encodeURIComponent(id)}/`, { answers }),
  submitQuizAttempt: (id, answers) => LMS.http.post(`/learn/attempts/${encodeURIComponent(id)}/submit/`, { answers }),
  // Assignments (Phase 9): the student's own work; files are private (permission-checked downloads)
  getMyAssignments: () => LMS.http.get('/learn/assignments/'),
  getAssignmentSummary: () => LMS.http.get('/learn/assignments/summary/', { authRedirect: false }),
  getCourseAssignments: (courseId) => LMS.http.get(`/learn/courses/${encodeURIComponent(courseId)}/assignments/`),
  getAssignment: (id) => LMS.http.get(`/learn/assignments/${encodeURIComponent(id)}/`),
  saveAssignmentDraft: (id, text) => LMS.http.put(`/learn/assignments/${encodeURIComponent(id)}/draft/`, text === undefined ? {} : { text }),
  uploadSubmissionFile: (submissionId, file) => LMS.http.upload(`/learn/submissions/${encodeURIComponent(submissionId)}/files/`, file),
  removeSubmissionFile: (fileId) => LMS.http.del(`/learn/submission-files/${encodeURIComponent(fileId)}/`),
  submitAssignment: (submissionId, text) => LMS.http.post(`/learn/submissions/${encodeURIComponent(submissionId)}/submit/`, text === undefined ? {} : { text }),
  withdrawSubmission: (submissionId) => LMS.http.post(`/learn/submissions/${encodeURIComponent(submissionId)}/withdraw/`),
  // Assignment review (instructors / admins)
  getSubmissions: (query = '') => LMS.http.get(`/manage/submissions/${query}`),
  getSubmissionSummary: () => LMS.http.get('/manage/submissions/summary/', { authRedirect: false }),
  getSubmission: (id) => LMS.http.get(`/manage/submissions/${encodeURIComponent(id)}/`),
  gradeSubmission: (id, body) => LMS.http.post(`/manage/submissions/${encodeURIComponent(id)}/grade/`, body),
  requestResubmission: (id, body) => LMS.http.post(`/manage/submissions/${encodeURIComponent(id)}/request-resubmission/`, body),
  // Communication (Phase 10): notifications, announcements, Q&A, messages
  getNotifications: (params = {}) => LMS.http.get(`/notifications/?${new URLSearchParams(params)}`, { authRedirect: false }),
  getNotificationSummary: () => LMS.http.get('/notifications/summary/', { authRedirect: false }),
  readNotification: (id) => LMS.http.post(`/notifications/${encodeURIComponent(id)}/read/`),
  readAllNotifications: () => LMS.http.post('/notifications/read-all/'),
  getMyAnnouncements: () => LMS.http.get('/learn/announcements/'),
  getAnnouncement: (id) => LMS.http.get(`/learn/announcements/${encodeURIComponent(id)}/`),
  getManagedAnnouncements: () => LMS.http.get('/manage/announcements/'),
  getAnnouncementCourses: () => LMS.http.get('/manage/announcements/courses/'),
  createAnnouncement: (body) => LMS.http.post('/manage/announcements/', body),
  deleteAnnouncement: (id) => LMS.http.del(`/manage/announcements/${encodeURIComponent(id)}/`),
  getLessonThreads: (lessonId) => LMS.http.get(`/qa/lessons/${encodeURIComponent(lessonId)}/threads/`),
  askQuestion: (lessonId, body) => LMS.http.post(`/qa/lessons/${encodeURIComponent(lessonId)}/threads/`, { body }),
  getThread: (id) => LMS.http.get(`/qa/threads/${encodeURIComponent(id)}/`),
  replyToThread: (id, body) => LMS.http.post(`/qa/threads/${encodeURIComponent(id)}/replies/`, { body }),
  deleteThread: (id) => LMS.http.del(`/qa/threads/${encodeURIComponent(id)}/`),
  deleteReply: (id) => LMS.http.del(`/qa/replies/${encodeURIComponent(id)}/`),
  likeThread: (id, on) => LMS.http[on ? 'put' : 'del'](`/qa/threads/${encodeURIComponent(id)}/like/`),
  getQuestions: (params = {}) => LMS.http.get(`/qa/questions/?${new URLSearchParams(params)}`),
  getQuestionSummary: () => LMS.http.get('/qa/questions/summary/', { authRedirect: false }),
  getConversations: () => LMS.http.get('/messages/'),
  getConversation: (userId) => LMS.http.get(`/messages/with/${encodeURIComponent(userId)}/`),
  sendMessage: (body) => LMS.http.post('/messages/', body),
  getMessageRecipients: (params = {}) => LMS.http.get(`/messages/recipients/?${new URLSearchParams(params)}`),
  // Prototype sample data (replaced by real endpoints in later phases)
  // Administration (Phase 11). Every endpoint checks the admin role on the server.
  getUsers: (params = {}) => LMS.http.get(`/admin/users/?${new URLSearchParams(params)}`),
  getUserSummary: () => LMS.http.get('/admin/users/summary/'),
  createUser: (body) => LMS.http.post('/admin/users/', body),
  updateUser: (id, body) => LMS.http.patch(`/admin/users/${encodeURIComponent(id)}/`, body),
  deleteUser: (id) => LMS.http.del(`/admin/users/${encodeURIComponent(id)}/`),
  sendUserReset: (id) => LMS.http.post(`/admin/users/${encodeURIComponent(id)}/send-reset/`),
  getApplications: () => LMS.http.get('/admin/instructor-applications/'),
  decideApplication: (id, decision, body) => LMS.http.post(`/admin/instructor-applications/${encodeURIComponent(id)}/${decision}/`, body),
  getQueue: () => LMS.http.get('/admin/courses/queue/'),
  getQueueSummary: () => LMS.http.get('/admin/courses/queue/summary/', { authRedirect: false }),
  getCourseReview: (courseId) => LMS.http.get(`/admin/courses/${encodeURIComponent(courseId)}/review/`),
  decideCourse: (courseId, decision, body) => LMS.http.post(`/manage/courses/${encodeURIComponent(courseId)}/${decision}/`, body),
  decideRevision: (id, decision, body) => LMS.http.post(`/admin/revisions/${encodeURIComponent(id)}/${decision}/`, body),
  getAdminCourses: (params = {}) => LMS.http.get(`/manage/courses/?${new URLSearchParams(params)}`),
  getAdminCategories: () => LMS.http.get('/admin/categories/'),
  createCategory: (body) => LMS.http.post('/admin/categories/', body),
  updateCategory: (slug, body) => LMS.http.patch(`/admin/categories/${encodeURIComponent(slug)}/`, body),
  deleteCategory: (slug) => LMS.http.del(`/admin/categories/${encodeURIComponent(slug)}/`),
  getSettings: () => LMS.http.get('/admin/settings/'),
  saveSettings: (body) => LMS.http.patch('/admin/settings/', body),
  getAuditLog: (params = {}) => LMS.http.get(`/admin/audit-log/?${new URLSearchParams(params)}`),
  // Certificates, reviews, progress (Phase 12)
  getProgress: () => LMS.http.get('/learn/progress/'),
  getCertificates: () => LMS.http.get('/learn/certificates/'),
  verifyCertificate: (code) => LMS.http.get(`/certificates/verify/${encodeURIComponent(code)}/`, { authRedirect: false }),
  getReviews: (courseId, page = 1) => LMS.http.get(`/courses/${encodeURIComponent(courseId)}/reviews/?page=${encodeURIComponent(page)}`, { authRedirect: false }),
  createReview: (courseId, body) => LMS.http.post(`/courses/${encodeURIComponent(courseId)}/reviews/`, body),
  updateReview: (courseId, body) => LMS.http.patch(`/courses/${encodeURIComponent(courseId)}/reviews/mine/`, body),
  deleteReview: (courseId) => LMS.http.del(`/courses/${encodeURIComponent(courseId)}/reviews/mine/`),
  // Dashboards, analytics, reports & gradebook (Phase 13)
  getStudentDashboard: () => LMS.http.get('/learn/dashboard/'),
  getStreak: () => LMS.http.get('/learn/streak/'),
  getRecommended: () => LMS.http.get('/learn/recommended/'),
  getInstructorDashboard: () => LMS.http.get('/instructor/dashboard/'),
  getInstructorStudents: (course) => LMS.http.get(`/instructor/students/${course ? `?course=${encodeURIComponent(course)}` : ''}`),
  getInstructorStudent: (id) => LMS.http.get(`/instructor/students/${encodeURIComponent(id)}/`),
  getInstructorAnalytics: (params = {}) => LMS.http.get(`/instructor/analytics/?${new URLSearchParams(params)}`),
  getGradebook: (course) => LMS.http.get(`/instructor/gradebook/?course=${encodeURIComponent(course)}`),
  saveGradebook: (course, body) => LMS.http.put(`/instructor/gradebook/?course=${encodeURIComponent(course)}`, body),
  getAdminDashboard: () => LMS.http.get('/admin/dashboard/'),
  getHealth: () => LMS.http.get('/admin/health/'),
  getReports: (months) => LMS.http.get(`/admin/reports/?months=${encodeURIComponent(months)}`),
  /** Same-origin CSV download (server-built: UTF-8 with BOM, formula-safe); the browser keeps the session cookie. */
  download: (path, filename) => {
    const a = document.createElement('a');
    a.href = `${LMS.config.apiBase}${path}`; a.download = filename;
    document.body.appendChild(a); a.click(); a.remove();
  },
  // Authentication (Phase 2)
  login: ({ email, password, remember, next }) => LMS.http.post('/auth/login/', { email, password, remember, next }, { authRedirect: false }),
  register: (payload) => LMS.http.post('/auth/register/', payload, { authRedirect: false }),
  logout: () => LMS.http.post('/auth/logout/', {}, { authRedirect: false }),
  me: () => LMS.http.get('/auth/me/'),
  forgotPassword: (email) => LMS.http.post('/auth/password/forgot/', { email }, { authRedirect: false }),
  resetPassword: (payload) => LMS.http.post('/auth/password/reset/', payload, { authRedirect: false }),
  // Profile & settings (Phase 14)
  updateMe: (body) => LMS.http.patch('/auth/me/', body),
  changePassword: (body) => LMS.http.post('/auth/password/change/', body),
  uploadAvatar: (file) => LMS.http.upload('/auth/me/avatar/', file),
  removeAvatar: () => LMS.http.del('/auth/me/avatar/'),
  getPreferences: () => LMS.http.get('/auth/me/preferences/'),
  savePreferences: (body) => LMS.http.patch('/auth/me/preferences/', body),
  changeEmail: (body) => LMS.http.post('/auth/email/change/', body),
  resendConfirmation: () => LMS.http.post('/auth/email/resend/'),
  confirmEmail: (token) => LMS.http.post('/auth/email/confirm/', { token }, { authRedirect: false }),
  resendVerification: (email) => LMS.http.post('/auth/email/verification/resend/', { email }, { authRedirect: false }),
  deleteAccount: (body) => LMS.http.post('/auth/me/delete/', body),
  uploadLogo: (file) => LMS.http.upload('/admin/settings/logo/', file),
  removeLogo: () => LMS.http.del('/admin/settings/logo/'),
  sendTestEmail: () => LMS.http.post('/admin/settings/test-email/'),
  clearCache: () => LMS.http.post('/admin/maintenance/clear-cache/'),
  getBackups: () => LMS.http.get('/admin/maintenance/backups/'),
  createBackup: () => LMS.http.post('/admin/maintenance/backups/')
};

/* 2. UI components ------------------------------------------------------- */
LMS.ui = {};

/** Approved video embeds only (U33): the server builds these URLs from a YouTube/Vimeo id; the
 *  pattern check here is defence in depth so no other URL can ever reach an <iframe>. */
LMS.ui.EMBED_PATTERNS = {
  youtube: /^https:\/\/www\.youtube-nocookie\.com\/embed\/[A-Za-z0-9_-]{11}\?[A-Za-z0-9_=&%.:\/-]*$/,
  vimeo: /^https:\/\/player\.vimeo\.com\/video\/\d{1,12}\?[A-Za-z0-9_=&%.-]*(?:#t=\d+s)?$/
};
LMS.ui.EMBED_ORIGINS = { youtube: 'https://www.youtube-nocookie.com', vimeo: 'https://player.vimeo.com' };
LMS.ui.videoEmbed = (video, title = 'Lesson video', style = '') => {
  if (!video || !LMS.ui.EMBED_PATTERNS[video.provider]?.test(video.embedUrl || '')) return '';
  return `<iframe src="${LMS.esc(video.embedUrl)}" title="${LMS.esc(title)}" style="${style}" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen referrerpolicy="strict-origin-when-cross-origin" sandbox="allow-scripts allow-same-origin allow-presentation allow-popups"></iframe>`;
};

LMS.ui.stars = (rating) => {
  let html = '';
  for (let i = 1; i <= 5; i++) {
    html += `<i class="bi ${rating >= i ? 'bi-star-fill' : rating >= i - 0.5 ? 'bi-star-half' : 'bi-star'}"></i>`;
  }
  const label = rating == null ? 'Not rated yet' : `Rated ${rating} out of 5`;  // null = no reviews yet (honest)
  return `<span class="rating" aria-label="${label}">${html}</span>`;
};
/** Rating as shown next to the stars: "—" while a course or instructor has no ratings yet. */
LMS.ui.ratingText = (rating) => (rating == null ? '—' : Number(rating).toFixed(1));

/** Profile photos (Phase 14) are server files under /media/ only; anything else falls back to initials. */
LMS.safeMedia = (url) => (typeof url === 'string' && /^\/media\/[A-Za-z0-9/_.-]+$/.test(url) && !url.includes('..')) ? url : '';
LMS.ui.avatar = (name, size = '', color, photo) => LMS.safeMedia(photo)
  ? `<span class="avatar ${size}" style="background:center / cover no-repeat url('${LMS.safeMedia(photo)}')" aria-hidden="true"></span>`
  : `<span class="avatar ${size}" style="background:${LMS.esc(color || LMS.colorFor(name))}" aria-hidden="true">${LMS.esc(LMS.initials(name))}</span>`;

LMS.ui.level = (level) => `<span class="badge-soft level-${LMS.esc(level.toLowerCase())}"><i class="bi bi-reception-${level === 'Beginner' ? 2 : level === 'Intermediate' ? 3 : 4}"></i>${LMS.esc(level)}</span>`;

// Every course is free (U137): no prices or currency anywhere, just the "Free" label.
LMS.ui.free = () => '<span class="price free">Free</span>';

/** Background style for an uploaded course thumbnail. Only the server's own /media/ paths are accepted,
 *  so a URL can never break out of the CSS url() (U32-style defence in depth). */
LMS.ui.thumbImage = (course) => (/^\/media\/(?:[A-Za-z0-9_-]+\/)*[A-Za-z0-9_-]+\.(?:jpg|jpeg|png|webp)$/.test(course.thumbnailUrl || '')
  ? `;background:center/cover url('${course.thumbnailUrl}')` : '');

LMS.ui.thumb = (course, { label = true, bookmark = false, size = '' } = {}) => {
  // API courses carry categoryName; prototype courses (dashboards, until their phases) use the lookup.
  const catName = course.categoryName || LMS.getCategory(course.category)?.name;
  const saved = LMS.bookmarks.has(course.id);
  const image = LMS.ui.thumbImage(course);
  return `<div class="thumb ${LMS.esc(course.color)} ${size}"${image ? ` style="${image.slice(1)}"` : ''}>
      ${image ? '' : `<i class="bi ${LMS.esc(course.icon)}"></i>`}
      ${label && catName ? `<span class="thumb-label">${LMS.esc(catName)}</span>` : ''}
      ${bookmark ? `<button class="thumb-action ${saved ? 'active' : ''}" data-bookmark="${course.id}" aria-label="${saved ? 'Remove bookmark' : 'Bookmark course'}" title="Bookmark"><i class="bi ${saved ? 'bi-bookmark-fill' : 'bi-bookmark'}"></i></button>` : ''}
    </div>`;
};

LMS.ui.courseCard = (c) => {
  // API courses embed instructorInfo; prototype courses (dashboards, until their phases) use the lookup.
  const inst = c.instructorInfo || LMS.getInstructor(c.instructor) || { name: '—' };
  const url = `${LMS.root()}course-details.html?id=${encodeURIComponent(c.id)}`;
  return `<article class="el-card hoverable course-card">
      <a href="${url}" tabindex="-1" aria-hidden="true">${LMS.ui.thumb(c, { bookmark: false })}</a>
      <div class="course-body">
        <div class="d-flex justify-content-between align-items-center mb-2">
          ${LMS.ui.level(c.level)}
          <button class="btn btn-link p-0 text-muted" data-bookmark="${c.id}" aria-label="Bookmark course"><i class="bi ${LMS.bookmarks.has(c.id) ? 'bi-bookmark-fill text-primary' : 'bi-bookmark'}"></i></button>
        </div>
        <h3 class="course-title"><a href="${url}">${LMS.esc(c.title)}</a></h3>
        <div class="d-flex align-items-center gap-2 mb-3 small text-muted">
          ${LMS.ui.avatar(inst.name, 'sm', inst.color)} <span>${LMS.esc(inst.name)}</span>
        </div>
        <div class="course-meta mb-3">
          <span><i class="bi bi-clock"></i>${c.hours}h</span>
          <span><i class="bi bi-play-circle"></i>${c.lessons} lessons</span>
          <span><i class="bi bi-people"></i>${LMS.fmtK(c.students)} enrolled</span>
        </div>
        <div class="course-footer">
          <div class="d-flex align-items-center gap-1"><span class="rating-value">${LMS.ui.ratingText(c.rating)}</span>${LMS.ui.stars(c.rating)}<span class="small text-muted">(${LMS.fmt(c.reviews)})</span></div>
          ${LMS.ui.free()}
        </div>
      </div>
    </article>`;
};

LMS.ui.skeletonCards = (n = 6, col = 'col-md-6 col-xl-4') => Array.from({ length: n }, () => `
  <div class="${col}"><div class="el-card course-card" aria-hidden="true">
    <div class="skeleton skeleton-thumb"></div>
    <div class="course-body">
      <div class="skeleton skeleton-line" style="width:30%"></div>
      <div class="skeleton skeleton-line" style="width:90%;height:16px"></div>
      <div class="skeleton skeleton-line" style="width:60%;height:16px"></div>
      <div class="skeleton skeleton-line mt-3" style="width:45%"></div>
      <div class="skeleton skeleton-line mt-3" style="width:100%"></div>
    </div>
  </div></div>`).join('');

LMS.ui.empty = ({ icon = 'bi-inbox', title = 'Nothing here yet', text = '', action = '' } = {}) => `
  <div class="empty-state">
    <span class="icon-box tone-primary"><i class="bi ${icon}"></i></span>
    <h5>${title}</h5><p>${text}</p>${action}
  </div>`;

LMS.ui.error = (retryFn) => {
  const id = 'retry-' + Math.random().toString(36).slice(2, 8);
  setTimeout(() => document.getElementById(id)?.addEventListener('click', retryFn));
  return `<div class="empty-state">
    <span class="icon-box tone-danger"><i class="bi bi-wifi-off"></i></span>
    <h5>Something went wrong</h5><p>We couldn't load this content. Check your connection and try again.</p>
    <button class="btn btn-outline-primary" id="${id}"><i class="bi bi-arrow-clockwise me-1"></i>Try again</button>
  </div>`;
};

LMS.ui.status = (text, tone) => `<span class="status-pill status-${tone}">${text}</span>`;

/* 3. Toasts & confirmation modals ---------------------------------------- */
LMS.ui.toast = (message, type = 'success', title) => {
  let wrap = document.getElementById('toastWrap');
  if (!wrap) {
    wrap = document.createElement('div');
    wrap.id = 'toastWrap';
    wrap.className = 'toast-container position-fixed bottom-0 end-0 p-3';
    wrap.setAttribute('aria-live', 'polite');
    document.body.appendChild(wrap);
  }
  const icons = { success: 'bi-check-circle-fill text-success', error: 'bi-x-circle-fill text-danger', warning: 'bi-exclamation-triangle-fill text-warning', info: 'bi-info-circle-fill text-primary' };
  const defaults = { success: 'Success', error: 'Error', warning: 'Warning', info: 'Info' };
  const el = document.createElement('div');
  el.className = 'toast el-toast';
  el.setAttribute('role', 'status');
  el.innerHTML = `<div class="toast-body">
      <i class="bi ${icons[type] || icons.info} toast-icon"></i>
      <div class="flex-grow-1"><strong class="d-block mb-1">${title || defaults[type]}</strong><span class="small text-muted">${message}</span></div>
      <button type="button" class="btn-close btn-sm" data-bs-dismiss="toast" aria-label="Close"></button>
    </div>`;
  wrap.appendChild(el);
  const t = new bootstrap.Toast(el, { delay: 3800 });
  el.addEventListener('hidden.bs.toast', () => el.remove());
  t.show();
};

LMS.ui.confirm = ({ title = 'Are you sure?', message = '', confirmText = 'Confirm', variant = 'danger', icon = 'bi-exclamation-triangle' } = {}) =>
  new Promise(resolve => {
    const el = document.createElement('div');
    el.className = 'modal fade';
    el.tabIndex = -1;
    el.innerHTML = `<div class="modal-dialog modal-dialog-centered" style="max-width:420px"><div class="modal-content">
        <div class="modal-body p-4 text-center">
          <span class="icon-box lg tone-${variant === 'danger' ? 'danger' : 'primary'} mb-3"><i class="bi ${icon}"></i></span>
          <h5 class="mb-2">${title}</h5><p class="text-muted mb-4">${message}</p>
          <div class="d-flex gap-2 justify-content-center">
            <button class="btn btn-light flex-fill" data-bs-dismiss="modal">Cancel</button>
            <button class="btn btn-${variant} flex-fill" data-confirm>${confirmText}</button>
          </div>
        </div></div></div>`;
    document.body.appendChild(el);
    const modal = new bootstrap.Modal(el);
    let ok = false;
    el.querySelector('[data-confirm]').addEventListener('click', () => { ok = true; modal.hide(); });
    el.addEventListener('hidden.bs.modal', () => { el.remove(); resolve(ok); });
    modal.show();
  });

/* Button loading state helper */
LMS.ui.loading = (btn, on = true, text = 'Please wait...') => {
  if (on) {
    btn.dataset.original = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = `<span class="spinner-border spinner-border-sm me-2" role="status" aria-hidden="true"></span>${text}`;
  } else {
    btn.disabled = false;
    btn.innerHTML = btn.dataset.original || btn.innerHTML;
  }
};

/* 4. Theme & language ---------------------------------------------------- */
LMS.theme = {
  get() { return localStorage.getItem('el-theme') || 'light'; },
  set(t, remember = true) {
    if (remember && t !== this.get() && LMS.site) LMS.site.save({ theme: t });
    localStorage.setItem('el-theme', t);
    document.documentElement.setAttribute('data-bs-theme', t);
    document.querySelectorAll('[data-theme-toggle] i').forEach(i => { i.className = t === 'dark' ? 'bi bi-sun' : 'bi bi-moon-stars'; });
    document.querySelectorAll('[data-theme-switch]').forEach(s => { s.checked = t === 'dark'; });
  },
  toggle() { this.set(this.get() === 'dark' ? 'light' : 'dark'); }
};

LMS.ui.langSelect = () => `<select class="form-select form-select-sm lang-select" aria-label="Language">
    <option value="en">EN</option><option value="so">SO</option></select>`;

/* 5. Public navbar & footer ---------------------------------------------- */
LMS.ui.brand = () => (LMS.site && LMS.site.logoUrl
  ? `<span class="brand-mark" style="background:#fff center / contain no-repeat url('${LMS.site.logoUrl}')"></span>`
  : '<span class="brand-mark"><i class="bi bi-mortarboard-fill"></i></span>') + LMS.esc(LMS.config.brand);

LMS.components = {
  publicNav() {
    const r = LMS.root();
    const page = document.body.dataset.page;
    const link = (href, key, label, p) => `<li class="nav-item"><a class="nav-link ${page === p ? 'active' : ''}" href="${r}${href}" data-i18n="${key}">${label}</a></li>`;
    const user = LMS.session.user;  // signed in: show only the user's own dashboard + log out
    const dashItem = (role, icon, label) => (!user || user.role === role)
      ? `<li><a class="dropdown-item" href="${r}${role}/dashboard.html"><i class="bi ${icon} me-2"></i>${label}</a></li>` : '';
    const accountButtons = user
      ? `<a href="${LMS.safePath(user.dashboardUrl)}" class="btn btn-light" data-i18n="side.dashboard">Dashboard</a>
            <button type="button" class="btn btn-primary" data-logout-public data-i18n="auth.logout">Log out</button>`
      : `<a href="${r}login.html" class="btn btn-light" data-i18n="auth.login">Log in</a>
            <a href="${r}register.html" class="btn btn-primary" data-i18n="auth.getStarted">Get started</a>`;
    return `<nav class="navbar navbar-expand-xl site-nav fixed-top" aria-label="Main navigation">
      <div class="container">
        <a class="navbar-brand brand" href="${r}index.html">${LMS.ui.brand()}</a>
        <button class="navbar-toggler border-0 shadow-none" type="button" data-bs-toggle="collapse" data-bs-target="#mainNav" aria-controls="mainNav" aria-expanded="false" aria-label="Toggle navigation">
          <i class="bi bi-list fs-2"></i>
        </button>
        <div class="collapse navbar-collapse" id="mainNav">
          <ul class="navbar-nav mx-auto mb-3 mb-xl-0">
            ${link('index.html', 'nav.home', 'Home', 'home')}
            ${link('courses.html', 'nav.courses', 'Courses', 'courses')}
            ${link('index.html#categories', 'nav.categories', 'Categories', '-')}
            ${link('index.html#instructors', 'nav.instructors', 'Instructors', '-')}
            <li class="nav-item dropdown">
              <a class="nav-link dropdown-toggle" href="#" role="button" data-bs-toggle="dropdown" aria-expanded="false">Dashboards</a>
              <ul class="dropdown-menu">
                ${dashItem('student', 'bi-person', 'Student')}
                ${dashItem('instructor', 'bi-easel', 'Instructor')}
                ${dashItem('admin', 'bi-shield-check', 'Administrator')}
              </ul>
            </li>
          </ul>
          <div class="d-flex align-items-center gap-2 flex-wrap">
            ${LMS.ui.langSelect()}
            <button class="btn btn-light btn-icon" data-theme-toggle aria-label="Toggle dark mode"><i class="bi bi-moon-stars"></i></button>
            ${accountButtons}
          </div>
        </div>
      </div>
    </nav>`;
  },

  footer() {
    const r = LMS.root();
    // Real categories from the API (LMS.catalog), filled in once LMS.ready resolves.
    const cats = LMS.catalog.categories.slice(0, 5).map(c => `<li><a href="${r}courses.html?category=${encodeURIComponent(c.id)}">${LMS.esc(c.name)}</a></li>`).join('');
    return `<footer class="site-footer">
      <div class="container">
        <div class="row g-4">
          <div class="col-lg-4">
            <a href="${r}index.html" class="brand mb-3">${LMS.ui.brand()}</a>
            <p class="mt-3 mb-4" style="max-width:320px">A modern learning platform helping students and professionals in Somalia and beyond build in-demand skills.</p>
            <div class="d-flex gap-2">
              <a href="#" class="social-link" aria-label="Facebook"><i class="bi bi-facebook"></i></a>
              <a href="#" class="social-link" aria-label="X"><i class="bi bi-twitter-x"></i></a>
              <a href="#" class="social-link" aria-label="LinkedIn"><i class="bi bi-linkedin"></i></a>
              <a href="#" class="social-link" aria-label="YouTube"><i class="bi bi-youtube"></i></a>
            </div>
          </div>
          <div class="col-6 col-md-3 col-lg-2"><h6>Platform</h6><ul>
            <li><a href="${r}courses.html">Browse Courses</a></li><li><a href="${r}index.html#instructors">Instructors</a></li>
            <li><a href="${r}register.html">Become a Student</a></li><li><a href="${r}register.html?role=instructor">Teach on ${LMS.config.brand}</a></li></ul></div>
          <div class="col-6 col-md-3 col-lg-2"><h6>Categories</h6><ul>${cats}</ul></div>
          <div class="col-6 col-md-3 col-lg-2"><h6>Dashboards</h6><ul>
            <li><a href="${r}student/dashboard.html">Student</a></li><li><a href="${r}instructor/dashboard.html">Instructor</a></li>
            <li><a href="${r}admin/dashboard.html">Admin</a></li><li><a href="${r}404.html">Error page</a></li></ul></div>
          <div class="col-6 col-md-3 col-lg-2"><h6>Support</h6><ul>
            <li><a href="#">Help Center</a></li><li><a href="#">Contact Us</a></li><li><a href="#">Privacy Policy</a></li><li><a href="#">Terms of Use</a></li></ul></div>
        </div>
        <div class="footer-bottom d-flex flex-wrap justify-content-between gap-2">
          <span>&copy; ${new Date().getFullYear()} ${LMS.config.brand}. All rights reserved.</span>
          <span>Built with HTML, CSS, JavaScript &amp; Bootstrap 5</span>
        </div>
      </div>
    </footer>`;
  }
};

/* 6. Form validation ----------------------------------------------------- */
LMS.forms = {
  /** Validate a form; returns true when valid. Handles [data-match] and custom messages. */
  validate(form) {
    form.querySelectorAll('[data-match]').forEach(input => {
      const other = form.querySelector(input.dataset.match);
      input.setCustomValidity(other && input.value !== other.value ? 'Passwords do not match' : '');
    });
    const valid = form.checkValidity();
    form.classList.add('was-validated');
    if (!valid) form.querySelector(':invalid')?.focus();
    return valid;
  },

  /**
   * Show API field errors under the matching inputs, reusing each input's existing
   * .invalid-feedback element. fieldMap: { apiField: '#inputSelector' }. Returns true if any shown.
   */
  showErrors(form, err, fieldMap = {}) {
    let shown = false;
    Object.entries(err.errors || {}).forEach(([field, messages]) => {
      const input = fieldMap[field] && form.querySelector(fieldMap[field]);
      if (!input) return;
      const message = [].concat(messages)[0] || 'Invalid value.';
      const feedback = input.parentElement.querySelector('.invalid-feedback');
      if (feedback) {
        if (feedback.dataset.original === undefined) feedback.dataset.original = feedback.textContent;
        feedback.textContent = message;
      }
      input.setCustomValidity(message);
      input.addEventListener('input', () => {
        input.setCustomValidity('');
        if (feedback) feedback.textContent = feedback.dataset.original;
      }, { once: true });
      if (!shown) input.focus();
      shown = true;
    });
    if (shown) form.classList.add('was-validated');
    return shown;
  },

  strength(pw) {
    let s = 0;
    if (pw.length >= 8) s++;
    if (/[A-Z]/.test(pw) && /[a-z]/.test(pw)) s++;
    if (/\d/.test(pw)) s++;
    if (/[^A-Za-z0-9]/.test(pw)) s++;
    return s;
  },

  init() {
    // Generic forms: <form data-validate data-success="Saved!" data-redirect="page.html">
    document.querySelectorAll('form[data-validate]').forEach(form => {
      form.setAttribute('novalidate', '');
      form.addEventListener('submit', async (e) => {
        e.preventDefault();
        if (!LMS.forms.validate(form)) {
          LMS.ui.toast('Please fix the highlighted fields and try again.', 'error', 'Check your form');
          return;
        }
        if (typeof form.onValid === 'function') return form.onValid(form);
        const btn = form.querySelector('[type="submit"]');
        if (btn) LMS.ui.loading(btn, true);
        await delay(null, 700);
        if (btn) LMS.ui.loading(btn, false);
        LMS.ui.toast(form.dataset.success || 'Your changes have been saved.', 'success');
        if (form.dataset.redirect) setTimeout(() => { location.href = form.dataset.redirect; }, 900);
        else if (form.dataset.reset !== 'false') { /* keep values for prototype */ }
        const modal = form.closest('.modal');
        if (modal) bootstrap.Modal.getInstance(modal)?.hide();
      });
      form.addEventListener('input', (e) => {
        if (e.target.matches('[data-match]') || form.querySelector('[data-match]')) {
          form.querySelectorAll('[data-match]').forEach(input => {
            const other = form.querySelector(input.dataset.match);
            input.setCustomValidity(other && input.value !== other.value ? 'Passwords do not match' : '');
          });
        }
      });
    });

    // Show/hide password buttons
    document.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-toggle-password]');
      if (!btn) return;
      const input = document.querySelector(btn.dataset.togglePassword);
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      btn.querySelector('i').className = show ? 'bi bi-eye-slash' : 'bi bi-eye';
      btn.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });

    // Password strength meters
    document.querySelectorAll('[data-strength]').forEach(input => {
      const meter = document.querySelector(input.dataset.strength);
      const label = meter?.nextElementSibling;
      const colors = ['var(--el-danger)', 'var(--el-danger)', 'var(--el-warning)', 'var(--el-primary)', 'var(--el-success)'];
      const names = ['Too weak', 'Weak', 'Fair', 'Good', 'Strong'];
      input.addEventListener('input', () => {
        const s = input.value ? LMS.forms.strength(input.value) : 0;
        meter.querySelectorAll('span').forEach((bar, i) => { bar.style.background = i < s ? colors[s] : ''; });
        if (label) label.textContent = input.value ? `Password strength: ${names[s]}` : 'Use 8+ characters with letters, numbers & symbols';
      });
    });
  }
};

/* 7. Bookmarks (saved courses, stored on the server for students — Phase 7) ---- */
LMS.bookmarks = {
  ids: new Set(),
  enabled: false,
  async load() {
    this.enabled = LMS.session.user?.role === 'student';
    if (!this.enabled) return;
    try {
      const list = await LMS.http.get('/learn/bookmarks/courses/', { authRedirect: false });
      this.ids = new Set(list.map(c => c.id));
    } catch { /* keep empty: the icons simply show "not saved" */ }
    this.sync();
  },
  all() { return [...this.ids]; },
  has(id) { return this.ids.has(Number(id)); },
  async toggle(id) {
    id = Number(id);
    const on = !this.has(id);
    await LMS.http[on ? 'put' : 'del'](`/learn/bookmarks/courses/${id}/`);
    if (on) this.ids.add(id); else this.ids.delete(id);
    return on;
  },
  /** Refresh every bookmark icon on the page (cards may render before the list has loaded). */
  sync() {
    document.querySelectorAll('[data-bookmark] i').forEach(i => {
      const on = this.has(i.closest('[data-bookmark]').dataset.bookmark);
      const action = i.closest('.thumb-action');
      i.className = on ? (action ? 'bi bi-bookmark-fill' : 'bi bi-bookmark-fill text-primary') : 'bi bi-bookmark';
      action?.classList.toggle('active', on);
    });
  }
};

document.addEventListener('click', async (e) => {
  const btn = e.target.closest('[data-bookmark]');
  if (!btn) return;
  e.preventDefault();
  await LMS.ready;
  if (!LMS.bookmarks.enabled) {
    LMS.ui.toast(LMS.session.user ? 'Only student accounts can save courses.' : 'Log in with a student account to save courses.', 'info', 'Bookmarks');
    return;
  }
  try {
    const added = await LMS.bookmarks.toggle(btn.dataset.bookmark);
    LMS.bookmarks.sync();
    LMS.ui.toast(added ? 'Course saved to your bookmarks.' : 'Course removed from bookmarks.', added ? 'success' : 'info', added ? 'Bookmarked' : 'Removed');
    document.dispatchEvent(new CustomEvent('lms:bookmarks'));
  } catch (err) {
    LMS.ui.toast(err.message || 'Could not update your bookmarks.', 'danger', 'Bookmarks');
  }
});

/* 8. Init ---------------------------------------------------------------- */
LMS.initReveal = () => {
  const els = document.querySelectorAll('.reveal:not(.visible)');
  if (!('IntersectionObserver' in window)) { els.forEach(el => el.classList.add('visible')); return; }
  const io = new IntersectionObserver((entries) => {
    entries.forEach(en => { if (en.isIntersecting) { en.target.classList.add('visible'); io.unobserve(en.target); } });
  }, { threshold: 0.12 });
  els.forEach(el => io.observe(el));
};

document.addEventListener('DOMContentLoaded', () => {
  const header = document.getElementById('site-header');
  if (header) header.innerHTML = LMS.components.publicNav();
  const footer = document.getElementById('site-footer');
  if (footer) {
    footer.innerHTML = LMS.components.footer();
    LMS.ready.then(() => { footer.innerHTML = LMS.components.footer(); });  // real categories in the footer
  }

  LMS.theme.set(LMS.theme.get());
  document.addEventListener('click', (e) => { if (e.target.closest('[data-theme-toggle]')) LMS.theme.toggle(); });
  document.addEventListener('change', (e) => {
    if (e.target.matches('.lang-select')) { LMS.site.save({ language: e.target.value }); LMS.lang.set(e.target.value); }
    if (e.target.matches('[data-theme-switch]')) LMS.theme.set(e.target.checked ? 'dark' : 'light');
  });

  // Look the navbar up on every scroll: it is re-rendered once the session is known.
  const onScroll = () => document.querySelector('.site-nav')?.classList.toggle('scrolled', window.scrollY > 10);
  if (document.querySelector('.site-nav')) {
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
  }
  // Signed-in visitors get their own dashboard link + "Log out" in the public navbar.
  LMS.ready.then((s) => {
    if (header && s.authenticated) { header.innerHTML = LMS.components.publicNav(); onScroll(); LMS.lang.apply(header); LMS.theme.set(LMS.theme.get()); }
  });
  document.addEventListener('click', async (e) => {
    if (!e.target.closest('[data-logout-public]')) return;
    await LMS.api.logout().catch(() => {});
    location.href = `${LMS.root()}index.html`;
  });

  LMS.forms.init();
  document.querySelectorAll('[data-bs-toggle="tooltip"]').forEach(el => new bootstrap.Tooltip(el));
  LMS.lang.apply();
  LMS.initReveal();
});
