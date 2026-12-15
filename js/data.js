/* ==========================================================================
   EduNova LMS — Sample data
   --------------------------------------------------------------------------
   All prototype data lives here. When the backend is ready, replace these
   arrays with API calls (see LMS.api in main.js) — the UI only reads from
   the functions in LMS.api, so pages do not need to change.
   ========================================================================== */
window.LMS = window.LMS || {};

LMS.config = {
  brand: 'EduNova',
  tagline: 'Learn without limits',
  apiBase: '/api/v1'           // future backend base URL (every course is free, U137: no currency)
};

LMS.data = {
  categories: [
    { id: 'web',      name: 'Web Development',    icon: 'bi-code-slash',      color: 'c-blue',    courses: 48 },
    { id: 'data',     name: 'Data Science',       icon: 'bi-bar-chart-line',  color: 'c-indigo',  courses: 32 },
    { id: 'design',   name: 'UI/UX Design',       icon: 'bi-palette',         color: 'c-rose',    courses: 27 },
    { id: 'business', name: 'Business',           icon: 'bi-briefcase',       color: 'c-amber',   courses: 35 },
    { id: 'mobile',   name: 'Mobile Development', icon: 'bi-phone',           color: 'c-teal',    courses: 21 },
    { id: 'security', name: 'Cybersecurity',      icon: 'bi-shield-lock',     color: 'c-slate',   courses: 18 },
    { id: 'language', name: 'Languages',          icon: 'bi-translate',       color: 'c-emerald', courses: 24 },
    { id: 'math',     name: 'Mathematics',        icon: 'bi-calculator',      color: 'c-violet',  courses: 16 }
  ],

  instructors: [
    { id: 1, name: 'Dr. Amina Yusuf',   title: 'Senior Software Engineer',   courses: 8, students: 12480, rating: 4.9, color: '#2563EB' },
    { id: 2, name: 'Mohamed Farah',     title: 'Data Scientist',             courses: 6, students: 9310,  rating: 4.8, color: '#4F46E5' },
    { id: 3, name: 'Sarah Johnson',     title: 'Product Designer',           courses: 5, students: 7650,  rating: 4.9, color: '#E11D48' },
    { id: 4, name: 'Abdullahi Hassan',  title: 'Cybersecurity Analyst',      courses: 4, students: 5120,  rating: 4.7, color: '#334155' },
    { id: 5, name: 'Hodan Ali',         title: 'Business Strategist, MBA',   courses: 7, students: 8840,  rating: 4.8, color: '#D97706' },
    { id: 6, name: 'David Chen',        title: 'Mobile App Developer',       courses: 5, students: 6230,  rating: 4.7, color: '#0D9488' }
  ],

  courses: [
    { id: 1, title: 'Complete Web Development Bootcamp: HTML, CSS & JavaScript', category: 'web', level: 'Beginner', instructor: 1, hours: 42, lessons: 186, rating: 4.9, reviews: 3240, students: 15820, color: 'c-blue', icon: 'bi-code-slash', featured: true, updated: '2026-11-02',
      description: 'Go from zero to a confident front-end developer. Build 12 real projects using semantic HTML5, modern CSS (Flexbox, Grid), responsive design, and vanilla JavaScript.' },
    { id: 2, title: 'Python for Data Analysis with Pandas & NumPy', category: 'data', level: 'Intermediate', instructor: 2, hours: 28, lessons: 120, rating: 4.8, reviews: 1980, students: 9870, color: 'c-indigo', icon: 'bi-bar-chart-line', featured: true, updated: '2026-10-18',
      description: 'Clean, analyze and visualize real-world datasets. Learn Pandas, NumPy and Matplotlib through practical case studies from business and public health.' },
    { id: 3, title: 'UI/UX Design Fundamentals with Figma', category: 'design', level: 'Beginner', instructor: 3, hours: 18, lessons: 74, rating: 4.9, reviews: 1420, students: 7340, color: 'c-rose', icon: 'bi-palette', featured: true, updated: '2026-11-20',
      description: 'Learn user research, wireframing, prototyping and visual design. Design a complete mobile app in Figma and build a portfolio-ready case study.' },
    { id: 4, title: 'Ethical Hacking & Network Security Essentials', category: 'security', level: 'Advanced', instructor: 4, hours: 36, lessons: 142, rating: 4.7, reviews: 860, students: 4210, color: 'c-slate', icon: 'bi-shield-lock', featured: true, updated: '2026-09-27',
      description: 'Understand how attackers think. Practice reconnaissance, vulnerability scanning, and defense techniques in safe, legal lab environments.' },
    { id: 5, title: 'Digital Marketing & Entrepreneurship', category: 'business', level: 'Beginner', instructor: 5, hours: 14, lessons: 58, rating: 4.6, reviews: 940, students: 6120, color: 'c-amber', icon: 'bi-megaphone', featured: false, updated: '2026-08-11',
      description: 'Launch and grow a small business online. Covers branding, social media marketing, SEO basics and building a simple business plan.' },
    { id: 6, title: 'Flutter & Dart: Build iOS and Android Apps', category: 'mobile', level: 'Intermediate', instructor: 6, hours: 32, lessons: 134, rating: 4.8, reviews: 1150, students: 5480, color: 'c-teal', icon: 'bi-phone', featured: true, updated: '2026-11-14',
      description: 'Build beautiful cross-platform mobile apps with Flutter. Learn widgets, state management, REST APIs and publishing to the app stores.' },
    { id: 7, title: 'Machine Learning A–Z: Theory and Practice', category: 'data', level: 'Advanced', instructor: 2, hours: 46, lessons: 168, rating: 4.8, reviews: 2210, students: 8930, color: 'c-violet', icon: 'bi-cpu', featured: false, updated: '2026-10-30',
      description: 'Master regression, classification, clustering and neural networks with scikit-learn. Every algorithm is explained visually before you code it.' },
    { id: 8, title: 'Academic English: Writing & Presentation Skills', category: 'language', level: 'Beginner', instructor: 5, hours: 12, lessons: 46, rating: 4.7, reviews: 620, students: 4890, color: 'c-emerald', icon: 'bi-translate', featured: false, updated: '2026-07-21',
      description: 'Write clear research papers and deliver confident presentations. Ideal for university students preparing their graduation projects.' },
    { id: 9, title: 'JavaScript Advanced Concepts & Async Programming', category: 'web', level: 'Advanced', instructor: 1, hours: 22, lessons: 88, rating: 4.9, reviews: 1730, students: 7210, color: 'c-sky', icon: 'bi-braces', featured: false, updated: '2026-11-05',
      description: 'Closures, prototypes, the event loop, promises and async/await explained clearly with interactive exercises and interview questions.' },
    { id: 10, title: 'Statistics & Probability for Beginners', category: 'math', level: 'Beginner', instructor: 2, hours: 16, lessons: 64, rating: 4.6, reviews: 540, students: 3980, color: 'c-violet', icon: 'bi-calculator', featured: false, updated: '2026-06-15',
      description: 'Build intuition for probability, distributions, hypothesis testing and confidence intervals with simple real-life examples.' },
    { id: 11, title: 'Responsive Web Design with Bootstrap 5', category: 'web', level: 'Beginner', instructor: 6, hours: 10, lessons: 42, rating: 4.7, reviews: 810, students: 6540, color: 'c-indigo', icon: 'bi-bootstrap', featured: false, updated: '2026-10-02',
      description: 'Build professional responsive layouts fast with the Bootstrap 5 grid, components and utilities. Includes three complete landing pages.' },
    { id: 12, title: 'Project Management Professional Essentials', category: 'business', level: 'Intermediate', instructor: 5, hours: 20, lessons: 80, rating: 4.7, reviews: 690, students: 3760, color: 'c-orange', icon: 'bi-kanban', featured: false, updated: '2026-09-09',
      description: 'Plan, execute and close projects successfully. Learn Agile, Scrum, risk management and stakeholder communication.' },
    { id: 13, title: 'Advanced Figma: Design Systems & Prototyping', category: 'design', level: 'Advanced', instructor: 3, hours: 15, lessons: 56, rating: 4.8, reviews: 470, students: 2890, color: 'c-rose', icon: 'bi-grid-1x2', featured: false, updated: '2026-11-25',
      description: 'Create scalable design systems with variables, components and auto layout, then build advanced interactive prototypes.' },
    { id: 14, title: 'SQL & Database Design from Scratch', category: 'data', level: 'Beginner', instructor: 1, hours: 19, lessons: 77, rating: 4.8, reviews: 1320, students: 8120, color: 'c-blue', icon: 'bi-database', featured: false, updated: '2026-10-22',
      description: 'Design normalized databases and write powerful SQL queries. Practice with MySQL and PostgreSQL on realistic datasets.' }
  ],

  testimonials: [
    { name: 'Fartun Mohamud', role: 'Computer Science Student, SIMAD University', text: 'The web development bootcamp helped me finish my graduation project with confidence. The lessons are clear and the quizzes really check your understanding.', rating: 5 },
    { name: 'Ahmed Abdi', role: 'Junior Data Analyst', text: 'I moved from Excel to Python in three months. The data analysis course uses real datasets, which made my portfolio stand out in interviews.', rating: 5 },
    { name: 'Layla Ibrahim', role: 'Freelance Designer', text: 'Beautiful platform, easy to follow on my phone. I studied UI/UX design during my commute and landed my first freelance client.', rating: 5 }
  ],

  // ---- Student-specific data (logged-in user: student) -----------------
  currentUser: {
    student:    { name: 'Abdirahman Ali', email: 'student@edunova.so', role: 'Student', color: '#2563EB' },
    instructor: { name: 'Dr. Amina Yusuf', email: 'amina.yusuf@edunova.so', role: 'Instructor', color: '#0D9488' },
    admin:      { name: 'Khadar Osman', email: 'admin@edunova.so', role: 'Administrator', color: '#0F172A' }
  },

  enrollments: [
    { courseId: 1, progress: 68, lastLesson: 'Flexbox Layouts in Practice', lastAccessed: '2 hours ago', status: 'in-progress' },
    { courseId: 2, progress: 34, lastLesson: 'Grouping & Aggregation', lastAccessed: 'Yesterday', status: 'in-progress' },
    { courseId: 3, progress: 100, lastLesson: 'Final Case Study', lastAccessed: '3 weeks ago', status: 'completed' },
    { courseId: 9, progress: 12, lastLesson: 'Understanding Closures', lastAccessed: '4 days ago', status: 'in-progress' },
    { courseId: 8, progress: 100, lastLesson: 'Presenting with Confidence', lastAccessed: '1 month ago', status: 'completed' },
    { courseId: 14, progress: 0, lastLesson: 'Not started', lastAccessed: '—', status: 'not-started' }
  ],

  assignments: [
    { id: 1, title: 'Build a Responsive Portfolio Page', courseId: 1, due: '2026-12-10', status: 'pending', points: 100 },
    { id: 2, title: 'Sales Data Cleaning Report', courseId: 2, due: '2026-12-14', status: 'pending', points: 50 },
    { id: 3, title: 'Mobile App Wireframes', courseId: 3, due: '2026-11-20', status: 'graded', points: 100, grade: 92 },
    { id: 4, title: 'JavaScript Closures Exercise Set', courseId: 9, due: '2026-12-18', status: 'submitted', points: 40 },
    { id: 5, title: 'CSS Grid Photo Gallery', courseId: 1, due: '2026-11-28', status: 'late', points: 60 }
  ],

  notifications: [
    { icon: 'bi-megaphone', tone: 'primary', text: '<strong>Dr. Amina Yusuf</strong> posted a new announcement in Web Development Bootcamp', time: '10 min ago', unread: true },
    { icon: 'bi-check2-circle', tone: 'success', text: 'Your assignment <strong>Mobile App Wireframes</strong> was graded: 92/100', time: '2 hours ago', unread: true },
    { icon: 'bi-clock-history', tone: 'warning', text: '<strong>Responsive Portfolio Page</strong> is due in 3 days', time: 'Today', unread: true },
    { icon: 'bi-award', tone: 'primary', text: 'You earned a certificate for <strong>UI/UX Design Fundamentals</strong>', time: '3 weeks ago', unread: false }
  ],

  activity: {
    labels: ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'],
    hours: [1.5, 2.2, 0.8, 3.1, 2.4, 4.0, 1.2]
  },

  // ---- Platform users (admin) ------------------------------------------
  users: [
    { id: 1, name: 'Abdirahman Ali',   email: 'abdirahman.ali@mail.so', role: 'Student',    status: 'Active',    joined: '2026-12-05', courses: 6 },
    { id: 2, name: 'Dr. Amina Yusuf',  email: 'amina.yusuf@edunova.so', role: 'Instructor', status: 'Active',    joined: '2025-03-14', courses: 8 },
    { id: 3, name: 'Fartun Mohamud',   email: 'fartun.m@mail.so',       role: 'Student',    status: 'Active',    joined: '2026-12-04', courses: 3 },
    { id: 4, name: 'Mohamed Farah',    email: 'm.farah@edunova.so',     role: 'Instructor', status: 'Active',    joined: '2025-05-02', courses: 6 },
    { id: 5, name: 'Ahmed Abdi',       email: 'ahmed.abdi@mail.so',     role: 'Student',    status: 'Suspended', joined: '2026-09-18', courses: 2 },
    { id: 6, name: 'Layla Ibrahim',    email: 'layla.ib@mail.so',       role: 'Student',    status: 'Active',    joined: '2026-12-03', courses: 4 },
    { id: 7, name: 'Yusuf Warsame',    email: 'yusuf.w@mail.so',        role: 'Instructor', status: 'Pending',   joined: '2026-12-02', courses: 0 },
    { id: 8, name: 'Hodan Ali',        email: 'hodan.ali@edunova.so',   role: 'Instructor', status: 'Active',    joined: '2025-07-21', courses: 7 },
    { id: 9, name: 'Ifrah Jama',       email: 'ifrah.jama@mail.so',     role: 'Student',    status: 'Active',    joined: '2026-11-29', courses: 1 },
    { id: 10, name: 'Khadar Osman',    email: 'admin@edunova.so',       role: 'Admin',      status: 'Active',    joined: '2025-01-01', courses: 0 },
    { id: 11, name: 'Nimco Aden',      email: 'nimco.aden@mail.so',     role: 'Student',    status: 'Active',    joined: '2026-11-27', courses: 5 },
    { id: 12, name: 'Sarah Johnson',   email: 's.johnson@edunova.so',   role: 'Instructor', status: 'Active',    joined: '2025-06-10', courses: 5 }
  ],

  // ---- Instructor's students -------------------------------------------
  students: [
    { name: 'Abdirahman Ali',  email: 'abdirahman.ali@mail.so', course: 1, progress: 68, grade: 88, lastActive: '2 hours ago' },
    { name: 'Fartun Mohamud',  email: 'fartun.m@mail.so',       course: 1, progress: 92, grade: 95, lastActive: '30 min ago' },
    { name: 'Layla Ibrahim',   email: 'layla.ib@mail.so',       course: 9, progress: 45, grade: 79, lastActive: 'Yesterday' },
    { name: 'Nimco Aden',      email: 'nimco.aden@mail.so',     course: 14, progress: 23, grade: 71, lastActive: '3 days ago' },
    { name: 'Ifrah Jama',      email: 'ifrah.jama@mail.so',     course: 1, progress: 8,  grade: null, lastActive: '1 week ago' },
    { name: 'Bashir Nur',      email: 'bashir.nur@mail.so',     course: 9, progress: 77, grade: 84, lastActive: '5 hours ago' },
    { name: 'Sagal Hirsi',     email: 'sagal.h@mail.so',        course: 14, progress: 100, grade: 97, lastActive: 'Today' },
    { name: 'Omar Gedi',       email: 'omar.gedi@mail.so',      course: 1, progress: 54, grade: 66, lastActive: '2 days ago' }
  ],

  submissions: [
    { id: 1, student: 'Fartun Mohamud', assignment: 'Build a Responsive Portfolio Page', course: 1, submitted: '2026-12-06 14:20', file: 'portfolio-fartun.zip', status: 'Needs review', grade: null },
    { id: 2, student: 'Bashir Nur',     assignment: 'JavaScript Closures Exercise Set',   course: 9, submitted: '2026-12-06 09:05', file: 'closures-bashir.js',   status: 'Needs review', grade: null },
    { id: 3, student: 'Omar Gedi',      assignment: 'CSS Grid Photo Gallery',             course: 1, submitted: '2026-11-29 22:41', file: 'gallery-omar.zip',     status: 'Late',         grade: null },
    { id: 4, student: 'Sagal Hirsi',    assignment: 'Normalize a Library Database',       course: 14, submitted: '2026-12-02 11:10', file: 'library-erd.pdf',     status: 'Graded',       grade: 97 },
    { id: 5, student: 'Abdirahman Ali', assignment: 'CSS Grid Photo Gallery',             course: 1, submitted: '2026-11-27 18:30', file: 'gallery-abdirahman.zip', status: 'Graded',     grade: 88 }
  ],

  pendingCourses: [
    { id: 101, title: 'Introduction to Cloud Computing with AWS', instructor: 'Yusuf Warsame', category: 'web', submitted: '2026-12-06', lessons: 48 },
    { id: 102, title: 'Somali Language for Beginners', instructor: 'Hodan Ali', category: 'language', submitted: '2026-12-05', lessons: 30 },
    { id: 103, title: 'React Native Crash Course', instructor: 'David Chen', category: 'mobile', submitted: '2026-12-03', lessons: 36 }
  ]
};

