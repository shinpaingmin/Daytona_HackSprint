"""API integration tests for US-22: Reject Offer.

Covers all 9 acceptance criteria for PUT /api/offers/<id>/reject,
plus GET /api/offers/mine (buyer-facing visibility needed for AC4).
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
def seed_data_reject(app):
    """Seed database for US-22 reject-offer tests."""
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
# AC1: Listing owner can reject a pending offer
# ==============================================================================

class TestUS22RejectOfferAC1:
    def test_reject_pending_offer_returns_200(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 200
        data = response.get_json()
        assert data['offer_id'] == offer_id
        assert data['status'] == 'rejected'

    def test_offer_status_updated_to_rejected_in_db(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT status FROM offers WHERE id = ?", (offer_id,)
            ).fetchone()
            assert offer['status'] == 'rejected'

    def test_rejected_offer_not_shown_as_pending(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        response = auth_client_seller.get('/api/offers/listing/1')
        data = response.get_json()
        assert data['total_offers'] == 0


# ==============================================================================
# AC2: Rejecting one offer does not affect other pending offers
# ==============================================================================

class TestUS22RejectOfferAC2:
    def test_other_pending_offers_remain_pending(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, buyer_id=1, price_offer=75.0)
            other_offer_id = _insert_offer(db, buyer_id=3, price_offer=80.0)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')
        assert response.status_code == 200

        with app.app_context():
            db = get_db()
            other = db.execute(
                "SELECT status FROM offers WHERE id = ?", (other_offer_id,)
            ).fetchone()
            assert other['status'] == 'pending'

    def test_offers_on_other_listings_unaffected(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, listing_id=1, buyer_id=1)
            other_listing_offer_id = _insert_offer(db, listing_id=2, buyer_id=3, price_offer=40.0)

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            other = db.execute(
                "SELECT status FROM offers WHERE id = ?", (other_listing_offer_id,)
            ).fetchone()
            assert other['status'] == 'pending'


# ==============================================================================
# AC3: Listing remains available after rejection
# ==============================================================================

class TestUS22RejectOfferAC3:
    def test_listing_status_unchanged_after_rejection(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            listing = db.execute(
                "SELECT status FROM listings WHERE id = 1"
            ).fetchone()
            assert listing['status'] == 'active'

    def test_new_offer_can_be_submitted_after_rejection(self, auth_client_buyer, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, buyer_id=1)

        with app.app_context():
            db = get_db()
            db.execute(
                "UPDATE offers SET status = 'rejected' WHERE id = ?", (offer_id,)
            )
            db.commit()

        response = auth_client_buyer.post('/api/offers', json={
            'listing_id': 1,
            'offer_type': 'price',
            'proposed_price': 90.0
        })

        assert response.status_code == 201


# ==============================================================================
# AC4: Buyer can see rejected offer status
# ==============================================================================

class TestUS22RejectOfferAC4:
    def test_buyer_sees_rejected_status_via_my_offers(self, app, seed_data_reject):
        # Two independent clients: the shared `client` fixture's session gets
        # overwritten if auth_client_seller/auth_client_buyer are both used in
        # one test (they mutate the same underlying test client), so log in
        # each role on its own client here instead.
        seller_client = app.test_client()
        buyer_client = app.test_client()
        login_session(seller_client, 2)
        login_session(buyer_client, 1)

        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, buyer_id=1)

        reject_response = seller_client.put(f'/api/offers/{offer_id}/reject')
        assert reject_response.status_code == 200

        response = buyer_client.get('/api/offers/mine')

        assert response.status_code == 200
        data = response.get_json()
        rejected = [o for o in data['offers'] if o['id'] == offer_id]
        assert len(rejected) == 1
        assert rejected[0]['status'] == 'rejected'


# ==============================================================================
# AC5: Rejected offer does not create transaction
# ==============================================================================

class TestUS22RejectOfferAC5:
    def test_no_transaction_created_on_rejection(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            txn = db.execute(
                "SELECT * FROM transactions WHERE offer_id = ?", (offer_id,)
            ).fetchone()
            assert txn is None

    def test_transaction_count_unchanged(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)
            before = db.execute("SELECT COUNT(*) as c FROM transactions").fetchone()['c']

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            after = db.execute("SELECT COUNT(*) as c FROM transactions").fetchone()['c']
            assert after == before


# ==============================================================================
# AC6: Non-owner cannot reject offer
# ==============================================================================

class TestUS22RejectOfferAC6:
    def test_non_owner_returns_403(self, auth_client_buyer, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        response = auth_client_buyer.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 403
        data = response.get_json()
        assert 'error' in data
        assert 'owner' in data['error'].lower()

    def test_offer_status_unchanged_for_non_owner(self, auth_client_buyer, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        auth_client_buyer.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT status FROM offers WHERE id = ?", (offer_id,)
            ).fetchone()
            assert offer['status'] == 'pending'


# ==============================================================================
# AC7: Already processed offer cannot be rejected again
# ==============================================================================

class TestUS22RejectOfferAC7:
    def test_already_accepted_returns_409(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, status='accepted')

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 409
        data = response.get_json()
        assert 'accepted' in data['error'].lower()

    def test_already_rejected_returns_409(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, status='rejected')

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 409
        data = response.get_json()
        assert 'rejected' in data['error'].lower()


# ==============================================================================
# AC8: Deleted or unavailable listing offer cannot be rejected through normal flow
# ==============================================================================

class TestUS22RejectOfferAC8:
    def test_inactive_listing_cannot_reject(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            seed_listing(db, 10, 2, 'Inactive Item', 'Description',
                        50.0, 'Books', 'Good', 'img.jpg', status='inactive')
            offer_id = _insert_offer(db, listing_id=10)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 400
        data = response.get_json()
        assert 'unavailable' in data['error'].lower() or 'deleted' in data['error'].lower()
        assert 'Inactive Item' not in data['error']

    def test_soft_deleted_listing_cannot_reject(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            seed_listing(db, 11, 2, 'Deleted Item', 'Description',
                        50.0, 'Books', 'Good', 'img.jpg', is_deleted=1)
            offer_id = _insert_offer(db, listing_id=11)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 400
        data = response.get_json()
        assert 'Deleted Item' not in data['error']


# ==============================================================================
# AC9: Unauthenticated user cannot reject offer
# ==============================================================================

class TestUS22RejectOfferAC9:
    def test_unauthenticated_returns_401(self, client, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        response = client.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 401

    def test_offer_status_unchanged_when_unauthenticated(self, client, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db)

        client.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT status FROM offers WHERE id = ?", (offer_id,)
            ).fetchone()
            assert offer['status'] == 'pending'


# ==============================================================================
# EDGE CASES
# ==============================================================================

class TestUS22RejectOfferEdgeCases:
    def test_nonexistent_offer_returns_404(self, auth_client_seller, seed_data_reject):
        response = auth_client_seller.put('/api/offers/99999/reject')

        assert response.status_code == 404
        data = response.get_json()
        assert 'not found' in data['error'].lower()

    def test_updated_at_timestamp_changed(self, auth_client_seller, app, seed_data_reject):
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

        auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        with app.app_context():
            db = get_db()
            offer = db.execute(
                "SELECT created_at, updated_at FROM offers WHERE id = ?",
                (offer_id,)
            ).fetchone()
            assert offer['updated_at'] != offer['created_at']

    def test_reject_swap_offer_returns_200(self, auth_client_seller, app, seed_data_reject):
        with app.app_context():
            db = get_db()
            offer_id = _insert_offer(db, offer_type='swap', price_offer=None, swap_listing_id=2)

        response = auth_client_seller.put(f'/api/offers/{offer_id}/reject')

        assert response.status_code == 200
