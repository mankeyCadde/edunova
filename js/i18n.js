/* ==========================================================================
   EduNova LMS — Translations (English / Somali)
   --------------------------------------------------------------------------
   Usage in HTML:  <span data-i18n="nav.courses">Courses</span>
                   <input data-i18n-placeholder="common.search">
   The English text in the HTML is the fallback. Add new keys to BOTH
   dictionaries. Somali strings are a first draft — have a native speaker
   on the team review them before the final presentation.
   ========================================================================== */
window.LMS = window.LMS || {};

LMS.i18n = {
  en: {
    'nav.home': 'Home', 'nav.courses': 'Courses', 'nav.categories': 'Categories', 'nav.instructors': 'Instructors', 'nav.about': 'About',
    'auth.login': 'Log in', 'auth.register': 'Sign up', 'auth.logout': 'Log out', 'auth.getStarted': 'Get started',
    'common.search': 'Search courses, lessons...', 'common.viewAll': 'View all', 'common.notifications': 'Notifications', 'common.markAllRead': 'Mark all as read',
    'common.profile': 'My Profile', 'common.settings': 'Settings', 'common.help': 'Help Center', 'common.darkMode': 'Dark mode',
    'side.main': 'Main', 'side.learning': 'Learning', 'side.account': 'Account', 'side.teaching': 'Teaching', 'side.management': 'Management', 'side.platform': 'Platform',
    'side.dashboard': 'Dashboard', 'side.myCourses': 'My Courses', 'side.learn': 'Continue Learning', 'side.quizzes': 'Quizzes', 'side.assignments': 'Assignments',
    'side.progress': 'Progress & Certificates', 'side.bookmarks': 'Bookmarks', 'side.profile': 'Profile & Settings', 'side.browse': 'Browse Courses',
    'side.courses': 'Courses', 'side.createCourse': 'Create Course', 'side.students': 'Students', 'side.reviews': 'Assignments & Grades', 'side.announcements': 'Announcements', 'side.analytics': 'Analytics',
    'side.users': 'Users', 'side.courseMgmt': 'Courses & Categories', 'side.reports': 'Reports', 'side.platformSettings': 'Platform Settings', 'side.auditLog': 'Audit log',
    'home.heroTitle1': 'Learn new skills,', 'home.heroTitle2': 'anytime, anywhere.',
    'home.heroLead': 'Learn from expert instructors. Flexible courses, real projects, and certificates that move your career forward.',
    'home.explore': 'Explore Courses', 'home.featured': 'Featured Courses', 'home.categories': 'Popular Categories',
    'dash.welcome': 'Welcome back'
  },
  so: {
    'nav.home': 'Bogga Hore', 'nav.courses': 'Koorsooyinka', 'nav.categories': 'Qaybaha', 'nav.instructors': 'Macallimiinta', 'nav.about': 'Nagu Saabsan',
    'auth.login': 'Gal', 'auth.register': 'Is diiwaangeli', 'auth.logout': 'Ka bax', 'auth.getStarted': 'Bilow hadda',
    'common.search': 'Raadi koorsooyin, casharro...', 'common.viewAll': 'Dhammaan eeg', 'common.notifications': 'Ogeysiisyada', 'common.markAllRead': 'Dhammaan akhriyey',
    'common.profile': 'Xogtayda', 'common.settings': 'Dejinta', 'common.help': 'Xarunta Caawinta', 'common.darkMode': 'Habka mugdiga',
    'side.main': 'Guud', 'side.learning': 'Waxbarasho', 'side.account': 'Akoonka', 'side.teaching': 'Wax-barid', 'side.management': 'Maamul', 'side.platform': 'Madal',
    'side.dashboard': 'Guddiga', 'side.myCourses': 'Koorsooyinkayga', 'side.learn': 'Sii wad barashada', 'side.quizzes': 'Imtixaanno', 'side.assignments': 'Hawlo',
    'side.progress': 'Horumarka & Shahaadooyinka', 'side.bookmarks': 'Kaydsanaha', 'side.profile': 'Xogta & Dejinta', 'side.browse': 'Baadh koorsooyinka',
    'side.courses': 'Koorsooyinka', 'side.createCourse': 'Samee koorso', 'side.students': 'Ardayda', 'side.reviews': 'Hawlaha & Dhibcaha', 'side.announcements': 'Ogeysiisyo', 'side.analytics': 'Falanqayn',
    'side.users': 'Isticmaalayaasha', 'side.courseMgmt': 'Koorsooyinka & Qaybaha', 'side.reports': 'Warbixinno', 'side.platformSettings': 'Dejinta Madasha', 'side.auditLog': 'Diiwaanka hawlaha',
    'home.heroTitle1': 'Baro xirfado cusub,', 'home.heroTitle2': 'wakhti kasta, meel kasta.',
    'home.heroLead': 'Ka baro macallimiin khibrad leh. Koorsooyin dabacsan, mashruucyo dhab ah, iyo shahaadooyin horumarinaya mustaqbalkaaga.',
    'home.explore': 'Baadh Koorsooyinka', 'home.featured': 'Koorsooyinka La Doortay', 'home.categories': 'Qaybaha Caanka ah',
    'dash.welcome': 'Ku soo dhawoow'
  }
};

LMS.lang = {
  current() { return localStorage.getItem('el-lang') || 'en'; },
  t(key) {
    const lang = this.current();
    return (LMS.i18n[lang] && LMS.i18n[lang][key]) || (LMS.i18n.en[key]) || key;
  },
  apply(root = document) {
    const lang = this.current();
    document.documentElement.lang = lang;
    root.querySelectorAll('[data-i18n]').forEach(el => {
      const v = LMS.i18n[lang] && LMS.i18n[lang][el.dataset.i18n];
      if (!el.dataset.i18nDefault) el.dataset.i18nDefault = el.textContent;
      el.textContent = v || el.dataset.i18nDefault;
    });
    root.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
      const v = LMS.i18n[lang] && LMS.i18n[lang][el.dataset.i18nPlaceholder];
      if (!el.dataset.i18nDefaultPh) el.dataset.i18nDefaultPh = el.placeholder;
      el.placeholder = v || el.dataset.i18nDefaultPh;
    });
    document.querySelectorAll('.lang-select').forEach(s => { s.value = lang; });
  },
  set(lang) { localStorage.setItem('el-lang', lang); this.apply(); }
};
