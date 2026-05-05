"""
transport_views.py — Transport Management for Aldra
=====================================================
Handles bus, route, and student transport allocation.
Uses MongoDB models (MongoBus, MongoRoute, MongoStudentTransport).
"""

from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.contrib import messages

from .models import Student
from .security import sanitize_input
from .audit import log_action

try:
    from .mongo_models import MongoBus, MongoRoute, MongoStudentTransport, RouteStop
    MONGO_OK = True
except Exception:
    MONGO_OK = False


def _school_id(request):
    return request.session.get('school_id', '')


# ── Transport Overview ─────────────────────────────────────────────────

def transport_overview(request):
    school_id = _school_id(request)
    buses = []
    routes = []
    allocations = []

    if MONGO_OK and school_id:
        buses = list(MongoBus.objects.filter(school_id=school_id, is_active=True))
        routes = list(MongoRoute.objects.filter(school_id=school_id, is_active=True))
        allocations = list(MongoStudentTransport.objects.filter(school_id=school_id))

    # Build route→students map for stats
    route_student_count = {}
    for a in allocations:
        route_student_count[str(a.route_id)] = route_student_count.get(str(a.route_id), 0) + 1

    routes_info = []
    for r in routes:
        bus = None
        if MONGO_OK and r.bus_id:
            try:
                bus = MongoBus.objects.get(id=r.bus_id)
            except Exception:
                pass
        routes_info.append({
            'route': r,
            'bus': bus,
            'student_count': route_student_count.get(str(r.id), 0),
            'stops': r.stops,
        })

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'add_bus':
            if not MONGO_OK:
                messages.error(request, 'Database unavailable.')
                return redirect('transport')
            bus = MongoBus(
                school_id=school_id,
                number=sanitize_input(request.POST.get('number', '')),
                registration_no=sanitize_input(request.POST.get('registration_no', '')),
                capacity=int(request.POST.get('capacity', 40) or 40),
                driver_name=sanitize_input(request.POST.get('driver_name', '')),
                driver_phone=sanitize_input(request.POST.get('driver_phone', '')),
                driver_license=sanitize_input(request.POST.get('driver_license', '')),
            )
            bus.save()
            log_action(request, 'create', 'bus', str(bus.id), {})
            messages.success(request, f'Bus {bus.number} added.')
            return redirect('transport')

        if action == 'delete_bus':
            bus_id = request.POST.get('bus_id')
            if MONGO_OK and bus_id:
                try:
                    MongoBus.objects.get(id=bus_id, school_id=school_id).delete()
                    messages.success(request, 'Bus removed.')
                except Exception:
                    messages.error(request, 'Bus not found.')
            return redirect('transport')

    return render(request, 'transport.html', {
        'buses': buses,
        'routes_info': routes_info,
        'total_students': len(allocations),
    })


# ── Route Management ───────────────────────────────────────────────────

def transport_routes(request):
    school_id = _school_id(request)
    buses = []
    routes = []

    if MONGO_OK and school_id:
        buses = list(MongoBus.objects.filter(school_id=school_id, is_active=True))
        routes = list(MongoRoute.objects.filter(school_id=school_id, is_active=True))

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'add_route':
            if not MONGO_OK:
                messages.error(request, 'Database unavailable.')
                return redirect('transport_routes')
            route = MongoRoute(
                school_id=school_id,
                name=sanitize_input(request.POST.get('name', '')),
                bus_id=request.POST.get('bus_id', ''),
                estimated_min=int(request.POST.get('estimated_min', 0) or 0),
            )
            # Parse stops (name|pickup|drop pairs)
            stop_names = request.POST.getlist('stop_name')
            stop_pickups = request.POST.getlist('stop_pickup')
            stop_drops = request.POST.getlist('stop_drop')
            for i, sname in enumerate(stop_names):
                if sname.strip():
                    route.stops.append(RouteStop(
                        name=sanitize_input(sname),
                        order=i + 1,
                        pickup_time=stop_pickups[i] if i < len(stop_pickups) else '',
                        drop_time=stop_drops[i] if i < len(stop_drops) else '',
                    ))
            route.save()
            log_action(request, 'create', 'route', str(route.id), {})
            messages.success(request, f'Route "{route.name}" created.')
            return redirect('transport_routes')

        if action == 'delete_route':
            route_id = request.POST.get('route_id')
            if MONGO_OK and route_id:
                try:
                    MongoRoute.objects.get(id=route_id, school_id=school_id).delete()
                    messages.success(request, 'Route removed.')
                except Exception:
                    messages.error(request, 'Route not found.')
            return redirect('transport_routes')

    routes_detail = []
    for r in routes:
        bus = None
        if MONGO_OK and r.bus_id:
            try:
                bus = MongoBus.objects.get(id=r.bus_id)
            except Exception:
                pass
        routes_detail.append({'route': r, 'bus': bus})

    return render(request, 'transport_routes.html', {
        'buses': buses,
        'routes_detail': routes_detail,
    })


# ── Student Allocation ─────────────────────────────────────────────────

def transport_allocate(request):
    school_id = _school_id(request)
    routes = []
    students = Student.objects.filter(status='active').select_related('student_class')
    allocations = []
    allocated_ids = set()

    if MONGO_OK and school_id:
        routes = list(MongoRoute.objects.filter(school_id=school_id, is_active=True))
        allocations = list(MongoStudentTransport.objects.filter(school_id=school_id))
        allocated_ids = {a.student_id for a in allocations}

    if request.method == 'POST':
        action = request.POST.get('action')

        if action == 'allocate':
            if not MONGO_OK:
                messages.error(request, 'Database unavailable.')
                return redirect('transport_allocate')
            student_id = request.POST.get('student_id')
            route_id = request.POST.get('route_id')
            stop_name = sanitize_input(request.POST.get('stop_name', ''))
            # Remove existing allocation for this student
            MongoStudentTransport.objects.filter(school_id=school_id, student_id=student_id).delete()
            alloc = MongoStudentTransport(
                school_id=school_id,
                student_id=student_id,
                route_id=route_id,
                stop_name=stop_name,
            )
            # Auto-fill times from route stop
            try:
                route = MongoRoute.objects.get(id=route_id)
                for stop in route.stops:
                    if stop.name == stop_name:
                        alloc.pickup_time = stop.pickup_time
                        alloc.drop_time = stop.drop_time
                        break
            except Exception:
                pass
            alloc.save()
            messages.success(request, 'Student allocated to route.')
            return redirect('transport_allocate')

        if action == 'remove':
            alloc_id = request.POST.get('alloc_id')
            if MONGO_OK and alloc_id:
                try:
                    MongoStudentTransport.objects.get(id=alloc_id, school_id=school_id).delete()
                    messages.success(request, 'Allocation removed.')
                except Exception:
                    messages.error(request, 'Not found.')
            return redirect('transport_allocate')

    # Build allocation display with student + route info
    alloc_display = []
    for a in allocations:
        try:
            student = Student.objects.get(id=int(a.student_id))
        except Exception:
            student = None
        route = None
        if MONGO_OK and a.route_id:
            try:
                route = MongoRoute.objects.get(id=a.route_id)
            except Exception:
                pass
        alloc_display.append({'alloc': a, 'student': student, 'route': route})

    return render(request, 'transport_allocate.html', {
        'routes': routes,
        'students': students,
        'alloc_display': alloc_display,
        'allocated_ids': allocated_ids,
    })
