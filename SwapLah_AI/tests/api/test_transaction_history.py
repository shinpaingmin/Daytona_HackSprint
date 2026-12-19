"""API integration tests for US-23: Create Transaction Record After Accepted Offer.

Transaction creation itself is largely exercised already by US-13's accept-offer
tests (tests/api/test_offers_sprint2.py). This file covers what's specific to
US-23: the swap_listing_id now stored on the transaction (AC2), the new
GET /api/transactions history endpoint (AC3, AC4, AC8, AC9), duplicate
prevention (AC5) and rollback-on-failure (AC6) framed explicitly for this
story, and that pending/rejected offers never create a transaction (AC7).
"""

import pytest
from app.db import get_db
from tests.conftest import seed_user, seed_listing, login_session


# ==============================================================================
# SHARED FIXTURES
# ==============================================================================

@pytest.fixture
def auth_client_seller(app, client):
    """Authenticated client as seller (user 2)."""
    with client.session_transaction() as sess:
        sess['user_id'] = 2
    return client


@pytest.fixture
def auth_client_buyer(app, client):
    """Authenticated client as buyer (user 1)."""
    with client.session_transaction() as sess:
        sess['user_id'] = 1
    return client


@pytest.fixture
def seed_data_us23(app):
    """Seed database for US-23 transaction-history tests."""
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
                  email='buyer2@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='Two',
                  contact_number='91111111')

        seed_listing(db, 1, 2, 'Calculus Textbook',
                    'Good condition textbook', 80.0,
                    'Textbooks', 'Good', 'calc.jpg')
        seed_listing(db, 2, 1, 'Scientific Calculator',
                    'TI-84 Plus', 50.0,
                    'Electronics', 'Like New', 'calc2.jpg')


