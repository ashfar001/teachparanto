
from django.contrib import admin
from django.urls import path,include
from . import views
from . import lms_views
from . import comms_views
from . import transport_views
from . import doc_views
from . import superadmin_views
from . import fee_views
from . import growth_event_views

urlpatterns = [
    path('welcome/', views.welcome_view, name='welcome'),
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
    path('signup/<str:role>/', views.tenant_signup_view, name='tenant_signup'),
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

    # ── Multi-Tenant School Login Flow ──────────────────────────────
    path('login/',          views.school_login_view,   name='school_login'),
    path('login/role/',     views.role_select_view,    name='role_select'),
    path('login/student/',  views.student_login_view,  name='student_login'),
    path('login/teacher/',  views.teacher_login_view,  name='teacher_login'),
    path('login/admin/',    views.admin_login_view,    name='admin_login'),
    path('login/change-password/', views.tenant_change_password_view, name='tenant_change_password'),
    path('logout/',         views.tenant_logout_view,  name='tenant_logout'),

    # ── Excel Import ────────────────────────────────────────────────
    path('import/students/', views.import_students_excel, name='import_students_excel'),
    path('import/teachers/', views.import_teachers_excel, name='import_teachers_excel'),

    # ── Timetable ───────────────────────────────────────────────────
    path('timetable/',              views.timetable_view,     name='timetable'),
    path('timetable/edit/',         views.timetable_edit,     name='timetable_edit'),
    path('timetable/substitute/',   views.substitute_teacher, name='substitute_teacher'),
    path('api/timetable/live/',     views.live_period_api,    name='live_period_api'),

    # ── Teacher Dashboard ───────────────────────────────────────────
    path('teacher/dashboard/', views.teacher_dashboard, name='teacher_dashboard'),
    path('teacher/class-detail/', views.teacher_class_detail, name='teacher_class_detail'),

    path('notifications/',                            views.notifications_view,      name='notifications'),
    path('notifications/<int:notification_id>/read/', views.notification_mark_read,  name='notification_mark_read'),
    path('api/notifications/',                        views.notifications_api,       name='notifications_api'),

    # ── Period Management (Admin) ───────────────────────────────────
    path('periods/',                views.manage_periods,     name='manage_periods'),

    # ── LMS (Phase 1) ──────────────────────────────────────────────
    path('lms/assignments/',        lms_views.lms_assignments,   name='lms_assignments'),
    path('lms/submit/<int:assignment_id>/', lms_views.lms_submit, name='lms_submit'),
    path('lms/exams/',              lms_views.exams_list,        name='exams_list'),
    path('lms/online-exams/',       lms_views.online_exams,      name='online_exams'),
    path('lms/online-exams/<int:exam_id>/take/', lms_views.take_online_exam, name='take_online_exam'),
    path('lms/online-exams/<int:exam_id>/results/', lms_views.online_exam_results, name='online_exam_results'),
    path('lms/online-exams/attempts/<int:attempt_id>/proctor-event/', lms_views.log_exam_proctor_event, name='log_exam_proctor_event'),
    path('lms/results/',            lms_views.exam_results,      name='exam_results'),
    path('lms/report-card/<int:student_id>/', lms_views.report_card_view, name='report_card'),
    path('lms/my-homework/',        lms_views.my_homework,       name='my_homework'),

    # ── Communication (Phase 3) ─────────────────────────────────────
    path('comms/inbox/',             comms_views.messages_inbox,     name='messages_inbox'),
    path('comms/chat/<str:thread_id>/', comms_views.chat_view,       name='chat'),
    path('comms/api/chat/<str:thread_id>/', comms_views.chat_messages_api, name='chat_api'),
    path('comms/broadcast/',         comms_views.broadcast_view,     name='broadcast'),

    # ── Transport (Phase 5) ─────────────────────────────────────────────
    path('transport/',               transport_views.transport_overview,  name='transport'),
    path('transport/routes/',        transport_views.transport_routes,    name='transport_routes'),
    path('transport/allocate/',      transport_views.transport_allocate,  name='transport_allocate'),

    # ── Documents (Phase 6) ─────────────────────────────────────────────
    path('documents/',               doc_views.documents_view,            name='documents'),
    path('documents/<str:doc_id>/download/', doc_views.document_download, name='document_download'),

    # ── AI Insights (Phase 4) ───────────────────────────────────────────
    path('ai/insights/',             views.ai_insights_view,              name='ai_insights'),

    # ── PWA ─────────────────────────────────────────────────────────────
    path('sw.js',                    views.service_worker,                name='service_worker'),

    # ── Super Admin ──────────────────────────────────────────────────────
    path('superadmin/login/',        superadmin_views.superadmin_login,        name='superadmin_login'),
    path('superadmin/logout/',       superadmin_views.superadmin_logout,       name='superadmin_logout'),
    path('superadmin/',              superadmin_views.superadmin_dashboard,    name='superadmin_dashboard'),
    path('superadmin/schools/',      superadmin_views.superadmin_schools,      name='superadmin_schools'),
    path('superadmin/billing/',      superadmin_views.superadmin_billing,      name='superadmin_billing'),
    path('superadmin/compare/',      superadmin_views.superadmin_compare,      name='superadmin_compare'),
    path('superadmin/export/',       superadmin_views.superadmin_export,       name='superadmin_export'),
    path('superadmin/impersonate/<str:school_code>/', superadmin_views.superadmin_impersonate, name='superadmin_impersonate'),
    path('superadmin/end-impersonate/', superadmin_views.superadmin_end_impersonate, name='superadmin_end_impersonate'),
    path('superadmin/schools/<str:school_code>/', superadmin_views.superadmin_school_detail, name='superadmin_school_detail'),

    # ── Fee Management ───────────────────────────────────────────────────
    path('fees/',                    fee_views.fee_dashboard,      name='fee_dashboard'),
    path('fees/structures/',         fee_views.fee_structures,     name='fee_structures'),
    path('fees/collection/',         fee_views.fee_collection,     name='fee_collection'),
    path('fees/defaulters/',         fee_views.fee_defaulters,     name='fee_defaulters'),
    path('fees/receipt/<str:collection_id>/', fee_views.fee_receipt, name='fee_receipt'),

    # ── Growth Timeline ──────────────────────────────────────────────────
    path('student/<int:student_id>/timeline/', growth_event_views.growth_timeline, name='growth_timeline'),

    # ── Event Calendar ───────────────────────────────────────────────────
    path('events/',                  growth_event_views.event_calendar,   name='event_calendar'),
    path('events/<str:event_id>/',   growth_event_views.event_detail,     name='event_detail'),

    # ── Feature 1: PTMA Group Messages ──────────────────────────────────
    path('comms/group/<str:group_name>/', views.group_chat_view,      name='group_chat'),
    path('comms/ptma/schedule/',          views.schedule_ptma_meeting, name='schedule_ptma_meeting'),

    # ── Feature 2: Daily Log ─────────────────────────────────────────────
    path('daily-log/',                    views.daily_log_view,        name='daily_log'),

    # ── Feature 3: Materials ─────────────────────────────────────────────
    path('materials/',                    views.materials_view,        name='materials'),
    path('materials/<int:pk>/delete/',    views.material_delete,       name='material_delete'),

    # ── Feature 4: AI Chat ───────────────────────────────────────────────
    path('ai/chat/',                      views.ai_chat_view,          name='ai_chat'),
    path('performance-predictor/',        views.performance_predictor_view, name='performance_predictor'),
    path('callback-tickets/',             views.callback_tickets_view, name='callback_tickets'),
    path('exam-applications/',            views.exam_applications_view, name='exam_applications'),
    path('student-leaves/',               views.student_leave_view,    name='student_leave'),

    # ── Feature 5: Health Card ───────────────────────────────────────────
    path('students/<int:student_id>/health/', views.health_card_view,  name='health_card'),

    # ── Feature 6: Leave Requests ────────────────────────────────────────
    path('leaves/',                       views.leave_request_view,    name='leave_request'),
    path('leaves/<int:pk>/review/',       views.leave_approve_view,    name='leave_approve'),

    # ── Settings ──────────────────────────────────────────────────────────
    path('settings/',                     views.settings_view,         name='settings'),

]
