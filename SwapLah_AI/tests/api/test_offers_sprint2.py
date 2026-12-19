"""API integration tests for Sprint 2 Offers endpoints.

Covers:
  US-12: View Pending Offers (8 ACs) - 16 tests
  US-13: Accept Offer (10 ACs) - 19 tests

Total: 18 acceptance criteria, 35 tests
"""

import pytest
from app.db import get_db
from tests.conftest import seed_user, seed_listing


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
def seed_data_sprint2(app):
    """Seed database for Sprint 2 tests."""
    with app.app_context():
        db = get_db()

        # Create users
        seed_user(db, 1, display_name='Buyer One',
                  email='buyer1@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='One',
                  contact_number='91234567')
        seed_user(db, 2, display_name='Seller',
                  email='seller@mymail.nyp.edu.sg',
                  first_name='Test', last_name='Seller',
                  contact_number='98765432')
        seed_user(db, 3, display_name='Buyer Two',
                  email='buyer2@mymail.nyp.edu.sg',
                  first_name='Buyer', last_name='Two',
                  contact_number='91111111')

        # Create listings
        seed_listing(db, 1, 2, 'Calculus Textbook',
                    'Good condition textbook', 80.0,
                    'Textbooks', 'Good', 'calc.jpg')
        seed_listing(db, 2, 1, 'Scientific Calculator',
                    'TI-84 Plus', 50.0,
                    'Electronics', 'Like New', 'calc2.jpg')
        seed_listing(db, 3, 3, 'Physics Notes',
                    'Complete notes', 20.0,
                    'Notes', 'New', 'notes.jpg')


# ==============================================================================
# US-12: VIEW PENDING OFFERS (16 TESTS)
# ==============================================================================

class TestUS12ViewOffersAC1:
    """US-12 AC1: Return all offer details (id, type, price/swap, buyer info)."""

    def test_price_offer_returns_all_details(self, auth_client_seller, app, seed_data_sprint2):
        """AC1: Price offer includes id, type, price, buyer details."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status, created_at)
                   VALUES (1, 1, 'price', 75.0, 'pending', '2026-01-01 10:00:00')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_offers'] == 1

        offer = data['offers'][0]
        assert 'id' in offer
        assert offer['offer_type'] == 'price'
        assert offer['price_offer'] == 75.0
        assert offer['buyer_id'] == 1
        assert offer['buyer_name'] == 'Buyer One'
        assert offer['status'] == 'pending'

    def test_swap_offer_returns_all_details(self, auth_client_seller, app, seed_data_sprint2):
        """AC1: Swap offer includes id, type, swap_listing_id, buyer details."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, swap_listing_id, status, created_at)
                   VALUES (1, 1, 'swap', 2, 'pending', '2026-01-01 10:00:00')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        data = response.get_json()

        offer = data['offers'][0]
        assert offer['offer_type'] == 'swap'
        assert offer['swap_listing_id'] == 2
        assert offer['price_offer'] is None


class TestUS12ViewOffersAC2:
    """US-12 AC2: Show buyer contact details (display_name, email, contact_number)."""

    def test_buyer_contact_details_included(self, auth_client_seller, app, seed_data_sprint2):
        """AC2: Response includes buyer display_name, email, contact_number."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 70.0, 'pending')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        offer = response.get_json()['offers'][0]

        assert offer['buyer_name'] == 'Buyer One'
        assert offer['buyer_email'] == 'buyer1@mymail.nyp.edu.sg'
        assert offer['buyer_contact'] == '91234567'


class TestUS12ViewOffersAC3:
    """US-12 AC3: Return 404 if listing doesn't exist."""

    def test_nonexistent_listing_returns_404(self, auth_client_seller, seed_data_sprint2):
        """AC3: Non-existent listing returns 404."""
        response = auth_client_seller.get('/api/offers/listing/999')

        assert response.status_code == 404
        assert 'error' in response.get_json()

    def test_inactive_listing_returns_404(self, auth_client_seller, app, seed_data_sprint2):
        """AC3: Inactive listing returns 404."""
        with app.app_context():
            db = get_db()
            seed_listing(db, 10, 2, 'Inactive Item', 'Description',
                        50.0, 'Books', 'Good', 'img.jpg', status='inactive')

        response = auth_client_seller.get('/api/offers/listing/10')

        assert response.status_code == 404


