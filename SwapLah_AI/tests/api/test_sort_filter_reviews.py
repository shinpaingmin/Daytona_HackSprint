"""API tests — sort/filter query params on GET /api/users/<id>/reviews — US-20."""
import pytest
from tests.conftest import seed_user, seed_transaction, seed_review


def _setup_reviews(app, db):
    """Seed seller 2 with three reviews at distinct timestamps.

    Explicit created_at values avoid the same-second ambiguity that would make
    sort-order assertions non-deterministic.
      oldest = 5★ (Jan), middle = 3★ (Feb), newest = 1★ (Mar)
    """
    seed_user(db, 1, 'Buyer')
    seed_user(db, 2, 'Seller')
    seed_transaction(db, 1, buyer_id=1, seller_id=2)
    seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=5, comment='Excellent',
                created_at='2026-01-01 10:00:00')
    seed_transaction(db, 2, buyer_id=1, seller_id=2)
    seed_review(db, 2, reviewer_id=1, reviewee_id=2, rating=3, comment='OK',
                created_at='2026-02-01 10:00:00')
    seed_transaction(db, 3, buyer_id=1, seller_id=2)
    seed_review(db, 3, reviewer_id=1, reviewee_id=2, rating=1, comment='Poor',
                created_at='2026-03-01 10:00:00')


def test_us20_invalid_sort_value_returns_400(auth_client, app):
    """Invalid ?sort= → 400 (never 500)."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?sort=random')
    assert resp.status_code == 400


def test_us20_invalid_rating_value_returns_400(auth_client, app):
    """Invalid ?rating= → 400."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?rating=bad')
    assert resp.status_code == 400


def test_us20_rating_out_of_range_returns_400(auth_client, app):
    """?rating=0 → 400."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?rating=0')
    assert resp.status_code == 400


def test_us20_filter_by_rating_returns_matching(auth_client, app):
    """?rating=5 → list holds only the 5-star review; headline count stays overall."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?rating=5')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['review_count'] == 3            # overall total, unaffected by filter
    assert len(data['reviews']) == 1            # filtered list
    assert data['reviews'][0]['rating'] == 5


def test_us20_average_reflects_all_reviews_under_filter(auth_client, app):
    """Headline average is the overall average, NOT the filtered subset's.

    Setup seeds ratings 5, 3, 1 (overall average 3.0). Filtering to 5-star
    must not inflate the seller's headline average to 5.0.
    """
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?rating=5')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['average_rating'] == 3.0
    assert data['review_count'] == 3
    assert len(data['reviews']) == 1


def test_us20_no_matching_reviews_returns_empty_list(auth_client, app):
    """No matches → 200 with empty array (not 404)."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?rating=2')
    assert resp.status_code == 200
    assert resp.get_json()['reviews'] == []


def test_us20_sort_newest_first(auth_client, app):
    """?sort=newest → most recently created review is first."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?sort=newest')
    assert resp.status_code == 200
    reviews = resp.get_json()['reviews']
    # Reviews seeded in order 5★, 3★, 1★ — newest = last inserted = 1★
    assert reviews[0]['rating'] == 1


def test_us20_sort_oldest_first(auth_client, app):
    """?sort=oldest → oldest created review is first."""
    with app.app_context():
        from app.db import get_db
        _setup_reviews(app, get_db())

    resp = auth_client.get('/api/users/2/reviews?sort=oldest')
    assert resp.status_code == 200
    reviews = resp.get_json()['reviews']
    assert reviews[0]['rating'] == 5


def test_us20_combined_sort_and_filter(auth_client, app):
    """sort + rating combined → only matching reviews in correct order."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        dates = ['2026-01-01 10:00:00', '2026-02-01 10:00:00', '2026-03-01 10:00:00']
        for i, (rating, dt) in enumerate(zip([3, 3, 5], dates), start=1):
            seed_transaction(db, i, buyer_id=1, seller_id=2)
            seed_review(db, i, reviewer_id=1, reviewee_id=2, rating=rating,
                        created_at=dt)

    resp = auth_client.get('/api/users/2/reviews?sort=oldest&rating=3')
    assert resp.status_code == 200
    data = resp.get_json()
    assert data['review_count'] == 3            # overall total
    assert len(data['reviews']) == 2            # two 3-star reviews match
    assert all(r['rating'] == 3 for r in data['reviews'])
