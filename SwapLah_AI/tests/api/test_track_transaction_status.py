"""API integration tests for US-43: Track Transaction Status.

Covers GET /api/transactions/<id> (single-transaction status view) and the
status-consistency guarantees of the existing GET /api/transactions list
(app/offers/routes.py). Transaction creation itself is exercised already by
US-13/US-23's tests — this file focuses on what's specific to US-43: the
new detail endpoint's authorization, and that no endpoint exists to let a
user directly rewrite a transaction's status.

Every test that needs more than one logged-in role uses independent
app.test_client() instances rather than mixing auth_client_seller/
auth_client_buyer fixtures — those fixtures share one underlying Flask
test client (both wrap the same `client` fixture), so using two of them
together in one test silently makes the second login overwrite the first
(see tests/api/test_reject_offer.py for the original discovery of this).
"""

import pytest
from app.db import get_db
from tests.conftest import seed_user, seed_listing, login_session


# ==============================================================================
# SHARED FIXTURES
# ==============================================================================

@pytest.fixture
def auth_client_buyer(app, client):
    """Authenticated client as buyer (user 1) — only safe to use alone."""
    with client.session_transaction() as sess:
        sess['user_id'] = 1
    return client


@pytest.fixture
def seed_data_txn_status(app):
    """Seed database for US-43 transaction-status tests."""
    with app.app_context():
        db = get_db()

        seed_user(db, 1, display_name='Buyer One',
                  email='buyer1@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='One',
                  contact_number='91234567')
        seed_user(db, 2, display_name='Seller',
                  email='seller@mymail.nyp.edu.sg',
                  first_name='Test', last_name='Seller',
                  contact_number='98765432')
        seed_user(db, 3, display_name='Unrelated User',
                  email='unrelated@mymail.nyp.edu.sg',
                  first_name='Unrelated', last_name='User',
                  contact_number='91111111')

        seed_listing(db, 1, 2, 'Calculus Textbook',
                    'Good condition textbook', 80.0,
                    'Textbooks', 'Good', 'calc.jpg')


def _seller_buyer_clients(app):
    """Two independent, logged-in test clients: seller (2) and buyer (1)."""
    seller_client = app.test_client()
    buyer_client = app.test_client()
    login_session(seller_client, 2)
    login_session(buyer_client, 1)
    return seller_client, buyer_client


def _completed_transaction(seller_client, buyer_client, listing_id=1, price=75.0):
    """Buyer submits + seller accepts a price offer; returns transaction_id."""
    offer = buyer_client.post('/api/offers', json={
        'listing_id': listing_id,
        'offer_type': 'price',
        'proposed_price': price,
    })
    assert offer.status_code == 201, offer.get_json()
    offer_id = offer.get_json()['offer_id']

    accepted = seller_client.put(f'/api/offers/{offer_id}/accept')
    assert accepted.status_code == 200, accepted.get_json()
    return accepted.get_json()['transaction_id']


# ==============================================================================
# AC1: User can view transaction status
# ==============================================================================

