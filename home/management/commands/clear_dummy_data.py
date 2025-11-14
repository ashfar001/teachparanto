from django.core.management.base import BaseCommand
from home.models import Student, Teacher, Class, Attendance, Assignment, Announcement, Mark, AttendanceNotification


class Command(BaseCommand):
    help = 'Clear dummy data from key models (Students, Teachers, Classes, Attendance, Marks, Assignments, Announcements)'

    def handle(self, *args, **options):
        models = [AttendanceNotification, Attendance, Mark, Assignment, Announcement, Student, Teacher, Class]
        for m in models:
            count = m.objects.count()
            m.objects.all().delete()
            self.stdout.write(self.style.SUCCESS(f'Deleted {count} objects from {m.__name__}'))

        self.stdout.write(self.style.SUCCESS('Dummy data cleared. Note: This does not delete users or admin accounts.'))
