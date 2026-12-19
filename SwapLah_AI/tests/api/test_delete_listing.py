"""API tests — DELETE /api/listings/<id> — US-26 Delete Own Listing.

Test function names map 1:1 to AC1–AC5 of US-26.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _delete(client, listing_id):
    return client.delete(f'/api/listings/{listing_id}')


# ---------------------------------------------------------------------------
# TC-DEL-001 — AC1: owner deletes own active listing → 200, soft-deleted
# ---------------------------------------------------------------------------

def test_tc_del_001_owner_delete_returns_200_and_soft_deletes(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='For Sale')

    resp = _delete(auth_client, 1)
    assert resp.status_code == 200

    with app.app_context():
        row = get_db().execute(
            'SELECT status FROM listings WHERE id = 1'
        ).fetchone()
    # Row still exists (soft delete) but is no longer active.
    assert row is not None
    assert row['status'] == 'deleted'


# ---------------------------------------------------------------------------
# TC-DEL-002 — AC2: a soft-deleted listing disappears from browse/search
# ---------------------------------------------------------------------------

def test_tc_del_002_deleted_listing_hidden_from_listings(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Doomed Item')
        seed_listing(db, 2, seller_id=1, title='Kept Item')

    assert _delete(auth_client, 1).status_code == 200

    # Browse
    browse = auth_client.get('/api/listings')
    assert [row['id'] for row in browse.get_json()] == [2]

    # Search by the deleted item's title returns nothing
    search = auth_client.get('/api/listings', query_string={'search': 'Doomed'})
    assert search.get_json() == []


# ---------------------------------------------------------------------------
# TC-DEL-003 — AC3: deleting another user's listing → 403, no change
# ---------------------------------------------------------------------------

def test_tc_del_003_deleting_other_users_listing_forbidden(app, client):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'User A')
        seed_user(db, 2, 'User B')
        seed_listing(db, 1, seller_id=2, title='Bob Item')  # owned by User B

    with client.session_transaction() as sess:
        sess['user_id'] = 1  # User A logs in

    resp = _delete(client, 1)
    assert resp.status_code == 403

    with app.app_context():
        status = get_db().execute(
            'SELECT status FROM listings WHERE id = 1'
        ).fetchone()['status']
    assert status == 'active'  # unchanged


# ---------------------------------------------------------------------------
# TC-DEL-004 — AC4: listing id does not exist → 404
# ---------------------------------------------------------------------------

def test_tc_del_004_nonexistent_listing_returns_404(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Owner')

    resp = _delete(auth_client, 9999)
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# TC-DEL-004b — AC4: an already-deleted listing is treated as gone → 404
# ---------------------------------------------------------------------------

def test_tc_del_004b_already_deleted_returns_404(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, status='deleted')

    resp = _delete(auth_client, 1)
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# TC-DEL-005 — AC5: unauthenticated → 401, no change
# ---------------------------------------------------------------------------

def test_tc_del_005_unauthenticated_returns_401(client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Original')

    resp = _delete(client, 1)
    assert resp.status_code == 401
    assert resp.data == b''

    with app.app_context():
        status = get_db().execute(
            'SELECT status FROM listings WHERE id = 1'
        ).fetchone()['status']
    assert status == 'active'  # unchanged
