"""Fill the site with fictional students, faculty and job postings for a demo.

Every name is randomly generated from the lists below, and every account uses
an ``example.edu`` address (a domain reserved for examples), so no real person
is involved. The generated accounts have unusable passwords: they exist to be
browsed, not signed in to.

The data comes from a seeded random generator, so running the command again
with the same options finds the same accounts and postings instead of adding
duplicates. ``--remove`` deletes everything this command created.
"""

import random
from datetime import timedelta

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from accounts.models import Faculty, Student, User
from jobs.models import JobPosting

STUDENT_DOMAIN = "students.example.edu"
FACULTY_DOMAIN = "faculty.example.edu"

FIRST_NAMES = [
    "Avery", "Jordan", "Riley", "Morgan", "Casey", "Taylor", "Quinn", "Harper",
    "Rowan", "Elliot", "Skyler", "Reese", "Emerson", "Finley", "Hayden", "Kendall",
    "Logan", "Parker", "Sawyer", "Dakota", "Jamie", "Peyton", "Cameron", "Drew",
    "Micah", "Sasha", "Blake", "Kai", "Noel", "Remy", "Ari", "Lane",
]
LAST_NAMES = [
    "Whitfield", "Okafor", "Lindqvist", "Marchetti", "Delgado", "Nakamura",
    "Brennan", "Castillo", "Haddad", "Kowalski", "Ferreira", "Osei", "Thornton",
    "Vance", "Ashby", "Mbeki", "Sorensen", "Galloway", "Petrov", "Reyes",
    "Hargrove", "Iwasaki", "Duval", "Quintero", "Abernathy", "Lockwood",
    "Fairbanks", "Pemberton", "Calloway", "Rasmussen",
]
MAJORS = {
    "Computer Science": ["Python", "Java", "SQL", "Git", "Data Structures", "Linux"],
    "Information Technology": ["Networking", "Help Desk", "Windows", "SQL", "Customer Service"],
    "Nursing": ["Patient Care", "CPR Certified", "Medical Terminology", "Teamwork"],
    "Business Administration": ["Excel", "Accounting", "Customer Service", "Scheduling"],
    "Biology": ["Lab Safety", "Microscopy", "Data Entry", "Research"],
    "Psychology": ["Research", "SPSS", "Tutoring", "Communication"],
    "Digital Media": ["Photoshop", "Video Editing", "Social Media", "Graphic Design"],
    "Exercise Science": ["CPR Certified", "Coaching", "First Aid", "Customer Service"],
    "English": ["Writing", "Editing", "Tutoring", "Research"],
    "Mathematics": ["Tutoring", "Excel", "Statistics", "Python"],
    "History": ["Archival Research", "Writing", "Customer Service", "Data Entry"],
    "Mass Communication": ["Writing", "Social Media", "Photography", "Public Speaking"],
}
GENERAL_SKILLS = ["Communication", "Time Management", "Microsoft Office", "Teamwork",
                  "Problem Solving", "Bilingual (Spanish)", "Leadership"]
