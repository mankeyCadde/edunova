"""Demo seeder for quizzes (Phase 8) — DEMO DATABASE ONLY (seed_demo refuses the real database).

Course 1 (the prototype's Web Development Bootcamp) gets its two quizzes: the CSS Layouts Quiz with
the prototype's 8 questions (js/quiz.js) and an HTML Fundamentals Quiz (10 questions, as its lesson
label "10 Qs" says). Each is linked to its quiz lesson. Sample attempts are produced through the
real attempt service (start, answer, submit), so scores are computed, not typed in:
student@edunova.so passed the HTML quiz with 9/10 (as on the prototype dashboard).
The other demo courses' generated "… Quiz" lessons get no invented questions.
Idempotent: quizzes are matched by (course, title); attempts are only added if none exist.
"""
from apps.courses.models import Course, Lesson

from . import services
from .models import Choice, Question, Quiz, QuizAttempt

# (text, choices, correct index, explanation). `code` renders as code on the quiz page.
HTML_QUESTIONS = [
    ("What does HTML stand for?", ["Hyperlinks and Text Markup Language", "HyperText Markup Language",
                                   "Home Tool Markup Language", "Hyper Transfer Markup Language"], 1,
     "HTML is the HyperText Markup Language: it describes the structure of web pages."),
    ("Which element holds the visible content of a page?", ["`<head>`", "`<meta>`", "`<body>`", "`<title>`"], 2,
     "Everything the visitor sees goes inside `<body>`; `<head>` holds metadata."),
    ("Which tag creates the most important heading?", ["`<h6>`", "`<heading>`", "`<h1>`", "`<header>`"], 2,
     "`<h1>` is the top-level heading. Use one per page for the main title."),
    ("Which attribute gives an image its text alternative?", ["`title`", "`alt`", "`src`", "`longdesc`"], 1,
     "Screen readers read the `alt` text, and it is shown when the image cannot load."),
    ("Which element is semantic?", ["`<div>`", "`<span>`", "`<article>`", "`<b>`"], 2,
     "`<article>` says what its content is; `<div>` and `<span>` are generic containers."),
    ("Which input type shows a date picker in modern browsers?", ["`type=\"calendar\"`", "`type=\"date\"`",
                                                                 "`type=\"datetime\"`", "`type=\"day\"`"], 1,
     "`<input type=\"date\">` gives a native date picker and validates the value."),
    ("How do you make a form field mandatory?", ["`required`", "`mandatory`", "`validate`", "`needed`"], 0,
     "The boolean `required` attribute stops the form from submitting while the field is empty."),
    ("Which element links a label to its input for accessibility?", ["`<legend>`", "`<label for=\"…\">`",
                                                                     "`<caption>`", "`<span id=\"…\">`"], 1,
     "A `<label>` whose `for` matches the input's `id` is read by screen readers and enlarges the click area."),
    ("Where should the `<meta charset=\"UTF-8\">` tag go?", ["At the end of `<body>`", "Inside `<head>`",
                                                             "Before `<!DOCTYPE html>`", "Inside `<footer>`"], 1,
     "Character encoding is declared early inside `<head>` so the browser reads the page correctly."),
    ("Which element creates a hyperlink?", ["`<link>`", "`<a>`", "`<href>`", "`<nav>`"], 1,
     "`<a href=\"…\">` creates a link; `<link>` connects resources such as stylesheets."),
]

