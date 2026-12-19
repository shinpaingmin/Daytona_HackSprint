"""API integration tests for US-33: View Submitted Offers.

Covers all 10 acceptance criteria for GET /api/offers/mine (aliased at
GET /api/offers/my per the user story's own literal wording).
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
def auth_client_other_buyer(app, client):
    """Authenticated client as a second, unrelated buyer (user 3)."""
    with client.session_transaction() as sess:
        sess['user_id'] = 3
    return client


@pytest.fixture
def seed_data_my_offers(app):
    """Seed database for US-33 view-submitted-offers tests."""
    with app.app_context():
        db = get_db()

        seed_user(db, 1, display_name='Buyer One',
                  email='buyer1@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='One',
                  contact_number='91234567')
        seed_user(db, 2, display_name='Seller Sam',
                  email='seller@mymail.nyp.edu.sg',
                  first_name='Test', last_name='Seller',
                  contact_number='98765432')
        seed_user(db, 3, display_name='Buyer Two',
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
                   price_offer=75.0, swap_listing_id=None, status='pending',
                   created_at=None):
    if created_at:
        cursor = db.execute(
            """INSERT INTO offers
               (listing_id, buyer_id, offer_type, price_offer, swap_listing_id,
                status, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (listing_id, buyer_id, offer_type, price_offer, swap_listing_id,
             status, created_at)
        )
    else:
        cursor = db.execute(
            """INSERT INTO offers
               (listing_id, buyer_id, offer_type, price_offer, swap_listing_id, status)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (listing_id, buyer_id, offer_type, price_offer, swap_listing_id, status)
        )
    db.commit()
    return cursor.lastrowid


# ==============================================================================
# AC1: Buyer can view submitted offers
# ==============================================================================

class TestUS33AC1ViewSubmittedOffers:
    def test_returns_200_with_offers(self, auth_client_buyer, app, seed_data_my_offers):
        with app.app_context():
            db = get_db()
            _insert_offer(db)

        response = auth_client_buyer.get('/api/offers/mine')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_offers'] == 1

    def test_api_offers_my_alias_matches_literal_ac1_wording(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        """AC1 literally names GET /api/offers/my as an alternative route."""
        with app.app_context():
            db = get_db()
            _insert_offer(db)

        response = auth_client_buyer.get('/api/offers/my')

        assert response.status_code == 200
        assert response.get_json()['total_offers'] == 1


# ==============================================================================
# AC2: Offer details are displayed clearly
# ==============================================================================

class TestUS33AC2OfferDetailsDisplayed:
    def test_price_offer_includes_all_required_fields(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, price_offer=42.0)

        response = auth_client_buyer.get('/api/offers/mine')
        offer = response.get_json()['offers'][0]

        assert offer['listing_title'] == 'Calculus Textbook'
        assert offer['seller_name'] == 'Seller Sam'
        assert offer['offer_type'] == 'price'
        assert offer['price_offer'] == 42.0
        assert offer['status'] == 'pending'
        assert 'created_at' in offer

    def test_swap_offer_includes_swap_item_details(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, offer_type='swap', price_offer=None, swap_listing_id=2)

        response = auth_client_buyer.get('/api/offers/mine')
        offer = response.get_json()['offers'][0]

        assert offer['offer_type'] == 'swap'
        assert offer['swap_listing_title'] == 'Scientific Calculator'
        assert offer['swap_listing_condition'] == 'Like New'
        assert offer['swap_listing_category'] == 'Electronics'


# ==============================================================================
# AC3: Submitted offers are ordered by newest first
# ==============================================================================

class TestUS33AC3NewestFirst:
    def test_offers_sorted_by_created_at_desc(self, auth_client_buyer, app, seed_data_my_offers):
        with app.app_context():
            db = get_db()
            _insert_offer(db, price_offer=10.0, created_at='2026-01-01 09:00:00')
            _insert_offer(db, price_offer=20.0, created_at='2026-01-01 11:00:00')
            _insert_offer(db, price_offer=30.0, created_at='2026-01-01 10:00:00')

        response = auth_client_buyer.get('/api/offers/mine')
        prices = [o['price_offer'] for o in response.get_json()['offers']]

        assert prices == [20.0, 30.0, 10.0]


# ==============================================================================
# AC4: Buyer can view both price and swap offers
# ==============================================================================

class TestUS33AC4PriceAndSwapOffers:
    def test_both_offer_types_displayed_correctly(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, listing_id=1, offer_type='price', price_offer=75.0)
            _insert_offer(db, listing_id=1, offer_type='swap',
                         price_offer=None, swap_listing_id=2)

        response = auth_client_buyer.get('/api/offers/mine')
        offers = response.get_json()['offers']

        assert len(offers) == 2
        types = {o['offer_type'] for o in offers}
        assert types == {'price', 'swap'}


# ==============================================================================
# AC5: Offer status is updated correctly
# ==============================================================================

class TestUS33AC5StatusUpdatedCorrectly:
    def test_accepted_offer_shows_accepted_status(self, app, seed_data_my_offers):
        # Two independent clients: reusing auth_client_buyer + auth_client_seller
        # in one test shares the same underlying Flask test client, so the
        # second login silently overwrites the first (see test_reject_offer.py).
        seller_client = app.test_client()
        buyer_client = app.test_client()
        login_session(seller_client, 2)
        login_session(buyer_client, 1)

        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        accept = seller_client.put(f'/api/offers/{offer_id}/accept')
        assert accept.status_code == 200

        response = buyer_client.get('/api/offers/mine')
        offer = response.get_json()['offers'][0]
        assert offer['status'] == 'accepted'

    def test_rejected_offer_shows_rejected_status(self, app, seed_data_my_offers):
        seller_client = app.test_client()
        buyer_client = app.test_client()
        login_session(seller_client, 2)
        login_session(buyer_client, 1)

        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        reject = seller_client.put(f'/api/offers/{offer_id}/reject')
        assert reject.status_code == 200

        response = buyer_client.get('/api/offers/mine')
        offer = response.get_json()['offers'][0]
        assert offer['status'] == 'rejected'

    def test_pending_offer_shows_pending_status(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db)

        response = auth_client_buyer.get('/api/offers/mine')
        assert response.get_json()['offers'][0]['status'] == 'pending'


# ==============================================================================
# AC6: Only logged-in user's offers are displayed
# ==============================================================================

class TestUS33AC6OnlyOwnOffersDisplayed:
    def test_other_users_offers_not_included(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, buyer_id=1, price_offer=10.0)
            _insert_offer(db, listing_id=2, buyer_id=3, price_offer=20.0)

        response = auth_client_buyer.get('/api/offers/mine')
        data = response.get_json()

        assert data['total_offers'] == 1
        assert data['offers'][0]['price_offer'] == 10.0


# ==============================================================================
# AC7: Buyer cannot access another user's submitted offers
# ==============================================================================

class TestUS33AC7NoAccessToOthersOffers:
    def test_foreign_user_id_query_param_is_ignored(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        """The endpoint takes no id parameter at all — always scoped to the
        session's own user — so attempting to smuggle another user's id in
        has no effect (AC7 is satisfied structurally, not by an extra check).
        """
        with app.app_context():
            db = get_db()
            _insert_offer(db, buyer_id=1, price_offer=10.0)
            _insert_offer(db, listing_id=2, buyer_id=3, price_offer=999.0)

        response = auth_client_buyer.get('/api/offers/mine?user_id=3&buyer_id=3')
        data = response.get_json()

        assert data['total_offers'] == 1
        assert data['offers'][0]['price_offer'] == 10.0

    def test_other_buyer_sees_only_their_own(
        self, auth_client_other_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, buyer_id=1, price_offer=10.0)
            _insert_offer(db, listing_id=2, buyer_id=3, price_offer=999.0)

        response = auth_client_other_buyer.get('/api/offers/mine')
        data = response.get_json()

        assert data['total_offers'] == 1
        assert data['offers'][0]['price_offer'] == 999.0


# ==============================================================================
# AC8: Empty submitted offer state is displayed
# ==============================================================================

class TestUS33AC8EmptyState:
    def test_empty_state_returns_exact_message(
        self, auth_client_buyer, seed_data_my_offers
    ):
        response = auth_client_buyer.get('/api/offers/mine')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_offers'] == 0
        assert data['message'] == 'You have not submitted any offers yet.'
        assert data['offers'] == []


# ==============================================================================
# AC9: Unauthenticated user cannot view submitted offers
# ==============================================================================

class TestUS33AC9Unauthenticated:
    def test_unauthenticated_returns_401(self, client, seed_data_my_offers):
        response = client.get('/api/offers/mine')
        assert response.status_code == 401

    def test_unauthenticated_returns_no_offer_data(self, client, seed_data_my_offers):
        response = client.get('/api/offers/mine')
        assert b'offers' not in response.data


# ==============================================================================
# AC10: Offer response does not expose unrelated private data
# ==============================================================================

class TestUS33AC10NoPrivateDataExposed:
    def test_no_sensitive_fields_in_response(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db)

        response = auth_client_buyer.get('/api/offers/mine')
        offer = response.get_json()['offers'][0]

        forbidden_keys = {
            'password_hash', 'seller_email', 'seller_contact',
            'buyer_email', 'buyer_contact', 'is_admin', 'account_status',
        }
        assert not (forbidden_keys & offer.keys())

    def test_no_other_users_offers_leaked(
        self, auth_client_buyer, app, seed_data_my_offers
    ):
        with app.app_context():
            db = get_db()
            _insert_offer(db, buyer_id=1)
            _insert_offer(db, listing_id=2, buyer_id=3)

        response = auth_client_buyer.get('/api/offers/mine')
        data = response.get_json()

        assert data['total_offers'] == 1
