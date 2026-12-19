"""Offers and transactions routes for SwapLah.

POST /api/offers              — Submit a price or swap offer
GET  /api/offers/listing/<id> — View pending offers for a listing (seller only)
PUT  /api/offers/<id>/accept  — Accept an offer (seller only)
PUT  /api/offers/<id>/reject  — Reject an offer (seller only)
GET  /api/offers/mine         — View own submitted offers (buyer only)
GET  /api/transactions        — View transaction history
GET  /api/transactions/<id>   — View one transaction's full detail

GET  /offers/mine             — page: buyer's own submitted offers
GET  /transactions            — page: transaction history
GET  /transactions/<id>       — page: one transaction's full detail

Auth pattern matches the rest of the app (see app/reviews/routes.py):
  API endpoints → 401 with an empty body when unauthenticated.
  Page routes   → redirect to /login when unauthenticated.

No blueprint-level url_prefix (matching listings_bp/reviews_bp) — each
route spells out its own full path, since a shared "/api" prefix would
make it impossible to register the plain page routes above alongside
their JSON counterparts on the same blueprint.
"""

from flask import Blueprint, jsonify, request, session, redirect, render_template
from app.auth.routes import require_auth, get_current_user_id
from app.db import get_db
from app.offers.validators import (
    validate_price_offer,
    validate_swap_listing_id,
    validate_offer_ownership,
    validate_offer_type,
    validate_offer_acceptance,
    validate_offer_rejection,
    derive_transaction_fields,
    build_listing_offers_response,
    build_my_offers_response,
    build_transaction_history_response,
    build_transaction_detail_response,
    tag_transaction_role,
    evaluate_listing_availability,
    evaluate_listing_owner_access,
    evaluate_has_active_listings,
    evaluate_swap_listing_active,
    build_price_offer_response,
    build_swap_offer_response,
    resolve_page_auth_guard,
)

offers_bp = Blueprint("offers", __name__)


def _page_auth_required():
    """Redirect to /login if not logged in, else None (mirrors reviews_bp)."""
    if resolve_page_auth_guard(bool(session.get('user_id'))):
        return redirect('/login')
    return None


def _validate_listing(listing_id, buyer_id, conn):
    """Validate listing exists, is active, and user can make offers on it.

    Returns: (listing, error_response)
        - (listing_row, None) if valid
        - (None, (json_response, status_code)) if invalid
    """
    listing = conn.execute(
        "SELECT id, seller_id, status FROM listings WHERE id = ?",
        (listing_id,)
    ).fetchone()

    if evaluate_listing_availability(listing) == 'not_found':
        return None, (jsonify({"error": "Listing not found"}), 404)

    is_valid, error = validate_offer_ownership(listing["seller_id"], buyer_id)
    if not is_valid:
        return None, (jsonify({"error": error}), 403)

    accepted_offer = conn.execute(
        "SELECT id FROM offers WHERE listing_id = ? AND status = 'accepted'",
        (listing_id,)
    ).fetchone()

    if accepted_offer:
        return None, (jsonify({
            "error": "This listing is no longer available for offers"
        }), 409)

    return listing, None


def _handle_price_offer(listing_id, buyer_id, price_offer, conn):
    """Create a price offer."""
    is_valid, error = validate_price_offer(price_offer)
    if not is_valid:
        return jsonify({"error": error}), 400

    cursor = conn.execute(
        """INSERT INTO offers
           (listing_id, buyer_id, offer_type, price_offer, status)
           VALUES (?, ?, 'price', ?, 'pending')""",
        (listing_id, buyer_id, float(price_offer))
    )
    conn.commit()

    return jsonify(build_price_offer_response(cursor.lastrowid, price_offer)), 201


def _get_buyer_listings(buyer_id, conn):
    """Get list of buyer's active listing IDs."""
    rows = conn.execute(
        "SELECT id FROM listings WHERE seller_id = ? AND status = 'active'",
        (buyer_id,)
    ).fetchall()
    return [row["id"] for row in rows]


