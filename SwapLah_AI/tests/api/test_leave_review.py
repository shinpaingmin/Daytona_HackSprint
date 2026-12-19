"""API tests — POST /api/reviews — US-19 (Sprint 2) / US-29 Leave Reviews.

The submit API was delivered under US-19; the US-29 wiki test plan re-covers
it with AC1–AC7 plus the leave-review form page. TC-REV-001..010 kept their
original Sprint 2 numbering; the US-29 AC mapping is:
  AC1 valid submit → TC-REV-001/002    AC2 not ACCEPTED → TC-REV-003
  AC3 non-participant → TC-REV-004     AC4 invalid rating → TC-REV-005
  AC5 duplicate → TC-REV-006           AC6 unauthenticated → TC-REV-009
  AC7 linked to correct profile → TC-REV-007
(TC-REV-008 average and TC-REV-010 missing-transaction are extra robustness.)
The GET /transactions/<id>/review page tests are at the bottom of this file.
Each test isolates its own in-memory DB via the `app` fixture.
"""
from tests.conftest import seed_user, seed_transaction, seed_review


def _post(client, payload=None):
    if payload is None:
        return client.post('/api/reviews')
    return client.post('/api/reviews', json=payload)


def _seed_pair(app, status='ACCEPTED'):
    """Seed buyer (id 1), seller (id 2) and transaction 1 between them."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2, status=status)


# ---------------------------------------------------------------------------
# TC-REV-001 (AC1): buyer reviews seller on an ACCEPTED transaction -> 201
# ---------------------------------------------------------------------------

def test_tc_rev_001_buyer_reviews_seller(auth_client, app):
    _seed_pair(app)
    resp = _post(auth_client, {'transaction_id': 1, 'rating': 5, 'comment': 'Great seller'})
    assert resp.status_code == 201


# ---------------------------------------------------------------------------
# TC-REV-002 (AC2): seller reviews buyer, comment optional -> 201
# ---------------------------------------------------------------------------

def test_tc_rev_002_seller_reviews_buyer(app, client):
    _seed_pair(app)
    with client.session_transaction() as sess:
        sess['user_id'] = 2  # seller logs in
    resp = _post(client, {'transaction_id': 1, 'rating': 4})  # no comment
    assert resp.status_code == 201


# ---------------------------------------------------------------------------
# Integration (AC1/AC3): the offers epic finalises a deal as status='completed'
# (app/offers/routes.py), NOT 'ACCEPTED'. A 'completed' transaction must be
# reviewable, otherwise no real review could ever be submitted.
# ---------------------------------------------------------------------------

def test_us19_completed_transaction_is_reviewable(auth_client, app):
    """A real accepted-offer transaction (status='completed') is reviewable -> 201."""
    _seed_pair(app, status='completed')
    resp = _post(auth_client, {'transaction_id': 1, 'rating': 5, 'comment': 'Real deal'})
    assert resp.status_code == 201


# ---------------------------------------------------------------------------
# TC-REV-003 (AC3): review only allowed for ACCEPTED transactions -> 400
# ---------------------------------------------------------------------------

def test_tc_rev_003_pending_transaction_rejected(auth_client, app):
    _seed_pair(app, status='PENDING')
    assert _post(auth_client, {'transaction_id': 1, 'rating': 4}).status_code == 400


def test_tc_rev_003_rejected_transaction_rejected(auth_client, app):
    _seed_pair(app, status='REJECTED')
    assert _post(auth_client, {'transaction_id': 1, 'rating': 4}).status_code == 400


# ---------------------------------------------------------------------------
# TC-REV-004 (AC4): only transaction participants can review -> 403
# ---------------------------------------------------------------------------

def test_tc_rev_004_non_participant_forbidden(app, client):
    _seed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 3, 'Stranger')
    with client.session_transaction() as sess:
        sess['user_id'] = 3  # neither buyer nor seller
    assert _post(client, {'transaction_id': 1, 'rating': 5}).status_code == 403


# ---------------------------------------------------------------------------
# TC-REV-005 (AC5): rating must be an integer 1-5; bad input -> 400
# ---------------------------------------------------------------------------

def test_tc_rev_005_rating_zero_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 0}).status_code == 400


def test_tc_rev_005_rating_six_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 6}).status_code == 400


def test_tc_rev_005_rating_float_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 3.5}).status_code == 400


def test_tc_rev_005_rating_bool_invalid(auth_client, app):
    """JSON `true` must not be stored as rating 1."""
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1, 'rating': True}).status_code == 400


def test_tc_rev_005_missing_rating_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1}).status_code == 400


def test_tc_rev_005_missing_transaction_id_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client, {'rating': 4}).status_code == 400


def test_tc_rev_005_no_body_invalid(auth_client, app):
    _seed_pair(app)
    assert _post(auth_client).status_code == 400


def test_tc_rev_005_non_string_comment_invalid(auth_client, app):
    """A non-string comment is rejected with 400 (never a 500 from the DB layer)."""
    _seed_pair(app)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 4,
                               'comment': {'x': 1}}).status_code == 400


# ---------------------------------------------------------------------------
# TC-REV-006 (AC6): duplicate review for the same transaction -> 409
# ---------------------------------------------------------------------------

def test_tc_rev_006_duplicate_review_conflict(auth_client, app):
    _seed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_review(get_db(), 1, reviewer_id=1, reviewee_id=2, rating=4)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 5}).status_code == 409


def test_tc_rev_006_duplicate_race_falls_back_to_409(auth_client, app, monkeypatch):
    """If a concurrent submit slips past the pre-check, the UNIQUE constraint
    still yields 409 (never a 500)."""
    _seed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_review(get_db(), 1, reviewer_id=1, reviewee_id=2, rating=4)
    # Simulate the race: force the pre-check to miss so we exercise the DB backstop.
    import app.reviews.routes as routes_mod
    monkeypatch.setattr(routes_mod, 'check_duplicate_review', lambda *a, **k: False)
    assert _post(auth_client, {'transaction_id': 1, 'rating': 5}).status_code == 409


# ---------------------------------------------------------------------------
# TC-REV-007 (AC7): the submitted review is linked to the correct profile
# ---------------------------------------------------------------------------

def test_tc_rev_007_review_linked_to_correct_profile(auth_client, app):
    _seed_pair(app)
    created = _post(auth_client, {'transaction_id': 1, 'rating': 5, 'comment': 'Linked!'})
    assert created.status_code == 201

    # buyer(1) reviewed seller(2): it shows on seller 2's profile...
    seller = auth_client.get('/api/users/2/reviews').get_json()
    assert seller['review_count'] == 1
    assert seller['reviews'][0]['rating'] == 5
    assert seller['reviews'][0]['comment'] == 'Linked!'

    # ...and NOT on the buyer's own profile.
    buyer = auth_client.get('/api/users/1/reviews').get_json()
    assert buyer['review_count'] == 0


# ---------------------------------------------------------------------------
# TC-REV-008 (AC8): average rating is computed correctly (1 dp) after submits
# ---------------------------------------------------------------------------

def test_tc_rev_008_average_rating_after_submissions(auth_client, app):
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2, status='ACCEPTED')
        seed_transaction(db, 2, buyer_id=1, seller_id=2, status='ACCEPTED')

    assert _post(auth_client, {'transaction_id': 1, 'rating': 4}).status_code == 201
    assert _post(auth_client, {'transaction_id': 2, 'rating': 5}).status_code == 201

    summary = auth_client.get('/api/users/2/reviews').get_json()
    assert summary['review_count'] == 2
    assert summary['average_rating'] == 4.5  # (4 + 5) / 2, one decimal place


def test_tc_rev_008_average_half_up_rounding(auth_client, app):
    """AC8: half-up rounding through submit+GET: [5,4,4] -> 4.3 (not 4.33/4.2)."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        for i in range(1, 4):
            seed_transaction(db, i, buyer_id=1, seller_id=2, status='ACCEPTED')

    for txn, rating in ((1, 5), (2, 4), (3, 4)):
        assert _post(auth_client, {'transaction_id': txn, 'rating': rating}).status_code == 201

    summary = auth_client.get('/api/users/2/reviews').get_json()
    assert summary['review_count'] == 3
    assert summary['average_rating'] == 4.3


