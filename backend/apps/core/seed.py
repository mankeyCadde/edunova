"""Demo seeder for core (Phase 4): home-page testimonials from js/data.js."""
from .models import Testimonial

TESTIMONIALS = [
    ("Fartun Mohamud", "Computer Science Student, SIMAD University",
     "The web development bootcamp helped me finish my graduation project with confidence. The lessons are clear and the quizzes really check your understanding.", 5),
    ("Ahmed Abdi", "Junior Data Analyst",
     "I moved from Excel to Python in three months. The data analysis course uses real datasets, which made my portfolio stand out in interviews.", 5),
    ("Layla Ibrahim", "Freelance Designer",
     "Beautiful platform, easy to follow on my phone. I studied UI/UX design during my commute and landed my first freelance client.", 5),
]


def run(ctx):
    for order, (name, role, text, rating) in enumerate(TESTIMONIALS):
        _, created = Testimonial.objects.update_or_create(
            name=name, role_text=role, defaults={"text": text, "rating": rating, "is_published": True, "order": order}
        )
        ctx.count("testimonials", created)