def _validate_swap_listing(swap_listing_id, buyer_id, buyer_listings, conn):
    """Validate swap listing is owned and active."""
    if not evaluate_has_active_listings(buyer_listings):
        return jsonify({
            "error": "You must have at least one active listing to propose a swap"
        }), 400

    is_valid, error = validate_swap_listing_id(swap_listing_id, buyer_listings)
    if not is_valid:
        return jsonify({"error": error}), 400

    swap_listing = conn.execute(
        "SELECT status FROM listings WHERE id = ? AND seller_id = ?",
        (int(swap_listing_id), buyer_id)
    ).fetchone()

    if not evaluate_swap_listing_active(swap_listing):
        return jsonify({
            "error": "The item you are offering is no longer active"
        }), 400

    return None


def _handle_swap_offer(listing_id, buyer_id, swap_listing_id, conn):
    """Create a swap offer."""
    buyer_listings = _get_buyer_listings(buyer_id, conn)

    error_response = _validate_swap_listing(
        swap_listing_id, buyer_id, buyer_listings, conn
    )
    if error_response:
        return error_response

    cursor = conn.execute(
        """INSERT INTO offers
           (listing_id, buyer_id, offer_type, swap_listing_id, status)
           VALUES (?, ?, 'swap', ?, 'pending')""",
        (listing_id, buyer_id, int(swap_listing_id))
    )
    conn.commit()

    return jsonify(build_swap_offer_response(cursor.lastrowid, swap_listing_id)), 201


@offers_bp.route("/api/offers", methods=["POST"])
@require_auth
def submit_offer():
    """Submit a price or swap offer (US-02, US-03).

    All 21 acceptance criteria covered.
    """
    data = request.get_json(silent=True) or {}
    buyer_id = get_current_user_id()
    conn = get_db()

    listing_id = data.get("listing_id")
    if not listing_id:
        return jsonify({"error": "Listing ID is required"}), 400

    offer_type = data.get("offer_type", "").strip()
    is_valid, error = validate_offer_type(offer_type)
    if not is_valid:
        return jsonify({"error": error}), 400

    offer_type = offer_type.lower()

    _, error_response = _validate_listing(listing_id, buyer_id, conn)
    if error_response:
        return error_response

    if offer_type == "price":
        price_offer = data.get("proposed_price")
        return _handle_price_offer(listing_id, buyer_id, price_offer, conn)

    swap_listing_id = data.get("swap_listing_id")
    return _handle_swap_offer(listing_id, buyer_id, swap_listing_id, conn)


def _verify_listing_ownership(listing_id, owner_id, conn):
    """Verify listing exists, is not deleted, and user is owner.

    Returns: (listing, error_response)
        - (listing_row, None) if valid
        - (None, (json_response, status_code)) if invalid
    """
    listing = conn.execute(
        "SELECT id, seller_id, title, status FROM listings WHERE id = ?",
        (listing_id,)
    ).fetchone()

    result = evaluate_listing_owner_access(listing, owner_id)
    if result == 'not_found':
        return None, (jsonify({"error": "Listing not found"}), 404)
    if result == 'forbidden':
        return None, (jsonify({
            "error": "Only listing owner can view offers"
        }), 403)

    return listing, None


def _fetch_offers_for_listing(listing_id, status_filter, conn):
    """Fetch offers with buyer and swap listing details."""
    return conn.execute("""
        SELECT
            o.id, o.offer_type, o.price_offer, o.swap_listing_id,
            o.status, o.created_at, o.updated_at,
            u.id as buyer_id, u.display_name as buyer_name,
            u.email as buyer_email, u.contact_number as buyer_contact,
            sl.title as swap_listing_title,
            sl.condition as swap_listing_condition,
            sl.category as swap_listing_category,
            u2.display_name as swap_listing_owner
        FROM offers o
        JOIN users u ON o.buyer_id = u.id
        LEFT JOIN listings sl ON o.swap_listing_id = sl.id
        LEFT JOIN users u2 ON sl.seller_id = u2.id
        WHERE o.listing_id = ? AND o.status = ?
        ORDER BY o.created_at DESC
    """, (listing_id, status_filter)).fetchall()