/* Course curriculum used by course details & learning page */
LMS.data.curriculum = [
  { title: 'Getting Started', lessons: [
    { title: 'Welcome to the Course', type: 'video', dur: '4:12', done: true },
    { title: 'Setting Up Your Development Environment', type: 'video', dur: '11:05', done: true },
    { title: 'How the Web Works', type: 'reading', dur: '8 min', done: true } ] },
  { title: 'HTML5 Foundations', lessons: [
    { title: 'Document Structure & Semantic Elements', type: 'video', dur: '14:30', done: true },
    { title: 'Forms and Input Types', type: 'video', dur: '18:22', done: true },
    { title: 'Accessibility Basics', type: 'reading', dur: '10 min', done: true },
    { title: 'HTML Fundamentals Quiz', type: 'quiz', dur: '10 Qs', done: true } ] },
  { title: 'Modern CSS Layouts', lessons: [
    { title: 'The Box Model Explained', type: 'video', dur: '12:48', done: true },
    { title: 'Flexbox Layouts in Practice', type: 'video', dur: '21:15', done: false, current: true },
    { title: 'CSS Grid from Zero', type: 'video', dur: '24:02', done: false },
    { title: 'Responsive Design & Media Queries', type: 'video', dur: '17:40', done: false },
    { title: 'CSS Layouts Quiz', type: 'quiz', dur: '8 Qs', done: false } ] },
  { title: 'JavaScript Essentials', lessons: [
    { title: 'Variables, Types and Operators', type: 'video', dur: '16:20', done: false },
    { title: 'Functions and Scope', type: 'video', dur: '19:05', done: false },
    { title: 'DOM Manipulation', type: 'video', dur: '23:30', done: false },
    { title: 'Build a Portfolio Page', type: 'assignment', dur: 'Project', done: false } ] }
];
