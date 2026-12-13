"""Demo seeder for the catalog (Phase 4) — data from js/data.js, demo database only.

Counters are honest: lessons/hours are computed from the seeded lessons (so they are smaller than
the prototype's invented "186 lessons, 42 h"); ratings and student counts stay null/0 until reviews
(Phase 12) and enrollments (Phase 7) are seeded.
"""
import io
import zipfile
from datetime import datetime, time
from zoneinfo import ZoneInfo

from django.core.files.base import ContentFile
from django.utils.text import slugify

from .models import Category, Course, Lesson, LessonResource, Module
from .services import recompute_course_stats

TZ = ZoneInfo("Africa/Mogadishu")

CATEGORIES = [
    ("web", "Web Development", "bi-code-slash", "c-blue"),
    ("data", "Data Science", "bi-bar-chart-line", "c-indigo"),
    ("design", "UI/UX Design", "bi-palette", "c-rose"),
    ("business", "Business", "bi-briefcase", "c-amber"),
    ("mobile", "Mobile Development", "bi-phone", "c-teal"),
    ("security", "Cybersecurity", "bi-shield-lock", "c-slate"),
    ("language", "Languages", "bi-translate", "c-emerald"),
    ("math", "Mathematics", "bi-calculator", "c-violet"),
]

# (data.js id, title, category, level, instructor key, price, colour, icon, featured, updated, short description, modules)
COURSES = [
    (1, "Complete Web Development Bootcamp: HTML, CSS & JavaScript", "web", "Beginner", "i1", 49, "c-blue", "bi-code-slash", True, "2026-11-02",
     "Go from zero to a confident front-end developer. Build 12 real projects using semantic HTML5, modern CSS (Flexbox, Grid), responsive design, and vanilla JavaScript.", None),
    (2, "Python for Data Analysis with Pandas & NumPy", "data", "Intermediate", "i2", 59, "c-indigo", "bi-bar-chart-line", True, "2026-10-18",
     "Clean, analyze and visualize real-world datasets. Learn Pandas, NumPy and Matplotlib through practical case studies from business and public health.",
     ["Python Data Toolkit", "Cleaning Real Datasets", "Grouping & Aggregation", "Visualizing Results"]),
    (3, "UI/UX Design Fundamentals with Figma", "design", "Beginner", "i3", 0, "c-rose", "bi-palette", True, "2026-11-20",
     "Learn user research, wireframing, prototyping and visual design. Design a complete mobile app in Figma and build a portfolio-ready case study.",
     ["Design Thinking & Research", "Wireframing", "Visual Design in Figma", "Prototyping & Testing"]),
    (4, "Ethical Hacking & Network Security Essentials", "security", "Advanced", "i4", 79, "c-slate", "bi-shield-lock", True, "2026-09-27",
     "Understand how attackers think. Practice reconnaissance, vulnerability scanning, and defense techniques in safe, legal lab environments.",
     ["Lab Setup & Ethics", "Reconnaissance", "Vulnerability Scanning", "Defense & Hardening"]),
    (5, "Digital Marketing & Entrepreneurship", "business", "Beginner", "i5", 29, "c-amber", "bi-megaphone", False, "2026-08-11",
     "Launch and grow a small business online. Covers branding, social media marketing, SEO basics and building a simple business plan.",
     ["Branding Basics", "Social Media Marketing", "SEO Essentials", "Your Business Plan"]),
    (6, "Flutter & Dart: Build iOS and Android Apps", "mobile", "Intermediate", "i6", 69, "c-teal", "bi-phone", True, "2026-11-14",
     "Build beautiful cross-platform mobile apps with Flutter. Learn widgets, state management, REST APIs and publishing to the app stores.",
     ["Dart Foundations", "Widgets & Layouts", "State Management", "APIs & Publishing"]),
    (7, "Machine Learning A–Z: Theory and Practice", "data", "Advanced", "i2", 89, "c-violet", "bi-cpu", False, "2026-10-30",
     "Master regression, classification, clustering and neural networks with scikit-learn. Every algorithm is explained visually before you code it.",
     ["Regression", "Classification", "Clustering", "Neural Networks"]),
    (8, "Academic English: Writing & Presentation Skills", "language", "Beginner", "i5", 0, "c-emerald", "bi-translate", False, "2026-07-21",
     "Write clear research papers and deliver confident presentations. Ideal for university students preparing their graduation projects.",
     ["Academic Writing Style", "Structuring a Paper", "Citations & Sources", "Presenting with Confidence"]),
    (9, "JavaScript Advanced Concepts & Async Programming", "web", "Advanced", "i1", 59, "c-sky", "bi-braces", False, "2026-11-05",
     "Closures, prototypes, the event loop, promises and async/await explained clearly with interactive exercises and interview questions.",
     ["Scope & Closures", "Prototypes & Classes", "The Event Loop", "Promises & Async/Await"]),
    (10, "Statistics & Probability for Beginners", "math", "Beginner", "i2", 19, "c-violet", "bi-calculator", False, "2026-06-15",
     "Build intuition for probability, distributions, hypothesis testing and confidence intervals with simple real-life examples.",
     ["Describing Data", "Probability Basics", "Distributions", "Hypothesis Testing"]),
    (11, "Responsive Web Design with Bootstrap 5", "web", "Beginner", "i6", 0, "c-indigo", "bi-bootstrap", False, "2026-10-02",
     "Build professional responsive layouts fast with the Bootstrap 5 grid, components and utilities. Includes three complete landing pages.",
     ["The Bootstrap Grid", "Components", "Utilities & Customizing", "Landing Page Projects"]),
    (12, "Project Management Professional Essentials", "business", "Intermediate", "i5", 39, "c-orange", "bi-kanban", False, "2026-09-09",
     "Plan, execute and close projects successfully. Learn Agile, Scrum, risk management and stakeholder communication.",
     ["Project Lifecycle", "Agile & Scrum", "Risk Management", "Stakeholder Communication"]),
    (13, "Advanced Figma: Design Systems & Prototyping", "design", "Advanced", "i3", 49, "c-rose", "bi-grid-1x2", False, "2026-11-25",
     "Create scalable design systems with variables, components and auto layout, then build advanced interactive prototypes.",
     ["Variables & Tokens", "Components & Variants", "Auto Layout", "Advanced Prototyping"]),
    (14, "SQL & Database Design from Scratch", "data", "Beginner", "i1", 39, "c-blue", "bi-database", False, "2026-10-22",
     "Design normalized databases and write powerful SQL queries. Practice with MySQL and PostgreSQL on realistic datasets.",
     ["Relational Thinking", "Writing SQL Queries", "Normalization", "Joins & Reporting"]),
]