CLASSIFICATIONS = ["freshman", "sophomore", "junior", "senior", "graduate"]
PAST_JOBS = [
    ("Cashier", "Corner Market", "Handled register and opening and closing duties"),
    ("Camp Counselor", "Lakeside Summer Camp", "Supervised groups of 10 campers"),
    ("Tutor", "Peer Tutoring Program", "Tutored classmates in introductory courses"),
    ("Server", "Main Street Diner", "Served tables during busy weekend shifts"),
    ("Volunteer", "County Animal Shelter", "Cared for animals and greeted visitors"),
    ("Intern", "Regional Hospital", "Assisted staff with records and patient check-in"),
    ("Sales Associate", "Outdoor Gear Shop", "Helped customers and restocked inventory"),
    ("Lifeguard", "City Aquatic Center", "Kept swimmers safe and taught lessons"),
    ("Office Assistant", "Family Law Office", "Answered phones and organized files"),
    ("Web Assistant", "Community Nonprofit", "Updated the organization's website"),
]
FACULTY_TITLES = ["Coordinator", "Director", "Assistant Director", "Manager", "Professor"]
JOBS = [
    ("Sherrod Library", "Library Circulation Assistant",
     "Check books in and out, shelve materials and help patrons find resources."),
    ("Sherrod Library", "Digital Archives Assistant",
     "Scan and catalog historical documents for the library's online collection."),
    ("Campus Recreation", "Front Desk Attendant",
     "Greet members, check IDs and keep the recreation center running smoothly."),
    ("Campus Recreation", "Intramural Sports Official",
     "Referee intramural games and help schedule leagues. Training provided."),
    ("Athletics Department", "Athletics Event Staff",
     "Help set up and run home games, from ticketing to crowd management."),
    ("Athletics Department", "Sports Video Assistant",
     "Record and edit game footage for coaches and the athletics website."),
    ("Center for Academic Achievement", "Math Tutor",
     "Tutor students in algebra, precalculus and calculus in a drop-in center."),
    ("Center for Academic Achievement", "Writing Center Consultant",
     "Work one-on-one with students on essays, lab reports and research papers."),
    ("Office of Admissions", "Campus Tour Guide",
     "Lead prospective students and families on tours and share your campus experience."),
    ("Office of Admissions", "Admissions Office Assistant",
     "Answer phone calls and emails from applicants and help process documents."),
    ("Office of Financial Aid and Scholarships", "Financial Aid Peer Advisor",
     "Help students navigate aid forms and scholarship deadlines."),
    ("Housing and Residence Life", "Residence Hall Desk Assistant",
     "Staff the residence hall front desk, handle packages and support residents."),
    ("D.P. Culp Student Center", "Student Center Event Assistant",
     "Set up rooms, run audio and visual equipment and support campus events."),
    ("Martin Center for the Arts", "Box Office Associate",
     "Sell tickets, answer patron questions and help with performance nights."),
    ("Reece Museum", "Museum Gallery Attendant",
     "Welcome visitors, monitor galleries and help install new exhibits."),
    ("Sodexo Dining Services", "Dining Hall Team Member",
     "Prepare and serve food, keep stations stocked and keep the dining hall clean."),
    ("Office of International Enrollment and Services", "International Student Ambassador",
     "Welcome new international students and help plan orientation activities."),
    ("other", "Computer Lab Assistant",
     "Help students with printing, software and basic troubleshooting in campus labs."),
    ("other", "Undergraduate Research Assistant",
     "Collect and enter data for a faculty research project. Flexible hours."),
    ("other", "Social Media Assistant",
     "Create posts, photos and short videos for a campus department's accounts."),
]


def _pdf_escape(text):
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_resume_pdf(lines):
    """Return the bytes of a one-page PDF with the given (size, text) lines."""
    commands = ["BT", "/F1 11 Tf", "54 740 Td"]
    previous_size = 11
    for size, text in lines:
        if size != previous_size:
            commands.append(f"/F1 {size} Tf")
            previous_size = size
        commands.append(f"({_pdf_escape(text)}) Tj")
        commands.append(f"0 -{size + 6} Td")
    commands.append("ET")
    stream = "\n".join(commands).encode("latin-1", "replace")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(output))
        output += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref_start = len(output)
    output += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        output += b"%010d 00000 n \n" % offset
    output += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1, xref_start)
    return bytes(output)


