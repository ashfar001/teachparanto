
from django.contrib import admin
from django.urls import path,include
from . import views

urlpatterns = [
    path('',views.homefn,name='home'),
    path('class/',views.classfn,name='class'),
    path('students/',views.studentsfn,name='students'),
    path('teachers/',views.teachersfn,name='teachers'),
    path('classes/',views.classesfn,name='classes'),
    path('class/<int:class_id>/',views.class_view,name='class_view'),
    path('class/<int:class_id>/edit/',views.class_edit,name='class_edit'),
    path('search/',views.searchfn,name='search'),
    path('reports/',views.reportsfn,name='reports'),
    path('attendance/',views.attendance_dashboard,name='attendance'),
    path('student/<int:student_id>/', views.student_view, name='student_view'),
    path('student/<int:student_id>/edit/', views.student_edit, name='student_edit'),
    path('teacher/<int:teacher_id>/', views.teacher_view, name='teacher_view'),
    path('teacher/<int:teacher_id>/edit/', views.teacher_edit, name='teacher_edit'),
    path('accounts/register/', views.register_view, name='register'),
    path('accounts/register/student/', views.student_register, name='student_register'),
    path('accounts/register/teacher/', views.teacher_register, name='teacher_register'),
    path('accounts/profile/', views.my_profile, name='my_profile'),
    path('accounts/login/', views.login_view, name='login'),
    path('accounts/logout/', views.logout_view, name='logout'),
    path('assignments/', views.assignments_view, name='assignments'),
    path('announcements/', views.announcements_view, name='announcements'),
    path('announcements/<int:announcement_id>/delete/', views.announcement_delete, name='announcement_delete'),
    path('marks/', views.marks_view, name='marks'),
    path('marks/download/', views.download_marksheet, name='download_marksheet'),
    path('parent/dashboard/', views.parent_dashboard, name='parent_dashboard'),
    path('parent/marksheet/<int:student_id>/', views.parent_download_marksheet, name='parent_download_marksheet'),
    path('marks/export/', views.export_marks, name='export_marks'),
    path('marks/import/', views.import_marks, name='import_marks'),
    path('marks/template/', views.download_template, name='download_template'),
    path('api/rfid/', views.rfid_data, name='rfid_data'),

]
