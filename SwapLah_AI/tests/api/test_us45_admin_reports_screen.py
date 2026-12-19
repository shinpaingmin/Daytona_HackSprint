"""US-45 — Admin Reports Management Screen (server-rendered + progressive JS).

These are fast Flask-test-client tests that always run in the suite. They cover
the acceptance criteria that are verifiable server-side (rendered markup,
access control, plain-form fallbacks, the forced-failure "row unchanged"
guarantee) plus a structural check on the JS the screen depends on.

The purely client-side behaviours (the confirm() dialog firing, the fetch-based
in-place row update) require a live browser and are exercised by the skip-safe
Selenium tests in tests/ui/test_admin_screens_ui.py — see that file's note.

Screen route:   GET  /admin/reports
Action (JSON):  POST /api/admin/reports/<id>/remove | /dismiss   (unchanged, teammate-owned contract)
Action (form):  POST /admin/reports/<id>/remove | /dismiss       (JS-off fallback, US-45)
"""
import os

from app.db import get_db
from tests.conftest import seed_account, seed_listing, seed_report, login_session

ADMIN_ID = 1
STUDENT_ID = 2
LISTING_ID = 1
PENDING_REPORT = 1
RESOLVED_REPORT = 2

ADMIN_JS_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    'app', 'static', 'js', 'admin.js',
)


def _seed(app, listing_status='active'):
    """Admin + reporter + one PENDING and one RESOLVED report on one listing."""
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
        seed_account(db, STUDENT_ID, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID,
                     title='Casio Calculator', status=listing_status)
        seed_report(db, PENDING_REPORT, listing_id=LISTING_ID,
                    reporter_id=STUDENT_ID, reason='Spam',
                    description='Looks like a scam', status='PENDING')
        seed_report(db, RESOLVED_REPORT, listing_id=LISTING_ID,
                    reporter_id=STUDENT_ID, reason='Fraud',
                    description='Already handled', status='RESOLVED')


def _report_status(app, report_id):
    with app.app_context():
        return get_db().execute(
            'SELECT status FROM reports WHERE id = ?', (report_id,)
        ).fetchone()['status']


def _listing_status(app, listing_id):
    with app.app_context():
        return get_db().execute(
            'SELECT status FROM listings WHERE id = ?', (listing_id,)
        ).fetchone()['status']


def _html(client, path):
    resp = client.get(path)
    return resp.status_code, resp.get_data(as_text=True)


# ---------------------------------------------------------------------------
# AC1 — every report shown with all required fields
# ---------------------------------------------------------------------------

def test_us45_ac1_reports_screen_lists_all_fields(client, app):
    """AC1: listing title, reporter, reason, description, date and status."""
    _seed(app)
    login_session(client, ADMIN_ID)

    status, body = _html(client, '/admin/reports')
    assert status == 200
    # Both reports rendered server-side (works with JS disabled).
    assert body.count('data-report-row') == 2
    assert 'Casio Calculator' in body      # listing title
    assert 'Alice Tan' in body             # reporter name
    assert 'Spam' in body                  # reason
    assert 'Looks like a scam' in body     # description
    assert 'PENDING' in body               # status
    # A submission date column is present for the row.
    assert 'report-submitted' in body


# ---------------------------------------------------------------------------
# AC2 — Delete Listing removes the listing + resolves (plain-form fallback)
# ---------------------------------------------------------------------------