class TestUS43AC1ViewTransactionStatus:
    def test_buyer_can_view_transaction_status(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 200
        assert 'status' in response.get_json()

    def test_status_also_visible_in_history_list(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        _completed_transaction(seller_client, buyer_client)

        response = buyer_client.get('/api/transactions')

        assert response.status_code == 200
        assert response.get_json()['transactions'][0]['status'] is not None


# ==============================================================================
# AC2: Transaction status is displayed clearly
# ==============================================================================

class TestUS43AC2StatusDisplayedClearly:
    def test_status_field_present_and_recognisable(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')
        status = response.get_json()['status']

        # Case-insensitive: the model recognises this value as one of the
        # three allowed statuses (see validate_transaction_status).
        assert status.lower() in {'pending', 'completed', 'cancelled'}


# ==============================================================================
# AC3: Newly created transaction has correct initial status
# ==============================================================================

class TestUS43AC3CorrectInitialStatus:
    def test_transaction_created_by_accept_is_completed(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.get_json()['status'] == 'completed'


# ==============================================================================
# AC4/AC5: Status synchronized for both buyer and seller
# ==============================================================================

class TestUS43AC4AC5StatusSynchronized:
    def test_buyer_and_seller_see_identical_status(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        buyer_view = buyer_client.get(f'/api/transactions/{txn_id}')
        seller_view = seller_client.get(f'/api/transactions/{txn_id}')

        assert buyer_view.get_json()['status'] == seller_view.get_json()['status']

    def test_buyer_and_seller_roles_are_tagged_correctly(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        assert buyer_client.get(f'/api/transactions/{txn_id}').get_json()['role'] == 'buyer'
        assert seller_client.get(f'/api/transactions/{txn_id}').get_json()['role'] == 'seller'


# ==============================================================================
# AC6: Users cannot modify transaction status directly
# ==============================================================================

class TestUS43AC6CannotModifyStatusDirectly:
    def test_no_route_accepts_a_direct_status_write(self, app, seed_data_txn_status):
        """No PUT/PATCH/POST route exists for transactions at all — the only
        way a transaction's status ever changes is through accept_offer()'s
        own internal logic. Flask's routing itself prevents direct writes.
        """
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        put_response = buyer_client.put(
            f'/api/transactions/{txn_id}', json={'status': 'cancelled'}
        )
        patch_response = buyer_client.patch(
            f'/api/transactions/{txn_id}', json={'status': 'cancelled'}
        )

        assert put_response.status_code in (404, 405)
        assert patch_response.status_code in (404, 405)

        # Confirm the status genuinely never changed.
        unchanged = buyer_client.get(f'/api/transactions/{txn_id}')
        assert unchanged.get_json()['status'] == 'completed'


# ==============================================================================
# AC7: Only involved users can view transaction status
# ==============================================================================

class TestUS43AC7OnlyInvolvedUsersCanView:
    def test_unrelated_user_gets_404(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        unrelated_client = app.test_client()
        login_session(unrelated_client, 3)

        txn_id = _completed_transaction(seller_client, buyer_client)

        response = unrelated_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code in (403, 404)
        assert 'status' not in (response.get_json() or {})

    def test_nonexistent_transaction_returns_404(
        self, auth_client_buyer, seed_data_txn_status
    ):
        response = auth_client_buyer.get('/api/transactions/99999')
        assert response.status_code == 404


# ==============================================================================
# AC8: Invalid transaction status update is rejected
# ==============================================================================
# No live endpoint in this app accepts a client-supplied status value —
# transactions are only ever finalised internally by accept_offer(), so
# there's no request payload to send an "invalid status value" through.
# The status *model* itself (allowed values + validation) is covered at
# the unit level in tests/unit/test_transaction_status_validator.py,
# ready for reuse if a status-mutation endpoint is ever added.


# ==============================================================================
# AC9: Transaction status remains consistent after refresh
# ==============================================================================

class TestUS43AC9ConsistentAfterRefresh:
    def test_status_matches_database_on_repeated_fetch(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        txn_id = _completed_transaction(seller_client, buyer_client)

        first = buyer_client.get(f'/api/transactions/{txn_id}')
        second = buyer_client.get(f'/api/transactions/{txn_id}')

        assert first.get_json()['status'] == second.get_json()['status']

        with app.app_context():
            db = get_db()
            stored = db.execute(
                'SELECT status FROM transactions WHERE id = ?', (txn_id,)
            ).fetchone()
            assert first.get_json()['status'] == stored['status']


# ==============================================================================
# AC10: Unauthenticated users cannot view transaction status
# ==============================================================================

class TestUS43AC10Unauthenticated:
    def test_unauthenticated_returns_401(self, app, seed_data_txn_status):
        seller_client, buyer_client = _seller_buyer_clients(app)
        anonymous_client = app.test_client()

        txn_id = _completed_transaction(seller_client, buyer_client)

        response = anonymous_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 401
        assert 'status' not in (response.get_json() or {})