# Course 1 uses the prototype's exact curriculum (LMS.data.curriculum in js/data.js).
BOOTCAMP_CURRICULUM = [
    ("Getting Started", [("Welcome to the Course", "video", "4:12"), ("Setting Up Your Development Environment", "video", "11:05"),
                         ("How the Web Works", "reading", "8 min")]),
    ("HTML5 Foundations", [("Document Structure & Semantic Elements", "video", "14:30"), ("Forms and Input Types", "video", "18:22"),
                           ("Accessibility Basics", "reading", "10 min"), ("HTML Fundamentals Quiz", "quiz", "10 Qs")]),
    ("Modern CSS Layouts", [("The Box Model Explained", "video", "12:48"), ("Flexbox Layouts in Practice", "video", "21:15"),
                            ("CSS Grid from Zero", "video", "24:02"), ("Responsive Design & Media Queries", "video", "17:40"),
                            ("CSS Layouts Quiz", "quiz", "8 Qs")]),
    ("JavaScript Essentials", [("Variables, Types and Operators", "video", "16:20"), ("Functions and Scope", "video", "19:05"),
                               ("DOM Manipulation", "video", "23:30"), ("Build a Portfolio Page", "assignment", "Project")]),
]
BOOTCAMP_OBJECTIVES = ["Build responsive websites with HTML5 and CSS3", "Use Flexbox and Grid for modern layouts",
                       "Add interactivity with vanilla JavaScript", "Publish a personal portfolio online"]
BOOTCAMP_REQUIREMENTS = [  # from course-details.html
    "A computer (Windows, macOS or Linux) with an internet connection",
    "No prior programming experience is needed — we start from the basics",
    "A free code editor such as Visual Studio Code (installation is covered)",
    "Willingness to practise for 4–5 hours per week",
]
FLEXBOX_TAKEAWAYS = ["justify-content aligns items on the main axis", "align-items aligns items on the cross axis",
                     "flex: 1 lets items share the remaining space equally"]

VIDEO_LENGTHS = ["9:40", "12:15", "14:05", "16:30", "11:50", "13:25", "18:10", "10:35"]