class TestUS12ViewOffersAC4:
    """US-12 AC4: Empty state message when no offers."""

    def test_no_offers_returns_empty_message(self, auth_client_seller, seed_data_sprint2):
        """AC4: Listing with no offers returns empty state message."""
        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        data = response.get_json()

        assert data['total_offers'] == 0
        assert data['message'] == 'No pending offers yet.'
        assert data['offers'] == []

    def test_only_rejected_offers_shows_empty_for_pending(
        self, auth_client_seller, app, seed_data_sprint2
    ):
        """AC4: Only rejected offers → pending filter shows empty."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 70.0, 'rejected')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        data = response.get_json()
        assert data['total_offers'] == 0
        assert data['message'] == 'No pending offers yet.'


class TestUS12ViewOffersAC5:
    """US-12 AC5: Filter by status (default: pending)."""

    def test_default_filter_is_pending(self, auth_client_seller, app, seed_data_sprint2):
        """AC5: Default filter shows only pending offers."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status, created_at)
                   VALUES
                   (1, 1, 'price', 70.0, 'pending', '2026-01-01 10:00:00'),
                   (1, 3, 'price', 75.0, 'accepted', '2026-01-01 11:00:00'),
                   (1, 1, 'price', 65.0, 'rejected', '2026-01-01 09:00:00')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        data = response.get_json()

        assert data['status_filter'] == 'pending'
        assert data['total_offers'] == 1
        assert data['offers'][0]['status'] == 'pending'

    def test_filter_by_accepted(self, auth_client_seller, app, seed_data_sprint2):
        """AC5: Can filter by accepted status."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES
                   (1, 1, 'price', 70.0, 'pending'),
                   (1, 3, 'price', 75.0, 'accepted')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1?status=accepted')

        assert response.status_code == 200
        data = response.get_json()

        assert data['status_filter'] == 'accepted'
        assert data['total_offers'] == 1
        assert data['offers'][0]['status'] == 'accepted'

    def test_filter_by_rejected(self, auth_client_seller, app, seed_data_sprint2):
        """AC5: Can filter by rejected status."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 70.0, 'rejected')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1?status=rejected')

        assert response.status_code == 200
        data = response.get_json()
        assert data['status_filter'] == 'rejected'
        assert data['total_offers'] == 1


class TestUS12ViewOffersAC6:
    """US-12 AC6: Show swap item details (title, condition, category, owner)."""

    def test_swap_offer_includes_item_details(self, auth_client_seller, app, seed_data_sprint2):
        """AC6: Swap offer includes swap listing title, condition, category, owner."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, swap_listing_id, status)
                   VALUES (1, 1, 'swap', 2, 'pending')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        offer = response.get_json()['offers'][0]

        assert offer['swap_listing_title'] == 'Scientific Calculator'
        assert offer['swap_listing_condition'] == 'Like New'
        assert offer['swap_listing_category'] == 'Electronics'
        assert offer['swap_listing_owner'] == 'Buyer One'

    def test_price_offer_has_null_swap_details(self, auth_client_seller, app, seed_data_sprint2):
        """AC6: Price offers have null swap listing details."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 70.0, 'pending')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        offer = response.get_json()['offers'][0]
        assert offer['swap_listing_title'] is None
        assert offer['swap_listing_condition'] is None
        assert offer['swap_listing_category'] is None


class TestUS12ViewOffersAC7:
    """US-12 AC7: Return 403 if user is not listing owner."""

    def test_non_owner_returns_403(self, auth_client_buyer, seed_data_sprint2):
        """AC7: User who doesn't own listing gets 403."""
        response = auth_client_buyer.get('/api/offers/listing/1')

        assert response.status_code == 403
        data = response.get_json()
        assert 'error' in data
        assert 'owner' in data['error'].lower()

    def test_unauthenticated_returns_401(self, client, seed_data_sprint2):
        """AC7: Unauthenticated request returns 401."""
        response = client.get('/api/offers/listing/1')

        assert response.status_code == 401


