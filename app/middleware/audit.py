"""
Audit log middleware - who changed or queried what, from where, with what result.

One JSON line per audited request on logger "audit" (see logging_config). Audited:
writes (POST, PUT, PATCH, DELETE, login included), every 401/403/429, and log queries
and data exports (GET under /logs, /export) with their query string.
Request bodies and headers are never logged: they can hold passwords, tokens and webhook secrets.
The caller comes from request.state.user, set by the auth dependencies and the login route.
"""

import logging
import time
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

audit_logger = logging.getLogger("audit")

_WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
_QUERY_PREFIXES = ("/api/v2/logs/", "/api/v2/export/")
_DENIED = {401, 403, 429}


def should_audit(method: str, path: str, status: int) -> bool:
    return method in _WRITE_METHODS or status in _DENIED or path.startswith(_QUERY_PREFIXES)


class AuditMiddleware(BaseHTTPMiddleware):
    """Emit an audit record after the response status is known (500 if the app raised)."""

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        start = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            return response
        finally:
            path = request.url.path
            if should_audit(request.method, path, status):
                route = request.scope.get("route")
                audit_logger.info("audit", extra={"audit": {
                    "user": getattr(request.state, "user", None),
                    "client_ip": request.client.host if request.client else None,
                    "method": request.method,
                    "path": path,
                    "route": getattr(route, "path_format", None),
                    "target": request.scope.get("path_params") or None,
                    "query": request.url.query[:1000] or None if path.startswith(_QUERY_PREFIXES) else None,
                    "status": status,
                    "duration_ms": round((time.perf_counter() - start) * 1000, 1),
                }})
