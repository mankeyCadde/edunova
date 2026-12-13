"""Demo seeder for assignments (Phase 9) — DEMO DATABASE ONLY (seed_demo refuses the real database).

The prototype's five assignments (js/data.js) on their courses, with due dates relative to the seeding
day so the demo keeps its shape (the prototype's "today" was Dec 8, 2026): two upcoming, one overdue,
one submitted, one graded. Submissions, files and grades go through the real services (draft -> file ->
submit -> grade), so lateness, penalties and percentages are computed, not typed in. The graded
wireframes attempt was made on time: its dates are moved back afterwards to the prototype's (submitted
before its Nov-20-style due date, graded later). Instructor review queue: Fartun (needs review),
Bashir (late), Layla (graded). Idempotent: assignments are matched by (course, title); a student's
work is only added when they have no submission for that assignment yet.
"""
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile

from apps.courses.models import Course, Lesson
from apps.learning import services as learning

from . import services
from .models import Assignment, RubricCriterion, Submission

DAY = timedelta(days=1)
INSTRUCTIONS = (
    "Apply what you learned in this module to build the deliverable described below. Your work should be original "
    "and follow the course coding/design guidelines.\n\n"
    "- Use semantic structure and meaningful names\n- Make it responsive for mobile, tablet and desktop\n"
    "- Include a short README explaining your decisions\n- Submit as a single ZIP file or PDF")

# course, title, due in days from today, points, file types, lesson title (or module order), rubric
ASSIGNMENTS = [
    (1, "Build a Responsive Portfolio Page", 2, 100, ["zip", "pdf", "code"], "Build a Portfolio Page",
     [("Functionality", 40), ("Code quality", 30), ("Design & responsiveness", 30)]),
    (2, "Sales Data Cleaning Report", 6, 50, ["pdf", "zip", "documents"], None, []),
    (3, "Mobile App Wireframes", -18, 100, ["pdf", "images"], None,
     [("User flow & structure", 30), ("Visual consistency", 25), ("Usability & accessibility", 25), ("Presentation", 20)]),
    (9, "JavaScript Closures Exercise Set", 10, 40, ["code", "zip"], None, []),
    (1, "CSS Grid Photo Gallery", -10, 60, ["zip", "pdf", "code", "images"], 3, []),  # module 3: Modern CSS Layouts
]

PDF = b"%PDF-1.4\n% EduNova demo file\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
JS = (b"// Closures exercises\nfunction counter() {\n  let n = 0;\n  return () => ++n;\n}\n"
      b"const next = counter();\nconsole.log(next(), next());\n")


def _assignment(ctx, course, title, due_days, points, types, lesson_title, rubric):
    a = Assignment.objects.filter(course=course, title=title).first()
    if a is not None:
        ctx.count("assignments", False)
        return a
    lesson = (Lesson.objects.filter(module__course=course, title=lesson_title, type=Lesson.Type.ASSIGNMENT)
              .select_related("module").first() if isinstance(lesson_title, str) else None)
    module = (lesson.module if lesson else course.modules.filter(order=lesson_title).first() if lesson_title
              else course.modules.order_by("-order").first())
    due = services.end_of_day(learning.platform_today() + DAY * due_days)
    # Created with a future due date when work must be "on time" (moved back after submitting, see run()).
    a = Assignment.objects.create(course=course, module=module, lesson=lesson, title=title, instructions=INSTRUCTIONS,
                                  allowed_file_types=types, points=points, due_at=due, late_penalty_percent=10)
    RubricCriterion.objects.bulk_create(RubricCriterion(assignment=a, name=n, max_points=p, order=i)
                                        for i, (n, p) in enumerate(rubric))
    ctx.count("assignments", True)
    return a


def _submit(ctx, user, a, name, data, text=""):
    if user is None or learning.enrollment_for(user, a.course_id) is None:
        return None
    if Submission.objects.filter(assignment=a, student=user).exists():
        return None
    draft = services.save_draft(user, a.pk, text)
    services.add_file(user, draft.pk, SimpleUploadedFile(name, data))
    sub, _ = services.submit(user, draft.pk)
    ctx.count("assignment submissions", True)
    return sub


def run(ctx):
    found = {}
    for course_id, title, due, points, types, lesson, rubric in ASSIGNMENTS:
        course = Course.objects.filter(pk=course_id).first()
        if course is not None:
            found[title] = _assignment(ctx, course, title, max(due, 1) if title == "Mobile App Wireframes" else due,
                                       points, types, lesson, rubric)
    student, sarah, amina = ctx.users.get("student"), ctx.users.get("i3"), ctx.users.get("i1")

    # Graded (prototype: 92/100, A-): submitted on time, graded with the rubric; then dated as in the prototype.
    wire = found.get("Mobile App Wireframes")
    sub = wire and _submit(ctx, student, wire, "wireframes-final.pdf", PDF, "Final wireframes attached.")
    if sub and sarah:
        ids = [c["id"] for c in sub.rubric_snapshot]
        services.grade(sarah, sub.pk, rubric_scores=[{"criterion": i, "points": p} for i, p in zip(ids, (28, 23, 21, 20))],
                       feedback="Excellent wireframes! Your user flow is clear and the navigation is consistent across "
                                "screens. To improve, add an empty state for the search results and increase the tap "
                                "target size on the filter chips.")
        due = services.end_of_day(learning.platform_today() - DAY * 18)
        Assignment.objects.filter(pk=wire.pk).update(due_at=due)
        Submission.objects.filter(pk=sub.pk).update(deadline_snapshot=due, submitted_at=due - 2 * DAY,
                                                    graded_at=due + 4 * DAY)
        sub.grade_history.update(created_at=due + 4 * DAY)

    # Submitted, waiting for grading (prototype: closures-exercises.js)
    closures = found.get("JavaScript Closures Exercise Set")
    if closures:
        _submit(ctx, student, closures, "closures-exercises.js", JS)

    # Instructor review queue on course 1
    portfolio, gallery = found.get("Build a Responsive Portfolio Page"), found.get("CSS Grid Photo Gallery")
    if portfolio:
        _submit(ctx, ctx.users.get("fartun"), portfolio, "portfolio.pdf", PDF,
                "I added a dark mode toggle as an extra feature. Let me know if the mobile menu works well!")
        layla = _submit(ctx, ctx.users.get("layla"), portfolio, "portfolio-layla.pdf", PDF)
        if layla and amina:
            ids = [c["id"] for c in layla.rubric_snapshot]
            services.grade(amina, layla.pk, rubric_scores=[{"criterion": i, "points": p} for i, p in zip(ids, (36, 26, 26))],
                           feedback="Great work — clean structure and a responsive layout.")
    if gallery:
        _submit(ctx, ctx.users.get("bashir"), gallery, "gallery.pdf", PDF)  # after the due date: late (−10 % once)
