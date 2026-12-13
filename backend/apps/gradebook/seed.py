"""Demo seeder for the gradebook (Phase 13) — DEMO DATABASE ONLY (seed_demo refuses the real database).

One instructor override so the gradebook shows an adjusted cell next to computed ones: Dr. Amina adjusts
Fartun's "CSS Grid Photo Gallery" score in the Web Development Bootcamp. Through the real service (audited).
Idempotent.
"""
from apps.assignments.models import Assignment
from apps.learning.models import Enrollment

from . import services
from .models import GradeOverride

COURSE_ID = 1
ASSIGNMENT = "CSS Grid Photo Gallery"
SCORE = 85
REASON = "Graded from the version sent by email (upload failed)"


def run(ctx):
    amina, fartun = ctx.users.get("i1"), ctx.users.get("fartun")
    assignment = Assignment.objects.filter(course_id=COURSE_ID, title=ASSIGNMENT).select_related("course").first()
    enrollment = Enrollment.objects.filter(student=fartun, course_id=COURSE_ID).first() if fartun else None
    if amina is None or assignment is None or enrollment is None:
        return
    exists = GradeOverride.objects.filter(enrollment=enrollment, assignment=assignment).exists()
    if not exists:
        services.save_overrides(assignment.course, [{"enrollment_id": enrollment.pk, "type": "assignment",
                                                     "id": assignment.pk, "score": SCORE}], amina, reason=REASON)
    ctx.count("grade overrides", not exists)
