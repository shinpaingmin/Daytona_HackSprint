"""API / page tests — rating breakdown & review statistics — US-30.

Maps to the US-30 wiki test plan (Sprint 3):
  AC1/AC2  per-tier counts for a known dataset (5,5,4,2)
  AC3      empty state 'No ratings yet.' with no breakdown rendered
  AC4      breakdown updates after a new review is submitted
  AC5      suspended seller's profile returns 404
  AC6      unauthenticated profile request redirects to login

Note: every authenticated test seeds user 1 first — the app-level
before_request hook clears any session whose user is missing from the DB.
"""
from tests.conftest import seed_user, seed_transaction, seed_review


def _seed_reviews(app, ratings):
    """Seed buyer(1), seller(2) and one ACCEPTED transaction + review per rating."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        for i, rating in enumerate(ratings, start=1):
            seed_transaction(db, i, buyer_id=1, seller_id=2)
            seed_review(db, i, reviewer_id=1, reviewee_id=2, rating=rating)


# ---------------------------------------------------------------------------
# AC1 + AC2: per-tier counts for the known dataset 5,5,4,2
# ---------------------------------------------------------------------------

def test_us30_ac2_api_breakdown_counts_for_5_5_4_2(auth_client, app):
    """Ratings 5,5,4,2 → 2×5★, 1×4★, 0×3★, 1×2★, 0×1★ in the JSON API."""
    _seed_reviews(app, [5, 5, 4, 2])

    body = auth_client.get('/api/users/2/reviews').get_json()
    assert body['review_count'] == 4
    assert body['rating_breakdown'] == {'5': 2, '4': 1, '3': 0, '2': 1, '1': 0}


def test_us30_ac1_profile_page_renders_breakdown(auth_client, app):
    """The seller profile page shows the 5→1 breakdown with per-tier counts."""
    _seed_reviews(app, [5, 5, 4, 2])

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 200
    assert b'rating-breakdown' in resp.data
    for star in (5, 4, 3, 2, 1):
        assert f'data-star="{star}"'.encode() in resp.data


def test_us30_breakdown_is_overall_even_when_list_filtered(auth_client, app):
    """?rating= filters the list only; the breakdown stays the overall stats
    (same contract as average/count in US-09 AC1/AC5)."""
    _seed_reviews(app, [5, 5, 4, 2])

    body = auth_client.get('/api/users/2/reviews?rating=4').get_json()
    assert len(body['reviews']) == 1
    assert body['rating_breakdown'] == {'5': 2, '4': 1, '3': 0, '2': 1, '1': 0}


# ---------------------------------------------------------------------------
# AC4: breakdown updates after a new review is submitted
# ---------------------------------------------------------------------------

def test_us30_ac4_breakdown_updates_after_new_review(auth_client, app):
    """4 seeded reviews + 1 new 3★ submit → total 5 and the 3★ tier is 1."""
    _seed_reviews(app, [5, 5, 4, 2])
    with app.app_context():
        from app.db import get_db
        seed_transaction(get_db(), 5, buyer_id=1, seller_id=2)

    before = auth_client.get('/api/users/2/reviews').get_json()
    assert before['review_count'] == 4
    assert before['rating_breakdown']['3'] == 0

    created = auth_client.post('/api/reviews',
                               json={'transaction_id': 5, 'rating': 3})
    assert created.status_code == 201

    after = auth_client.get('/api/users/2/reviews').get_json()
    assert after['review_count'] == 5
    assert after['rating_breakdown']['3'] == 1
    assert after['rating_breakdown']['5'] == 2  # other tiers untouched


# ---------------------------------------------------------------------------
# AC3: empty state — 'No ratings yet.' and no breakdown component
# ---------------------------------------------------------------------------

def test_us30_ac3_empty_state_shows_no_ratings_yet(auth_client, app):
    """Seller with zero reviews → 'No ratings yet.' and no breakdown markup."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 200
    assert b'No ratings yet.' in resp.data
    assert b'rating-breakdown' not in resp.data


# ---------------------------------------------------------------------------
# AC5: suspended seller's profile is not viewable
# ---------------------------------------------------------------------------

def test_us30_ac5_suspended_seller_profile_returns_404(auth_client, app):
    """Admin-suspended seller → 404 with a 'no longer active' message."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        db.execute("UPDATE users SET account_status = 'suspended' WHERE id = 2")
        db.commit()

    resp = auth_client.get('/users/2/profile')
    assert resp.status_code == 404
    assert b'no longer active' in resp.data


def test_us30_ac5_active_seller_profile_still_renders(auth_client, app):
    """Control: an active seller's profile is unaffected by the AC5 check."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')

    assert auth_client.get('/users/2/profile').status_code == 200


# ---------------------------------------------------------------------------
# AC6: unauthenticated access redirects to login
# ---------------------------------------------------------------------------

def test_us30_ac6_unauthenticated_profile_redirects_to_login(client):
    """No session → 3xx redirect to /login, no profile data returned."""
    resp = client.get('/users/2/profile')
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()