@offers_bp.route("/api/offers/listing/<int:listing_id>", methods=["GET"])
@require_auth
def get_listing_offers(listing_id):
    """View all pending offers for a listing (US-12).

    All 8 acceptance criteria covered.
    """
    current_user_id = get_current_user_id()
    conn = get_db()

    # AC7 & AC3: Verify ownership and listing exists
    listing, error_response = _verify_listing_ownership(
        listing_id, current_user_id, conn
    )
    if error_response:
        return error_response

    # AC5: Get status filter (default: pending)
    status_filter = request.args.get("status", "pending").lower()

    # AC6 & AC2: Fetch offers with all details, sorted by newest first
    offers = _fetch_offers_for_listing(listing_id, status_filter, conn)

    # AC1 & AC4: Return offers with all details, or the empty-state message
    return jsonify(build_listing_offers_response(
        listing_id, listing["title"], status_filter,
        [dict(offer) for offer in offers]
    )), 200


def _get_offer_with_listing(offer_id, conn):
    """Fetch offer with listing details for acceptance/rejection validation."""
    return conn.execute("""
        SELECT
            o.*,
            l.seller_id, l.title as listing_title, l.status as listing_status,
            l.is_deleted as listing_is_deleted
        FROM offers o
        JOIN listings l ON o.listing_id = l.id
        WHERE o.id = ?
    """, (offer_id,)).fetchone()


def _accept_and_reject_offers(offer_id, listing_id, conn):
    """Accept offer and auto-reject competing offers atomically."""
    conn.execute(
        """UPDATE offers
           SET status = 'accepted', updated_at = datetime('now')
           WHERE id = ?""",
        (offer_id,)
    )

    result = conn.execute(
        """UPDATE offers
           SET status = 'rejected', updated_at = datetime('now')
           WHERE listing_id = ? AND id != ? AND status = 'pending'""",
        (listing_id, offer_id)
    )

    return result.rowcount


def _create_transaction(offer, conn):
    """Create transaction record for accepted offer (US-13, US-23)."""
    transaction_type, amount, swap_listing_id = derive_transaction_fields(
        offer["offer_type"], offer["price_offer"], offer["swap_listing_id"]
    )

    cursor = conn.execute("""
        INSERT INTO transactions
        (offer_id, listing_id, seller_id, buyer_id,
         transaction_type, amount, swap_listing_id, status)
        VALUES (?, ?, ?, ?, ?, ?, ?, 'completed')
    """, (
        offer["id"],
        offer["listing_id"],
        offer["seller_id"],
        offer["buyer_id"],
        transaction_type,
        amount,
        swap_listing_id
    ))

    return cursor.lastrowid, transaction_type


@offers_bp.route("/api/offers/<int:offer_id>/accept", methods=["PUT"])
@require_auth
def accept_offer(offer_id):
    """Accept an offer and auto-reject all others (US-13).

    All 10 acceptance criteria covered.
    """
    current_user_id = get_current_user_id()
    conn = get_db()

    # AC6, AC7, AC8: Validate offer can be accepted
    offer = _get_offer_with_listing(offer_id, conn)
    is_valid, error, status_code = validate_offer_acceptance(offer, current_user_id)
    if not is_valid:
        return jsonify({"error": error}), status_code

    # AC4: Atomic operation with rollback
    try:
        # AC3: Accept offer and auto-reject competing offers
        rejected_count = _accept_and_reject_offers(
            offer_id, offer["listing_id"], conn
        )

        # AC2: Create transaction record
        transaction_id, transaction_type = _create_transaction(offer, conn)

        conn.commit()

        return jsonify({
            "message": "Offer accepted and transaction created successfully",
            "offer_id": offer_id,
            "transaction_id": transaction_id,
            "rejected_count": rejected_count,
            "transaction_type": transaction_type
        }), 200

    except (ValueError, TypeError, KeyError):
        conn.rollback()
        return jsonify({
            "error": "Failed to accept offer. Please try again."
        }), 500