def test_us45_ac2_delete_removes_listing_and_resolves(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/reports/{PENDING_REPORT}/remove')
    # Fallback redirects back to the screen (progressive enhancement).
    assert resp.status_code == 302
    assert resp.headers['Location'].endswith('/admin/reports')
    assert _listing_status(app, LISTING_ID) == 'removed'      # gone from public view
    assert _report_status(app, PENDING_REPORT) == 'RESOLVED'  # status updated


def test_us45_ac2_removed_listing_hidden_from_public_browse(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)
    client.post(f'/admin/reports/{PENDING_REPORT}/remove')

    resp = client.get('/api/listings')  # active-only
    ids = [item['id'] for item in resp.get_json()]
    assert LISTING_ID not in ids


# ---------------------------------------------------------------------------
# AC3 — Dismiss resolves the report, leaves the listing visible
# ---------------------------------------------------------------------------

def test_us45_ac3_dismiss_resolves_but_keeps_listing(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/reports/{PENDING_REPORT}/dismiss')
    assert resp.status_code == 302
    assert _report_status(app, PENDING_REPORT) == 'RESOLVED'
    assert _listing_status(app, LISTING_ID) == 'active'  # still publicly visible

    ids = [item['id'] for item in client.get('/api/listings').get_json()]
    assert LISTING_ID in ids


# ---------------------------------------------------------------------------
# AC4 — action controls on PENDING reports only
# ---------------------------------------------------------------------------

def test_us45_ac4_controls_only_on_pending_reports(client, app):
    _seed(app)
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/reports')
    # The PENDING report exposes both action endpoints...
    assert f'/api/admin/reports/{PENDING_REPORT}/remove' in body
    assert f'/api/admin/reports/{PENDING_REPORT}/dismiss' in body
    # ...the RESOLVED report exposes none.
    assert f'/api/admin/reports/{RESOLVED_REPORT}/remove' not in body
    assert f'/api/admin/reports/{RESOLVED_REPORT}/dismiss' not in body
    assert f'/admin/reports/{RESOLVED_REPORT}/remove' not in body


# ---------------------------------------------------------------------------
# AC5 — Delete is gated by a confirmation prompt; declining sends no request
# ---------------------------------------------------------------------------

def test_us45_ac5_delete_button_is_confirm_gated_not_a_submit(client, app):
    """The destructive Delete control cannot fire a request without the script.

    A browser dialog cannot be driven here (no live browser), so we assert the
    verifiable facts: the enhanced Delete button is type="button" (not a submit,
    so JS-off it does nothing), it is flagged destructive, and it carries the
    confirm message. The dialog itself is checked in the Selenium suite.
    """
    _seed(app)
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/reports')
    # The Delete control block: type=button + destructive + confirm text.
    assert 'js-admin-action' in body
    assert 'data-destructive="true"' in body
    assert 'data-confirm=' in body
    # It is NOT a submit button in the enhanced layer.
    assert 'type="button"' in body


def test_us45_ac5_confirmation_gate_has_early_return_in_js():
    """The single shared gate declines before dispatching (source-level check)."""
    with open(ADMIN_JS_PATH, encoding='utf-8') as handle:
        source = handle.read()
    # One shared gate...
    assert source.count('function confirmAction') == 1
    # ...and the destructive branch returns BEFORE the request is dispatched.
    gate_call = source.index('if (!confirmAction(message))')
    early_return = source.index('return;', gate_call)
    dispatch_call = source.index('await dispatch(url)')
    assert gate_call < early_return < dispatch_call, \
        'confirm must early-return before any request'


# ---------------------------------------------------------------------------
# AC6 — empty state text exact; failures are visible, never silent
# ---------------------------------------------------------------------------

def test_us45_ac6_empty_state_exact_message(client, app):
    with app.app_context():
        seed_account(get_db(), ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
    login_session(client, ADMIN_ID)

    _status, body = _html(client, '/admin/reports')
    assert 'No reports to review.' in body
    assert 'data-report-row' not in body


def test_us45_ac6_error_region_present_for_failed_requests(client, app):
    """A dedicated visible error region exists so a failure is never silent."""
    _seed(app)
    login_session(client, ADMIN_ID)
    _status, body = _html(client, '/admin/reports')
    assert 'id="admin-error"' in body


# ---------------------------------------------------------------------------
# Forced failure — the view/state is NEVER changed when the action fails
# ---------------------------------------------------------------------------

def test_us45_forced_failure_leaves_state_unchanged(client, app):
    """Removing an already-RESOLVED report fails and changes nothing.

    The fallback route must not claim success: it flashes an error and leaves
    both the report and its listing exactly as they were.
    """
    _seed(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/admin/reports/{RESOLVED_REPORT}/remove',
                       follow_redirects=True)
    body = resp.get_data(as_text=True)
    # Error surfaced to the admin.
    assert 'Report has already been resolved.' in body
    # Nothing mutated.
    assert _report_status(app, RESOLVED_REPORT) == 'RESOLVED'
    assert _listing_status(app, LISTING_ID) == 'active'


def test_us45_js_updates_view_only_after_success():
    """Source-level guarantee that the DOM is mutated only on a successful response."""
    with open(ADMIN_JS_PATH, encoding='utf-8') as handle:
        source = handle.read()
    # The failure branch shows an error and returns before any apply*Success().
    assert 'if (!result.ok)' in source
    fail_branch = source.index('if (!result.ok)')
    apply_call = source.index('applyReportSuccess(reportRow)')
    assert fail_branch < apply_call
    # applyReportSuccess is only reached on the success path (after the guard).
    guard_return = source.index('return;', fail_branch)
    assert guard_return < apply_call


# ---------------------------------------------------------------------------
# AC7 — access control on the route (screen + both action endpoints)
# ---------------------------------------------------------------------------

def test_us45_ac7_non_admin_denied_screen(client, app):
    _seed(app)
    login_session(client, STUDENT_ID)
    assert client.get('/admin/reports').status_code == 403


def test_us45_ac7_unauthenticated_redirected_from_screen(client, app):
    _seed(app)
    resp = client.get('/admin/reports')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']


def test_us45_ac7_non_admin_cannot_act_and_state_unchanged(client, app):
    """A non-admin hitting each action endpoint directly is refused; no state changes."""
    _seed(app)
    login_session(client, STUDENT_ID)

    # Plain-form fallback routes (US-45) — refused with 403.
    assert client.post(f'/admin/reports/{PENDING_REPORT}/remove').status_code == 403
    assert client.post(f'/admin/reports/{PENDING_REPORT}/dismiss').status_code == 403
    # Underlying JSON endpoints — refused with 403 (teammate contract).
    assert client.post(f'/api/admin/reports/{PENDING_REPORT}/remove').status_code == 403
    assert client.post(f'/api/admin/reports/{PENDING_REPORT}/dismiss').status_code == 403
    # Nothing changed.
    assert _report_status(app, PENDING_REPORT) == 'PENDING'
    assert _listing_status(app, LISTING_ID) == 'active'


def test_us45_ac7_unauthenticated_cannot_act(client, app):
    _seed(app)
    # Fallback route redirects an anonymous visitor to /login (no mutation).
    resp = client.post(f'/admin/reports/{PENDING_REPORT}/remove')
    assert resp.status_code == 302
    assert '/login' in resp.headers['Location']
    assert _report_status(app, PENDING_REPORT) == 'PENDING'


# ---------------------------------------------------------------------------
# Markup hooks — a future template edit that drops a hook fails a test here
# ---------------------------------------------------------------------------

def test_us45_markup_hooks_present_for_script(client, app):
    """The DOM contract admin.js relies on must exist in the template."""
    _seed(app)
    login_session(client, ADMIN_ID)
    _status, body = _html(client, '/admin/reports')
    for hook in (
        'data-report-row',
        'class="report-status"',
        'report-actions',
        'js-admin-action',
        'data-action="remove"',
        'data-action="dismiss"',
        'data-url="/api/admin/reports/1/remove"',
        'id="admin-error"',
        'js/admin.js',
    ):
        assert hook in body, f'missing markup hook: {hook}'


def test_us45_noscript_fallback_forms_present(client, app):
    """Every action has a plain-form fallback for the JS-disabled path."""
    _seed(app)
    login_session(client, ADMIN_ID)
    _status, body = _html(client, '/admin/reports')
    assert '<noscript>' in body
    assert f'action="/admin/reports/{PENDING_REPORT}/remove"' in body
    assert f'action="/admin/reports/{PENDING_REPORT}/dismiss"' in body
    assert 'type="submit"' in body  # the fallback IS a real submit
