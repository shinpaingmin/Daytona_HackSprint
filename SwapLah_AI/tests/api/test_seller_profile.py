"""API / page tests — GET /users/<seller_id>/profile — US-10."""
import pytest
from tests.conftest import seed_user, seed_transaction, seed_review


def test_us10_ac5_unauthenticated_redirects(client):
    """AC5: unauthenticated → redirect to /login (3xx)."""
    resp = client.get('/users/1/profile')
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()


def test_us10_ac1_page_shows_name_average_total_comments(auth_client, app):
    """AC1: authenticated page → 200 with seller name, average, total and comments."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'SellerName')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4, comment='Solid seller')

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 200
    assert b'SellerName' in resp.data        # seller name
    assert b'4.0' in resp.data               # average
    assert b'1 review' in resp.data          # total
    assert b'Solid seller' in resp.data      # comment text


def test_us10_ac2_average_displayed_as_one_dp(auth_client, app):
    """AC2: ratings 4,3,5 → page shows exactly '4.0'."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4)
        seed_transaction(db, 2, buyer_id=1, seller_id=2)
        seed_review(db, 2, reviewer_id=1, reviewee_id=2, rating=3)
        seed_transaction(db, 3, buyer_id=1, seller_id=2)
        seed_review(db, 3, reviewer_id=1, reviewee_id=2, rating=5)

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 200
    assert b'4.0' in resp.data


def test_us10_ac3_no_reviews_shows_na(auth_client, app):
    """AC3: seller with no reviews → 'No reviews yet.' and 'N/A'."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 200
    assert b'No reviews yet.' in resp.data
    assert b'N/A' in resp.data


def test_us10_nonexistent_seller_returns_404(auth_client, app):
    """Negative: seller does not exist → 404."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')

    resp = auth_client.get('/users/9999/profile')
    assert resp.status_code == 404


def test_us10_rating_data_sourced_from_reviews_service(auth_client, app):
    """US-10 item #6: the page's rating data comes from the same reviews logic
    as the US-09 API (shared _rating_summary), so the two agree for one seller."""
    _seed_three_reviews(app)                 # ratings 5,3,1 → overall avg 3.0, count 3

    api = auth_client.get('/api/users/2/reviews').get_json()
    page = auth_client.get('/users/2/profile')
    assert page.status_code == 200
    assert api['average_rating'] == 3.0
    assert api['review_count'] == 3
    assert b'3.0' in page.data               # page shows the same average
    assert b'3 reviews' in page.data         # page shows the same total


def _seed_three_reviews(app):
    """Seed seller 2 with reviews rated 5/3/1 and distinct comments."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        for i, (rating, comment) in enumerate(
                zip([5, 3, 1], ['Excellent', 'Okayish', 'Poor']), start=1):
            seed_transaction(db, i, buyer_id=1, seller_id=2)
            seed_review(db, i, reviewer_id=1, reviewee_id=2, rating=rating,
                        comment=comment)


def test_us10_page_filter_shows_only_matching(auth_client, app):
    """US-20 on the page: ?rating=5 renders only the 5-star review while the
    headline average + count stay overall (not the filtered subset)."""
    _seed_three_reviews(app)

    resp = auth_client.get('/users/2/profile?rating=5')
    assert resp.status_code == 200
    assert b'Excellent' in resp.data        # 5-star review is shown
    assert b'Poor' not in resp.data         # 1-star review filtered out of list
    assert b'3 reviews' in resp.data        # overall count, unaffected by filter
    assert b'3.0' in resp.data              # overall average, not inflated to 5.0


def test_us10_page_filter_no_match_shows_message(auth_client, app):
    """US-20 on the page: a filter matching nothing shows a distinct message,
    not the 'no reviews at all' text, and keeps the headline summary."""
    _seed_three_reviews(app)

    resp = auth_client.get('/users/2/profile?rating=2')
    assert resp.status_code == 200
    assert b'No reviews match the selected filter.' in resp.data
    assert b'No reviews yet.' not in resp.data
    assert b'3 reviews' in resp.data


def test_us10_page_invalid_param_falls_back_to_defaults(auth_client, app):
    """A page must not 400 on a stray query string — invalid params default
    to newest / all ratings and the page still renders."""
    _seed_three_reviews(app)

    resp = auth_client.get('/users/2/profile?sort=bogus&rating=99')
    assert resp.status_code == 200
    assert b'Excellent' in resp.data        # renders all reviews with defaults
    assert b'3 reviews' in resp.data
