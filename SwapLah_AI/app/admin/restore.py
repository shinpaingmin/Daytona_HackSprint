"""Admin Restore Removed Listing — US-28 (REST/JSON, admin-only).

    GET  /api/admin/listings/removed         list soft-deleted listings
    POST /api/admin/listings/<id>/restore    restore a soft-deleted listing

Auth matches the app's API convention (session['user_id'], see admin/routes.py):
  not logged in / suspended -> 401 (empty body)
  logged in but not admin   -> 403 (JSON error)

'Removed' here means a listing soft-deleted via US-26/US-36 (is_deleted = 1,
status = 'deleted'). Restoring reverses both flags (is_deleted = 0,
status = 'active') so the listing reappears in the public browse — GET
/api/listings filters `status = 'active' AND is_deleted = 0`. Admin-removed
listings (US-05, status = 'removed') are a separate flow and are not shown here.

All SQL is parameterized (DoD: no string-built queries).
"""
from flask import jsonify

from app.db import get_db
from . import admin_bp
from .routes import admin_required, _acting_admin_id
from .utils import (
    record_admin_action,
    ACTION_RESTORE_LISTING,
    TARGET_TYPE_LISTING,
    check_restorable,
    build_removed_listings_payload,
)

# US-28 AC4/AC5: exact user-facing strings (asserted verbatim by the tests).
LISTING_NOT_FOUND = 'Listing not found.'
LISTING_ALREADY_ACTIVE = 'Listing is already active.'

REMOVED_LISTINGS_QUERY = (
    'SELECT l.id, l.title, l.description, l.price, l.price_type, l.category, '
    '       l.condition, l.image, l.status, l.updated_at, '
    '       u.display_name AS seller_name '
    'FROM listings l '
    'JOIN users u ON u.id = l.seller_id '
    'WHERE l.is_deleted = 1 '
    'ORDER BY l.updated_at DESC, l.id DESC'
)


def _serialize_removed(row):
    """Shape a soft-deleted listing row for the admin removed-listings view."""
    return {
        'id': row['id'],
        'title': row['title'],
        'description': row['description'],
        'price': row['price'],
        'price_type': row['price_type'],
        'category': row['category'],
        'condition': row['condition'],
        'image': row['image'],
        'status': row['status'],
        'seller_name': row['seller_name'],
        'removed_at': row['updated_at'],
    }


@admin_bp.route('/api/admin/listings/removed', methods=['GET'])
@admin_required
def removed_listings():
    """US-28 AC1/AC6: list every soft-deleted listing, newest removal first.

    Each row carries the title, seller display name, description and the removal
    timestamp. Returns an empty list plus a message when nothing is currently
    removed (AC6).
    """
    rows = get_db().execute(REMOVED_LISTINGS_QUERY).fetchall()
    payload = build_removed_listings_payload([_serialize_removed(r) for r in rows])
    return jsonify(payload), 200


@admin_bp.route('/api/admin/listings/<int:listing_id>/restore', methods=['POST'])
@admin_required
def restore_listing(listing_id):
    """US-28 AC2/AC4/AC5: restore a soft-deleted listing.

    AC2: flips is_deleted -> 0 and status -> 'active' (reversing the US-26/US-36
         soft delete) so the listing reappears in the public browse (AC3); 200.
    AC4: unknown listing id -> 404 'Listing not found.'
    AC5: a listing that is not currently removed -> 409 'Listing is already active.'
    """
    db = get_db()
    # SAST rule flags any Flask-request value reaching db.execute(), even when
    # only bound as a `?` parameter (as here). See SECURITY_FINDINGS_LOG.md.
    listing = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, title, is_deleted FROM listings WHERE id = ?', (listing_id,)
    ).fetchone()

    result = check_restorable(listing)
    if result == 'not_found':
        return jsonify({'error': LISTING_NOT_FOUND}), 404
    if result == 'already_active':
        return jsonify({'error': LISTING_ALREADY_ACTIVE}), 409

    db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        "UPDATE listings SET is_deleted = 0, status = 'active', "
        'updated_at = CURRENT_TIMESTAMP WHERE id = ?',
        (listing_id,),
    )
    db.commit()

    # US-35 AC4: success path only — below the 404 (not found) and the 409
    # (already active) rejections above, so a refused restore is never logged.
    record_admin_action(
        db, _acting_admin_id(), ACTION_RESTORE_LISTING, TARGET_TYPE_LISTING,
        listing_id, listing['title'],
    )
    return jsonify({'message': f"Listing '{listing['title']}' restored"}), 200
