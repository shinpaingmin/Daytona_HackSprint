"""Simple in-memory rate limiter for login endpoints (A06:2025 Insecure Design).

Prevents brute-force attacks by limiting the number of requests per IP address
within a sliding time window. This is a basic implementation suitable for a
single-process deployment; production environments behind a load balancer should
use a distributed store (Redis) or a WAF rate-limiting rule.

Usage:
    from app.rate_limit import rate_limit

    @app.route('/api/login', methods=['POST'])
    @rate_limit(max_requests=5, window_seconds=60)
    def login():
        ...
"""
import time
import os
from collections import defaultdict
from functools import wraps
from threading import Lock

from flask import jsonify, request

# Configurable via environment variables
_MAX_LOGIN_ATTEMPTS = int(os.environ.get('RATE_LIMIT_MAX_REQUESTS', 5))
_WINDOW_SECONDS = int(os.environ.get('RATE_LIMIT_WINDOW_SECONDS', 60))

# In-memory store: {ip_address: [timestamp, timestamp, ...]}
_request_log = defaultdict(list)
_lock = Lock()


def _get_client_ip():
    """Return the client's IP, respecting X-Forwarded-For if behind a proxy."""
    forwarded = request.headers.get('X-Forwarded-For')
    if forwarded:
        # First IP in the chain is the original client
        return forwarded.split(',')[0].strip()
    return request.remote_addr or '127.0.0.1'


def _cleanup_old_entries(ip, window_seconds):
    """Remove timestamps older than the current window."""
    now = time.time()
    _request_log[ip] = [
        ts for ts in _request_log[ip]
        if now - ts < window_seconds
    ]


def rate_limit(max_requests=None, window_seconds=None):
    """Decorator that limits requests per IP within a time window.

    Only FAILED requests (non-2xx responses) count toward the limit.
    A successful login resets the counter for that IP.

    Args:
        max_requests: Maximum allowed requests in the window. Defaults to
                      RATE_LIMIT_MAX_REQUESTS env var or 5.
        window_seconds: Time window in seconds. Defaults to
                        RATE_LIMIT_WINDOW_SECONDS env var or 60.
    """
    if max_requests is None:
        max_requests = _MAX_LOGIN_ATTEMPTS
    if window_seconds is None:
        window_seconds = _WINDOW_SECONDS

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            from flask import current_app
            if current_app.config.get('TESTING'):
                return func(*args, **kwargs)
            if os.environ.get('RATE_LIMIT_DISABLED', '').lower() == 'true':
                return func(*args, **kwargs)

            ip = _get_client_ip()

            with _lock:
                _cleanup_old_entries(ip, window_seconds)

                if len(_request_log[ip]) >= max_requests:
                    return jsonify({
                        'error': 'Too many login attempts. Please try again later.'
                    }), 429

            # Execute the actual login handler
            response = func(*args, **kwargs)

            # Only count failed attempts; successful login resets the counter
            with _lock:
                status = response[1] if isinstance(response, tuple) else response.status_code
                if status >= 400:
                    _request_log[ip].append(time.time())
                else:
                    _request_log[ip].clear()

            return response
        return wrapper
    return decorator
