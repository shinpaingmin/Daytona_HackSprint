"""API tests — Admin Dashboard Overview — US-25 (AC1-AC6).

GET /api/admin/dashboard returns live marketplace stats plus the 5 most recent
PENDING reports. Access control mirrors the rest of the admin epic:
401 (empty body) when unauthenticated, 403 (JSON) for a non-admin.
Each test seeds its own isolated in-memory DB.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, seed_report, login_session

ADMIN_ID = 1
STUDENT_ID = 2
OTHER_STUDENT_ID = 3
LISTING_ID = 1
EMPTY_MESSAGE = 'No activity to report.'


def _seed_admin(db):
    seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                 display_name='Admin', is_admin=1)


def _seed_full_scenario(app):
    """Admin + 2 students (one suspended), a listing, and 2 pending / 1 resolved reports."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice Tan')
        seed_account(db, OTHER_STUDENT_ID, email='bob@mymail.nyp.edu.sg',
                     display_name='Bob Lim', account_status='suspended')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Casio Calculator')
        seed_report(db, 1, LISTING_ID, STUDENT_ID, reason='Spam',
                    status='PENDING')
        seed_report(db, 2, LISTING_ID, STUDENT_ID, reason='Offensive',
                    status='PENDING')
        seed_report(db, 3, LISTING_ID, STUDENT_ID, reason='Duplicate',
                    status='RESOLVED')


# ---------------------------------------------------------------------------
# AC1 — HTTP 200 with the five live marketplace counts
# ---------------------------------------------------------------------------

def test_ac1_dashboard_returns_all_counts(client, app):
    """AC1: 200 + pending/resolved reports, active/suspended users, active listings."""
    _seed_full_scenario(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/dashboard')
    assert resp.status_code == 200
    stats = resp.get_json()['stats']
    assert stats['pending_reports'] == 2
    assert stats['resolved_reports'] == 1
    assert stats['active_users'] == 1      # Alice only (Bob suspended, admin excluded)
    assert stats['suspended_users'] == 1   # Bob
    assert stats['active_listings'] == 1


def test_ac1_active_listings_excludes_removed_and_deleted(client, app):
    """AC1: active-listings count excludes admin-removed and soft-deleted rows."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, 1, seller_id=STUDENT_ID, title='Live', status='active')
        seed_listing(db, 2, seller_id=STUDENT_ID, title='Removed', status='removed')
        seed_listing(db, 3, seller_id=STUDENT_ID, title='Deleted', is_deleted=1)
    login_session(client, ADMIN_ID)

    stats = client.get('/api/admin/dashboard').get_json()['stats']
    assert stats['active_listings'] == 1   # only the 'Live' listing


# ---------------------------------------------------------------------------
# AC2 — 5 most recent pending reports, newest first, with required fields
# ---------------------------------------------------------------------------

def test_ac2_recent_reports_fields(client, app):
    """AC2: each recent report carries listing title, reporter name, reason, date."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Casio Calculator')
        seed_report(db, 1, LISTING_ID, STUDENT_ID, reason='Spam',
                    submitted_at='2026-06-11 10:00:00')
    login_session(client, ADMIN_ID)

    recent = client.get('/api/admin/dashboard').get_json()['recent_reports']
    assert len(recent) == 1
    r = recent[0]
    assert r['listing_title'] == 'Casio Calculator'
    assert r['reporter_name'] == 'Alice Tan'
    assert r['reason'] == 'Spam'
    assert r['submitted_at'] == '2026-06-11 10:00:00'


def test_ac2_recent_reports_limited_to_5_newest_first(client, app):
    """AC2: only the 5 most recent PENDING reports, sorted newest first."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Item')
        # 7 pending reports on consecutive days (id 1 = oldest .. id 7 = newest)
        for i in range(1, 8):
            seed_report(db, i, LISTING_ID, STUDENT_ID, reason=f'R{i}',
                        submitted_at=f'2026-06-{10 + i:02d} 09:00:00')
    login_session(client, ADMIN_ID)

    recent = client.get('/api/admin/dashboard').get_json()['recent_reports']
    assert len(recent) == 5
    dates = [r['submitted_at'] for r in recent]
    assert dates == sorted(dates, reverse=True)
    # Newest (day 17) present, oldest two (days 11-12) dropped.
    assert recent[0]['submitted_at'] == '2026-06-17 09:00:00'
    assert '2026-06-11 09:00:00' not in dates


def test_ac2_resolved_reports_excluded(client, app):
    """AC2: resolved reports never appear in the recent-pending section."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Item')
        seed_report(db, 1, LISTING_ID, STUDENT_ID, status='RESOLVED')
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/dashboard').get_json()
    assert body['recent_reports'] == []


# ---------------------------------------------------------------------------
# AC3 — empty state message when there are no pending reports
# ---------------------------------------------------------------------------

def test_ac3_empty_state_message(client, app):
    """AC3: exact 'No activity to report.' string when no pending reports exist."""
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/dashboard')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['recent_reports'] == []
    assert body['message'] == EMPTY_MESSAGE


def test_ac3_message_absent_when_reports_exist(client, app):
    """AC3: the empty-state message is omitted once a pending report exists."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Item')
        seed_report(db, 1, LISTING_ID, STUDENT_ID, status='PENDING')
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/dashboard').get_json()
    assert 'message' not in body


# ---------------------------------------------------------------------------
# AC4 — counts read live from the DB on every request (no caching)
# ---------------------------------------------------------------------------

def test_ac4_counts_update_live_between_requests(client, app):
    """AC4: a report inserted between two requests is reflected immediately."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Item')
    login_session(client, ADMIN_ID)

    first = client.get('/api/admin/dashboard').get_json()['stats']
    assert first['pending_reports'] == 0

    with app.app_context():
        seed_report(get_db(), 1, LISTING_ID, STUDENT_ID, status='PENDING')

    second = client.get('/api/admin/dashboard').get_json()['stats']
    assert second['pending_reports'] == 1


# ---------------------------------------------------------------------------
# AC5 — non-admin blocked (HTTP 403)
# ---------------------------------------------------------------------------

def test_ac5_non_admin_blocked(client, app):
    """AC5: an authenticated non-admin gets 403, enforced server-side."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        seed_account(db, STUDENT_ID, display_name='Alice Tan')
    login_session(client, STUDENT_ID)

    resp = client.get('/api/admin/dashboard')
    assert resp.status_code == 403


# ---------------------------------------------------------------------------
# AC6 — unauthenticated blocked (HTTP 401)
# ---------------------------------------------------------------------------

def test_ac6_unauthenticated_blocked(client):
    """AC6: an anonymous visitor gets 401 (no session set)."""
    resp = client.get('/api/admin/dashboard')
    assert resp.status_code == 401
