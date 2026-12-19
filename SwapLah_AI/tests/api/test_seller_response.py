"""API / page tests — seller response to a review — US-39 (Sprint 4).

Maps to the US-39 wiki ACs:
  AC1  reviewed seller posts a response → 201, rendered beneath the review
  AC2  anyone else → 403, nothing created
  AC3  second response to the same review → 409 (+ DB-level UNIQUE proof)
  AC4  empty / whitespace-only text → 400
  AC5  more than 500 characters → 400 (500 exactly is accepted)
  AC6  unauthenticated → 401, nothing created

Note: every authenticated test seeds its session user first — the app-level
before_request hook clears any session whose user is missing from the DB.
"""
import sqlite3

import pytest

from tests.conftest import seed_user, seed_transaction, seed_review, login_session


def _seed_reviewed_pair(app):
    """Buyer(1) reviewed Seller(2) on transaction 1 → review id 1."""
    with app.app_context():
        from app.db import get_db
        db = get_db()
        seed_user(db, 1, 'Buyer')
        seed_user(db, 2, 'Seller')
        seed_transaction(db, 1, buyer_id=1, seller_id=2)
        seed_review(db, 1, reviewer_id=1, reviewee_id=2, rating=4,
                    comment='Item was okay but late.')


def _post_response(client, review_id, payload):
    return client.post(f'/api/reviews/{review_id}/response', json=payload)


def _get_review_json(client, seller_id=2):
    return client.get(f'/api/users/{seller_id}/reviews').get_json()


# ---------------------------------------------------------------------------
# AC1: reviewed seller posts a response
# ---------------------------------------------------------------------------

def test_us39_ac1_seller_posts_response_201(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)                       # the reviewed seller

    resp = _post_response(client, 1, {'response_text': 'Sorry about the delay!'})
    assert resp.status_code == 201
    assert 'success' in resp.get_json()['message'].lower()


def test_us39_ac1_response_in_reviews_json(app, client):
    """The US-09 JSON carries the response beneath its review (additive key)."""
    _seed_reviewed_pair(app)
    login_session(client, 2)
    _post_response(client, 1, {'response_text': 'Sorry about the delay!'})

    body = _get_review_json(client)
    assert body['reviews'][0]['response']['text'] == 'Sorry about the delay!'


def test_us39_ac1_response_rendered_beneath_review_on_profile(app, client):
    """DoD: the response is rendered under its parent review on the profile."""
    _seed_reviewed_pair(app)
    login_session(client, 2)
    _post_response(client, 1, {'response_text': 'Sorry about the delay!'})

    page = client.get('/users/2/profile')
    assert page.status_code == 200
    html = page.get_data(as_text=True)
    assert 'review-response' in html
    assert 'Response from Seller' in html
    assert 'Sorry about the delay!' in html
    # the response block sits after the review comment in document order
    assert html.index('Item was okay but late.') < html.index('Sorry about the delay!')


def test_us39_response_stored_trimmed(app, client):
    """Surrounding whitespace is not stored (mirrors the validator contract)."""
    _seed_reviewed_pair(app)
    login_session(client, 2)
    _post_response(client, 1, {'response_text': '   Thanks!   '})

    assert _get_review_json(client)['reviews'][0]['response']['text'] == 'Thanks!'


def test_us39_unanswered_review_has_null_response(app, client):
    """Before any response exists the additive key is present but null."""
    _seed_reviewed_pair(app)
    login_session(client, 2)

    assert _get_review_json(client)['reviews'][0]['response'] is None


# ---------------------------------------------------------------------------
# AC2: only the reviewed seller may respond
# ---------------------------------------------------------------------------

def test_us39_ac2_reviewer_cannot_respond_403(auth_client, app):
    """The buyer who wrote the review (user 1) is not the reviewee → 403."""
    _seed_reviewed_pair(app)

    resp = _post_response(auth_client, 1, {'response_text': 'I disagree!'})
    assert resp.status_code == 403
    assert _get_review_json(auth_client)['reviews'][0]['response'] is None