def _insert_offer(db, listing_id=1, buyer_id=1, offer_type='price',
                   price_offer=75.0, swap_listing_id=None, status='pending'):
    cursor = db.execute(
        """INSERT INTO offers
           (listing_id, buyer_id, offer_type, price_offer, swap_listing_id, status)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (listing_id, buyer_id, offer_type, price_offer, swap_listing_id, status)
    )
    db.commit()
    return cursor.lastrowid


# ==============================================================================
# AC1: Transaction is created for accepted price offer
# ==============================================================================

class TestUS23AC1PriceOfferTransaction:
    def test_transaction_has_correct_fields(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, price_offer=75.0)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')
        assert response.status_code == 200

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()

            assert txn['buyer_id'] == 1
            assert txn['seller_id'] == 2
            assert txn['listing_id'] == 1
            assert txn['offer_id'] == offer_id
            assert txn['amount'] == 75.0
            assert txn['status'] == 'completed'
            assert txn['transaction_date'] is not None


# ==============================================================================
# AC2: Transaction is created for accepted swap offer
# ==============================================================================

class TestUS23AC2SwapOfferTransaction:
    def test_transaction_has_correct_swap_fields(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(
                db, listing_id=1, buyer_id=1,
                offer_type='swap', price_offer=None, swap_listing_id=2
            )

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')
        assert response.status_code == 200

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()

            assert txn['buyer_id'] == 1
            assert txn['seller_id'] == 2
            assert txn['listing_id'] == 1
            assert txn['swap_listing_id'] == 2
            assert txn['offer_id'] == offer_id
            assert txn['transaction_type'] == 'swap'
            assert txn['status'] == 'completed'
            assert txn['transaction_date'] is not None


# ==============================================================================
# AC3: Buyer can see completed transaction
# ==============================================================================

class TestUS23AC3BuyerSeesTransaction:
    def test_buyer_sees_transaction_in_history(self, app, seed_data_us23):
        seller_client = app.test_client()
        buyer_client = app.test_client()
        login_session(seller_client, 2)
        login_session(buyer_client, 1)

        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        accept_response = seller_client.put(f'/api/offers/{offer_id}/accept')
        assert accept_response.status_code == 200

        response = buyer_client.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        matching = [t for t in data['transactions'] if t['accepted_offer_id'] == offer_id]
        assert len(matching) == 1
        assert matching[0]['role'] == 'buyer'


# ==============================================================================
# AC4: Seller can see completed transaction
# ==============================================================================

class TestUS23AC4SellerSeesTransaction:
    def test_seller_sees_transaction_in_history(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        response = auth_client_seller.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        matching = [t for t in data['transactions'] if t['accepted_offer_id'] == offer_id]
        assert len(matching) == 1
        assert matching[0]['role'] == 'seller'

    def test_unauthenticated_cannot_view_history(self, client, seed_data_us23):
        response = client.get('/api/transactions')
        assert response.status_code == 401


# ==============================================================================
# AC5: Duplicate transaction is prevented
# ==============================================================================

class TestUS23AC5DuplicatePrevention:
    def test_re_accepting_same_offer_returns_409(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        first = auth_client_seller.put(f'/api/offers/{offer_id}/accept')
        assert first.status_code == 200

        second = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert second.status_code == 409
        data = second.get_json()
        assert 'error' in data

    def test_transaction_count_unchanged_after_duplicate_attempt(
        self, auth_client_seller, app, seed_data_us23
    ):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')
        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        with app.app_context():
            db = get_db()
            count = db.execute(
                "SELECT COUNT(*) as c FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()['c']
            assert count == 1


# ==============================================================================
# AC6: Failed transaction creation rolls back acceptance
# ==============================================================================

class TestUS23AC6RollbackOnFailure:
    def test_failed_transaction_creation_rolls_back_everything(
        self, auth_client_seller, app, seed_data_us23, monkeypatch
    ):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, buyer_id=1, price_offer=75.0)
            other_offer_id = _insert_offer(db, buyer_id=3, price_offer=80.0)

        def _boom(_offer, _conn):
            raise ValueError("simulated transaction failure")

        monkeypatch.setattr('app.offers.routes._create_transaction', _boom)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 500

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT status FROM offers WHERE id = ?", (offer_id,)
            ).fetchone()
            assert offer['status'] == 'pending'

            other_offer = db.execute(
                "SELECT status FROM offers WHERE id = ?", (other_offer_id,)
            ).fetchone()
            assert other_offer['status'] == 'pending'

            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()
            assert txn is None


# ==============================================================================
# AC7: Rejected or pending offers do not create transactions
# ==============================================================================

class TestUS23AC7NoTransactionForPendingOrRejected:
    def test_pending_offer_has_no_transaction(self, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, status='pending')

            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()
            assert txn is None

    def test_rejected_offer_has_no_transaction(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, status='pending')

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()
            assert txn is None


# ==============================================================================
# AC8: Transaction contains correct deal type
# ==============================================================================

class TestUS23AC8CorrectDealType:
    def test_price_transaction_identifies_as_sale(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, offer_type='price', price_offer=75.0)

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        response = auth_client_seller.get('/api/transactions')
        txn = next(t for t in response.get_json()['transactions']
                   if t['accepted_offer_id'] == offer_id)

        assert txn['transaction_type'] == 'sale'
        assert txn['amount'] == 75.0
        assert txn['swap_listing_id'] is None

    def test_swap_transaction_identifies_as_swap(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(
                db, offer_type='swap', price_offer=None, swap_listing_id=2
            )

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        response = auth_client_seller.get('/api/transactions')
        txn = next(t for t in response.get_json()['transactions']
                   if t['accepted_offer_id'] == offer_id)

        assert txn['transaction_type'] == 'swap'
        assert txn['amount'] is None
        assert txn['swap_listing_id'] == 2
        assert txn['swap_listing_title'] == 'Scientific Calculator'


# ==============================================================================
# AC9: Transaction record does not expose unrelated private data
# ==============================================================================

class TestUS23AC9NoPrivateDataExposed:
    def test_no_sensitive_user_fields_in_response(self, auth_client_seller, app, seed_data_us23):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        response = auth_client_seller.get('/api/transactions')
        txn = response.get_json()['transactions'][0]

        forbidden_keys = {
            'password_hash', 'buyer_email', 'buyer_contact',
            'seller_email', 'seller_contact', 'is_admin', 'account_status',
        }
        assert not (forbidden_keys & txn.keys())

    def test_unrelated_user_does_not_see_others_transaction(
        self, auth_client_seller, app, seed_data_us23
    ):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, buyer_id=1)

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        unrelated_client = app.test_client()
        login_session(unrelated_client, 3)

        response = unrelated_client.get('/api/transactions')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_transactions'] == 0
        assert data['transactions'] == []
