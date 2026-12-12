from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from monitor.models import Classroom, StudentGroup


class Command(BaseCommand):
    help = "Boshlang'ich sinf xonasi, guruh va admin hisobini yaratadi."

    def handle(self, *args, **options):
        Classroom.objects.get_or_create(name="101-xona", defaults={"camera_name": "Asosiy sinf kamerasi"})
        StudentGroup.objects.get_or_create(name="AT-101", defaults={"description": "Namuna guruh"})

        User = get_user_model()
        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "admin@example.com", "Admin2026!")
            self.stdout.write(self.style.SUCCESS("Admin yaratildi: login=admin, parol=Admin2026!"))
        else:
            self.stdout.write("Admin hisobi allaqachon mavjud.")