def test_us39_ac2_third_party_cannot_respond_403(app, client):
    _seed_reviewed_pair(app)
    with app.app_context():
        from app.db import get_db
        seed_user(get_db(), 3, 'Stranger')
    login_session(client, 3)

    resp = _post_response(client, 1, {'response_text': 'Unrelated opinion'})
    assert resp.status_code == 403
    assert _get_review_json(client)['reviews'][0]['response'] is None


# ---------------------------------------------------------------------------
# AC3: one response per review
# ---------------------------------------------------------------------------

def test_us39_ac3_second_response_409(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _post_response(client, 1, {'response_text': 'First'}).status_code == 201

    dup = _post_response(client, 1, {'response_text': 'Second attempt'})
    assert dup.status_code == 409
    assert 'one response' in dup.get_json()['error'].lower()
    # the original response is untouched
    assert _get_review_json(client)['reviews'][0]['response']['text'] == 'First'


def test_us39_ac3_unique_enforced_at_database_level(app):
    """DoD: UNIQUE(review_id) rejects a duplicate even without the route."""
    _seed_reviewed_pair(app)
    with app.app_context():
        from app.db import get_db
        db = get_db()
        db.execute(
            'INSERT INTO review_responses (review_id, responder_id, response_text) '
            "VALUES (1, 2, 'first')"
        )
        db.commit()
        with pytest.raises(sqlite3.IntegrityError):
            db.execute(
                'INSERT INTO review_responses (review_id, responder_id, response_text) '
                "VALUES (1, 2, 'second')"
            )


# ---------------------------------------------------------------------------
# AC4 + AC5: text validation
# ---------------------------------------------------------------------------

def test_us39_ac4_whitespace_only_400(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    resp = _post_response(client, 1, {'response_text': '   \n  '})
    assert resp.status_code == 400
    assert 'error' in resp.get_json()


def test_us39_ac4_missing_field_400(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _post_response(client, 1, {}).status_code == 400
    assert _post_response(client, 1, None).status_code == 400


def test_us39_ac5_over_500_chars_400(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    resp = _post_response(client, 1, {'response_text': 'x' * 501})
    assert resp.status_code == 400
    assert '500' in resp.get_json()['error']


def test_us39_ac5_exactly_500_chars_201(app, client):
    """Boundary: the limit is inclusive."""
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _post_response(client, 1, {'response_text': 'x' * 500}).status_code == 201


# ---------------------------------------------------------------------------
# AC6: unauthenticated
# ---------------------------------------------------------------------------

def test_us39_ac6_unauthenticated_401(app, client):
    _seed_reviewed_pair(app)

    resp = _post_response(client, 1, {'response_text': 'Sneaky response'})
    assert resp.status_code == 401
    # nothing was created — verify as a logged-in user
    login_session(client, 2)
    assert _get_review_json(client)['reviews'][0]['response'] is None


# ---------------------------------------------------------------------------
# Robustness beyond the ACs
# ---------------------------------------------------------------------------

def test_us39_nonexistent_review_404(app, client):
    _seed_reviewed_pair(app)
    login_session(client, 2)
    assert _post_response(client, 999, {'response_text': 'Hello?'}).status_code == 404


def test_us39_respond_form_only_shown_to_reviewed_seller(app, client):
    """The profile page offers the respond form only to the profile owner.

    Matches the form ELEMENT's class attribute — the page's static JS always
    mentions '.respond-form' as a selector, so a bare substring would match
    every profile render.
    """
    _seed_reviewed_pair(app)

    login_session(client, 2)                       # seller sees the form
    assert 'class="respond-form' in client.get('/users/2/profile').get_data(as_text=True)

    login_session(client, 1)                       # visitor does not
    assert 'class="respond-form' not in client.get('/users/2/profile').get_data(as_text=True)