# ---------------------------------------------------------------------------
# TC-REV-009 (AC9): unauthenticated submission -> 401 with empty body
# ---------------------------------------------------------------------------

def test_tc_rev_009_unauthenticated_returns_401(client):
    resp = _post(client, {'transaction_id': 1, 'rating': 3})
    assert resp.status_code == 401
    assert resp.data == b''


# ---------------------------------------------------------------------------
# TC-REV-010 (AC10): non-existent transaction -> 404
# ---------------------------------------------------------------------------

def test_comment_over_500_chars_rejected(auth_client, app):
    """Max-length hardening (OWASP sweep): a >500-char comment → 400.

    The length cap itself was added by the security epic; this test pins it
    so the validator line stays covered and the limit stays enforced.
    """
    _seed_pair(app)
    resp = _post(auth_client, {'transaction_id': 1, 'rating': 4,
                               'comment': 'x' * 501})
    assert resp.status_code == 400
    assert '500' in resp.get_json()['error']


def test_tc_rev_010_nonexistent_transaction(auth_client, app):
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 1, 'Buyer')
    assert _post(auth_client, {'transaction_id': 9999, 'rating': 3}).status_code == 404


# ---------------------------------------------------------------------------
# US-29 leave-review form page — GET /transactions/<id>/review
# ---------------------------------------------------------------------------

