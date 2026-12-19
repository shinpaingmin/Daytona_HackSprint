"""API integration tests for US-32: View Transaction History.

GET /api/transactions (US-23) and GET /api/transactions/<id> (US-43) already
implement most of this story's acceptance criteria — this file exercises
all 10 ACs explicitly under the US-32 story, but the ones genuinely NOT
already covered elsewhere are:

  AC3: transactions are returned newest-first (no existing test asserted
       explicit ordering across more than one transaction)
  AC4: a single user's history mixes their buyer-side AND seller-side deals
       together in one list (no existing test used more than one deal per
       user)
  AC5: the empty-state message is sourced from the API response itself
       (build_transaction_history_response), not just template copy

AC1/AC2/AC6/AC7/AC9/AC10 re-verify existing US-23 list behaviour under the
US-32 story; AC8 re-verifies the existing US-43 single-transaction endpoint,
which US-32 reuses as-is for viewing one transaction's full detail.

Every test that needs more than one logged-in role uses independent
app.test_client() instances rather than mixing auth_client_seller/
auth_client_buyer fixtures — those fixtures share one underlying Flask
test client (both wrap the same `client` fixture), so using two of them
together in one test silently makes the second login overwrite the first.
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
def seed_data_us32(app):
    """Seed database for US-32 transaction-history tests."""
    with app.app_context():
        db = get_db()

        seed_user(db, 1, display_name='Buyer One',
                  email='buyer1@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='One',
                  contact_number='91234567')
        seed_user(db, 2, display_name='Seller One',
                  email='seller1@mymail.nyp.edu.sg',
                  first_name='Test', last_name='SellerOne',
                  contact_number='98765432')
        seed_user(db, 3, display_name='Unrelated User',
                  email='unrelated@mymail.nyp.edu.sg',
                  first_name='Unrelated', last_name='User',
                  contact_number='91111111')

        seed_listing(db, 1, 2, 'Calculus Textbook',
                    'Good condition textbook', 80.0,
                    'Textbooks', 'Good', 'calc.jpg')
        seed_listing(db, 2, 1, 'Scientific Calculator',
                    'TI-84 Plus', 50.0,
                    'Electronics', 'Like New', 'calc2.jpg')
        seed_listing(db, 3, 3, 'Desk Lamp',
                    'Adjustable LED lamp', 20.0,
                    'Furniture', 'Good', 'lamp.jpg')
        seed_listing(db, 4, 2, 'Graphing Set',
                    'Compass and protractor set', 15.0,
                    'Stationery', 'Good', 'graphing.jpg')


def _clients(app):
    """Three independent, logged-in test clients: seller (2), buyer (1), unrelated (3)."""
    seller_client = app.test_client()
    buyer_client = app.test_client()
    unrelated_client = app.test_client()
    login_session(seller_client, 2)
    login_session(buyer_client, 1)
    login_session(unrelated_client, 3)
    return seller_client, buyer_client, unrelated_client


def _completed_price_transaction(seller_client, buyer_client, listing_id, price):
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
# AC1: User can view a list of all their past transactions
# ==============================================================================

class TestUS32AC1ViewTransactionList:
    def test_user_sees_own_transactions(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)
        _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = buyer_client.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_transactions'] == 1
        assert len(data['transactions']) == 1


# ==============================================================================
# AC2: Each entry shows listing, deal type, counterparty, date, and status
# ==============================================================================

class TestUS32AC2TransactionDetailsShown:
    def test_transaction_row_has_required_display_fields(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)
        _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = buyer_client.get('/api/transactions')
        txn = response.get_json()['transactions'][0]

        assert txn['listing_title'] == 'Calculus Textbook'
        assert txn['transaction_type'] == 'sale'
        assert txn['seller_name'] == 'Seller One'
        assert txn['transaction_date'] is not None
        assert txn['status'] == 'completed'


# ==============================================================================
# AC3: Transactions are returned newest-first (NEW — genuine gap)
# ==============================================================================

class TestUS32AC3NewestFirstOrdering:
    def test_transactions_sorted_by_date_descending(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)

        first_id = _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)
        second_id = _completed_price_transaction(seller_client, buyer_client, listing_id=4, price=15.0)

        response = buyer_client.get('/api/transactions')
        data = response.get_json()

        assert data['total_transactions'] == 2
        returned_ids = [t['id'] for t in data['transactions']]
        # The later-created transaction (second_id) must appear before the
        # earlier one (first_id) — newest first.
        assert returned_ids.index(second_id) < returned_ids.index(first_id)


# ==============================================================================
# AC4: A user's history mixes buyer-side and seller-side deals (NEW — genuine gap)
# ==============================================================================

class TestUS32AC4MixedBuyerAndSellerRoles:
    def test_history_includes_both_roles_for_same_user(self, app, seed_data_us32):
        """User 1 is the buyer on listing 1 (owned by user 2) and the seller
        on listing 2 (which user 1 owns, bought by user 2) — both deals must
        appear together in user 1's single transaction history.
        """
        seller_client, buyer_client, _ = _clients(app)

        # Deal A: user 1 buys listing 1 from user 2 -> user 1 is buyer.
        deal_a_id = _completed_price_transaction(
            seller_client, buyer_client, listing_id=1, price=75.0
        )

        # Deal B: user 2 buys listing 2 from user 1 -> user 1 is seller.
        deal_b = seller_client.post('/api/offers', json={
            'listing_id': 2,
            'offer_type': 'price',
            'proposed_price': 45.0,
        })
        assert deal_b.status_code == 201, deal_b.get_json()
        deal_b_offer_id = deal_b.get_json()['offer_id']
        deal_b_accept = buyer_client.put(f'/api/offers/{deal_b_offer_id}/accept')
        assert deal_b_accept.status_code == 200, deal_b_accept.get_json()
        deal_b_id = deal_b_accept.get_json()['transaction_id']

        response = buyer_client.get('/api/transactions')
        data = response.get_json()

        assert data['total_transactions'] == 2
        by_id = {t['id']: t for t in data['transactions']}
        assert by_id[deal_a_id]['role'] == 'buyer'
        assert by_id[deal_b_id]['role'] == 'seller'


# ==============================================================================
# AC5: Empty-state message is sourced from the API itself (NEW — genuine gap)
# ==============================================================================

class TestUS32AC5EmptyStateMessage:
    def test_no_transactions_returns_exact_message(self, auth_client_buyer, seed_data_us32):
        response = auth_client_buyer.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_transactions'] == 0
        assert data['transactions'] == []
        assert data['message'] == 'You have no completed transactions yet.'

    def test_non_empty_history_has_no_message_key(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)
        _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = buyer_client.get('/api/transactions')
        data = response.get_json()

        assert 'message' not in data


# ==============================================================================
# AC6: Only the current user's own completed transactions are ever returned
# ==============================================================================

class TestUS32AC6OnlyOwnTransactionsReturned:
    def test_unrelated_user_sees_none_of_this_history(self, app, seed_data_us32):
        seller_client, buyer_client, unrelated_client = _clients(app)
        _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = unrelated_client.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_transactions'] == 0
        assert data['transactions'] == []


# ==============================================================================
# AC7: Unauthenticated users cannot view transaction history
# ==============================================================================

class TestUS32AC7Unauthenticated:
    def test_unauthenticated_returns_401(self, client, seed_data_us32):
        response = client.get('/api/transactions')
        assert response.status_code == 401


# ==============================================================================
# AC8: User can view full details of a specific transaction
# ==============================================================================

class TestUS32AC8ViewSingleTransactionDetail:
    def test_buyer_can_view_transaction_detail(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 200
        detail = response.get_json()
        assert detail['id'] == txn_id
        assert detail['listing_title'] == 'Calculus Textbook'
        assert detail['status'] == 'completed'
        assert detail['role'] == 'buyer'

    def test_unrelated_user_cannot_view_transaction_detail(self, app, seed_data_us32):
        seller_client, buyer_client, unrelated_client = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = unrelated_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 404


# ==============================================================================
# AC9: No private counterparty data is exposed
# ==============================================================================

class TestUS32AC9NoPrivateDataExposed:
    def test_no_sensitive_user_fields_in_history_response(self, app, seed_data_us32):
        seller_client, buyer_client, _ = _clients(app)
        _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        response = buyer_client.get('/api/transactions')
        txn = response.get_json()['transactions'][0]

        forbidden_keys = {
            'password_hash', 'buyer_email', 'buyer_contact',
            'seller_email', 'seller_contact', 'is_admin', 'account_status',
        }
        assert not (forbidden_keys & txn.keys())


# ==============================================================================
# AC10: Only the two involved users can ever see a given transaction
# ==============================================================================

class TestUS32AC10OnlyInvolvedUsersCanView:
    def test_transaction_absent_from_unrelated_users_history_and_detail(
        self, app, seed_data_us32
    ):
        seller_client, buyer_client, unrelated_client = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0)

        list_response = unrelated_client.get('/api/transactions')
        detail_response = unrelated_client.get(f'/api/transactions/{txn_id}')

        assert txn_id not in [t['id'] for t in list_response.get_json()['transactions']]
        assert detail_response.status_code == 404