@offers_bp.route("/api/offers/<int:offer_id>/reject", methods=["PUT"])
@require_auth
def reject_offer(offer_id):
    """Reject a pending offer (US-22).

    All 9 acceptance criteria covered. Unlike accept, rejection only
    touches the single offer — other pending offers on the same listing
    are left untouched (AC2), the listing itself stays active (AC3), and
    no transaction record is created (AC5).
    """
    current_user_id = get_current_user_id()
    conn = get_db()

    # AC6, AC7, AC8: Validate offer can be rejected
    offer = _get_offer_with_listing(offer_id, conn)
    is_valid, error, status_code = validate_offer_rejection(offer, current_user_id)
    if not is_valid:
        return jsonify({"error": error}), status_code

    try:
        # AC1, AC2: Reject only this offer, leave every other offer untouched
        conn.execute(
            """UPDATE offers
               SET status = 'rejected', updated_at = datetime('now')
               WHERE id = ?""",
            (offer_id,)
        )
        conn.commit()

        return jsonify({
            "message": "Offer rejected successfully",
            "offer_id": offer_id,
            "status": "rejected"
        }), 200

    except (ValueError, TypeError, KeyError):
        conn.rollback()
        return jsonify({
            "error": "Failed to reject offer. Please try again."
        }), 500


def _fetch_offers_for_buyer(buyer_id, conn):
    """Fetch all offers submitted by a buyer, across listings, newest first.

    Includes the listing's seller name and (for swap offers) the swapped
    item's own details, so a buyer can read each offer without a second
    lookup (US-33 AC2/AC4).
    """
    return conn.execute("""
        SELECT
            o.id, o.listing_id, o.offer_type, o.price_offer,
            o.swap_listing_id, o.status, o.created_at, o.updated_at,
            l.title as listing_title,
            u.display_name as seller_name,
            sl.title as swap_listing_title,
            sl.condition as swap_listing_condition,
            sl.category as swap_listing_category
        FROM offers o
        JOIN listings l ON o.listing_id = l.id
        JOIN users u ON l.seller_id = u.id
        LEFT JOIN listings sl ON o.swap_listing_id = sl.id
        WHERE o.buyer_id = ?
        ORDER BY o.created_at DESC
    """, (buyer_id,)).fetchall()


@offers_bp.route("/api/offers/mine", methods=["GET"])
@offers_bp.route("/api/offers/my", methods=["GET"])
@require_auth
def get_my_offers():
    """View the current user's own submitted offers (US-22 AC4, US-33).

    Lets a buyer see when their offer status has changed to REJECTED
    (or ACCEPTED/PENDING) without needing listing-owner access. Always
    scoped to the caller's own buyer_id — there is no way to pass another
    user's id to this endpoint, which is how AC7 (no access to another
    user's submitted offers) is satisfied structurally rather than via an
    extra ownership check.
    """
    buyer_id = get_current_user_id()
    conn = get_db()

    offers = _fetch_offers_for_buyer(buyer_id, conn)

    return jsonify(build_my_offers_response([dict(offer) for offer in offers])), 200


def _fetch_transactions_for_user(user_id, conn):
    """Fetch all transactions where the user is buyer or seller, newest first.

    Only display_name is pulled for the counterparty (AC9: public details
    only) — no email, contact number, or other account fields are exposed.
    """
    return conn.execute("""
        SELECT
            t.id, t.offer_id as accepted_offer_id, t.listing_id,
            l.title as listing_title,
            t.swap_listing_id, sl.title as swap_listing_title,
            t.transaction_type, t.amount, t.status, t.transaction_date,
            t.buyer_id, ub.display_name as buyer_name,
            t.seller_id, us.display_name as seller_name
        FROM transactions t
        JOIN listings l ON t.listing_id = l.id
        JOIN users ub ON t.buyer_id = ub.id
        JOIN users us ON t.seller_id = us.id
        LEFT JOIN listings sl ON t.swap_listing_id = sl.id
        WHERE t.buyer_id = ? OR t.seller_id = ?
        ORDER BY t.transaction_date DESC, t.id DESC
    """, (user_id, user_id)).fetchall()


