from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from home.models import Teacher, Class, Student, Profile


class Command(BaseCommand):
    help = 'Create sample users, teachers, classes and students for testing'

    def handle(self, *args, **options):
        created = {'users': [], 'teachers': [], 'classes': [], 'students': []}

        # Create a superuser for convenience if not exists
        admin_username = 'admin'
        admin_password = 'adminpass'
        if not User.objects.filter(username=admin_username).exists():
            admin = User.objects.create_superuser(admin_username, 'admin@example.com', admin_password)
            created['users'].append(admin.username)
            self.stdout.write(self.style.SUCCESS(f'Created superuser: {admin_username}/{admin_password}'))
        else:
            self.stdout.write('Superuser already exists')

        # Create two teacher users and Teacher records
        teachers_data = [
            {'username': 'sarah', 'email': 'sarah@example.com', 'name': 'Sarah Johnson'},
            {'username': 'michael', 'email': 'michael@example.com', 'name': 'Michael Brown'},
        ]

        for t in teachers_data:
            user, created_user = User.objects.get_or_create(username=t['username'], defaults={'email': t['email']})
            if created_user:
                user.set_password('password')
                user.save()
                created['users'].append(user.username)
            # ensure profile exists and mark as teacher
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = 'teacher'
            profile.save()

            teacher_obj, _ = Teacher.objects.get_or_create(email=t['email'], defaults={'name': t['name']})
            created['teachers'].append(teacher_obj.name)

        # Create two classes
        class_defs = [
            {'name': '10A', 'grade': 'Grade 10', 'room': 'Room 101', 'capacity': 30, 'academic_year': '2024-2025', 'teacher_email': 'sarah@example.com'},
            {'name': '9B', 'grade': 'Grade 9', 'room': 'Room 205', 'capacity': 30, 'academic_year': '2024-2025', 'teacher_email': 'michael@example.com'},
        ]

        for cd in class_defs:
            teacher = Teacher.objects.filter(email=cd['teacher_email']).first()
            cls_obj, created_cls = Class.objects.get_or_create(name=cd['name'], defaults={
                'grade': cd['grade'],
                'room': cd['room'],
                'capacity': cd['capacity'],
                'academic_year': cd['academic_year'],
                'class_teacher': teacher,
            })
            if created_cls:
                created['classes'].append(cls_obj.name)
            else:
                # ensure teacher set
                if teacher and cls_obj.class_teacher is None:
                    cls_obj.class_teacher = teacher
                    cls_obj.save()

        # Create students for each class
        sample_students = [
            {'name': 'Alice Moore', 'admission_number': 'A1001', 'roll_no': '1', 'class': '10A'},
            {'name': 'Bob Lee', 'admission_number': 'A1002', 'roll_no': '2', 'class': '10A'},
            {'name': 'Cathy Park', 'admission_number': 'A1003', 'roll_no': '3', 'class': '10A'},
            {'name': 'David King', 'admission_number': 'B2001', 'roll_no': '1', 'class': '9B'},
            {'name': 'Eva Long', 'admission_number': 'B2002', 'roll_no': '2', 'class': '9B'},
            {'name': 'Frank Cole', 'admission_number': 'B2003', 'roll_no': '3', 'class': '9B'},
        ]

        for s in sample_students:
            cls = Class.objects.filter(name=s['class']).first()
            if not cls:
                continue
            student_obj, created_st = Student.objects.get_or_create(admission_number=s['admission_number'], defaults={
                'name': s['name'],
                'roll_no': s['roll_no'],
                'student_class': cls,
                'status': 'active',
            })
            if created_st:
                created['students'].append(student_obj.name)

        # Summary
        self.stdout.write(self.style.SUCCESS('Sample data creation complete.'))
        self.stdout.write('Created:')
        self.stdout.write(f"  Users: {', '.join(created['users']) if created['users'] else 'none'}")
        self.stdout.write(f"  Teachers: {', '.join(created['teachers']) if created['teachers'] else 'none'}")
        self.stdout.write(f"  Classes: {', '.join(created['classes']) if created['classes'] else 'none'}")
        self.stdout.write(f"  Students: {', '.join(created['students']) if created['students'] else 'none'}")
