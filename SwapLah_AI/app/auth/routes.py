"""Authentication routes.

US-01  POST /api/register        — student registration (201 on success)
US-01  POST /api/login           — start session (200 on success)
US-01  POST /api/logout          — end session
US-04  GET  /profile             — own profile (must be logged in)
US-04  GET  /profile/<user_id>   — own profile by explicit id (403 for others)
US-31  POST /api/auth/login      — JWT login (parallel to the session login above)
US-34  POST /api/auth/logout     — JWT logout, blacklists the token
US-24  POST /api/auth/logout     — same route; also enforces 30-min inactivity timeout
US-21  PUT  /api/users/profile   — update own display/contact details (JWT)
US-21  PUT  /api/users/<user_id> — same, explicit id (403 if not the caller)
"""
import bcrypt
from flask import request, jsonify, session, g, render_template, redirect, current_app

from app.db import get_db
from app.rate_limit import rate_limit
from . import auth_bp
from .jwt_utils import (
    generate_access_token, blacklist_token, require_jwt, start_session, end_session,
)
from .validators import (
    NYP_EMAIL_RE,
    validate_registration,
    reject_immutable_fields,
    profile_validation_errors,
    validate_profile_update,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _check_existing_user(db, email, student_id):
    """Check if email or student_id already exists. Return error or None."""
    if db.execute('SELECT id FROM users WHERE email = ?',
                  (email.strip().lower(),)).fetchone():
        return 'An account with this email already exists.'
    if db.execute('SELECT id FROM users WHERE student_id = ?',
                  (student_id.strip(),)).fetchone():
        return 'This Student ID is already registered.'
    return None


def _create_user_record(db, data, pw_hash):
    """Insert new user record into database."""
    db.execute(
        'INSERT INTO users '
        '(student_id, first_name, last_name, display_name, email, contact_number, password_hash) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        (
            data['student_id'].strip(),
            data['first_name'].strip(),
            data['last_name'].strip(),
            data['display_name'].strip(),
            data['email'].strip().lower(),
            data['contact_number'].strip(),
            pw_hash,
        ),
    )
    db.commit()


# ---------------------------------------------------------------------------
# US-01: Registration
# ---------------------------------------------------------------------------

@auth_bp.route('/api/register', methods=['POST'])
def register():
    """US-01: Create a new student account."""
    if session.get('user_id'):
        return jsonify({'redirect': '/dashboard'}), 302

    data = request.get_json(silent=True) or {}

    error, status = validate_registration(data)
    if error:
        return jsonify({'error': error}), status

    db = get_db()

    existing_error = _check_existing_user(db, data['email'], data['student_id'])
    if existing_error:
        return jsonify({'error': existing_error}), 409

    pw_hash = bcrypt.hashpw(
        data['password'].encode('utf-8'), bcrypt.gensalt()
    ).decode('utf-8')

    _create_user_record(db, data, pw_hash)

    return jsonify({'message': 'Account created successfully. Please log in.'}), 201


# ---------------------------------------------------------------------------
# US-01: Login / Logout
# ---------------------------------------------------------------------------

@auth_bp.route('/api/login', methods=['POST'])
@rate_limit(max_requests=5, window_seconds=60)
def login():
    """US-01: Authenticate and start a session."""
    data = request.get_json(silent=True) or {}
    email = str(data.get('email', '')).strip().lower()
    password = str(data.get('password', ''))

    if not email or not password:
        return jsonify({'error': 'Email and password are required.'}), 400

    db = get_db()
    # SAST rule below flags any Flask-request value reaching db.execute(),
    # even when only bound as a `?` parameter (as here). See
    # SECURITY_FINDINGS_LOG.md.
    user = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT * FROM users WHERE email = ?', (email,)
    ).fetchone()

    if not user or not bcrypt.checkpw(
        password.encode('utf-8'), user['password_hash'].encode('utf-8')
    ):
        return jsonify({'error': 'Invalid email or password.'}), 401

    # US-08 AC3 (Admin epic, Darian): a suspended account cannot log in.
    # account_status is added to users by app/db.py's admin migration.
    if user['account_status'] == 'suspended':
        return jsonify({
            'error': 'Your account has been suspended. '
                     'Please contact the administrator.'
        }), 403

    session.clear()
    # Make the session cookie permanent so it carries an expiry; the app
    # config's PERMANENT_SESSION_LIFETIME controls how long it lives.
    session.permanent = True
    session['user_id'] = user['id']
    return jsonify({'message': 'Logged in successfully.', 'user_id': user['id']}), 200


@auth_bp.route('/api/logout', methods=['POST'])
def logout():
    """US-41: End an authenticated browser session."""
    if 'user_id' not in session:
        return jsonify({'error': 'Authentication required.'}), 401

    # Clear server-side session data and explicitly remove the session
    # cookie from the client so the old cookie cannot be reused.
    session.clear()
    resp = jsonify({'message': 'Logged out successfully.'})
    # Ensure the session cookie is deleted client-side using the configured
    # cookie name (Flask stores this in app config as SESSION_COOKIE_NAME).
    cookie_name = current_app.config.get('SESSION_COOKIE_NAME', 'session')
    resp.delete_cookie(cookie_name)
    return resp, 200