def _fetch_transaction_by_id(transaction_id, conn):
    """Fetch a single transaction by id, with full listing detail (US-42).

    Unlike the history-list query, this also pulls each listing's
    description/condition/category — not just its title — so the detail
    view can show full "original/target listing" (AC3) and "swapped
    listing" (AC4) information, not just a name.

    Soft-deleting or editing a listing only flags/updates its row, never
    removes it (US-36), so this join always still resolves after either
    change (AC10).
    """
    return conn.execute("""
        SELECT
            t.id, t.offer_id as accepted_offer_id, t.listing_id,
            l.title as listing_title, l.description as listing_description,
            l.condition as listing_condition, l.category as listing_category,
            t.swap_listing_id, sl.title as swap_listing_title,
            sl.description as swap_listing_description,
            sl.condition as swap_listing_condition,
            sl.category as swap_listing_category,
            t.transaction_type, t.amount, t.status, t.transaction_date,
            t.buyer_id, ub.display_name as buyer_name,
            t.seller_id, us.display_name as seller_name
        FROM transactions t
        JOIN listings l ON t.listing_id = l.id
        JOIN users ub ON t.buyer_id = ub.id
        JOIN users us ON t.seller_id = us.id
        LEFT JOIN listings sl ON t.swap_listing_id = sl.id
        WHERE t.id = ?
    """, (transaction_id,)).fetchone()


@offers_bp.route("/api/transactions/<int:transaction_id>", methods=["GET"])
@require_auth
def get_transaction_detail(transaction_id):
    """View a single transaction's full detail (US-43 status, US-42 detail).

    Only the buyer or seller in the transaction may view it — everyone
    else gets 404 (transaction doesn't exist, from their point of view)
    to avoid confirming a transaction id exists at all to a non-participant.
    """
    current_user_id = get_current_user_id()
    conn = get_db()

    row = _fetch_transaction_by_id(transaction_id, conn)
    if not row or current_user_id not in (row["buyer_id"], row["seller_id"]):
        return jsonify({"error": "Transaction not found"}), 404

    return jsonify(build_transaction_detail_response(dict(row), current_user_id)), 200


@offers_bp.route("/api/transactions", methods=["GET"])
@require_auth
def get_transaction_history():
    """View the current user's completed transaction history (US-23, US-32).

    A single shared endpoint covers both AC3 (buyer view) and AC4 (seller
    view) — each transaction row is tagged with the caller's role in it.
    Rows are already ordered newest-first by _fetch_transactions_for_user
    (US-32 AC3), and cover both buyer- and seller-side deals for the same
    user (US-32 AC4).
    """
    current_user_id = get_current_user_id()
    conn = get_db()

    rows = _fetch_transactions_for_user(current_user_id, conn)

    transactions = []
    for row in rows:
        txn = dict(row)
        txn["role"] = tag_transaction_role(row["buyer_id"], current_user_id)
        transactions.append(txn)

    return jsonify(build_transaction_history_response(transactions)), 200


# ---------------------------------------------------------------------------
# Page routes (server-rendered frontend for Offers & Transactions)
# ---------------------------------------------------------------------------

@offers_bp.route("/offers/mine", methods=["GET"])
@offers_bp.route("/my-offers", methods=["GET"])
def my_offers_page():
    """US-22 AC4 / US-33: page listing the buyer's own submitted offers.

    Loads client-side from GET /api/offers/mine so a buyer can see a
    rejected offer's status without needing listing-owner access.
    """
    guard = _page_auth_required()
    if guard:
        return guard
    return render_template('offers/my_offers.html', protected=True)


@offers_bp.route("/transactions", methods=["GET"])
def transaction_history_page():
    """US-23 AC3/AC4: page listing the current user's transaction history.

    Loads client-side from GET /api/transactions; one shared page serves
    both the buyer and seller view, same as the JSON endpoint underneath.
    """
    guard = _page_auth_required()
    if guard:
        return guard
    return render_template('offers/transactions.html', protected=True)


@offers_bp.route("/transactions/<int:transaction_id>", methods=["GET"])
def transaction_detail_page(transaction_id):
    """US-42: page showing one transaction's full detail.

    Loads client-side from GET /api/transactions/<id>; unauthenticated
    visitors are redirected to /login (AC9), same as the other pages
    in this blueprint.
    """
    guard = _page_auth_required()
    if guard:
        return guard
    return render_template(
        'offers/transaction_detail.html', protected=True, transaction_id=transaction_id
    )
