"""API tests — US-36 Soft-Delete Own Listing (AC1-AC5).

US-36 refines US-26's soft delete: a deleted listing is flagged is_deleted=1
with every original column value preserved, stays hidden from buyers, blocks
duplicate deletes, keeps transaction-history references valid, and remains
visible to administrators.

Each test uses its own isolated in-memory DB via the `app` fixture. Test names
map 1:1 to the acceptance criteria of US-36.
"""
from app.db import get_db
from tests.conftest import (
    seed_user, seed_listing, seed_transaction,
    seed_account, login_session,
)


def _delete(client, listing_id):
    return client.delete(f'/api/listings/{listing_id}')


# ---------------------------------------------------------------------------
# AC1 — after soft delete the row is preserved with is_deleted = TRUE and all
#       original data intact
# ---------------------------------------------------------------------------

def test_us36_ac1_soft_delete_sets_flag_and_preserves_data(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(
            db, 1, seller_id=1, title='Physics Textbook',
            description='2nd edition, barely used', price=42.50,
            category='Textbooks', condition='Like New', image='book.jpg',
        )

    assert _delete(auth_client, 1).status_code == 200

    with app.app_context():
        row = get_db().execute('SELECT * FROM listings WHERE id = 1').fetchone()

    # Row still exists and is flagged deleted (AC1).
    assert row is not None
    assert row['is_deleted'] == 1
    # Every original value is preserved (AC1: "all original data is preserved").
    assert row['title'] == 'Physics Textbook'
    assert row['description'] == '2nd edition, barely used'
    assert row['price'] == 42.50
    assert row['category'] == 'Textbooks'
    assert row['condition'] == 'Like New'
    assert row['image'] == 'book.jpg'
    assert row['seller_id'] == 1


# ---------------------------------------------------------------------------
# AC2 — a soft-deleted listing is excluded from all public browse/search/filter
# ---------------------------------------------------------------------------

def test_us36_ac2_deleted_listing_excluded_from_public_results(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Doomed Item', category='Electronics')
        seed_listing(db, 2, seller_id=1, title='Kept Item', category='Electronics')

    assert _delete(auth_client, 1).status_code == 200

    # Plain browse
    browse = auth_client.get('/api/listings')
    assert [row['id'] for row in browse.get_json()] == [2]

    # Search by the deleted title
    search = auth_client.get('/api/listings', query_string={'search': 'Doomed'})
    assert search.get_json() == []

    # Category filter that would otherwise match the deleted item
    filtered = auth_client.get('/api/listings', query_string={'category': 'Electronics'})
    assert [row['id'] for row in filtered.get_json()] == [2]


def test_us36_ac2_pre_deleted_row_never_appears(auth_client, app):
    """A row seeded with is_deleted=1 is hidden even if its status is 'active'."""
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Ghost', status='active', is_deleted=1)
        seed_listing(db, 2, seller_id=1, title='Visible', status='active')

    resp = auth_client.get('/api/listings')
    assert [row['id'] for row in resp.get_json()] == [2]


# ---------------------------------------------------------------------------
# AC3 — a duplicate delete is prevented and returns an appropriate response
# ---------------------------------------------------------------------------

def test_us36_ac3_duplicate_delete_is_prevented(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Owner')
        seed_listing(db, 1, seller_id=1, title='Delete Me')

    assert _delete(auth_client, 1).status_code == 200
    # Second delete is a no-op: the listing is already gone → 404.
    second = _delete(auth_client, 1)
    assert second.status_code == 404

    # The soft-delete flag was set exactly once — no double mutation.
    with app.app_context():
        row = get_db().execute(
            'SELECT is_deleted FROM listings WHERE id = 1'
        ).fetchone()
    assert row['is_deleted'] == 1


# ---------------------------------------------------------------------------
# AC4 — transaction-history references to a deleted listing remain valid
# ---------------------------------------------------------------------------

def test_us36_ac4_transaction_reference_remains_valid(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, 'Seller')
        seed_user(db, 2, 'Buyer')
        seed_listing(db, 1, seller_id=1, title='Sold Item', price=30.0)
        # A transaction that references listing 1 (seed_transaction uses listing_id=1).
        seed_transaction(db, txn_id=1, buyer_id=2, seller_id=1, status='ACCEPTED')

    assert _delete(auth_client, 1).status_code == 200

    with app.app_context():
        # The transaction can still resolve its listing after the soft delete.
        row = get_db().execute(
            'SELECT t.id AS txn_id, l.title, l.price, l.is_deleted '
            'FROM transactions t JOIN listings l ON l.id = t.listing_id '
            'WHERE t.id = 1'
        ).fetchone()

    assert row is not None
    assert row['title'] == 'Sold Item'
    assert row['price'] == 30.0
    assert row['is_deleted'] == 1


# ---------------------------------------------------------------------------
# AC5 — an administrator can still access soft-deleted listing records
# ---------------------------------------------------------------------------

def test_us36_ac5_admin_sees_deleted_listings(client, app):
    with app.app_context():
        db = get_db()
        seed_account(db, 1, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin', is_admin=1)
        seed_account(db, 2, email='seller@mymail.nyp.edu.sg', display_name='Seller')
        seed_listing(db, 1, seller_id=2, title='Deleted Item', is_deleted=1)
        seed_listing(db, 2, seller_id=2, title='Live Item')

    login_session(client, 1)
    resp = client.get('/api/admin/listings')
    assert resp.status_code == 200

    listings = resp.get_json()['listings']
    by_id = {item['id']: item for item in listings}
    # Both the live and the deleted listing are visible to the admin.
    assert set(by_id) == {1, 2}
    assert by_id[1]['is_deleted'] is True
    assert by_id[1]['title'] == 'Deleted Item'
    assert by_id[2]['is_deleted'] is False


def test_us36_ac5_admin_listings_requires_admin(client, app):
    """A non-admin user cannot access the admin listings view (403)."""
    with app.app_context():
        db = get_db()
        seed_account(db, 1, email='student@mymail.nyp.edu.sg', display_name='Student')

    login_session(client, 1)
    resp = client.get('/api/admin/listings')
    assert resp.status_code == 403


def test_us36_ac5_admin_listings_unauthenticated_401(client, app):
    """Unauthenticated access to the admin listings view is rejected (401)."""
    resp = client.get('/api/admin/listings')
    assert resp.status_code == 401
