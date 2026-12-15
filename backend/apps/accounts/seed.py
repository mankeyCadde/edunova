"""Demo seeder for accounts (Phase 4): the prototype's users from js/data.js (demo DB only)."""
from datetime import datetime, time
from zoneinfo import ZoneInfo

from .models import InstructorProfile, User

TZ = ZoneInfo("Africa/Mogadishu")

# key, first, last, email, role, status, joined, colour, instructor headline
USERS = [
    ("admin", "Khadar", "Osman", "admin@edunova.so", "admin", "active", "2025-01-01", "#0F172A", ""),
    ("i1", "Dr. Amina", "Yusuf", "amina.yusuf@edunova.so", "instructor", "active", "2025-03-14", "#2563EB", "Senior Software Engineer"),
    ("i2", "Mohamed", "Farah", "m.farah@edunova.so", "instructor", "active", "2025-05-02", "#4F46E5", "Data Scientist"),
    ("i3", "Sarah", "Johnson", "s.johnson@edunova.so", "instructor", "active", "2025-06-10", "#E11D48", "Product Designer"),
    ("i4", "Abdullahi", "Hassan", "abdullahi.hassan@edunova.so", "instructor", "active", "2025-06-20", "#334155", "Cybersecurity Analyst"),
    ("i5", "Hodan", "Ali", "hodan.ali@edunova.so", "instructor", "active", "2025-07-21", "#D97706", "Business Strategist, MBA"),
    ("i6", "David", "Chen", "david.chen@edunova.so", "instructor", "active", "2025-08-05", "#0D9488", "Mobile App Developer"),
    ("pending_instructor", "Yusuf", "Warsame", "yusuf.w@mail.so", "instructor", "pending", "2026-12-02", "", "Cloud Engineer"),
    ("student", "Abdirahman", "Ali", "student@edunova.so", "student", "active", "2026-12-05", "#2563EB", ""),
    ("fartun", "Fartun", "Mohamud", "fartun.m@mail.so", "student", "active", "2026-12-04", "", ""),
    ("ahmed", "Ahmed", "Abdi", "ahmed.abdi@mail.so", "student", "suspended", "2026-09-18", "", ""),
    ("layla", "Layla", "Ibrahim", "layla.ib@mail.so", "student", "active", "2026-12-03", "", ""),
    ("ifrah", "Ifrah", "Jama", "ifrah.jama@mail.so", "student", "active", "2026-11-29", "", ""),
    ("nimco", "Nimco", "Aden", "nimco.aden@mail.so", "student", "active", "2026-11-27", "", ""),
    ("bashir", "Bashir", "Nur", "bashir.nur@mail.so", "student", "active", "2026-11-20", "", ""),
    ("sagal", "Sagal", "Hirsi", "sagal.h@mail.so", "student", "active", "2026-11-15", "", ""),
    ("omar", "Omar", "Gedi", "omar.gedi@mail.so", "student", "active", "2026-11-10", "", ""),
]
INSTRUCTOR_BIOS = {  # demo profiles (shown in the course page's "Your instructor" box)
    "i1": "Software engineer who has taught web development to university students for many years. Known for clear explanations and practical projects.",
    "i2": "Data scientist working with public-health and business datasets. Teaches analysis and machine learning through real case studies.",
    "i3": "Product designer focused on research-driven mobile apps and design systems.",
    "i4": "Security analyst who runs hands-on, legal lab exercises in network defence.",
    "i5": "Business strategist and MBA who helps students turn ideas into small businesses and well-run projects.",
    "i6": "Mobile developer building cross-platform apps with Flutter.",
}
INSTRUCTOR_EXPERTISE = {
    "i1": "Web development, JavaScript, databases", "i2": "Data analysis, machine learning, statistics",
    "i3": "UI/UX design, Figma, design systems", "i4": "Network security, ethical hacking",
    "i5": "Marketing, entrepreneurship, project management", "i6": "Flutter, mobile development",
    "pending_instructor": "Cloud computing, AWS",
}


def run(ctx):
    ctx.users = {}
    for key, first, last, email, role, status, joined, color, headline in USERS:
        user = User.objects.filter(email=email).first()
        created = user is None
        if created:
            if role == "admin":  # demo convenience: the demo admin may also open /django-admin/
                user = User.objects.create_superuser(email, ctx.password, first_name=first, last_name=last)
            else:
                user = User.objects.create_user(email, ctx.password, first_name=first, last_name=last,
                                                role=role, status=status)
        elif ctx.reset_passwords:
            user.set_password(ctx.password)
        user.first_name, user.last_name, user.status = first, last, status
        user.email_verified = True  # U127: demo addresses are fictitious and can't receive a confirmation link
        if key in INSTRUCTOR_BIOS:
            user.bio = INSTRUCTOR_BIOS[key]
        if color:
            user.avatar_color = color
        user.date_joined = datetime.combine(datetime.fromisoformat(joined).date(), time(9, 0), TZ)
        user.save()
        if role == "instructor":
            profile, _ = InstructorProfile.objects.get_or_create(user=user)
            profile.headline, profile.expertise = headline, INSTRUCTOR_EXPERTISE.get(key, "")
            profile.years_experience = profile.years_experience or 6
            if status == "pending":
                profile.application_note = "Six years of cloud engineering experience; would like to teach AWS fundamentals."
            profile.save()
        ctx.users[key] = user
        ctx.count("users", created)