def test_us29_page_unauthenticated_redirects_to_login(client):
    """Page auth pattern: no session → redirect to /login."""
    resp = client.get('/transactions/1/review')
    assert resp.status_code in (301, 302, 303, 307, 308)
    assert 'login' in resp.headers.get('Location', '').lower()


def test_us29_page_renders_form_for_participant(auth_client, app):
    """Buyer opens the form for their transaction → 200 with star picker,
    the reviewee's name, and the transaction id wired for the POST."""
    _seed_pair(app)
    resp = auth_client.get('/transactions/1/review')
    assert resp.status_code == 200
    assert b'review-form' in resp.data
    assert b'star-5' in resp.data
    assert b'Seller' in resp.data                      # reviewee display name
    assert b'data-transaction-id="1"' in resp.data
    assert b'data-reviewee-id="2"' in resp.data


def test_us29_page_seller_sees_buyer_as_reviewee(app, client):
    """The other party is symmetric: seller reviewing → reviewee is the buyer."""
    _seed_pair(app)
    with client.session_transaction() as sess:
        sess['user_id'] = 2
    resp = client.get('/transactions/1/review')
    assert resp.status_code == 200
    assert b'Buyer' in resp.data
    assert b'data-reviewee-id="1"' in resp.data


def test_us29_page_nonexistent_transaction_404(auth_client, app):
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 1, 'Buyer')
    assert auth_client.get('/transactions/9999/review').status_code == 404


def test_us29_page_non_participant_403(app, client):
    """A stranger cannot even open the form (mirrors the API's AC3)."""
    _seed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 3, 'Stranger')
    with client.session_transaction() as sess:
        sess['user_id'] = 3
    assert client.get('/transactions/1/review').status_code == 403


# ---------------------------------------------------------------------------
# Discoverability: the reviews screens are reachable through normal navigation
# (nav item, transaction rows, listing detail) — not only by typed URLs.
# ---------------------------------------------------------------------------

def test_review_screens_reachable_from_ui(auth_client, app):
    """Nav links /reviews/pending; transaction rows offer Leave Review;
    the listing detail page carries the seller-profile link shell."""
    _seed_pair(app)

    # Nav bar (base.html): any logged-in page shows the Reviews item.
    dashboard = auth_client.get('/dashboard').get_data(as_text=True)
    assert 'href="/reviews/pending"' in dashboard

    # Transaction history: completed rows render a Leave Review link
    # (client-side template — the page ships the gated link markup).
    transactions = auth_client.get('/transactions').get_data(as_text=True)
    assert '/review">Leave Review' in transactions

    # Listing detail: the seller card links to the ratings profile.
    from tests.conftest import seed_listing
    with app.app_context():
        from app.db import get_db
        seed_listing(get_db(), 1, seller_id=2, title='Linked Item')
    detail = auth_client.get('/listings/1').get_data(as_text=True)
    assert 'id="s-profile-link"' in detail
    assert '/profile' in detail
