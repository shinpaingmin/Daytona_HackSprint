"""API tests — report an inappropriate review — US-50 (Sprint 5).

  AC1  report with valid reason + description → 201, stored PENDING
  AC2  missing/invalid reason or description → 400, nothing created
  AC3  reporting your own review → 403
  AC4  duplicate report of the same review → 409 (+ DB-level UNIQUE proof)
  AC5  reported review stays visible and counted in the average
  AC6  report appears on the admin reports panel (US-45 screen)
  AC7  unauthenticated → 401 on the API; the hosting page redirects to /login

Note: every authenticated test seeds its session user first — the app-level
before_request hook clears any session whose user is missing from the DB.
"""
import sqlite3

import pytest

from tests.conftest import (
    seed_user,
    seed_account,
    seed_transaction,
    seed_review,
    login_session,
)

VALID = {'reason': 'Fake Review', 'description': 'This buyer never met me.'}
_MISSING = object()   # sentinel: "use VALID" (None must mean "no JSON body")


def _seed_reviewed_pair(app):
    """Buyer(1) reviewed Seller(2) on transaction 1 → review id 1."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=2,
                    comment='Terrible experience, avoid!')


def _report(client, review_id=1, payload=_MISSING):
    if payload is _MISSING:
        payload = VALID
    if payload is None:                            # "no JSON body at all"
        return client.post(f'/api/reviews/{review_id}/report')
    return client.post(f'/api/reviews/{review_id}/report', json=payload)


def _report_count(app):
    with app.app_context():
        from app.db import get_db
        return get_db().execute(
            'SELECT COUNT(*) AS n FROM review_reports').fetchone()['n']


# ---------------------------------------------------------------------------
# AC1: report saved as PENDING
# ---------------------------------------------------------------------------

def test_us50_ac1_report_saved_pending_201(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)                       # the reviewed seller reports

    resp = _report(client)
    assert resp.status_code == 201

    with app.app_context():
        from app.db import get_db
        row = get_db().execute('SELECT * FROM review_reports').fetchone()
    assert row['review_id'] == 1
    assert row['reporter_id'] == 2
    assert row['reason'] == 'Fake Review'
    assert row['status'] == 'PENDING'
    assert row['submitted_at'] is not None


def test_us50_ac1_third_party_reader_can_report(app, client):
    """Any logged-in user who didn't write the review may report it."""
    _seed_reviewed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 3, 'Reader')
    login_session(client, 3)

    assert _report(client).status_code == 201


# ---------------------------------------------------------------------------
# AC2: validation — missing/invalid fields, nothing created
# ---------------------------------------------------------------------------

def test_us50_ac2_missing_reason_400(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)

    resp = _report(client, payload={'description': 'no reason picked'})
    assert resp.status_code == 400
    assert 'error' in resp.get_json()
    assert _report_count(app) == 0


def test_us50_ac2_missing_description_400(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)

    for bad in ({'reason': 'Spam'},
                {'reason': 'Spam', 'description': '   '},
                None):
        assert _report(client, payload=bad).status_code == 400
    assert _report_count(app) == 0


def test_us50_ac2_invalid_reason_400(app, client):
    """The reason must come from the dropdown whitelist."""
    _seed_reviewed_pair(app)
    login_session(client, 2)

    resp = _report(client, payload={'reason': 'I just dislike them',
                                    'description': 'meh'})
    assert resp.status_code == 400
    assert _report_count(app) == 0


# ---------------------------------------------------------------------------
# AC3: cannot report your own review
# ---------------------------------------------------------------------------

def test_us50_ac3_author_cannot_report_own_review_403(auth_client, app):
    """User 1 wrote review 1 → their report attempt is refused."""
    _seed_reviewed_pair(app)

    resp = _report(auth_client)
    assert resp.status_code == 403
    assert _report_count(app) == 0


# ---------------------------------------------------------------------------
# AC4: duplicate report blocked (route + database level)
# ---------------------------------------------------------------------------

