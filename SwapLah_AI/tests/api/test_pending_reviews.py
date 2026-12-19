"""Page tests — pending reviews list — US-40 (Sprint 4).

Maps to the US-40 wiki ACs:
  AC1  unreviewed ACCEPTED transactions listed (title, other party, date), 200
  AC2  transactions I already reviewed are excluded
  AC3  empty state "You're all caught up — no reviews pending."
  AC4  each entry links to the US-29 review form for that transaction
  AC5  only my own transactions are shown
  AC6  unauthenticated → redirect to /login

Note: every authenticated test seeds its session user first — the app-level
before_request hook clears any session whose user is missing from the DB.
"""
from tests.conftest import (
    seed_user,
    seed_listing,
    seed_transaction,
    seed_review,
    login_session,
)


def _seed_marketplace(app):
    """Users 1-3, listings 1-3 (sellers 2/2/3) — no transactions yet."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_user(db, 3, 'Other Student')
        seed_listing(db, 1, seller_id=2, title='Calculus Textbook')
        seed_listing(db, 2, seller_id=2, title='Lab Coat')
        seed_listing(db, 3, seller_id=3, title='USB-C Hub')


def _page(client):
    return client.get('/reviews/pending')


# ---------------------------------------------------------------------------
# AC1: pending transactions listed with title, other party, date
# ---------------------------------------------------------------------------

def test_us40_ac1_unreviewed_transactions_listed(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1,
                         transaction_date='2026-07-01 10:00:00')
        seed_transaction(db, 2, buyer_id=1, seller_id=2, listing_id=2,
                         transaction_date='2026-07-10 10:00:00')

    resp = _page(auth_client)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert 'Calculus Textbook' in html          # item title
    assert 'Lab Coat' in html
    assert 'Seller' in html                     # other party's display name
    assert '2026-07-01' in html                 # transaction date
    assert 'data-transaction-id="1"' in html
    assert 'data-transaction-id="2"' in html


def test_us40_ac1_newest_transaction_listed_first(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1,
                         transaction_date='2026-07-01 10:00:00')
        seed_transaction(db, 2, buyer_id=1, seller_id=2, listing_id=2,
                         transaction_date='2026-07-10 10:00:00')

    html = _page(auth_client).get_data(as_text=True)
    assert html.index('Lab Coat') < html.index('Calculus Textbook')


def test_us40_seller_side_transaction_also_listed(app, client):
    """A pending review where I was the SELLER counts too (participant)."""
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        seed_transaction(get_db(), 1, buyer_id=1, seller_id=2, listing_id=1)
    login_session(client, 2)

    html = _page(client).get_data(as_text=True)
    assert 'Calculus Textbook' in html
    assert 'Buyer' in html                      # the other party, from seller's view


def test_us40_non_completed_transactions_excluded(auth_client, app):
    """Only ACCEPTED/completed deals await a review — PENDING ones don't."""
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1,
                         status='PENDING')
        seed_transaction(db, 2, buyer_id=1, seller_id=2, listing_id=2,
                         status='completed')    # offers epic's real status value

    html = _page(auth_client).get_data(as_text=True)
    assert 'Calculus Textbook' not in html
    assert 'Lab Coat' in html


# ---------------------------------------------------------------------------
# AC2: reviewed transactions excluded
# ---------------------------------------------------------------------------

def test_us40_ac2_reviewed_transaction_excluded(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1)
        seed_transaction(db, 2, buyer_id=1, seller_id=2, listing_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=5)

    html = _page(auth_client).get_data(as_text=True)
    assert 'Calculus Textbook' not in html      # txn 1 already reviewed by me
    assert 'Lab Coat' in html                   # txn 2 still pending


def test_us40_ac2_other_partys_review_does_not_clear_mine(auth_client, app):
    """The SELLER reviewing txn 1 doesn't remove it from MY pending list —
    pending means *I* haven't reviewed it yet."""
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1)
        seed_review(db, 1, reviewer_id=2, reviewee_id=1, rating=4)

    assert 'Calculus Textbook' in _page(auth_client).get_data(as_text=True)


# ---------------------------------------------------------------------------
# AC3: empty state
# ---------------------------------------------------------------------------

def test_us40_ac3_empty_state_exact_message(auth_client, app):
    _seed_marketplace(app)

    resp = _page(auth_client)
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    assert "You're all caught up — no reviews pending." in html
    assert 'data-transaction-id' not in html    # AC3: no list is shown


def test_us40_ac3_all_reviewed_shows_empty_state(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=5)

    assert "You're all caught up" in _page(auth_client).get_data(as_text=True)


# ---------------------------------------------------------------------------
# AC4: entries link to the US-29 review form for the right transaction
# ---------------------------------------------------------------------------

def test_us40_ac4_entry_links_to_review_form(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        seed_transaction(get_db(), 7, buyer_id=1, seller_id=2, listing_id=1)

    html = _page(auth_client).get_data(as_text=True)
    assert '/transactions/7/review' in html

    # and that link really is the US-29 form for transaction 7
    form = auth_client.get('/transactions/7/review')
    assert form.status_code == 200
    assert b'data-transaction-id="7"' in form.data


# ---------------------------------------------------------------------------
# AC5: only my own transactions
# ---------------------------------------------------------------------------

def test_us40_ac5_other_users_transactions_hidden(auth_client, app):
    _seed_marketplace(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_transaction(db, 1, buyer_id=1, seller_id=2, listing_id=1)   # mine
        seed_transaction(db, 2, buyer_id=3, seller_id=2, listing_id=2)   # user 3's
        seed_transaction(db, 3, buyer_id=2, seller_id=3, listing_id=3)   # 2↔3

    html = _page(auth_client).get_data(as_text=True)
    assert 'Calculus Textbook' in html          # my pending deal
    assert 'Lab Coat' not in html               # not a participant
    assert 'USB-C Hub' not in html              # not a participant


# ---------------------------------------------------------------------------
# AC6: unauthenticated
# ---------------------------------------------------------------------------

def test_us40_ac6_unauthenticated_redirects_to_login(client):
    resp = _page(client)
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()