CSS_QUESTIONS = [  # the prototype's quiz (js/quiz.js), with `code` instead of HTML tags
    ("Which CSS property turns an element into a flex container?",
     ["position: flex", "display: flex", "flex: container", "float: flex"], 1,
     "`display: flex` (or `inline-flex`) creates a flex container; its direct children become flex items."),
    ("In a row-direction flex container, which property aligns items along the main (horizontal) axis?",
     ["align-items", "align-content", "justify-content", "text-align"], 2,
     "`justify-content` distributes items along the main axis; `align-items` works on the cross axis."),
    ("What does `flex-wrap: wrap` do?",
     ["Prevents items from shrinking", "Allows items to move onto multiple lines", "Reverses the order of items",
      "Wraps text inside each item"], 1,
     "By default flex items stay on one line. `wrap` lets them flow onto new lines when there is not enough space."),
    ("Which CSS Grid declaration creates three equal-width columns?",
     ["grid-template-columns: 3fr", "grid-columns: 1 1 1", "grid-template-columns: repeat(3, 1fr)", "columns: 3"], 2,
     "`repeat(3, 1fr)` creates three tracks that each take one fraction of the available space."),
    ("What is the main difference between Flexbox and CSS Grid?",
     ["Flexbox is newer than Grid", "Flexbox is one-dimensional, Grid is two-dimensional", "Grid only works in Chrome",
      "Flexbox cannot be responsive"], 1,
     "Flexbox lays items out in one direction at a time; Grid controls rows and columns together."),
    ("Which media query targets screens 768px wide and smaller?",
     ["@media (min-width: 768px)", "@media (max-width: 768px)", "@media screen = 768px", "@media (width < 768)"], 1,
     "`max-width: 768px` applies when the viewport is at most 768px wide."),
    ("What does the shorthand `flex: 1` mean for a flex item?",
     ["The item is 1px wide", "The item can grow and share remaining space equally", "The item appears first",
      "The item cannot shrink"], 1,
     "`flex: 1` sets `flex-grow: 1`, `flex-shrink: 1` and `flex-basis: 0%`, so items share free space equally."),
    ("Which unit is relative to the viewport width?", ["em", "rem", "vw", "%"], 2,
     "`1vw` equals 1% of the viewport width."),
]

QUIZZES = [("HTML Fundamentals Quiz", HTML_QUESTIONS), ("CSS Layouts Quiz", CSS_QUESTIONS)]
# (user key, quiz title, answers given: question index -> choice index; missing = correct answer)
ATTEMPTS = [
    ("student", "HTML Fundamentals Quiz", {7: 0}),            # 9/10, passed
    ("fartun", "CSS Layouts Quiz", {1: 0, 3: 1, 5: 0}),       # 5/8 = 62.5 %, not passed
    ("fartun", "HTML Fundamentals Quiz", {}),                 # 10/10
]


def _quiz(ctx, course, title, questions):
    quiz = Quiz.objects.filter(course=course, title=title).first()
    if quiz is not None:
        ctx.count("quizzes", False)
        return quiz
    lesson = Lesson.objects.filter(module__course=course, title=title, type=Lesson.Type.QUIZ).select_related("module").first()
    quiz = Quiz.objects.create(course=course, title=title, lesson=lesson, module=lesson.module if lesson else None,
                               time_limit_minutes=10, pass_mark=70, max_attempts=3, show_answers=True,
                               description="Check your understanding of this module before moving on.")
    for order, (text, choices, correct, explanation) in enumerate(questions, 1):
        q = Question.objects.create(quiz=quiz, text=text, explanation=explanation, points=1, order=order)
        Choice.objects.bulk_create(Choice(question=q, text=c, is_correct=i == correct, order=i) for i, c in enumerate(choices))
    ctx.count("quizzes", True)
    return quiz


def _attempt(ctx, user, quiz, wrong):
    if user is None or QuizAttempt.objects.filter(quiz=quiz, student=user).exists():
        return
    attempt, _ = services.start_attempt(user, quiz.pk)
    answers = []
    for pos, q in enumerate(attempt.questions_snapshot):
        index = next(i for i, (text, *_rest) in enumerate(dict(QUIZZES)[quiz.title]) if text == q["text"])
        answers.append({"position": pos, "selected": wrong.get(index, q["correct"])})
    services.submit_attempt(user, attempt.pk, answers)
    ctx.count("quiz attempts", True)


def run(ctx):
    course = Course.objects.filter(pk=1).first()
    if course is None:
        return
    quizzes = {title: _quiz(ctx, course, title, questions) for title, questions in QUIZZES}
    for key, title, wrong in ATTEMPTS:
        user = ctx.users.get(key)
        if user is not None and services.learning.enrollment_for(user, course.pk) is not None:
            _attempt(ctx, user, quizzes[title], wrong)