class Command(BaseCommand):
    help = ("Create fictional students (with PDF resumes), faculty and job postings "
            "for demos. Safe to run more than once.")

    def add_arguments(self, parser):
        parser.add_argument("--students", type=int, default=30,
                            help="Number of example students (default 30).")
        parser.add_argument("--jobs", type=int, default=len(JOBS),
                            help=f"Number of example job postings (max and default {len(JOBS)}).")
        parser.add_argument("--seed", type=int, default=4250,
                            help="Random seed; the same seed gives the same people.")
        parser.add_argument("--remove", action="store_true",
                            help="Delete all example data this command created, then stop.")

    def handle(self, *args, **options):
        if options["remove"]:
            self.remove()
            return
        rng = random.Random(options["seed"])
        with transaction.atomic():
            faculty = self.create_faculty(rng)
            jobs = self.create_jobs(rng, faculty, min(max(options["jobs"], 0), len(JOBS)))
        students = resumes = 0
        for index in range(1, max(options["students"], 0) + 1):
            created, resume_added = self.create_student(rng, index)
            students += created
            resumes += resume_added
        self.stdout.write(self.style.SUCCESS(
            f"Example data ready: {students} new students ({resumes} new resumes), "
            f"{len(faculty)} faculty, {jobs} new job postings. "
            f"Remove it any time with --remove."
        ))

    def remove(self):
        users = User.objects.filter(email__iendswith="@" + STUDENT_DOMAIN) | \
            User.objects.filter(email__iendswith="@" + FACULTY_DOMAIN)
        for student in Student.objects.filter(user__in=users).exclude(resume=""):
            student.resume.delete(save=False)
        count = users.count()
        users.delete()  # Cascades to profiles and job postings.
        self.stdout.write(self.style.SUCCESS(f"Removed {count} example accounts and their data."))

    def pick_name(self, rng):
        return rng.choice(FIRST_NAMES), rng.choice(LAST_NAMES)

    def get_user(self, email, role, first, last):
        user, created = User.objects.get_or_create(
            username=email,
            defaults={"email": email, "role": role, "first_name": first, "last_name": last},
        )
        if created:
            user.set_unusable_password()
            user.save(update_fields=["password"])
        return user, created

    def create_faculty(self, rng):
        departments = sorted({dept for dept, _, _ in JOBS})
        faculty = {}
        for index, department in enumerate(departments, start=1):
            first, last = self.pick_name(rng)
            title = rng.choice(FACULTY_TITLES)
            email = f"{first}.{last}.{index}@{FACULTY_DOMAIN}".lower()
            user, _ = self.get_user(email, User.Role.FACULTY, first, last)
            Faculty.objects.get_or_create(user=user, defaults={
                "is_approved": True,
                "department": "" if department == "other" else department,
                "title": title,
            })
            faculty[department] = user
        return faculty

    def create_jobs(self, rng, faculty, count):
        today = timezone.localdate()
        created = 0
        for department, title, description in JOBS[:count]:
            start = today + timedelta(days=rng.randint(3, 45))
            end = start + timedelta(days=rng.choice([60, 90, 120]))
            hours = rng.choice([8, 10, 12, 15, 20])
            pay = rng.choice(["$9.00", "$10.00", "$11.00", "$12.50"])
            _, was_created = JobPosting.objects.get_or_create(
                faculty=faculty[department],
                title=title,
                defaults={
                    "department": department,
                    "description": f"{description}\n\nAbout {hours} hours a week at {pay} an hour. "
                                   "(Example posting for the demo.)",
                    "start_date": start,
                    "end_date": end,
                },
            )
            created += was_created
        return created

    def create_student(self, rng, index):
        first, last = self.pick_name(rng)
        major = rng.choice(list(MAJORS))
        skills = rng.sample(MAJORS[major], k=min(3, len(MAJORS[major])))
        skills += rng.sample(GENERAL_SKILLS, k=2)
        classification = rng.choice(CLASSIFICATIONS)
        jobs = rng.sample(PAST_JOBS, k=rng.randint(1, 2))
        gpa = f"{rng.uniform(2.8, 4.0):.2f}"
        seeking = rng.random() < 0.85
        with_resume = rng.random() < 0.8

        email = f"{first}.{last}.{index}@{STUDENT_DOMAIN}".lower()
        level = "grad" if classification == "graduate" else "undergrad"
        experience = "\n".join(f"{role}, {place}: {detail}." for role, place, detail in jobs)
        with transaction.atomic():
            user, created = self.get_user(email, User.Role.STUDENT, first, last)
            student, _ = Student.objects.get_or_create(user=user, defaults={
                "student_id": f"E{rng.randint(10000000, 99999999)}",
                "fields_of_study": major,
                "classification": classification,
                "level": level,
                "seeking_employment": seeking,
                "credentials": ", ".join(skills),
                "experience": experience,
                "advertisement": (f"{classification.title()} {major} student looking for "
                                  f"on-campus work. Strengths: {skills[0]} and {skills[-1]}."),
            })
            resume_added = False
            if with_resume and not student.resume:
                pdf = build_resume_pdf(self.resume_lines(
                    first, last, email, major, classification, gpa, skills, jobs))
                filename = f"{first}_{last}_Resume.pdf"
                student.resume.save(filename, ContentFile(pdf), save=True)
                # Show a friendly download name instead of the stored random one.
                student.resume_original_name = filename
                student.save(update_fields=["resume_original_name"])
                resume_added = True
        return created, resume_added

    def resume_lines(self, first, last, email, major, classification, gpa, skills, jobs):
        lines = [
            (20, f"{first} {last}"),
            (10, f"{email}  |  (555) 010-{rng_digits(first, last)}"),
            (10, ""),
            (13, "Education"),
            (11, f"B.S. track in {major} ({classification.title()}), GPA {gpa}"
                 if classification != "graduate" else f"Graduate student in {major}, GPA {gpa}"),
            (11, ""),
            (13, "Experience"),
        ]
        for role, place, detail in jobs:
            lines.append((11, f"{role}, {place}"))
            lines.append((10, f"    - {detail}."))
        lines += [
            (11, ""),
            (13, "Skills"),
            (11, ", ".join(skills)),
            (11, ""),
            (9, "Example resume generated for a class demo. This person is fictional."),
        ]
        return lines


def rng_digits(first, last):
    """Four stable digits for a fictional 555-010x phone number."""
    return f"{sum(map(ord, first + last)) % 10000:04d}"