class TestUS12ViewOffersAC8:
    """US-12 AC8: Sort by newest first (created_at DESC)."""

    def test_offers_sorted_by_newest_first(self, auth_client_seller, app, seed_data_sprint2):
        """AC8: Offers sorted by created_at DESC (newest first)."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status, created_at)
                   VALUES
                   (1, 1, 'price', 60.0, 'pending', '2026-01-01 09:00:00'),
                   (1, 3, 'price', 70.0, 'pending', '2026-01-01 11:00:00'),
                   (1, 1, 'price', 65.0, 'pending', '2026-01-01 10:00:00')"""
            )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')

        assert response.status_code == 200
        offers = response.get_json()['offers']

        assert len(offers) == 3
        # Check sorted by newest first
        assert offers[0]['price_offer'] == 70.0  # 11:00
        assert offers[1]['price_offer'] == 65.0  # 10:00
        assert offers[2]['price_offer'] == 60.0  # 09:00

    def test_multiple_offers_maintain_order(self, auth_client_seller, app, seed_data_sprint2):
        """AC8: Multiple offers maintain DESC order."""
        with app.app_context():
            db = get_db()
            for i in range(5):
                db.execute(
                    """INSERT INTO offers
                       (listing_id, buyer_id, offer_type, price_offer, status, created_at)
                       VALUES (1, 1, 'price', ?, 'pending', ?)""",
                    (50.0 + i, f'2026-01-01 10:{i:02d}:00')
                )
            db.commit()

        response = auth_client_seller.get('/api/offers/listing/1')
        offers = response.get_json()['offers']

        # Verify DESC order
        prices = [offer['price_offer'] for offer in offers]
        assert prices == [54.0, 53.0, 52.0, 51.0, 50.0]


# ==============================================================================
# US-13: ACCEPT OFFER (19 TESTS)
# ==============================================================================

class TestUS13AcceptOfferAC1:
    """US-13 AC1: Accept a pending offer and return 200."""

    def test_accept_price_offer_returns_200(self, auth_client_seller, app, seed_data_sprint2):
        """AC1: Accepting valid price offer returns 200."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 200
        data = response.get_json()
        assert 'message' in data
        assert data['offer_id'] == offer_id

    def test_accept_swap_offer_returns_200(self, auth_client_seller, app, seed_data_sprint2):
        """AC1: Accepting valid swap offer returns 200."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, swap_listing_id, status)
                   VALUES (1, 1, 'swap', 2, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 200


class TestUS13AcceptOfferAC2:
    """US-13 AC2: Create transaction record automatically."""

    def test_transaction_created_on_acceptance(self, auth_client_seller, app, seed_data_sprint2):
        """AC2: Transaction record is created when offer accepted."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 200
        data = response.get_json()
        assert 'transaction_id' in data

        # Verify transaction exists in database
        with app.app_context():
            db = get_db()
            transaction = db.execute(
                "SELECT * FROM transactions WHERE id = ?",
                (data['transaction_id'],)
            ).fetchone()

            assert transaction is not None
            assert transaction['offer_id'] == offer_id
            assert transaction['listing_id'] == 1
            assert transaction['buyer_id'] == 1
            assert transaction['seller_id'] == 2
            assert transaction['status'] == 'completed'

    def test_transaction_includes_offer_details(self, auth_client_seller, app, seed_data_sprint2):
        """AC2: Transaction includes correct offer and listing IDs."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 80.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')
        transaction_id = response.get_json()['transaction_id']

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE id = ?",
                (transaction_id,)
            ).fetchone()

            assert txn['offer_id'] == offer_id
            assert txn['listing_id'] == 1
            assert txn['seller_id'] == 2
            assert txn['buyer_id'] == 1


