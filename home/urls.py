
from django.contrib import admin
from django.urls import path,include
from . import views

urlpatterns = [
    path('',views.homefn,name='home'),
    path('class/',views.classfn,name='class'),
    path('students/',views.studentsfn,name='students'),
    path('teachers/',views.teachersfn,name='teachers'),
    path('classes/',views.classesfn,name='classes'),
    path('search/',views.searchfn,name='search'),
    path('reports/',views.reportsfn,name='reports'),
    path('attendance/',views.attendance_dashboard,name='attendance'),

]
