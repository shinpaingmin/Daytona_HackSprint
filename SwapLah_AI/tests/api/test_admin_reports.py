"""API tests — Admin Review Reports — US-05 (AC1-AC7).

REST endpoints under /api/admin. Each test seeds its own isolated in-memory DB.
'Remove' integrates with the Listings epic: it sets listings.status='removed',
which the GET /api/listings query (status='active') hides.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, seed_report, login_session

ADMIN_ID = 1
STUDENT_ID = 2
LISTING_ID = 1
REPORT_ID = 1


def _seed_report_scenario(app, listing_status='active', report_status='PENDING'):
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
        seed_account(db, STUDENT_ID, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID,
                     title='Casio Calculator', status=listing_status)
        seed_report(db, REPORT_ID, listing_id=LISTING_ID, reporter_id=STUDENT_ID,
                    reason='Spam', description='Looks like a scam',
                    status=report_status)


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


# ---------------------------------------------------------------------------
# AC1 — all reports displayed with required fields
# ---------------------------------------------------------------------------

def test_us05_ac1_all_reports_listed(client, app):
    """AC1: GET returns each report with listing, reporter, reason, etc."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/reports')
    assert resp.status_code == 200
    reports = resp.get_json()['reports']
    assert len(reports) == 1
    r = reports[0]
    assert r['listing_title'] == 'Casio Calculator'
    assert r['reporter_name'] == 'Alice Tan'
    assert r['reason'] == 'Spam'
    assert r['description'] == 'Looks like a scam'
    assert r['status'] == 'PENDING'


# ---------------------------------------------------------------------------
# AC2 — remove: listing -> 'removed', report -> RESOLVED, HTTP 200
# ---------------------------------------------------------------------------

def test_us05_ac2_remove_sets_removed_and_resolved(client, app):
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    assert resp.status_code == 200
    assert _listing_status(app, LISTING_ID) == 'removed'
    assert _report_status(app, REPORT_ID) == 'RESOLVED'


def test_us05_ac2_remove_missing_report_404(client, app):
    """Negative: removing a non-existent report → 404."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.post('/api/admin/reports/999/remove')
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC3 — removed listing hidden from the public browse/search
# ---------------------------------------------------------------------------

def test_us05_ac3_removed_listing_hidden_from_browse(client, app):
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/reports/{REPORT_ID}/remove')

    resp = client.get('/api/listings')  # active-only
    assert resp.status_code == 200
    ids = [item['id'] for item in resp.get_json()]
    assert LISTING_ID not in ids


# ---------------------------------------------------------------------------
# AC4 — dismiss: report RESOLVED, listing stays active/visible
# ---------------------------------------------------------------------------

def test_us05_ac4_dismiss_resolves_keeps_listing(client, app):
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/reports/{REPORT_ID}/dismiss')
    assert resp.status_code == 200
    assert _report_status(app, REPORT_ID) == 'RESOLVED'
    assert _listing_status(app, LISTING_ID) == 'active'


def test_us05_ac4_dismissed_listing_still_in_browse(client, app):
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/reports/{REPORT_ID}/dismiss')

    resp = client.get('/api/listings')
    ids = [item['id'] for item in resp.get_json()]
    assert LISTING_ID in ids


def test_us05_ac4_dismiss_missing_report_404(client, app):
    """Negative: dismissing a non-existent report → 404."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.post('/api/admin/reports/999/dismiss')
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC5 — empty state when there are no reports
# ---------------------------------------------------------------------------

def test_us05_ac5_empty_reports_list(client, app):
    with app.app_context():
        seed_account(get_db(), ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/reports')
    assert resp.status_code == 200
    assert resp.get_json()['reports'] == []


# ---------------------------------------------------------------------------
# AC6 — non-admin access blocked (HTTP 403)
# ---------------------------------------------------------------------------

def test_us05_ac6_non_admin_list_blocked(client, app):
    _seed_report_scenario(app)
    login_session(client, STUDENT_ID)

    resp = client.get('/api/admin/reports')
    assert resp.status_code == 403


def test_us05_ac6_non_admin_cannot_remove(client, app):
    _seed_report_scenario(app)
    login_session(client, STUDENT_ID)

    resp = client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    assert resp.status_code == 403
    assert _listing_status(app, LISTING_ID) == 'active'  # unchanged


# ---------------------------------------------------------------------------
# AC7 — unauthenticated access blocked (HTTP 401)
# ---------------------------------------------------------------------------

def test_us05_ac7_unauthenticated_blocked(client):
    resp = client.get('/api/admin/reports')
    assert resp.status_code == 401


# ---------------------------------------------------------------------------
# Targeting + state-machine hardening
# ---------------------------------------------------------------------------

def test_us05_remove_targets_only_reported_listing(client, app):
    """Remove flips ONLY the reported listing; other listings stay active."""
    other_listing = 2
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
        seed_account(db, STUDENT_ID, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Reported')
        seed_listing(db, other_listing, seller_id=STUDENT_ID, title='Untouched')
        seed_report(db, REPORT_ID, listing_id=LISTING_ID, reporter_id=STUDENT_ID)
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    assert _listing_status(app, LISTING_ID) == 'removed'
    assert _listing_status(app, other_listing) == 'active'  # sibling untouched


def test_us05_resolved_report_cannot_be_removed_409(client, app):
    """A dismissed (RESOLVED) report cannot later be removed — 409, listing kept."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/reports/{REPORT_ID}/dismiss')  # -> RESOLVED, listing active

    resp = client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    assert resp.status_code == 409
    assert _listing_status(app, LISTING_ID) == 'active'  # not clobbered
    assert _report_status(app, REPORT_ID) == 'RESOLVED'


def test_us05_report_cannot_be_actioned_twice_409(client, app):
    """Removing the same report twice → first 200, second 409."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)

    first = client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    second = client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    assert first.status_code == 200
    assert second.status_code == 409


def test_us05_dismiss_resolved_report_409(client, app):
    """Dismissing an already-resolved report → 409."""
    _seed_report_scenario(app)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/reports/{REPORT_ID}/remove')  # -> RESOLVED

    resp = client.post(f'/api/admin/reports/{REPORT_ID}/dismiss')
    assert resp.status_code == 409
