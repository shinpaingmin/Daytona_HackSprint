"""API tests — GET /api/users/<seller_id>/reviews — US-09.

Every test: ≥1 positive + ≥1 negative path.
Test isolation: each test gets its own in-memory DB via the `app` fixture.
"""
import pytest
from tests.conftest import seed_user, seed_transaction, seed_review


# ---------------------------------------------------------------------------
# Auth guard (AC6)
# ---------------------------------------------------------------------------

def test_us09_ac6_unauthenticated_returns_401(client):
    """AC6: unauthenticated call → 401 with empty body."""
    resp = client.get('/api/users/1/reviews')
    assert resp.status_code == 401
    assert resp.data == b''


# ---------------------------------------------------------------------------
# Seller existence check
# ---------------------------------------------------------------------------

def test_us09_nonexistent_seller_returns_404(auth_client, app):
    """Negative: seller id 999 does not exist → 404."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')

    resp = auth_client.get('/api/users/999/reviews')
    assert resp.status_code == 404


# ---------------------------------------------------------------------------
# AC2: zero reviews
# ---------------------------------------------------------------------------

def test_us09_ac2_empty_state(auth_client, app):
    """AC2: seller has no reviews → average_rating null, count 0, empty list."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')

    resp = auth_client.get('/api/users/2/reviews')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['average_rating'] is None
    assert data['review_count'] == 0
    assert data['reviews'] == []


# ---------------------------------------------------------------------------
# AC1: average + count
# ---------------------------------------------------------------------------

def test_us09_ac1_average_and_count(auth_client, app):
    """AC1: returns average rounded to 1 dp and correct count."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4)
        seed_transaction(db, 2, buyer_id=1, seller_id=2)
        seed_review(db, 2, reviewer_id=1, reviewee_id=2, rating=3)

    resp = auth_client.get('/api/users/2/reviews')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['review_count'] == 2
    assert data['average_rating'] == 3.5


# ---------------------------------------------------------------------------
# AC4: review fields + "No comment." fallback
# ---------------------------------------------------------------------------

def test_us09_ac4_review_fields_present(auth_client, app):
    """AC4: each review has reviewer_name, rating, date, comment."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Alice')
        seed_user(db, 2, 'Bob')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=5, comment='Great!')

    resp = auth_client.get('/api/users/2/reviews')
    review = resp.get_json()['reviews'][0]
    assert review['reviewer_name'] == 'Alice'
    assert review['rating'] == 5
    assert 'date' in review
    assert review['comment'] == 'Great!'


def test_us09_ac4_null_comment_shows_placeholder(auth_client, app):
    """AC4: review with no comment → 'No comment.'"""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=3, comment=None)

    resp = auth_client.get('/api/users/2/reviews')
    review = resp.get_json()['reviews'][0]
    assert review['comment'] == 'No comment.'


# ---------------------------------------------------------------------------
# AC5: average includes all reviews regardless of role
# ---------------------------------------------------------------------------

def test_us09_ac5_all_roles_included(auth_client, app):
    """AC5: buyer-reviews-seller and seller-reviews-buyer both count in avg."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4)
        seed_transaction(db, 2, buyer_id=2, seller_id=1)
        seed_review(db, 2, reviewer_id=2, reviewee_id=1, rating=2)

    # Seller 2 was reviewed with rating 4; check that average = 4.0
    resp = auth_client.get('/api/users/2/reviews')
    assert resp.get_json()['review_count'] == 1
    assert resp.get_json()['average_rating'] == 4.0

    # Buyer 1 was reviewed with rating 2 (by seller acting as reviewer)
    resp2 = auth_client.get('/api/users/1/reviews')
    assert resp2.get_json()['average_rating'] == 2.0


# ---------------------------------------------------------------------------
# AC3: average + count are recomputed on every read (refresh after new review)
# ---------------------------------------------------------------------------

def test_us09_ac3_average_refreshes_after_new_review(auth_client, app):
    """AC3: figures are recomputed on each read, so they refresh once another
    review exists for the seller (no stale/cached average)."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4)

    first = auth_client.get('/api/users/2/reviews').get_json()
    assert first['review_count'] == 1
    assert first['average_rating'] == 4.0

    # A second review appears → re-reading reflects it.
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 2, buyer_id=1, seller_id=2)
        seed_review(db, 2, reviewer_id=1, reviewee_id=2, rating=2)

    second = auth_client.get('/api/users/2/reviews').get_json()
    assert second['review_count'] == 2
    assert second['average_rating'] == 3.0
