"""SwapLah AI application factory."""
import os
from datetime import timedelta
from flask import Flask, session, request as flask_request, jsonify

from .db import get_db, init_db, init_app as db_init_app
from .reviews import reviews_bp
from .listings import listings_bp
from .core import core_bp
from .offers import offers_bp
from .auth import auth_bp
from .admin import admin_bp
from .reports import reports_bp


def create_app(test_config=None):
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_relative_config=True)

    # Session lifetime (permanent session cookie) — defaults to 30 minutes.
    session_lifetime_seconds = int(os.environ.get('SESSION_PERMANENT_SECONDS', 1800))

    app.config.from_mapping(
        # A generated fallback avoids shipping a known signing key. Set stable
        # values through environment variables in deployed environments.
        SECRET_KEY=os.environ.get('SECRET_KEY') or os.urandom(32),
        LOCAL_DEMO=os.getenv('LOCAL_DEMO') == '1',
        DATABASE=os.environ.get('DATABASE', 'swaplah.db'),
        UPLOAD_FOLDER=os.environ.get('UPLOAD_FOLDER', 'uploads'),
        JWT_SECRET_KEY=os.environ.get('JWT_SECRET_KEY') or os.urandom(32),
        JWT_EXP_SECONDS=int(os.environ.get('JWT_EXP_SECONDS', 3600)),
        INACTIVITY_TIMEOUT_SECONDS=int(os.environ.get('INACTIVITY_TIMEOUT_SECONDS', 1800)),
        MAX_CONTENT_LENGTH=int(os.environ.get('MAX_CONTENT_LENGTH', 5 * 1024 * 1024)),
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Lax',
        SESSION_COOKIE_SECURE=os.environ.get('SESSION_COOKIE_SECURE', '').lower() == 'true',
        PERMANENT_SESSION_LIFETIME=timedelta(seconds=session_lifetime_seconds),
    )

    if test_config is not None:
        app.config.update(test_config)

    db_init_app(app)

    with app.app_context():
        init_db()

    @app.before_request
    def clear_inactive_session():
        """Reject a stale session after an account is removed or suspended."""
        user_id = session.get('user_id')
        if user_id is None:
            return None
        user = get_db().execute(
            'SELECT account_status FROM users WHERE id = ?', (user_id,)
        ).fetchone()
        if user is None or user['account_status'] != 'active':
            session.clear()
        return None

    # -----------------------------------------------------------------
    # A08:2025 Software & Data Integrity — CSRF mitigation.
    # State-changing API requests (POST/PUT/DELETE) on /api/ paths must
    # carry either application/json or multipart/form-data Content-Type.
    # Browsers cannot send cross-origin requests with these content types
    # via simple forms/img tags, which blocks CSRF without tokens.
    # Combined with SESSION_COOKIE_SAMESITE='Lax' this provides defence
    # in depth against cross-site request forgery.
    # -----------------------------------------------------------------
    @app.before_request
    def enforce_content_type():
        """Block state-changing API requests without a proper Content-Type."""
        if flask_request.method in ('POST', 'PUT', 'DELETE'):
            # Only enforce on API endpoints — page routes use GET redirects.
            if flask_request.path.startswith('/api/'):
                # Skip enforcement for requests with no body (e.g. action
                # endpoints like /api/admin/reports/<id>/remove that take no
                # payload). content_length is None or 0 when no body is sent.
                if not flask_request.content_length:
                    return None
                content_type = flask_request.content_type or ''
                allowed = (
                    'application/json' in content_type
                    or 'multipart/form-data' in content_type
                )
                if not allowed:
                    return jsonify({
                        'error': 'Content-Type must be application/json or multipart/form-data'
                    }), 415
        return None

    # -----------------------------------------------------------------
    # A02:2025 Security Misconfiguration — security response headers.
    # These mitigate clickjacking, MIME-sniffing, and reflected XSS even
    # if application code has a flaw.
    # -----------------------------------------------------------------
    @app.after_request
    def set_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-XSS-Protection'] = '1; mode=block'
        response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
        response.headers['Permissions-Policy'] = 'geolocation=(), camera=(), microphone=()'
        # HSTS — only meaningful over HTTPS; harmless if served over HTTP in dev.
        if os.environ.get('SESSION_COOKIE_SECURE', '').lower() == 'true':
            response.headers['Strict-Transport-Security'] = (
                'max-age=31536000; includeSubDomains'
            )
        return response

    # -----------------------------------------------------------------
    # A10:2025 Mishandling of Exceptional Conditions — generic error
    # handlers prevent stack traces, system details, or session data from
    # leaking to clients when an unhandled exception occurs.
    # -----------------------------------------------------------------
    @app.errorhandler(400)
    def bad_request(e):
        return jsonify({'error': 'Bad request'}), 400

    @app.errorhandler(404)
    def not_found(e):
        return jsonify({'error': 'Resource not found'}), 404

    @app.errorhandler(405)
    def method_not_allowed(e):
        return jsonify({'error': 'Method not allowed'}), 405

    @app.errorhandler(413)
    def payload_too_large(e):
        return jsonify({'error': 'Request payload is too large'}), 413

    @app.errorhandler(429)
    def too_many_requests(e):
        return jsonify({'error': 'Too many requests. Please try again later.'}), 429

    @app.errorhandler(500)
    def internal_server_error(e):
        # Log the real error server-side; never expose it to the client.
        app.logger.error('Unhandled exception: %s', e)
        return jsonify({'error': 'An internal error occurred'}), 500

    app.register_blueprint(reviews_bp)
    app.register_blueprint(listings_bp)
    app.register_blueprint(core_bp)
    app.register_blueprint(offers_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(reports_bp)
    return app