def generated_curriculum(module_titles):
    curriculum = []
    for m, title in enumerate(module_titles):
        lessons = [
            (f"{title}: Introduction", "video", VIDEO_LENGTHS[(2 * m) % 8]),
            (f"{title} in Practice", "video", VIDEO_LENGTHS[(2 * m + 1) % 8]),
            (f"{title}: Reading Notes", "reading", f"{8 + m * 2} min"),
            (f"{title} Quiz", "quiz", f"{5 + m} Qs"),
        ]
        if m == len(module_titles) - 1:
            lessons.append(("Final Project", "assignment", "Project"))
        curriculum.append((title, lessons))
    return curriculum


def long_description(short, category_name):
    return (f"{short}\n\nThis course is designed for university students and self-learners who want practical, "
            f"job-ready skills in {category_name.lower()}. Each module combines short video lessons, reading material, "
            "hands-on exercises and a quiz so you can check your understanding before moving on.\n\n"
            "By the end of the course you will have completed several real projects and a final assessment reviewed "
            "by the instructor.")


def default_objectives(category_name):  # same wording the prototype's course page generated
    return [f"Understand the core concepts of {category_name.lower()} from first principles",
            "Build complete, portfolio-ready projects step by step",
            "Apply industry best practices and professional workflows",
            "Debug problems confidently and write clean, maintainable work",
            "Prepare for internships, freelance work and job interviews",
            "Earn a verified certificate of completion"]


def _minimal_pdf(text):
    stream = f"BT /F1 18 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
               b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
               b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, obj in enumerate(objects, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + obj + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref))
    return out.getvalue()


def _starter_zip():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("navbar-project/index.html", "<!DOCTYPE html>\n<title>Navbar project</title>\n<nav class=\"nav\"></nav>\n")
        zf.writestr("navbar-project/style.css", ".nav { display: flex; justify-content: space-between; }\n")
    return buf.getvalue()


FLEXBOX_RESOURCES = [  # downloadable materials shown on student/learning.html
    ("Flexbox Cheat Sheet.pdf", "pdf", "flexbox-cheat-sheet.pdf", lambda: _minimal_pdf("Flexbox cheat sheet")),
    ("Starter Files - Navbar Project.zip", "zip", "starter-files.zip", _starter_zip),
    ("Completed Solution.html", "html", "solution.html",
     lambda: b"<!DOCTYPE html>\n<title>Solution</title>\n<nav style=\"display:flex;justify-content:space-between\">EduNova</nav>\n"),
]


def _seed_curriculum(ctx, course, curriculum):
    for m_order, (module_title, lessons) in enumerate(curriculum, 1):
        module, created = Module.objects.update_or_create(course=course, order=m_order, defaults={"title": module_title})
        ctx.count("modules", created)
        for l_order, (title, kind, duration) in enumerate(lessons, 1):
            lesson, created = Lesson.objects.update_or_create(
                module=module, order=l_order,
                defaults={"title": title, "type": kind, "duration_label": duration, "duration_seconds": 0,
                          "is_preview": m_order == 1 and l_order <= 2},
            )
            ctx.count("lessons", created)
    recompute_course_stats(course)


def _seed_resources(ctx, course):
    lesson = Lesson.objects.get(module__course=course, title="Flexbox Layouts in Practice")
    lesson.key_takeaways = FLEXBOX_TAKEAWAYS
    lesson.body = ("Flexbox lays items out along one axis. In this lesson you build a responsive navigation bar "
                   "and learn how justify-content, align-items and flex work together.")
    lesson.video_url = ""  # U33: YouTube/Vimeo links only; the demo data invents no video links
    lesson.save()
    for order, (title, kind, filename, make) in enumerate(FLEXBOX_RESOURCES):
        if LessonResource.objects.filter(lesson=lesson, title=title).exists():
            ctx.count("resources", False)
            continue
        data = make()
        LessonResource.objects.create(lesson=lesson, title=title, kind=kind, order=order, size_bytes=len(data),
                                      file=ContentFile(data, name=filename))
        ctx.count("resources", True)
    _, created = LessonResource.objects.update_or_create(
        lesson=lesson, title="MDN: Basic concepts of flexbox",
        defaults={"kind": "link", "order": 9,
                  "url": "https://developer.mozilla.org/en-US/docs/Web/CSS/CSS_flexible_box_layout/Basic_concepts_of_flexbox"},
    )
    ctx.count("resources", created)