def test_us50_ac4_duplicate_report_409(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _report(client).status_code == 201

    dup = _report(client, payload={'reason': 'Spam', 'description': 'again'})
    assert dup.status_code == 409
    assert 'already reported' in dup.get_json()['error'].lower()
    assert _report_count(app) == 1                 # original untouched


def test_us50_ac4_two_users_may_report_same_review(app, client):
    """The uniqueness is per (review, reporter) — not per review."""
    _seed_reviewed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 3, 'Reader')

    login_session(client, 2)
    assert _report(client).status_code == 201
    login_session(client, 3)
    assert _report(client).status_code == 201
    assert _report_count(app) == 2


def test_us50_ac4_unique_enforced_at_database_level(app):
    """DoD: UNIQUE(review_id, reporter_id) rejects a duplicate directly."""
    _seed_reviewed_pair(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        db.execute(
            "INSERT INTO review_reports (review_id, reporter_id, reason, description) "
            "VALUES (1, 2, 'Spam', 'first')"
        )
        db.commit()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                "INSERT INTO review_reports (review_id, reporter_id, reason, description) "
                "VALUES (1, 2, 'Spam', 'second')"
            )


# ---------------------------------------------------------------------------
# AC5: reported review remains visible and counted
# ---------------------------------------------------------------------------

def test_us50_ac5_reported_review_still_visible_and_counted(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _report(client).status_code == 201

    body = client.get('/api/users/2/reviews').get_json()
    assert body['review_count'] == 1               # still counted
    assert body['average_rating'] == 2.0           # still in the average
    assert body['reviews'][0]['comment'] == 'Terrible experience, avoid!'

    page = client.get('/users/2/profile').get_data(as_text=True)
    assert 'Terrible experience, avoid!' in page   # still displayed


# ---------------------------------------------------------------------------
# AC6: report visible on the admin reports panel (US-45 screen)
# ---------------------------------------------------------------------------

def test_us50_ac6_report_visible_on_admin_panel(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _report(client).status_code == 201

    with app.app_context():
        from app.db import get_db
        seed_account(get_db(), 9, display_name='Admin', is_admin=1)
    login_session(client, 9)

    page = client.get('/admin/reports')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'review-reports-table' in html
    assert '>#1<' in html                          # review id cell
    assert 'id 2' in html                          # reporter's id
    assert 'Seller' in html                        # reporter display name
    assert 'Fake Review' in html                   # reason
    assert 'This buyer never met me.' in html      # description
    assert 'PENDING' in html                       # status


def test_us50_ac6_admin_panel_empty_state_for_review_reports(app, client):
    with app.app_context():
        from app.db import get_db
        seed_account(get_db(), 9, display_name='Admin', is_admin=1)
    login_session(client, 9)

    html = client.get('/admin/reports').get_data(as_text=True)
    assert 'No reported reviews.' in html


# ---------------------------------------------------------------------------
# AC7: unauthenticated
# ---------------------------------------------------------------------------

def test_us50_ac7_unauthenticated_api_401_nothing_saved(app, client):
    _seed_reviewed_pair(app)

    resp = _report(client)
    assert resp.status_code == 401
    assert _report_count(app) == 0


def test_us50_ac7_hosting_page_redirects_to_login(app, client):
    """The report form lives on the profile page, which redirects when anon."""
    _seed_reviewed_pair(app)

    resp = client.get('/users/2/profile')
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()


# ---------------------------------------------------------------------------
# Robustness beyond the ACs
# ---------------------------------------------------------------------------

def test_us50_nonexistent_review_404(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _report(client, review_id=999).status_code == 404


def test_us50_report_form_hidden_for_own_review(app, client):
    """Profile page renders the report control only for other users' reviews."""
    _seed_reviewed_pair(app)

    login_session(client, 2)                       # seller: not the author
    assert 'class="report-form' in client.get('/users/2/profile').get_data(as_text=True)

    login_session(client, 1)                       # author of the review
    assert 'class="report-form' not in client.get('/users/2/profile').get_data(as_text=True)
