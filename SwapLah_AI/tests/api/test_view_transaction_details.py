"""API integration tests for US-42: View Transaction Details.

GET /api/transactions/<id> already exists (US-43, Sprint 4) and already
satisfies most of this story's acceptance criteria: authorization (AC1,
AC5, AC9), invalid-id handling (AC6), and the fact no mutation route
exists at all (AC7). This file exercises all 10 US-42 ACs explicitly, and
covers what's genuinely new to this story:

  AC2/AC3/AC4: the response now also carries each listing's description,
      condition, and category (not just its title), plus a human-readable
      transaction_type_label ("Price Offer"/"Swap Offer") — see
      _fetch_transaction_by_id() and describe_transaction_type().
  AC10: a transaction's detail remains fully viewable after its listing is
      later edited or soft-deleted — no existing test proved this.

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
def seed_data_us42(app):
    """Seed database for US-42 transaction-detail tests."""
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


def _clients(app):
    """Three independent, logged-in test clients: seller (2), buyer (1), unrelated (3)."""
    seller_client = app.test_client()
    buyer_client = app.test_client()
    unrelated_client = app.test_client()
    login_session(seller_client, 2)
    login_session(buyer_client, 1)
    login_session(unrelated_client, 3)
    return seller_client, buyer_client, unrelated_client


def _completed_price_transaction(seller_client, buyer_client, listing_id=1, price=75.0):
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


def _completed_swap_transaction(seller_client, buyer_client):
    """Buyer swaps listing 2 for listing 1; returns transaction_id."""
    offer = buyer_client.post('/api/offers', json={
        'listing_id': 1,
        'offer_type': 'swap',
        'swap_listing_id': 2,
    })
    assert offer.status_code == 201, offer.get_json()
    offer_id = offer.get_json()['offer_id']

    accepted = seller_client.put(f'/api/offers/{offer_id}/accept')
    assert accepted.status_code == 200, accepted.get_json()
    return accepted.get_json()['transaction_id']


# ==============================================================================
# AC1: User can view details of their completed transaction
# ==============================================================================

class TestUS42AC1ViewTransactionDetails:
    def test_buyer_can_view_own_transaction_detail(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 200
        assert response.get_json()['id'] == txn_id


# ==============================================================================
# AC2: Transaction details are displayed clearly
# ==============================================================================

class TestUS42AC2TransactionDetailsDisplayedClearly:
    def test_response_has_all_required_display_fields(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')
        txn = response.get_json()

        assert txn['listing_title'] == 'Calculus Textbook'
        assert txn['listing_description'] == 'Good condition textbook'
        assert txn['transaction_type_label'] == 'Price Offer'
        assert txn['amount'] == 75.0
        assert txn['buyer_name'] == 'Buyer One'
        assert txn['seller_name'] == 'Seller One'
        assert txn['transaction_date'] is not None
        assert txn['status'] == 'completed'


# ==============================================================================
# AC3: Price transaction details are displayed correctly
# ==============================================================================

class TestUS42AC3PriceTransactionDetails:
    def test_price_transaction_shows_listing_and_price_and_parties(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client, price=42.0)

        response = buyer_client.get(f'/api/transactions/{txn_id}')
        txn = response.get_json()

        assert txn['transaction_type'] == 'sale'
        assert txn['transaction_type_label'] == 'Price Offer'
        assert txn['listing_title'] == 'Calculus Textbook'
        assert txn['amount'] == 42.0
        assert txn['buyer_name'] == 'Buyer One'
        assert txn['seller_name'] == 'Seller One'


# ==============================================================================
# AC4: Swap transaction details are displayed correctly
# ==============================================================================

class TestUS42AC4SwapTransactionDetails:
    def test_swap_transaction_shows_target_and_swapped_listing_and_parties(
        self, app, seed_data_us42
    ):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_swap_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')
        txn = response.get_json()

        assert txn['transaction_type'] == 'swap'
        assert txn['transaction_type_label'] == 'Swap Offer'
        # Target listing (the one being swapped for).
        assert txn['listing_title'] == 'Calculus Textbook'
        assert txn['listing_condition'] == 'Good'
        assert txn['listing_category'] == 'Textbooks'
        # Swapped listing (what the buyer gave up).
        assert txn['swap_listing_title'] == 'Scientific Calculator'
        assert txn['swap_listing_condition'] == 'Like New'
        assert txn['swap_listing_category'] == 'Electronics'
        assert txn['buyer_name'] == 'Buyer One'
        assert txn['seller_name'] == 'Seller One'
        assert txn['transaction_date'] is not None
        assert txn['status'] == 'completed'


# ==============================================================================
# AC5: Transaction details can only be accessed by involved users
# ==============================================================================

class TestUS42AC5OnlyInvolvedUsersCanAccess:
    def test_unrelated_user_cannot_view_details(self, app, seed_data_us42):
        seller_client, buyer_client, unrelated_client = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = unrelated_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code in (403, 404)
        assert 'listing_title' not in (response.get_json() or {})


# ==============================================================================
# AC6: Transaction ID must exist
# ==============================================================================

class TestUS42AC6TransactionIdMustExist:
    def test_invalid_transaction_id_returns_404(self, auth_client_buyer, seed_data_us42):
        response = auth_client_buyer.get('/api/transactions/99999')

        assert response.status_code == 404
        assert 'error' in response.get_json()


# ==============================================================================
# AC7: Completed transaction information cannot be modified
# ==============================================================================

class TestUS42AC7CannotModifyCompletedTransaction:
    def test_put_and_patch_are_rejected(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        put_response = buyer_client.put(
            f'/api/transactions/{txn_id}', json={'amount': 999.0}
        )
        patch_response = buyer_client.patch(
            f'/api/transactions/{txn_id}', json={'amount': 999.0}
        )

        assert put_response.status_code in (404, 405)
        assert patch_response.status_code in (404, 405)

        unchanged = buyer_client.get(f'/api/transactions/{txn_id}')
        assert unchanged.get_json()['amount'] == 75.0


# ==============================================================================
# AC8: Transaction does not expose unrelated private information
# ==============================================================================

class TestUS42AC8NoPrivateInformationExposed:
    def test_no_sensitive_fields_in_response(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = buyer_client.get(f'/api/transactions/{txn_id}')
        txn = response.get_json()

        forbidden_keys = {
            'password_hash', 'buyer_email', 'buyer_contact',
            'seller_email', 'seller_contact', 'is_admin', 'account_status',
            'session', 'is_deleted',
        }
        assert not (forbidden_keys & txn.keys())

    def test_unrelated_user_never_sees_other_users_transaction(self, app, seed_data_us42):
        seller_client, buyer_client, unrelated_client = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = unrelated_client.get(f'/api/transactions/{txn_id}')

        assert response.get_json() == {'error': 'Transaction not found'}


# ==============================================================================
# AC9: Unauthenticated user cannot view transaction details
# ==============================================================================

class TestUS42AC9Unauthenticated:
    def test_unauthenticated_returns_401(self, app, client, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        response = client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 401
        assert 'listing_title' not in (response.get_json() or {})


# ==============================================================================
# AC10: Transaction remains available after listing changes
# ==============================================================================

class TestUS42AC10TransactionSurvivesListingChanges:
    def test_detail_still_viewable_after_listing_edited(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        edit = seller_client.put('/api/listings/1', json={
            'title': 'Edited Title',
            'description': 'Edited description',
            'price': 80.0,
            'category': 'Textbooks',
            'condition': 'Good',
        })
        assert edit.status_code == 200, edit.get_json()

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 200
        # The recorded transaction amount is unaffected by the listing edit.
        assert response.get_json()['amount'] == 75.0

    def test_detail_still_viewable_after_listing_soft_deleted(self, app, seed_data_us42):
        seller_client, buyer_client, _ = _clients(app)
        txn_id = _completed_price_transaction(seller_client, buyer_client)

        delete = seller_client.delete('/api/listings/1')
        assert delete.status_code == 200, delete.get_json()

        response = buyer_client.get(f'/api/transactions/{txn_id}')

        assert response.status_code == 200
        txn = response.get_json()
        assert txn['listing_title'] == 'Calculus Textbook'
        assert txn['amount'] == 75.0
        assert txn['status'] == 'completed'
