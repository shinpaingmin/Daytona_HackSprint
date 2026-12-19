"""API tests — US-15 Report Inappropriate Listings — POST /api/reports (AC1-AC7).

Each test seeds its own isolated in-memory DB. Reports use the `reports` table
created by the Admin epic; this epic adds the public submit endpoint.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, login_session

ALICE = 1          # reporter
BOB = 2            # owns the reported listing
ADMIN = 3
BOB_LISTING = 10   # owned by BOB (alice can report it)
ALICE_LISTING = 11  # owned by ALICE (own-listing test)


def _seed(app, with_admin=False):
    with app.app_context():
        db = get_db()
        seed_account(db, ALICE, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice', student_id='240001A')
        seed_account(db, BOB, email='bob@mymail.nyp.edu.sg',
                     display_name='Bob', student_id='240002B')
        if with_admin:
            seed_account(db, ADMIN, email='admin@mymail.nyp.edu.sg',
                         display_name='Admin', is_admin=1, student_id='990001A')
        seed_listing(db, BOB_LISTING, seller_id=BOB, title='Bob Textbook')
        seed_listing(db, ALICE_LISTING, seller_id=ALICE, title='Alice Calculator')


def _valid(listing_id=BOB_LISTING):
    return {'listing_id': listing_id, 'reason': 'Spam',
            'description': 'This listing looks like spam.'}


def _report_count(app):
    with app.app_context():
        return get_db().execute('SELECT COUNT(*) AS c FROM reports').fetchone()['c']


# ---------------------------------------------------------------------------
# AC1 — valid submission → 201, linked to listing, PENDING
# ---------------------------------------------------------------------------

def test_us15_ac1_valid_report_returns_201(client, app):
    _seed(app)
    login_session(client, ALICE)
    resp = client.post('/api/reports', json=_valid())
    assert resp.status_code == 201
    report = resp.get_json()['report']
    assert report['listing_id'] == BOB_LISTING
    assert report['status'] == 'PENDING'


def test_us15_ac1_report_persisted_and_linked(client, app):
    _seed(app)
    login_session(client, ALICE)
    client.post('/api/reports', json=_valid())
    with app.app_context():
        row = get_db().execute(
            'SELECT reporter_id, listing_id FROM reports'
        ).fetchone()
    assert row['reporter_id'] == ALICE
    assert row['listing_id'] == BOB_LISTING


# ---------------------------------------------------------------------------
# AC2 — report appears in the admin queue as PENDING
# ---------------------------------------------------------------------------

def test_us15_ac2_report_appears_in_admin_queue(client, app):
    _seed(app, with_admin=True)
    login_session(client, ALICE)
    client.post('/api/reports', json=_valid())

    login_session(client, ADMIN)  # admin views the queue (Sprint 1 endpoint)
    resp = client.get('/api/admin/reports')
    assert resp.status_code == 200
    reports = resp.get_json()['reports']
    assert len(reports) == 1
    assert reports[0]['listing_title'] == 'Bob Textbook'
    assert reports[0]['reason'] == 'Spam'
    assert reports[0]['status'] == 'PENDING'


# ---------------------------------------------------------------------------
# AC3 — missing required field → 400, no report created
# ---------------------------------------------------------------------------

def test_us15_ac3_missing_reason_returns_400(client, app):
    _seed(app)
    login_session(client, ALICE)
    payload = _valid()
    del payload['reason']
    resp = client.post('/api/reports', json=payload)
    assert resp.status_code == 400
    assert 'reason' in resp.get_json()['error'].lower()


def test_us15_ac3_missing_listing_id_returns_400(client, app):
    _seed(app)
    login_session(client, ALICE)
    resp = client.post('/api/reports', json={'reason': 'Spam', 'description': 'x'})
    assert resp.status_code == 400


def test_us15_ac3_no_report_created_on_validation_failure(client, app):
    _seed(app)
    login_session(client, ALICE)
    payload = _valid()
    del payload['description']
    client.post('/api/reports', json=payload)
    assert _report_count(app) == 0


# ---------------------------------------------------------------------------
# AC4 — non-existent listing → 404 with exact message
# ---------------------------------------------------------------------------

def test_us15_ac4_nonexistent_listing_returns_404(client, app):
    _seed(app)
    login_session(client, ALICE)
    resp = client.post('/api/reports', json=_valid(99999))
    assert resp.status_code == 404
    assert resp.get_json()['error'] == 'Listing not found.'


def test_us15_ac4_no_report_for_nonexistent_listing(client, app):
    _seed(app)
    login_session(client, ALICE)
    client.post('/api/reports', json=_valid(99999))
    assert _report_count(app) == 0


def test_us15_ac4_non_numeric_listing_id_returns_404(client, app):
    """Negative: a non-numeric listing_id is treated as not-found → 404."""
    _seed(app)
    login_session(client, ALICE)
    payload = _valid()
    payload['listing_id'] = 'abc'
    resp = client.post('/api/reports', json=payload)
    assert resp.status_code == 404
    assert resp.get_json()['error'] == 'Listing not found.'


# ---------------------------------------------------------------------------
# AC5 — invalid reason → 400 with exact message
# ---------------------------------------------------------------------------

def test_us15_ac5_invalid_reason_returns_400(client, app):
    _seed(app)
    login_session(client, ALICE)
    payload = _valid()
    payload['reason'] = 'Not on the whitelist'
    resp = client.post('/api/reports', json=payload)
    assert resp.status_code == 400
    assert resp.get_json()['error'] == 'Invalid reason. Please select a valid option.'


# ---------------------------------------------------------------------------
# AC6 — cannot report your own listing → 403 with exact message
# ---------------------------------------------------------------------------

def test_us15_ac6_cannot_report_own_listing(client, app):
    _seed(app)
    login_session(client, ALICE)
    resp = client.post('/api/reports', json=_valid(ALICE_LISTING))
    assert resp.status_code == 403
    assert resp.get_json()['error'] == 'You cannot report your own listing.'


# ---------------------------------------------------------------------------
# AC7 — unauthenticated → 401, no report created
# ---------------------------------------------------------------------------

def test_us15_ac7_unauthenticated_returns_401(client, app):
    _seed(app)
    resp = client.post('/api/reports', json=_valid())
    assert resp.status_code == 401
    assert _report_count(app) == 0
