"""API tests — US-18 View My Submitted Reports — GET /api/reports/me (AC1-AC6).

Each test seeds its own isolated in-memory DB.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, seed_report, login_session

ALICE = 1
BOB = 2
BOB_LISTING = 10
ALICE_LISTING = 11


def _seed_users_and_listings(db):
    seed_account(db, ALICE, email='alice@mymail.nyp.edu.sg',
                 display_name='Alice', student_id='240001A')
    seed_account(db, BOB, email='bob@mymail.nyp.edu.sg',
                 display_name='Bob', student_id='240002B')
    seed_listing(db, BOB_LISTING, seller_id=BOB, title='Bob Textbook')
    seed_listing(db, ALICE_LISTING, seller_id=ALICE, title='Alice Calculator')


# ---------------------------------------------------------------------------
# AC1 — authenticated user retrieves own reports with required fields
# ---------------------------------------------------------------------------

def test_us18_ac1_user_retrieves_own_reports(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE)
    login_session(client, ALICE)

    resp = client.get('/api/reports/me')
    assert resp.status_code == 200
    body = resp.get_json()
    assert 'reports' in body
    assert len(body['reports']) == 1


def test_us18_ac1_required_fields_present(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE)
    login_session(client, ALICE)

    report = client.get('/api/reports/me').get_json()['reports'][0]
    for field in ('listing_title', 'reason', 'description', 'submitted_at', 'status'):
        assert field in report


# ---------------------------------------------------------------------------
# AC2 — empty state with exact message
# ---------------------------------------------------------------------------

def test_us18_ac2_empty_state(client, app):
    with app.app_context():
        _seed_users_and_listings(get_db())
    login_session(client, ALICE)

    resp = client.get('/api/reports/me')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['message'] == 'You have not submitted any reports.'
    assert body['reports'] == []


# ---------------------------------------------------------------------------
# AC3 — status reflects current value
# ---------------------------------------------------------------------------

def test_us18_ac3_resolved_status_reflected(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE, status='RESOLVED')
    login_session(client, ALICE)
    assert client.get('/api/reports/me').get_json()['reports'][0]['status'] == 'RESOLVED'


def test_us18_ac3_pending_status_reflected(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE, status='PENDING')
    login_session(client, ALICE)
    assert client.get('/api/reports/me').get_json()['reports'][0]['status'] == 'PENDING'


# ---------------------------------------------------------------------------
# AC4 — cross-user isolation
# ---------------------------------------------------------------------------

def test_us18_ac4_other_users_reports_not_returned(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE)     # alice's report
        seed_report(db, 2, ALICE_LISTING, BOB)     # bob's report
    login_session(client, ALICE)

    reports = client.get('/api/reports/me').get_json()['reports']
    assert len(reports) == 1
    assert reports[0]['reporter_id'] == ALICE


# ---------------------------------------------------------------------------
# AC5 — sorted by submitted_at descending
# ---------------------------------------------------------------------------

def test_us18_ac5_reports_sorted_descending(client, app):
    with app.app_context():
        db = get_db()
        _seed_users_and_listings(db)
        seed_report(db, 1, BOB_LISTING, ALICE, submitted_at='2026-06-11 10:00:00')
        seed_report(db, 2, BOB_LISTING, ALICE, submitted_at='2026-06-12 10:00:00')
        seed_report(db, 3, BOB_LISTING, ALICE, submitted_at='2026-06-13 10:00:00')
    login_session(client, ALICE)

    reports = client.get('/api/reports/me').get_json()['reports']
    timestamps = [r['submitted_at'] for r in reports]
    assert timestamps == sorted(timestamps, reverse=True)


# ---------------------------------------------------------------------------
# AC6 — unauthenticated → 401, no report data
# ---------------------------------------------------------------------------

def test_us18_ac6_unauthenticated_returns_401(client):
    resp = client.get('/api/reports/me')
    assert resp.status_code == 401


def test_us18_ac6_no_report_data_when_unauthenticated(client):
    resp = client.get('/api/reports/me')
    body = resp.get_json() or {}
    assert 'reports' not in body
