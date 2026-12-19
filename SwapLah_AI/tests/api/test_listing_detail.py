"""API tests — GET /api/listings/<id> — US-46 View Listing Details.

Test function names map to AC1–AC4 of US-46.
Each test uses its own in-memory DB via the `app` fixture.
"""
from app.db import get_db
from tests.conftest import seed_user, seed_listing


# ---------------------------------------------------------------------------
# US-46 AC1 — active listing returns full detail + seller info
# ---------------------------------------------------------------------------

def test_tc_detail_001_returns_listing_with_seller(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, display_name='John',
                  email='john@mymail.nyp.edu.sg', contact_number='91234567')
        seed_listing(db, 5, seller_id=1, title='Programming Textbook',
                     description='Like new', price=20.0,
                     category='Textbooks', condition='Like New', image='book.jpg')

    resp = auth_client.get('/api/listings/5')
    assert resp.status_code == 200

    body = resp.get_json()
    assert body['id'] == 5
    assert body['title'] == 'Programming Textbook'
    assert body['description'] == 'Like new'
    assert body['price'] == 20.0
    assert body['category'] == 'Textbooks'
    assert body['condition'] == 'Like New'
    assert body['image'] == 'book.jpg'
    assert body['seller'] == {
        'display_name': 'John',
        'email': 'john@mymail.nyp.edu.sg',
        'contact_number': '91234567',
    }


# ---------------------------------------------------------------------------
# US-46 AC2 — unknown id returns 404 and no listing data
# ---------------------------------------------------------------------------

def test_tc_detail_002_missing_listing_returns_404(auth_client, app):
    with app.app_context():
        seed_user(get_db(), 1, display_name='Seller')

    resp = auth_client.get('/api/listings/999')
    assert resp.status_code == 404
    body = resp.get_json()
    assert body == {'message': 'Listing not found'}


# ---------------------------------------------------------------------------
# US-46 AC3 — soft-deleted listing is treated as not found
# ---------------------------------------------------------------------------

def test_tc_detail_003_soft_deleted_listing_returns_404(auth_client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, display_name='Seller')
        seed_listing(db, 7, seller_id=1, title='Gone', status='deleted')

    resp = auth_client.get('/api/listings/7')
    assert resp.status_code == 404
    assert 'title' not in resp.get_json()


# ---------------------------------------------------------------------------
# US-46 AC4 — unauthenticated request is rejected (no data leaked)
# ---------------------------------------------------------------------------

def test_tc_detail_004_unauthenticated_returns_401(client, app):
    with app.app_context():
        db = get_db()
        seed_user(db, 1, display_name='Seller')
        seed_listing(db, 8, seller_id=1, title='Secret Item')

    resp = client.get('/api/listings/8')
    assert resp.status_code == 401
    assert resp.get_data(as_text=True) == ''
