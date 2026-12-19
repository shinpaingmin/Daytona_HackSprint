"""US-48 — Admin User Management Screen + Suspended Login Message.

Fast Flask-test-client tests (always run). They cover the server-verifiable
acceptance criteria: rendered markup with the opposite-action control, the
plain-form suspend/reinstate fallbacks, the confirm gate being script-only for
the destructive direction, the forced-failure "state unchanged" guarantee,
server-side access control, and the exact suspended-login message (AC6).

The client-side confirm() dialog and the fetch-based in-place status flip are
exercised by the skip-safe Selenium tests in tests/ui/test_admin_screens_ui.py.

Screen route:   GET  /admin/users
Action (JSON):  POST /api/admin/users/<id>/suspend | /reinstate   (unchanged contract)
Action (form):  POST /admin/users/<id>/suspend | /reinstate       (JS-off fallback, US-48)
Login:          POST /api/login  -> 403 + exact message for a suspended account (AC6)
"""
import os

from app.db import get_db
from tests.conftest import seed_account, login_session

ADMIN_ID = 1
ACTIVE_USER = 2
SUSPENDED_USER = 3
ADMIN2_ID = 4
STUDENT_EMAIL = 'alice@mymail.nyp.edu.sg'
STUDENT_PW = 'password1'

SUSPENDED_LOGIN_MESSAGE = (
    'Your account has been suspended. Please contact the administrator.'
)

ADMIN_JS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    'app', 'static', 'js', 'admin.js',
)
LOGIN_HTML_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    'app', 'templates', 'auth', 'login.html',
)


def _seed(app):
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1, student_id='990001A')
        seed_account(db, ACTIVE_USER, email=STUDENT_EMAIL,
                     display_name='Alice Tan', password=STUDENT_PW,
                     account_status='active', student_id='240001A')
        seed_account(db, SUSPENDED_USER, email='bob@mymail.nyp.edu.sg',
                     display_name='Bob Lee', account_status='suspended',
                     student_id='240002B')


def _status_of(app, user_id):
    with app.app_context():
        return get_db().execute(
            'SELECT account_status FROM users WHERE id = ?', (user_id,)
        ).fetchone()['account_status']


def _html(client, path):
    resp = client.get(path)
    return resp.status_code, resp.get_data(as_text=True)


# ---------------------------------------------------------------------------
# AC1 — every user shown with student id, name, email, status
# ---------------------------------------------------------------------------