# ---------------------------------------------------------------------------
# US-31 / US-34: JWT login and logout
#
# These are a separate, token-based auth flow that runs alongside the
# session-based /api/login and /api/logout above. They do not touch
# `session`, require_auth, or get_current_user_id.
# ---------------------------------------------------------------------------

@auth_bp.route('/api/auth/login', methods=['POST'])
@rate_limit(max_requests=5, window_seconds=60)
def jwt_login():
    """US-31: Authenticate with NYP credentials and issue a JWT."""
    data = request.get_json(silent=True) or {}

    raw_email = data.get('email')
    if raw_email is None or not str(raw_email).strip():
        return jsonify({'message': 'Email is required.'}), 400
    email = str(raw_email).strip().lower()

    raw_password = data.get('password')
    if raw_password is None or not str(raw_password):
        return jsonify({'message': 'Password is required.'}), 400
    password = str(raw_password)

    if not NYP_EMAIL_RE.match(email):
        return jsonify({'message': 'Only NYP email addresses are allowed.'}), 400

    db = get_db()
    user = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT * FROM users WHERE email = ?', (email,)
    ).fetchone()

    if not user or not bcrypt.checkpw(
        password.encode('utf-8'), user['password_hash'].encode('utf-8')
    ):
        return jsonify({'message': 'Invalid email or password.'}), 401

    if user['account_status'] == 'suspended':
        return jsonify({
            'message': 'Your account has been suspended. Please contact the administrator.'
        }), 403

    token, jti, _expires_at = generate_access_token(user)
    start_session(jti, user['id'])

    return jsonify({
        'message': 'Login successful',
        'access_token': token,
        'user': {
            'user_id': user['id'],
            'name': user['display_name'],
            'email': user['email'],
        },
    }), 200


@auth_bp.route('/api/auth/logout', methods=['POST'])
@require_jwt
def jwt_logout():
    """US-34/US-24: Invalidate the current JWT by blacklisting its jti and
    ending its tracked session (require_jwt already rejects it if it had
    gone idle past the inactivity timeout)."""
    payload = g.jwt_payload
    blacklist_token(payload['jti'], payload['user_id'], payload['exp'])
    end_session(payload['jti'])
    return jsonify({'message': 'Logout successful.'}), 200


# ---------------------------------------------------------------------------
# US-21: Update own profile (JWT)
# ---------------------------------------------------------------------------

def _apply_profile_update(db, user_id, data):
    """Update the editable columns present in *data* for *user_id*."""
    db.execute(
        'UPDATE users SET '
        'display_name = :display_name, '
        'contact_number = :contact_number, '
        'first_name = COALESCE(:first_name, first_name), '
        'last_name = COALESCE(:last_name, last_name) '
        'WHERE id = :user_id',
        {
            'display_name': str(data['display_name']).strip(),
            'contact_number': str(data['contact_number']).strip(),
            'first_name': str(data['first_name']).strip() if 'first_name' in data else None,
            'last_name': str(data['last_name']).strip() if 'last_name' in data else None,
            'user_id': user_id,
        },
    )
    db.commit()


@auth_bp.route('/api/profile', methods=['PUT'])
@auth_bp.route('/api/profile/<int:user_id>', methods=['PUT'])
def update_session_profile(user_id=None):
    """US-44: update the authenticated user's editable profile fields."""
    current_user_id = session.get('user_id')
    if current_user_id is None:
        return jsonify({'error': 'Authentication required.'}), 401

    target_user_id = user_id if user_id is not None else current_user_id
    if target_user_id != current_user_id:
        return jsonify({'error': 'You are not authorised to update this profile.'}), 403

    data = request.get_json(silent=True)
    immutable_error = reject_immutable_fields(data or {})
    if immutable_error:
        return jsonify({'error': immutable_error}), 403

    errors = profile_validation_errors(data, require_all_fields=True)
    if errors:
        return jsonify({'error': 'Profile validation failed.', 'errors': errors}), 400

    db = get_db()
    _apply_profile_update(db, target_user_id, data)
    updated = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, student_id, first_name, last_name, display_name, email, contact_number '
        'FROM users WHERE id = ?',
        (target_user_id,),
    ).fetchone()
    return jsonify({'message': 'Profile updated successfully.', 'user': dict(updated)}), 200


@auth_bp.route('/api/users/profile', methods=['PUT'])
@auth_bp.route('/api/users/<int:user_id>', methods=['PUT'])
@require_jwt
def update_profile(user_id=None):
    """US-21: Update the caller's own display/contact details."""
    target_user_id = user_id if user_id is not None else g.jwt_payload['user_id']

    if target_user_id != g.jwt_payload['user_id']:
        return jsonify({'message': 'You are not authorised to update this profile.'}), 403

    data = request.get_json(silent=True) or {}

    immutable_error = reject_immutable_fields(data)
    if immutable_error:
        return jsonify({'message': immutable_error}), 403

    error, status = validate_profile_update(data)
    if error:
        return jsonify({'message': error}), status

    db = get_db()
    _apply_profile_update(db, target_user_id, data)

    updated = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT display_name, first_name, last_name, contact_number '
        'FROM users WHERE id = ?',
        (target_user_id,),
    ).fetchone()

    return jsonify({
        'message': 'Profile updated successfully.',
        'user': dict(updated),
    }), 200


