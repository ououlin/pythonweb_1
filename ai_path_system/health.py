"""Liveness and readiness endpoints for load balancers / orchestrators."""
from django.db import connections
from django.db.utils import OperationalError
from django.http import JsonResponse
from django.views.decorators.http import require_GET


@require_GET
def livez(request):
    """Liveness — process is up. No external dependency checks."""
    return JsonResponse({'status': 'ok'})


@require_GET
def readyz(request):
    """Readiness — process can serve traffic (DB reachable)."""
    checks = {'db': 'ok'}
    status = 200
    try:
        with connections['default'].cursor() as cursor:
            cursor.execute('SELECT 1')
            cursor.fetchone()
    except OperationalError as exc:
        checks['db'] = f'error: {exc.__class__.__name__}'
        status = 503
    return JsonResponse({'status': 'ok' if status == 200 else 'error', 'checks': checks}, status=status)