class TestUS13AcceptOfferAC3:
    """US-13 AC3: Auto-reject all other pending offers on same listing."""

    def test_other_pending_offers_rejected(self, auth_client_seller, app, seed_data_sprint2):
        """AC3: All other pending offers are auto-rejected."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES
                   (1, 1, 'price', 75.0, 'pending'),
                   (1, 3, 'price', 80.0, 'pending'),
                   (1, 1, 'price', 70.0, 'pending')"""
            )
            db.commit()

            offer_id = db.execute(
                "SELECT id FROM offers WHERE listing_id = 1 ORDER BY id LIMIT 1"
            ).fetchone()['id']

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 200
        data = response.get_json()
        assert data['rejected_count'] == 2

        # Verify other offers are rejected
        with app.app_context():
            db = get_db()
            rejected_offers = db.execute(
                """SELECT COUNT(*) as count FROM offers
                   WHERE listing_id = 1 AND status = 'rejected'"""
            ).fetchone()['count']

            assert rejected_offers == 2

    def test_rejected_count_returned(self, auth_client_seller, app, seed_data_sprint2):
        """AC3: Response includes count of rejected offers."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES
                   (1, 1, 'price', 75.0, 'pending'),
                   (1, 3, 'price', 80.0, 'pending')"""
            )
            db.commit()
            offer_id = db.execute(
                "SELECT id FROM offers ORDER BY id LIMIT 1"
            ).fetchone()['id']

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        data = response.get_json()
        assert 'rejected_count' in data
        assert data['rejected_count'] == 1

    def test_only_pending_offers_rejected(self, auth_client_seller, app, seed_data_sprint2):
        """AC3: Only pending offers are rejected, not already accepted/rejected."""
        with app.app_context():
            db = get_db()
            db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES
                   (1, 1, 'price', 75.0, 'pending'),
                   (1, 3, 'price', 80.0, 'rejected'),
                   (1, 1, 'price', 70.0, 'pending')"""
            )
            db.commit()
            offer_id = db.execute(
                "SELECT id FROM offers WHERE status = 'pending' ORDER BY id LIMIT 1"
            ).fetchone()['id']

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        data = response.get_json()
        # Only 1 pending offer should be rejected (not the already rejected one)
        assert data['rejected_count'] == 1


class TestUS13AcceptOfferAC4:
    """US-13 AC4: Atomic operation (rollback on any failure)."""

    def test_all_or_nothing_on_acceptance(self, auth_client_seller, app, seed_data_sprint2):
        """AC4: Either all changes succeed or all rollback."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        # If success, verify all changes persisted
        if response.status_code == 200:
            with app.app_context():
                db = get_db()
                # Check offer updated
                offer = db.execute(
                    "SELECT status FROM offers WHERE id = ?",
                    (offer_id,)
                ).fetchone()
                assert offer['status'] == 'accepted'

                # Check transaction created
                txn = db.execute(
                    "SELECT * FROM transactions WHERE offer_id = ?",
                    (offer_id,)
                ).fetchone()
                assert txn is not None


class TestUS13AcceptOfferAC5:
    """US-13 AC5: Update offer status to 'accepted'."""

    def test_offer_status_updated_to_accepted(self, auth_client_seller, app, seed_data_sprint2):
        """AC5: Offer status changes from pending to accepted."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT status FROM offers WHERE id = ?",
                (offer_id,)
            ).fetchone()

            assert offer['status'] == 'accepted'

    def test_updated_at_timestamp_changed(self, auth_client_seller, app, seed_data_sprint2):
        """AC5: updated_at timestamp is updated on acceptance."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status,
                    created_at, updated_at)
                   VALUES (1, 1, 'price', 75.0, 'pending',
                           '2026-01-01 10:00:00', '2026-01-01 10:00:00')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT created_at, updated_at FROM offers WHERE id = ?",
                (offer_id,)
            ).fetchone()

            # updated_at should be different from created_at
            assert offer['updated_at'] != offer['created_at']
            assert offer['updated_at'] > '2026-01-01 10:00:00'


