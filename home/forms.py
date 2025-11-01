from django import forms
from .models import Student, Teacher, Class, Assignment, Announcement, Mark
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import Profile
from django import forms


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=Profile.ROLE_CHOICES, initial='student')

    class Meta:
        model = User
        fields = ("username", "email", "password1", "password2", "role")

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        if commit:
            user.save()
            # create or update profile
            profile, _ = Profile.objects.get_or_create(user=user)
            profile.role = self.cleaned_data.get('role', 'student')
            profile.save()
        return user

class StudentForm(forms.ModelForm):
    class Meta:
        model = Student
        fields = ['name', 'admission_number', 'student_email', 'roll_no', 'student_class',
                 'date_of_birth', 'parent_contact', 'student_address', 'student_photo',
                 'gender', 'blood_group', 'guardian_name', 'guardian_email',
                 'emergency_contact', 'status', 'previous_school', 'notes']
        widgets = {
            'date_of_birth': forms.DateInput(attrs={'type': 'date'}),
            'status': forms.Select(choices=[('active', 'Active'), ('inactive', 'Inactive')]),
            'gender': forms.Select(choices=[('M', 'Male'), ('F', 'Female'), ('O', 'Other')]),
            'blood_group': forms.Select(choices=[
                ('', 'Select blood group'),
                ('A+', 'A+'), ('A-', 'A-'),
                ('B+', 'B+'), ('B-', 'B-'),
                ('O+', 'O+'), ('O-', 'O-'),
                ('AB+', 'AB+'), ('AB-', 'AB-'),
            ]),
            'student_address': forms.Textarea(attrs={'rows': 3}),
            'notes': forms.Textarea(attrs={'rows': 3}),
        }

class TeacherForm(forms.ModelForm):
    class Meta:
        model = Teacher
        fields = ['name', 'email', 'phone', 'subject_specialization', 'department', 'subjects']
        widgets = {
            'department': forms.Select(choices=Teacher.DEPARTMENT_CHOICES),
            'subjects': forms.SelectMultiple(attrs={'class': 'select2'}),
        }

class ClassForm(forms.ModelForm):
    class Meta:
        model = Class
        fields = ['name', 'grade', 'room', 'capacity', 'academic_year', 'class_teacher']
        widgets = {
            'capacity': forms.NumberInput(attrs={'min': '1', 'max': '100'}),
            'academic_year': forms.TextInput(attrs={'placeholder': 'e.g., 2025-2026'}),
        }

class AssignmentForm(forms.ModelForm):
    class Meta:
        model = Assignment
        fields = ['title', 'description', 'subject', 'due_date', 'file']
        widgets = {
            'due_date': forms.DateInput(attrs={'type': 'date'}),
            'description': forms.Textarea(attrs={'rows': 4}),
        }

class AnnouncementForm(forms.ModelForm):
    class Meta:
        model = Announcement
        fields = ['title', 'message', 'image', 'image1', 'image2']
        widgets = {
            'message': forms.Textarea(attrs={'rows': 4}),
        }

class MarkForm(forms.ModelForm):
    class Meta:
        model = Mark
        fields = ['marks_obtained', 'total_marks', 'exam_type', 'remarks']
        widgets = {
            'marks_obtained': forms.NumberInput(attrs={'step': '0.5', 'min': '0'}),
            'total_marks': forms.NumberInput(attrs={'step': '0.5', 'min': '0'}),
            'exam_type': forms.Select(),
            'remarks': forms.Textarea(attrs={'rows': 2}),
        }

class BulkMarkForm(forms.Form):
    exam_type = forms.ChoiceField(choices=Mark._meta.get_field('exam_type').choices)
    total_marks = forms.DecimalField(max_digits=5, decimal_places=2, min_value=0,
                                   widget=forms.NumberInput(attrs={'step': '0.5'}))