#!/bin/bash
# JobSite setup for a PythonAnywhere Bash console.
# Usage:  DEMO_PASSWORD='pick-a-password' bash setup_pythonanywhere.sh
set -euo pipefail

: "${DEMO_PASSWORD:?Set DEMO_PASSWORD first, e.g. DEMO_PASSWORD='Presentation2026!' bash setup_pythonanywhere.sh}"
HOST="$USER.pythonanywhere.com"
APP="$HOME/CSCI-4250_Project_JobSite"
VENV="$HOME/.virtualenvs/jobsite"

cd "$HOME"
if [ ! -d "$APP" ]; then
  git clone https://github.com/Blueboxdriver/CSCI-4250_Project_JobSite.git "$APP"
fi
cd "$APP"
git pull --ff-only
# Use the deployment-settings branch until that PR is merged into main.
grep -q STATIC_ROOT config/settings.py || { git fetch origin deploy-settings && git checkout deploy-settings; }

# Virtualenv (mysqlclient is skipped: the site uses SQLite).
[ -d "$VENV" ] || "$(command -v python3.11 || command -v python3)" -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
grep -v -i '^mysqlclient' requirements.txt > /tmp/jobsite-reqs.txt
"$VENV/bin/pip" install -q -r /tmp/jobsite-reqs.txt

# Production settings, read by config/settings.py from .env
if [ ! -f .env ]; then
  KEY=$("$VENV/bin/python" -c "from django.core.management.utils import get_random_secret_key as k; print(k())")
  cat > .env <<ENV
DJANGO_SECRET_KEY=$KEY
DJANGO_DEBUG=0
DJANGO_ALLOWED_HOSTS=$HOST
DJANGO_CSRF_TRUSTED_ORIGINS=https://$HOST
DJANGO_SECURE_SSL_REDIRECT=0
ENV
  chmod 600 .env
fi
mkdir -p media && chmod 750 media

"$VENV/bin/python" manage.py migrate --noinput
"$VENV/bin/python" manage.py collectstatic --noinput

# Demo accounts and a sample posting for the presentation.
"$VENV/bin/python" manage.py shell <<PY
from datetime import timedelta
from django.utils import timezone
from accounts.models import User, Student, Faculty
from jobs.models import JobPosting
pw = """$DEMO_PASSWORD"""

def user(email, role, first, last, **extra):
    # The site signs people in by email, and stores the email as the username.
    u, _ = User.objects.get_or_create(username=email, defaults=dict(role=role, first_name=first, last_name=last, email=email, **extra))
    u.set_password(pw); u.save()
    return u

admin = user("admin@demo-jobsite.com", User.Role.FACULTY, "Demo", "Admin", is_staff=True, is_superuser=True)
Faculty.objects.update_or_create(user=admin, defaults=dict(is_approved=True, department="Computing", title="Administrator"))
fac = user("faculty@demo-jobsite.com", User.Role.FACULTY, "Dana", "Faculty")
Faculty.objects.update_or_create(user=fac, defaults=dict(is_approved=True, department="Computing", title="Professor"))
stu = user("student@demo-jobsite.com", User.Role.STUDENT, "Sam", "Student")
Student.objects.get_or_create(user=stu, defaults=dict(seeking_employment=True, fields_of_study="Computer Science", classification="junior", level="undergrad"))
today = timezone.localdate()
JobPosting.objects.get_or_create(faculty=fac, title="Campus Research Assistant", defaults=dict(
    department="Sherrod Library", description="Help with a campus research project. Sample posting for the class demo.",
    start_date=today + timedelta(days=14), end_date=today + timedelta(days=74)))
print("Demo logins ready: admin@demo-jobsite.com, faculty@demo-jobsite.com, student@demo-jobsite.com")
PY

"$VENV/bin/python" manage.py check --deploy 2>&1 | tail -3 || true
echo
echo "Done. Now finish the Web tab steps in the guide. Site will be https://$HOST"