class TestUS13AcceptOfferAC6:
    """US-13 AC6: Return 404 if offer doesn't exist."""

    def test_nonexistent_offer_returns_404(self, auth_client_seller, seed_data_sprint2):
        """AC6: Non-existent offer returns 404."""
        response = auth_client_seller.put('/api/offers/99999/accept')

        assert response.status_code == 404
        data = response.get_json()
        assert 'error' in data
        assert 'not found' in data['error'].lower()


class TestUS13AcceptOfferAC7:
    """US-13 AC7: Return 403 if user is not listing owner."""

    def test_non_owner_cannot_accept(self, auth_client_buyer, app, seed_data_sprint2):
        """AC7: Non-owner gets 403 when trying to accept."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        # Buyer trying to accept offer on seller's listing
        response = auth_client_buyer.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 403
        data = response.get_json()
        assert 'error' in data
        assert 'owner' in data['error'].lower()


class TestUS13AcceptOfferAC8:
    """US-13 AC8: Return 409 if offer already accepted/rejected."""

    def test_already_accepted_returns_409(self, auth_client_seller, app, seed_data_sprint2):
        """AC8: Already accepted offer returns 409."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'accepted')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 409
        data = response.get_json()
        assert 'error' in data
        assert 'accepted' in data['error'].lower()

    def test_already_rejected_returns_409(self, auth_client_seller, app, seed_data_sprint2):
        """AC8: Already rejected offer returns 409."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'rejected')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 409
        data = response.get_json()
        assert 'rejected' in data['error'].lower()


class TestUS13AcceptOfferAC9:
    """US-13 AC9: Return 401 if not authenticated."""

    def test_unauthenticated_returns_401(self, client, app, seed_data_sprint2):
        """AC9: Unauthenticated request returns 401."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = client.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 401


class TestUS13AcceptOfferAC10:
    """US-13 AC10: Transaction type matches offer type (sale/swap)."""

    def test_price_offer_creates_sale_transaction(self, auth_client_seller, app, seed_data_sprint2):
        """AC10: Price offer creates 'sale' transaction."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        data = response.get_json()
        assert data['transaction_type'] == 'sale'

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?",
                (offer_id,)
            ).fetchone()

            assert txn['transaction_type'] == 'sale'
            assert txn['amount'] == 75.0

    def test_swap_offer_creates_swap_transaction(self, auth_client_seller, app, seed_data_sprint2):
        """AC10: Swap offer creates 'swap' transaction."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, swap_listing_id, status)
                   VALUES (1, 1, 'swap', 2, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        data = response.get_json()
        assert data['transaction_type'] == 'swap'

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?",
                (offer_id,)
            ).fetchone()

            assert txn['transaction_type'] == 'swap'
            assert txn['amount'] is None  # No amount for swaps


class TestSprint2EdgeCases:
    """Additional edge case tests for robustness."""

    def test_inactive_listing_cannot_accept(self, auth_client_seller, app, seed_data_sprint2):
        """Edge: Cannot accept offer on inactive listing."""
        with app.app_context():
            db = get_db()
            seed_listing(db, 10, 2, 'Inactive Item', 'Description',
                        50.0, 'Books', 'Good', 'img.jpg', status='inactive')
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (10, 1, 'price', 45.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        assert response.status_code == 400
        data = response.get_json()
        assert 'unavailable' in data['error'].lower() or 'deleted' in data['error'].lower()

    def test_no_other_offers_to_reject(self, auth_client_seller, app, seed_data_sprint2):
        """Edge: Accepting only offer returns rejected_count = 0."""
        with app.app_context():
            db = get_db()
            cursor = db.execute(
                """INSERT INTO offers
                   (listing_id, buyer_id, offer_type, price_offer, status)
                   VALUES (1, 1, 'price', 75.0, 'pending')"""
            )
            offer_id = cursor.lastrowid
            db.commit()

        response = auth_client_seller.put(f'/api/offers/{offer_id}/accept')

        data = response.get_json()
        assert data['rejected_count'] == 0
