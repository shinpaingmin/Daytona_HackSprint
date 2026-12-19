"""API tests — Admin Restore Removed Listing — US-28 (AC1-AC7).

GET /api/admin/listings/removed lists soft-deleted listings; POST
/api/admin/listings/<id>/restore restores one. 'Removed' means soft-deleted via
US-26/US-36 (is_deleted=1, status='deleted'). Access control mirrors the admin
epic: 401 (empty) when unauthenticated, 403 (JSON) for a non-admin.
Each test seeds its own isolated in-memory DB.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, login_session

ADMIN_ID = 1
STUDENT_ID = 2
LISTING_ID = 1


def _seed_admin_and_seller(db):
    seed_account(db, ADMIN_ID, email='admin@mymail.nyp.edu.sg',
                 display_name='Admin', is_admin=1)
    seed_account(db, STUDENT_ID, email='alice@mymail.nyp.edu.sg',
                 display_name='Alice Tan')


def _seed_removed_listing(db, listing_id=LISTING_ID, title='Casio Calculator',
                          description='A gently used calculator'):
    """Seed a listing in the soft-deleted state (mirrors the DELETE route)."""
    seed_listing(db, listing_id, seller_id=STUDENT_ID, title=title,
                 description=description, status='deleted', is_deleted=1)


def _listing(app, listing_id):
    with app.app_context():
        return get_db().execute(
            'SELECT * FROM listings WHERE id = ?', (listing_id,)
        ).fetchone()


# ---------------------------------------------------------------------------
# AC1 — removed listings displayed with required fields
# ---------------------------------------------------------------------------

def test_ac1_removed_listings_displayed(client, app):
    """AC1: each removed listing carries title, description, seller, removal date."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/listings/removed')
    assert resp.status_code == 200
    removed = resp.get_json()['removed_listings']
    assert len(removed) == 1
    r = removed[0]
    assert r['title'] == 'Casio Calculator'
    assert r['description'] == 'A gently used calculator'
    assert r['seller_name'] == 'Alice Tan'
    assert r['removed_at'] is not None


def test_ac1_only_removed_listings_shown(client, app):
    """AC1: active listings must not appear in the removed view."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db, 1, title='Deleted Item')
        seed_listing(db, 2, seller_id=STUDENT_ID, title='Active Item')  # active
    login_session(client, ADMIN_ID)

    removed = client.get('/api/admin/listings/removed').get_json()['removed_listings']
    titles = [r['title'] for r in removed]
    assert 'Deleted Item' in titles
    assert 'Active Item' not in titles


# ---------------------------------------------------------------------------
# AC2 — restore clears the soft-delete flags + HTTP 200
# ---------------------------------------------------------------------------

def test_ac2_restore_clears_deleted_flags(client, app):
    """AC2: restore sets is_deleted=0 and status='active', returning 200."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db)
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/listings/{LISTING_ID}/restore')
    assert resp.status_code == 200
    row = _listing(app, LISTING_ID)
    assert row['is_deleted'] == 0
    assert row['status'] == 'active'


# ---------------------------------------------------------------------------
# AC3 — restored listing reappears in the public browse
# ---------------------------------------------------------------------------

def test_ac3_restored_listing_reappears_in_browse(client, app):
    """AC3: after restore the listing is visible again in GET /api/listings."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db, title='Back In Stock')
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/listings/{LISTING_ID}/restore')

    resp = client.get('/api/listings')  # active-only
    assert resp.status_code == 200
    titles = [item['title'] for item in resp.get_json()]
    assert 'Back In Stock' in titles


# ---------------------------------------------------------------------------
# AC4 — non-existent listing -> 404 + exact message
# ---------------------------------------------------------------------------

def test_ac4_nonexistent_returns_404(client, app):
    """AC4: restoring an unknown listing id returns 404 with the exact message."""
    with app.app_context():
        _seed_admin_and_seller(get_db())
    login_session(client, ADMIN_ID)

    resp = client.post('/api/admin/listings/99999/restore')
    assert resp.status_code == 404
    assert resp.get_json()['error'] == 'Listing not found.'


def test_ac4_no_state_change_on_not_found(client, app):
    """AC4: a miss must not touch any real listing."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db)
    login_session(client, ADMIN_ID)

    client.post('/api/admin/listings/99999/restore')
    assert _listing(app, LISTING_ID)['is_deleted'] == 1  # untouched


# ---------------------------------------------------------------------------
# AC5 — already-active listing -> 409 + exact message
# ---------------------------------------------------------------------------

def test_ac5_already_active_returns_409(client, app):
    """AC5: restoring a listing that is not removed returns 409 + exact message."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Active')  # not deleted
    login_session(client, ADMIN_ID)

    resp = client.post(f'/api/admin/listings/{LISTING_ID}/restore')
    assert resp.status_code == 409
    assert resp.get_json()['error'] == 'Listing is already active.'


def test_ac5_no_state_change_when_already_active(client, app):
    """AC5: a 409 restore attempt leaves the active listing unchanged."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        seed_listing(db, LISTING_ID, seller_id=STUDENT_ID, title='Active')
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/listings/{LISTING_ID}/restore')
    row = _listing(app, LISTING_ID)
    assert row['is_deleted'] == 0
    assert row['status'] == 'active'


# ---------------------------------------------------------------------------
# AC6 — empty state when nothing is removed
# ---------------------------------------------------------------------------

def test_ac6_empty_state_when_none_removed(client, app):
    """AC6: with nothing removed, the view returns [] and the empty-state message."""
    with app.app_context():
        _seed_admin_and_seller(get_db())
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/listings/removed')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['removed_listings'] == []
    assert body['message'] == 'No removed listings.'


# ---------------------------------------------------------------------------
# AC7 — non-admin blocked (403); unauthenticated blocked (401)
# ---------------------------------------------------------------------------

def test_ac7_non_admin_view_blocked(client, app):
    """AC7: a non-admin cannot view the removed-listings endpoint (403)."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db)
    login_session(client, STUDENT_ID)

    assert client.get('/api/admin/listings/removed').status_code == 403


def test_ac7_non_admin_restore_blocked(client, app):
    """AC7: a non-admin cannot restore, and the listing stays removed."""
    with app.app_context():
        db = get_db()
        _seed_admin_and_seller(db)
        _seed_removed_listing(db)
    login_session(client, STUDENT_ID)

    resp = client.post(f'/api/admin/listings/{LISTING_ID}/restore')
    assert resp.status_code == 403
    assert _listing(app, LISTING_ID)['is_deleted'] == 1  # unchanged


def test_ac7_unauthenticated_blocked(client):
    """AC7: an anonymous visitor is blocked (401) on both endpoints."""
    assert client.get('/api/admin/listings/removed').status_code == 401
    assert client.post('/api/admin/listings/1/restore').status_code == 401
