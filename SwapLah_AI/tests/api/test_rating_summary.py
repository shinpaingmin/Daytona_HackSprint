"""Page tests — seller profile rating summary — US-49 (Sprint 5).

US-49 formalises the profile rating summary delivered under US-09/US-10:
  AC1  average shown 1.0–5.0 to one decimal place, page 200
  AC2  ratings 4, 3, 5 → 4.0
  AC3  total review count displayed (7 reviews → "7")
  AC4  5, 4, 4 → 4.3 (never 4.33/4.333)
  AC5  no reviews → "N/A" and count 0
  AC6  summary updates after a new review is submitted
  AC7  unauthenticated → redirect to login, no rating data

Note: every authenticated test seeds its session user first — the app-level
before_request hook clears any session whose user is missing from the DB.
"""
import re

from tests.conftest import seed_user, seed_transaction, seed_review


def _seed_ratings(app, ratings):
    """Buyer(1) reviews Seller(2) once per rating."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        for i, rating in enumerate(ratings, start=1):
            seed_transaction(db, i, buyer_id=1, seller_id=2)
            seed_review(db, i, reviewer_id=1, reviewee_id=2, rating=rating)


def _profile(client, seller_id=2):
    return client.get(f'/users/{seller_id}/profile')


# ---------------------------------------------------------------------------
# AC1 + AC2: average displayed, 1 dp, correct value
# ---------------------------------------------------------------------------

def test_us49_ac1_ac2_average_displayed_one_dp(auth_client, app):
    _seed_ratings(app, [4, 3, 5])

    resp = _profile(auth_client)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert '4.0' in html                          # AC2: (4+3+5)/3
    assert '/ 5.0' in html                        # AC1: rendered as x.x / 5.0


# ---------------------------------------------------------------------------
# AC3: total review count displayed
# ---------------------------------------------------------------------------

def test_us49_ac3_review_count_displayed(auth_client, app):
    _seed_ratings(app, [5, 4, 3, 5, 4, 3, 5])    # seven reviews

    html = _profile(auth_client).get_data(as_text=True)
    assert '7 reviews' in html


# ---------------------------------------------------------------------------
# AC4: rounding to exactly one decimal place
# ---------------------------------------------------------------------------

def test_us49_ac4_rounded_to_one_dp_not_more(auth_client, app):
    _seed_ratings(app, [5, 4, 4])                 # 13/3 = 4.333…

    html = _profile(auth_client).get_data(as_text=True)
    assert '4.3' in html
    assert '4.33' not in html
    assert not re.search(r'\d\.\d{2,}', html), 'average must be 1 dp'


# ---------------------------------------------------------------------------
# AC5: empty state — N/A and count 0
# ---------------------------------------------------------------------------

def test_us49_ac5_empty_state_na_and_zero_count(auth_client, app):
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')

    resp = _profile(auth_client)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'N/A' in html
    assert '0 reviews' in html                    # the Sprint-5 gap closure


# ---------------------------------------------------------------------------
# AC6: summary updates after a new review is submitted
# ---------------------------------------------------------------------------

def test_us49_ac6_summary_updates_after_new_review(auth_client, app):
    """3 reviews averaging 4.0 + a new 5★ → count 4, average 4.3."""
    _seed_ratings(app, [4, 4, 4])
    with app.app_context():
        from app.db import get_db
        seed_transaction(get_db(), 4, buyer_id=1, seller_id=2)

    before = _profile(auth_client).get_data(as_text=True)
    assert '4.0' in before and '3 reviews' in before

    created = auth_client.post('/api/reviews',
                               json={'transaction_id': 4, 'rating': 5})
    assert created.status_code == 201

    after = _profile(auth_client).get_data(as_text=True)
    assert '4 reviews' in after
    assert '4.3' in after                         # 17/4 = 4.25 → 4.3 half-up


# ---------------------------------------------------------------------------
# AC7: unauthenticated access blocked
# ---------------------------------------------------------------------------

def test_us49_ac7_unauthenticated_redirects_no_data(app, client):
    _seed_ratings(app, [5])

    resp = _profile(client)
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()
    assert b'5.0' not in resp.data                # no rating data leaked
