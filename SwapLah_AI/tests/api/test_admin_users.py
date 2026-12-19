"""API tests — Admin Suspend User — US-08 (AC1-AC7).

REST endpoints under /api/admin, plus the login-time suspension block (AC3)
which is enforced in app/auth/routes.py login(). Isolated in-memory DB per test.
"""
from app.db import get_db
from tests.conftest import seed_account, login_session

ADMIN_ID = 1
STUDENT_ID = 2
ADMIN2_ID = 3
STUDENT_EMAIL = 'alice@mymail.nyp.edu.sg'
STUDENT_PW = 'password1'


def _seed_admin(db):
    seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                 display_name='Admin', is_admin=1, student_id='990001A')


def _seed_student(db, status='active'):
    seed_account(db, STUDENT_ID, email=STUDENT_EMAIL, display_name='Alice Tan',
                 password=STUDENT_PW, account_status=status, student_id='240001A')


def _status_of(app, user_id):
    with app.app_context():
        return get_db().execute(
            'SELECT account_status FROM users WHERE id = ?', (user_id,)
        ).fetchone()['account_status']


def _login_api(client, email, password):
    return client.post('/api/login', json={'email': email, 'password': password})


# ---------------------------------------------------------------------------
# AC1 — all users displayed with required fields
# ---------------------------------------------------------------------------

def test_us08_ac1_all_users_listed(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users')
    assert resp.status_code == 200
    users = resp.get_json()['users']
    student = next(u for u in users if u['id'] == STUDENT_ID)
    assert student['student_id'] == '240001A'
    assert student['display_name'] == 'Alice Tan'
    assert student['email'] == STUDENT_EMAIL
    assert student['account_status'] == 'active'


# ---------------------------------------------------------------------------
# AC2 — admin suspends an active user
# ---------------------------------------------------------------------------

def test_us08_ac2_admin_suspends_user(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/users/{STUDENT_ID}/suspend')
    assert resp.status_code == 200
    assert _status_of(app, STUDENT_ID) == 'suspended'
    assert _status_of(app, ADMIN_ID) == 'active'  # WHERE targets only the student


def test_us08_suspend_reinstate_target_only_one_user(client, app):
    """suspend/reinstate touch only the target row, never bystanders."""
    bystander = 4
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
        seed_account(db, bystander, email='bob@mymail.nyp.edu.sg',
                     display_name='Bob', account_status='suspended',
                     student_id='240004D')
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')
    assert _status_of(app, bystander) == 'suspended'  # untouched suspended user

    client.post(f'/api/admin/users/{STUDENT_ID}/reinstate')
    assert _status_of(app, STUDENT_ID) == 'active'
    assert _status_of(app, bystander) == 'suspended'  # still untouched
    assert _status_of(app, ADMIN_ID) == 'active'


def test_us08_ac2_suspend_missing_user_404(client, app):
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)

    resp = client.post('/api/admin/users/999/suspend')
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC3 — suspended user cannot log in (+ exact message)
# ---------------------------------------------------------------------------

def test_us08_ac3_suspended_user_cannot_log_in(client, app):
    with app.app_context():
        _seed_student(get_db(), status='suspended')

    resp = _login_api(client, STUDENT_EMAIL, STUDENT_PW)
    assert resp.status_code == 403
    assert resp.get_json()['error'] == (
        'Your account has been suspended. Please contact the administrator.'
    )


def test_us08_ac3_active_user_can_still_log_in(client, app):
    """Positive control: a non-suspended user with the same password logs in."""
    with app.app_context():
        _seed_student(get_db(), status='active')

    resp = _login_api(client, STUDENT_EMAIL, STUDENT_PW)
    assert resp.status_code == 200


# ---------------------------------------------------------------------------
# AC4 — admin reinstates a suspended user
# ---------------------------------------------------------------------------

def test_us08_ac4_admin_reinstates_user(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db, status='suspended')
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/users/{STUDENT_ID}/reinstate')
    assert resp.status_code == 200
    assert _status_of(app, STUDENT_ID) == 'active'


def test_us08_ac4_reinstated_user_can_log_in(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db, status='suspended')
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/users/{STUDENT_ID}/reinstate')

    resp = _login_api(client, STUDENT_EMAIL, STUDENT_PW)
    assert resp.status_code == 200


def test_us08_ac4_reinstate_missing_user_404(client, app):
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)

    resp = client.post('/api/admin/users/999/reinstate')
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC5 — admin cannot suspend another admin (+ message)
# ---------------------------------------------------------------------------

def test_us08_ac5_admin_cannot_suspend_admin(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, ADMIN2_ID, email='admin2@mymail.nyp.edu.sg',
                     display_name='Admin Two', is_admin=1, student_id='990002B')
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/users/{ADMIN2_ID}/suspend')
    assert resp.status_code == 403
    assert resp.get_json()['error'] == 'Admin accounts cannot be suspended.'
    assert _status_of(app, ADMIN2_ID) == 'active'


# ---------------------------------------------------------------------------
# AC6 — suspended user blocked on next protected request
# ---------------------------------------------------------------------------

def test_us08_ac6_suspended_user_blocked_next_request(client, app):
    with app.app_context():
        _seed_student(get_db())
    login_session(client, STUDENT_ID)

    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET account_status = 'suspended' WHERE id = ?",
                   (STUDENT_ID,))
        db.commit()

    # Suspended session is no longer 'current' -> 401 (not 403), which pins the
    # assertion to the suspension check rather than the non-admin branch.
    resp = client.get('/api/admin/users')
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# AC7 — non-admin access blocked (HTTP 403)
# ---------------------------------------------------------------------------

def test_us08_ac7_non_admin_access_blocked(client, app):
    with app.app_context():
        _seed_student(get_db())
    login_session(client, STUDENT_ID)

    resp = client.get('/api/admin/users')
    assert resp.status_code == 403