# Phase 6: courses in other workflow states (instructor.js "myCourses" and the admin approval queue).
# The prototype's queue also lists an AWS course by Yusuf Warsame, but he is a *pending* instructor who
# cannot submit courses, so it is not seeded.
# (id, title, category, level, instructor, price, colour, icon, status, short description, modules)
WORKFLOW_COURSES = [
    (201, "Node.js & Express: Build REST APIs", "web", "Intermediate", "i1", 49, "c-emerald", "bi-hdd-network", "draft",
     "Build secure REST APIs with Node.js, Express and a database, from routing to authentication.",
     ["Node.js Basics", "Express Routing"]),
    (202, "TypeScript Fundamentals", "web", "Beginner", "i1", 29, "c-sky", "bi-filetype-tsx", "pending",
     "Add type safety to your JavaScript projects with TypeScript, from basic types to generics.",
     ["Types and Interfaces", "Generics in Practice"]),
    (102, "Somali Language for Beginners", "language", "Beginner", "i5", 0, "c-emerald", "bi-translate", "pending",
     "Learn everyday Somali: greetings, numbers, family words and simple conversations.",
     ["Greetings and Introductions", "Everyday Conversations"]),
    (103, "React Native Crash Course", "mobile", "Intermediate", "i6", 59, "c-teal", "bi-phone", "pending",
     "Build a cross-platform mobile app with React Native, navigation and a REST API backend.",
     ["React Native Setup", "Navigation and Data"]),
]


def _seed_workflow_courses(ctx, categories):
    from django.utils import timezone

    for data_id, title, cat, level, inst, price, color, icon, status, short, modules in WORKFLOW_COURSES:
        category = categories[cat]
        course, created = Course.objects.update_or_create(
            id=data_id,
            defaults={
                "slug": slugify(title)[:140], "title": title, "subtitle": short,
                "description": long_description(short, category.name), "category": category, "level": level,
                "instructor": ctx.users[inst], "price": price, "color": color, "icon": icon, "language": "English",
                "objectives": default_objectives(category.name)[:4], "requirements": ["A computer with an internet connection"],
                "status": status, "is_featured": False, "published_at": None,
                "submitted_at": timezone.now() if status == "pending" else None,
                "content_updated_on": timezone.localdate(),
            },
        )
        ctx.count("workflow courses", created)
        _seed_curriculum(ctx, course, generated_curriculum(modules))


def run(ctx):
    categories = {}
    for order, (slug, name, icon, color) in enumerate(CATEGORIES):
        categories[slug], created = Category.objects.update_or_create(
            slug=slug, defaults={"name": name, "icon": icon, "color": color, "order": order})
        ctx.count("categories", created)

    for data_id, title, cat, level, inst, price, color, icon, featured, updated, short, modules in COURSES:
        category = categories[cat]
        updated_on = datetime.fromisoformat(updated).date()
        # The prototype's ids are kept as primary keys, so links like course-details.html?id=3 match.
        course, created = Course.objects.update_or_create(
            id=data_id,
            defaults={
                "slug": slugify(title)[:140], "title": title, "subtitle": short, "description": long_description(short, category.name),
                "category": category, "level": level, "instructor": ctx.users[inst], "price": price,
                "color": color, "icon": icon, "language": "English",
                "objectives": BOOTCAMP_OBJECTIVES if data_id == 1 else default_objectives(category.name),
                "requirements": BOOTCAMP_REQUIREMENTS if data_id == 1 else [
                    "A computer with an internet connection", "No prior experience needed unless stated in the level"],
                "status": Course.Status.PUBLISHED, "is_featured": featured,
                "published_at": datetime.combine(updated_on, time(9, 0), TZ), "content_updated_on": updated_on,
            },
        )
        ctx.count("courses", created)
        _seed_curriculum(ctx, course, BOOTCAMP_CURRICULUM if data_id == 1 else generated_curriculum(modules))
        if data_id == 1:
            _seed_resources(ctx, course)

    _seed_workflow_courses(ctx, categories)
    _seed_pending_changes(ctx)


def _seed_pending_changes(ctx):
    """Phase 11 (U43): Amina proposed changes to a published course; they wait in the admin approval queue
    while students keep the live version. Made through the real service; skipped once any proposal exists."""
    from . import revisions
    from .models import CourseRevision

    course = Course.objects.get(pk=9)
    if CourseRevision.objects.filter(course=course).exists():
        ctx.count("course changes", False)
        return
    amina = ctx.users["i1"]
    revisions.propose_basics(course, {
        "title": "JavaScript Advanced Concepts: Async, Closures & Modules",
        "subtitle": "Master closures, the event loop, promises, async/await and ES modules with real projects.",
        "price": 49,
    }, amina)
    revisions.submit(course, amina)
    ctx.count("course changes", True)
