"""Shared HTTP middleware."""
import threading
import uuid


_request_state = threading.local()


def get_request_id() -> str:
    return getattr(_request_state, 'request_id', '-')


class RequestIDMiddleware:
    """Attach an X-Request-ID header to each response.

    Reuses the inbound header if present (for trace continuity behind a
    reverse proxy), otherwise mints a short UUID. Stored on the request
    *and* in thread-local state so log records can pick it up without
    threading the value through every call site.
    """
    HEADER = 'HTTP_X_REQUEST_ID'

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.META.get(self.HEADER, '')
        request_id = incoming.strip() or uuid.uuid4().hex[:16]
        request.request_id = request_id
        _request_state.request_id = request_id
        try:
            response = self.get_response(request)
        finally:
            _request_state.request_id = '-'
        response['X-Request-ID'] = request_id
        return response