# ---------------------------------------------------------------------------
# US-04: Profile
# ---------------------------------------------------------------------------

@auth_bp.route('/profile', methods=['GET'])
@auth_bp.route('/profile/<int:user_id>', methods=['GET'])
def profile(user_id=None):
    """US-04: Return the logged-in user's profile (no password fields)."""
    current_user_id = session.get('user_id')

    if not current_user_id:
        return jsonify({'error': 'Unauthorized. Please log in.', 'redirect': '/login'}), 401

    target_id = user_id if user_id is not None else current_user_id

    if target_id != current_user_id:
        return jsonify({'error': 'Forbidden. You may only view your own profile.'}), 403

    db = get_db()
    user = db.execute(
        'SELECT id, student_id, first_name, last_name, display_name, email, contact_number '
        'FROM users WHERE id = ?',
        (current_user_id,),
    ).fetchone()

    if not user:
        return jsonify({'error': 'User not found.'}), 404

    return jsonify({
        'id': user['id'],
        'student_id': user['student_id'],
        'first_name': user['first_name'],
        'last_name': user['last_name'],
        'display_name': user['display_name'],
        'email': user['email'],
        'contact_number': user['contact_number'],
    }), 200


# ---------------------------------------------------------------------------
# Page routes (server-rendered frontend) — US-01, US-04, US-21, US-24
#
# These serve the HTML pages that drive the JSON endpoints above. Page auth
# uses the same session cookie as /api/login (matching the pattern other
# blueprints already rely on — see app/reviews/routes.py's _page_auth_required,
# which redirects to this exact '/login' path).
# ---------------------------------------------------------------------------

@auth_bp.route('/forgot-password', methods=['GET'])
def forgot_password_page():
    """Forgot password form page."""
    if session.get('user_id'):
        return redirect('/dashboard')
    return render_template('auth/forgot_password.html')


@auth_bp.route('/api/forgot-password', methods=['POST'])
@rate_limit(max_requests=3, window_seconds=60)
def forgot_password():
    """Handle forgot password request. Always returns success to prevent
    email enumeration."""
    data = request.get_json(silent=True) or {}
    email = str(data.get('email', '')).strip().lower()

    if not email:
        return jsonify({'error': 'Email is required.'}), 400

    if not NYP_EMAIL_RE.match(email):
        return jsonify({'error': 'Only NYP email addresses are accepted.'}), 400

    db = get_db()
    user = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, email FROM users WHERE email = ?', (email,)
    ).fetchone()

    if user:
        current_app.logger.info(
            'Password reset requested for user_id=%s', user['id']
        )

    return jsonify({
        'message': 'If an account with that email exists, '
                   'a password reset link has been sent.'
    }), 200


@auth_bp.route('/register', methods=['GET'])
def register_page():
    """US-01: registration form. Already-logged-in users skip to the dashboard."""
    if session.get('user_id'):
        return redirect('/dashboard')
    return render_template('auth/register.html')


@auth_bp.route('/login', methods=['GET'])
def login_page():
    """US-01: login form. Already-logged-in users skip to the dashboard."""
    if session.get('user_id'):
        return redirect('/dashboard')
    return render_template('auth/login.html')


@auth_bp.route('/dashboard', methods=['GET'])
def dashboard():
    """US-24: landing page after login; the protected page Selenium drives."""
    if not session.get('user_id'):
        return redirect('/login')
    db = get_db()
    user = db.execute(
        'SELECT display_name FROM users WHERE id = ?', (session['user_id'],)
    ).fetchone()
    return render_template(
        'dashboard.html',
        display_name=user['display_name'] if user else '',
        protected=True,
    )


@auth_bp.route('/account', methods=['GET'])
def account_page():
    """US-04 (view) + US-21 (update) own profile. Data is loaded/saved via JS
    against the existing /profile and /api/users/profile JSON endpoints."""
    if not session.get('user_id'):
        return redirect('/login')
    return render_template('auth/account.html', protected=True)


# ---------------------------------------------------------------------------
# Helper functions for other modules (offers, etc.)
# ---------------------------------------------------------------------------

def require_auth(func):
    """Decorator to require authentication via session.

    Used by offers and other modules that need authentication.
    """
    from functools import wraps

    @wraps(func)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return jsonify({'error': 'Authentication required'}), 401
        return func(*args, **kwargs)

    return wrapper


def get_current_user_id():
    """Get current user ID from session.

    Returns:
        int: User ID from session

    Raises:
        Returns None if not authenticated
    """
    return session.get('user_id')
