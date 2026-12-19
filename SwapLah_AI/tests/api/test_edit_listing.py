"""API tests — PUT /api/listings/<id> — US-07 Edit Own Listing.

Test function names map 1:1 to AC1–AC5 of US-07.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


def _put(client, listing_id, payload):
    return client.put(f'/api/listings/{listing_id}', json=payload)


# ---------------------------------------------------------------------------
# TC-EDIT-001 — AC1: owner submits valid updates → 200, changes persisted
# ---------------------------------------------------------------------------

def test_tc_edit_001_owner_valid_update_returns_200(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Old Title', price=10.0)

    resp = _put(auth_client, 1, {'title': 'New Title', 'price': 18.50})
    assert resp.status_code == 200

    with app.app_context():
        row = get_db().execute(
            'SELECT title, price FROM listings WHERE id = 1'
        ).fetchone()
    assert row['title'] == 'New Title'
    assert row['price'] == 18.50


# ---------------------------------------------------------------------------
# TC-EDIT-002 — AC2: a successful edit bumps updated_at
# ---------------------------------------------------------------------------

def test_tc_edit_002_updated_at_changes(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        # seeded created_at/updated_at fixed in the past via seed_listing default
        seed_listing(db, 1, seller_id=1)
        before = db.execute('SELECT updated_at FROM listings WHERE id = 1').fetchone()['updated_at']

    resp = _put(auth_client, 1, {'price': 99})
    assert resp.status_code == 200

    with app.app_context():
        after = get_db().execute(
            'SELECT updated_at FROM listings WHERE id = 1'
        ).fetchone()['updated_at']
    assert after != before
    assert after > before


# ---------------------------------------------------------------------------
# TC-EDIT-003 — AC3: editing another user's listing → 403, no changes
# ---------------------------------------------------------------------------

def test_tc_edit_003_editing_other_users_listing_forbidden(app, client):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'User A')
        seed_user(db, 2, 'User B')
        seed_listing(db, 1, seller_id=2, title='Bob Item')  # owned by User B

    with client.session_transaction() as sess:
        sess['user_id'] = 1  # User A logs in

    resp = _put(client, 1, {'title': 'Hijacked'})
    assert resp.status_code == 403

    with app.app_context():
        title = get_db().execute('SELECT title FROM listings WHERE id = 1').fetchone()['title']
    assert title == 'Bob Item'  # unchanged


# ---------------------------------------------------------------------------
# TC-EDIT-004 — AC4: listing id does not exist → 404
# ---------------------------------------------------------------------------

def test_tc_edit_004_nonexistent_listing_returns_404(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, 'Owner')

    resp = _put(auth_client, 9999, {'title': 'Whatever'})
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# TC-EDIT-005 — AC5: unauthenticated → 401, no changes
# ---------------------------------------------------------------------------

def test_tc_edit_005_unauthenticated_returns_401(client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Original')

    resp = _put(client, 1, {'title': 'Changed'})
    assert resp.status_code == 401
    assert resp.data == b''

    with app.app_context():
        title = get_db().execute('SELECT title FROM listings WHERE id = 1').fetchone()['title']
    assert title == 'Original'


# ---------------------------------------------------------------------------
# Extra: invalid field value on edit → 400 (supports AC1 validation)
# ---------------------------------------------------------------------------

def test_tc_edit_006_invalid_category_returns_400(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1)

    resp = _put(auth_client, 1, {'category': 'NotReal'})
    assert resp.status_code == 400