def test_us48_ac1_users_screen_lists_all_fields(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    status, body = _html(client, '/admin/users')
    assert status == 200
    assert body.count('data-user-row') == 3
    assert '240001A' in body          # student id
    assert 'Alice Tan' in body        # display name
    assert STUDENT_EMAIL in body      # email
    assert 'user-status' in body      # status column present


# ---------------------------------------------------------------------------
# AC2 — each row's control offers the OPPOSITE action
# ---------------------------------------------------------------------------

def test_us48_ac2_control_shows_opposite_action(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/users')
    # Active user -> Suspend control targeting its suspend endpoint.
    assert f'/api/admin/users/{ACTIVE_USER}/suspend' in body
    assert f'/api/admin/users/{ACTIVE_USER}/reinstate' not in body
    # Suspended user -> Reinstate control targeting its reinstate endpoint.
    assert f'/api/admin/users/{SUSPENDED_USER}/reinstate' in body
    assert f'/api/admin/users/{SUSPENDED_USER}/suspend' not in body
    # Both labels are visible.
    assert 'Suspend' in body
    assert 'Reinstate' in body


def test_us48_ac2_admin_row_is_not_suspendable(client, app):
    """An admin account offers no Suspend control (mirrors the 403 backend rule)."""
    _seed(app)
    with app.app_context():
        seed_account(get_db(), ADMIN2_ID, email='admin2@mymail.nyp.edu.sg',
                     display_name='Admin Two', is_admin=1, student_id='990002B')
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/users')
    assert f'/api/admin/users/{ADMIN2_ID}/suspend' not in body


# ---------------------------------------------------------------------------
# AC3 — confirming a suspend toggles status (plain-form fallback)
# ---------------------------------------------------------------------------

def test_us48_ac3_suspend_updates_status(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/users/{ACTIVE_USER}/suspend')
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/admin/users')
    assert _status_of(app, ACTIVE_USER) == 'suspended'
    assert _status_of(app, ADMIN_ID) == 'active'  # only the target changed


# ---------------------------------------------------------------------------
# AC4 — confirming a reinstate toggles status back (plain-form fallback)
# ---------------------------------------------------------------------------

def test_us48_ac4_reinstate_updates_status(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/users/{SUSPENDED_USER}/reinstate')
    assert resp.status_code == 302
    assert _status_of(app, SUSPENDED_USER) == 'active'


# ---------------------------------------------------------------------------
# AC5 — suspend is confirm-gated (script-only); reinstate is not gated
# ---------------------------------------------------------------------------

def test_us48_ac5_suspend_gated_reinstate_not(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/users')
    # The Suspend control is the destructive one: type=button + confirm gate.
    suspend_idx = body.index(f'/api/admin/users/{ACTIVE_USER}/suspend')
    suspend_block = body[body.rindex('<button', 0, suspend_idx):suspend_idx + 200]
    assert 'data-destructive="true"' in suspend_block
    assert 'data-confirm=' in suspend_block

    # The Reinstate control is NOT destructive (no confirm gate).
    reinstate_idx = body.index(f'/api/admin/users/{SUSPENDED_USER}/reinstate')
    reinstate_block = body[body.rindex('<button', 0, reinstate_idx):reinstate_idx + 200]
    assert 'data-destructive' not in reinstate_block


def test_us48_ac5_confirmation_gate_early_return_in_js():
    """Destructive path routes through the single gate and returns early."""
    with open(ADMIN_JS_PATH, encoding='utf-8') as handle:
        source = handle.read()
    assert source.count('function confirmAction') == 1
    gate_call = source.index('if (!confirmAction(message))')
    early_return = source.index('return;', gate_call)
    dispatch_call = source.index('await dispatch(url)')
    assert gate_call < early_return < dispatch_call


# ---------------------------------------------------------------------------
# AC6 — a suspended user cannot log in; the login page shows the exact message
# ---------------------------------------------------------------------------

def test_us48_ac6_suspended_user_login_blocked_with_exact_message(client, app):
    """The suspended account is refused (403) with the exact AC6 string."""
    with app.app_context():
        seed_account(get_db(), SUSPENDED_USER, email=STUDENT_EMAIL,
                     display_name='Alice Tan', password=STUDENT_PW,
                     account_status='suspended', student_id='240001A')

    resp = client.post('/api/login', json={'email': STUDENT_EMAIL,
                                            'password': STUDENT_PW})
    assert resp.status_code == 403
    assert resp.get_json()['error'] == SUSPENDED_LOGIN_MESSAGE


def test_us48_ac6_active_user_can_still_login(client, app):
    """Positive control: an active account with the same password logs in."""
    with app.app_context():
        seed_account(get_db(), ACTIVE_USER, email=STUDENT_EMAIL,
                     display_name='Alice Tan', password=STUDENT_PW,
                     account_status='active', student_id='240001A')

    resp = client.post('/api/login', json={'email': STUDENT_EMAIL,
                                            'password': STUDENT_PW})
    assert resp.status_code == 200


def test_us48_ac6_login_page_wired_to_display_the_error(client, app):
    """The login page has the error region and renders the API error into it.

    AC6's message is delivered by /api/login and shown by the login page's
    existing script (errorBox.textContent = sessionBody.error). We assert the
    region exists and the wiring is present; the live render is checked by the
    Selenium suite.
    """
    _status, body = _html(client, '/login')
    assert 'id="login-error"' in body
    with open(LOGIN_HTML_PATH, encoding='utf-8') as handle:
        login_src = handle.read()
    assert 'errorBox.textContent = sessionBody.error' in login_src


# ---------------------------------------------------------------------------
# Forced failure — the view/state is NEVER changed when the action fails
# ---------------------------------------------------------------------------

def test_us48_forced_failure_leaves_state_unchanged(client, app):
    """Suspending an admin fails; the fallback flashes an error, nothing changes."""
    _seed(app)
    with app.app_context():
        seed_account(get_db(), ADMIN2_ID, email='admin2@mymail.nyp.edu.sg',
                     display_name='Admin Two', is_admin=1, student_id='990002B')
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/users/{ADMIN2_ID}/suspend',
                       follow_redirects=True)
    body = resp.get_data(as_text=True)
    assert 'Admin accounts cannot be suspended.' in body
    assert _status_of(app, ADMIN2_ID) == 'active'  # unchanged


def test_us48_js_updates_view_only_after_success():
    """Source-level guarantee: the status flip happens only on a successful response."""
    with open(ADMIN_JS_PATH, encoding='utf-8') as handle:
        source = handle.read()
    assert 'if (!result.ok)' in source
    fail_branch = source.index('if (!result.ok)')
    apply_call = source.index('applyUserSuccess(userRow')
    assert fail_branch < apply_call
    guard_return = source.index('return;', fail_branch)
    assert guard_return < apply_call


# ---------------------------------------------------------------------------
# AC7 — access control on the route (screen + both action endpoints)
# ---------------------------------------------------------------------------

def test_us48_ac7_non_admin_denied_screen(client, app):
    _seed(app)
    login_session(client, ACTIVE_USER)
    assert client.get('/admin/users').status_code == 403


def test_us48_ac7_unauthenticated_redirected_from_screen(client, app):
    _seed(app)
    resp = client.get('/admin/users')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_us48_ac7_non_admin_cannot_act_and_state_unchanged(client, app):
    _seed(app)
    login_session(client, ACTIVE_USER)

    assert client.post(f'/admin/users/{ACTIVE_USER}/suspend').status_code == 403
    assert client.post(f'/admin/users/{SUSPENDED_USER}/reinstate').status_code == 403
    assert client.post(f'/api/admin/users/{ACTIVE_USER}/suspend').status_code == 403
    assert client.post(f'/api/admin/users/{SUSPENDED_USER}/reinstate').status_code == 403
    # Nothing changed.
    assert _status_of(app, ACTIVE_USER) == 'active'
    assert _status_of(app, SUSPENDED_USER) == 'suspended'


# ---------------------------------------------------------------------------
# Markup hooks — a future template edit that drops a hook fails a test here
# ---------------------------------------------------------------------------

def test_us48_markup_hooks_present_for_script(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)
    _status, body = _html(client, '/admin/users')
    for hook in (
        'data-user-row',
        'data-user-id="2"',
        'class="user-status"',
        'user-actions',
        'js-admin-action',
        'data-action="suspend"',
        'data-action="reinstate"',
        'id="admin-error"',
        'js/admin.js',
    ):
        assert hook in body, f'missing markup hook: {hook}'


def test_us48_noscript_fallback_forms_present(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)
    _status, body = _html(client, '/admin/users')
    assert '<noscript>' in body
    assert f'action="/admin/users/{ACTIVE_USER}/suspend"' in body
    assert f'action="/admin/users/{SUSPENDED_USER}/reinstate"' in body
