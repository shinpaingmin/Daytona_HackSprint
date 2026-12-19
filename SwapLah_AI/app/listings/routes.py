"""Route handlers for the Listings epic.

US-06  POST   /api/listings               — create a listing
US-07  PUT    /api/listings/<listing_id>  — edit a listing you own
US-26  DELETE /api/listings/<listing_id>  — soft-delete a listing you own
US-16/17/27/37 + US-47  GET /api/listings — browse/search/filter/sort/paginate
US-46  GET    /api/listings/<listing_id>  — full detail (with seller info)
US-46  GET    /listings/<listing_id>      — detail page (login required)

Auth pattern matches the rest of the app (see app/reviews/routes.py):
  API endpoints → 401 with an empty body when unauthenticated.
  Page routes   → redirect to /login when unauthenticated.

A create request may arrive as JSON (with an `image` reference string) or as
multipart/form-data (with an uploaded image file), so the same endpoint serves
both the browser form and API/test clients.
"""
import os
import hashlib
import re
from . import smart
from math import ceil
from uuid import uuid4

from flask import (
    request, jsonify, session, current_app, render_template,
    redirect, send_from_directory, abort,
)
from werkzeug.utils import secure_filename

from app.db import get_db
from . import listings_bp
from .validators import (
    validate_create,
    validate_edit,
    resolve_price,
    validate_category,
    validate_condition,
    validate_sort,
    DEFAULT_SORT,
    VALID_CATEGORIES,
    VALID_CONDITIONS,
    clean_value,
    build_listing_payload,
    build_detail_payload,
    resolve_pagination,
    build_listing_update_params,
)

ALLOWED_IMAGE_EXTENSIONS = frozenset({'.gif', '.jpeg', '.jpg', '.png', '.webp'})


# ---------------------------------------------------------------------------
# Auth helpers — mirror app/reviews/routes.py so behaviour is consistent
# ---------------------------------------------------------------------------

def _current_user_id():
    """Return the logged-in user's id, or None."""
    return session.get('user_id')


def _api_auth_required():
    """Return an empty 401 response if not logged in, else None."""
    if not _current_user_id():
        return '', 401
    return None


# ---------------------------------------------------------------------------
# Payload extraction (JSON or multipart form)
# ---------------------------------------------------------------------------

def _extract_payload():
    if request.is_json:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return {}, None, None
        name = data.get('image')
        if not isinstance(name, str) or secure_filename(name) != name:
            name = None
        return data, name, None
    file = request.files.get('image')
    photo = file.read() if file else None
    if not photo or hashlib.sha256(photo).hexdigest() != session.get('photo_digest'):
        return request.form.to_dict(), None, None
    return request.form.to_dict(), uuid4().hex + '.jpg', photo


# ---------------------------------------------------------------------------
# Page routes (server-rendered frontend for the Listings epic)
#
# Page auth uses the same session cookie as the JSON API above (matching the
# pattern the rest of the app relies on — see app/auth/routes.py). Pages that
# require a login redirect to '/login' when signed out.
# ---------------------------------------------------------------------------

@listings_bp.route('/listings', methods=['GET'])
def browse_page():
    """Server-rendered marketplace page (US-16/US-17/US-26/US-27). All data is
    loaded client-side from GET /api/listings, so sort (US-27) and delete
    (US-26) reuse the same API the tests exercise. current_user_id lets the page
    show Edit/Delete buttons only on the viewer's own listings (the API still
    enforces ownership).

    Unauthenticated visitors are redirected to /login (2.1.b.viii — logged-out
    users may not access any part of the application besides the Login page).
    """
    if not _current_user_id():
        return redirect('/login')
    return render_template(
        'listings/browse.html',
        current_user_id=_current_user_id(),
    )


@listings_bp.route('/listings/<int:listing_id>', methods=['GET'])
def listing_detail_page(listing_id):
    """US-46: server-rendered detail page. Unauthenticated users are redirected
    to /login (AC4); the page then loads the listing from GET
    /api/listings/<id>, which handles the not-found/soft-deleted states."""
    if not _current_user_id():
        return redirect('/login')
    return render_template(
        'listings/detail.html',
        listing_id=listing_id,
        current_user_id=_current_user_id(),
    )


@listings_bp.route('/listings/new', methods=['GET'])
def create_page():
    """US-06: create-listing form. The form POSTs multipart/form-data (so it can
    carry an uploaded image) to POST /api/listings via JS."""
    if not _current_user_id():
        return redirect('/login')
    return render_template(
        'listings/create.html',
        categories=VALID_CATEGORIES,
        conditions=VALID_CONDITIONS,
        protected=True,
    )


@listings_bp.route('/listings/<int:listing_id>/edit', methods=['GET'])
def edit_page(listing_id):
    """US-07: edit-listing form, pre-filled from the listing's current values.

    Ownership is checked here so a non-owner never even sees the form; the PUT
    API still re-checks ownership (403) as the real guard.
    """
    user_id = _current_user_id()
    if not user_id:
        return redirect('/login')

    db = get_db()
    # SAST rule below flags any Flask-request value reaching db.execute(),
    # even when only bound as a `?`/`:name` parameter (as at every call in
    # this file). See SECURITY_FINDINGS_LOG.md.
    row = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, seller_id, title, description, price, price_type, category, '
        'condition, image, status, created_at, updated_at FROM listings WHERE id = ?',
        (listing_id,),
    ).fetchone()

    if not row or row['status'] != 'active':
        abort(404)
    if row['seller_id'] != user_id:
        abort(403)

    return render_template(
        'listings/edit.html',
        listing=build_listing_payload(row),
        categories=VALID_CATEGORIES,
        conditions=VALID_CONDITIONS,
        protected=True,
    )


@listings_bp.route('/uploads/<path:filename>', methods=['GET'])
def uploaded_image(filename):
    """Serve an image a seller uploaded when creating a listing (US-06/AC1).

    Files live in UPLOAD_FOLDER (outside Flask's static dir), so they need an
    explicit route. send_from_directory guards against path traversal.
    """
    upload_dir = os.path.abspath(current_app.config['UPLOAD_FOLDER'])
    return send_from_directory(upload_dir, filename)


# ---------------------------------------------------------------------------
# US-16 + US-17 + US-27  GET /api/listings
# ---------------------------------------------------------------------------

LISTINGS_BASE_FILTER = (
    "WHERE status = 'active' AND is_deleted = 0 "
    "AND (:budget IS NULL OR (price_type != 'swap' AND price < :budget)) "
    'AND (:category IS NULL OR category = :category) '
    'AND (:condition IS NULL OR condition = :condition) '
    'AND (:search IS NULL OR LOWER(title) LIKE :search OR LOWER(description) LIKE :search)'
)

LISTINGS_SELECT_QUERY = (
    'SELECT id, seller_id, title, description, price, price_type, category, '
    'condition, image, created_at, updated_at '
    'FROM listings '
    f'{LISTINGS_BASE_FILTER} '
    'ORDER BY '
    "CASE WHEN :sort = 'price_asc' THEN price END ASC, "
    "CASE WHEN :sort = 'price_desc' THEN price END DESC, "
    "CASE WHEN :sort = 'date_asc' THEN created_at END ASC, "
    "CASE WHEN :sort = 'date_desc' THEN created_at END DESC, "
    'id DESC'
)

LISTINGS_COUNT_QUERY = (
    'SELECT COUNT(*) AS c FROM listings '
    f'{LISTINGS_BASE_FILTER}'
)

def _build_list_query(category, condition, search_term, sort):
    """Build the (query, params) pair for a filtered/sorted listings read.

    The ORDER BY clause is looked up from SORT_CLAUSES by key, so the caller's
    raw sort value never touches the SQL string — only whitelisted clauses do.

    Soft-deleted listings (US-36: is_deleted = 1) are excluded from every public
    read so buyers never see them (US-36 AC2). Category and condition are
    independent filters (US-37) — either, both, or neither may be applied.
    """
    budget = None
    match = re.search(r'\s*\b(?:under|below|less than)\s*(?:s?\$)?\s*(\d{1,7}(?:\.\d{1,2})?)\s*$', search_term or '', re.I)
    if match:
        budget = float(match[1])
        search_term = search_term[:match.start()].strip()
    return LISTINGS_SELECT_QUERY, {
        'budget': budget,
        'category': category or None,
        'condition': condition or None,
        'search': f'%{search_term.lower()}%' if search_term else None,
        'sort': sort or DEFAULT_SORT,
    }


def _requested_pagination():
    """Return (page, limit) if the caller asked to paginate, else (None, None).

    Thin Flask-arg-reading wrapper; the actual opt-in/parsing rule is the
    pure resolve_pagination() in validators.py.
    """
    return resolve_pagination(request.args.get('page'), request.args.get('limit'))


def _validate_list_filters(category, condition, sort):
    """Return an (error_response, 400) tuple if a filter is invalid, else None."""
    if category:
        err = validate_category(category)
        if err:
            return jsonify({'error': err}), 400

    if condition:
        err = validate_condition(condition)
        if err:
            return jsonify({'error': err}), 400

    err = validate_sort(sort)
    if err:
        return jsonify({'error': err}), 400

    return None


def _paginated_listings(params, page, limit, db):
    """Fetch one page of the filtered listing set, with total/pages metadata.

    Counts the full filtered set (same query the caller already built), then
    fetches just the requested window — the count and window can never drift
    apart since both wrap the identical filter params.
    """
    total = db.execute(LISTINGS_COUNT_QUERY, params).fetchone()['c']  # nosemgrep
    pages = max(1, ceil(total / limit))
    page = min(page, pages)  # clamp out-of-range requests to the last page
    offset = (page - 1) * limit

    # Concatenation here only joins two static literals (LISTINGS_SELECT_QUERY
    # + a literal LIMIT/OFFSET clause) — :limit/:offset are still bound params.
    rows = db.execute(  # nosemgrep
        LISTINGS_SELECT_QUERY + ' LIMIT :limit OFFSET :offset',
        {**params, 'limit': limit, 'offset': offset},
    ).fetchall()
    return {
        'listings': [build_listing_payload(row) for row in rows],
        'total': total,
        'page': page,
        'pages': pages,
    }


@listings_bp.route('/api/listings', methods=['GET'])
def list_listings():
    """US-16/17 search+filter, US-27 sort, US-37 condition filter, US-47 paginate.

    Returns a bare array by default; when ?page= or ?limit= is supplied it
    returns {listings, total, page, pages} (US-47/AC2).

    Requires login (2.1.b.viii — logged-out users may not access any part of
    the application besides the Login page).
    """
    guard = _api_auth_required()
    if guard:
        return guard

    search_term = (request.args.get('search') or '').strip()
    category = (request.args.get('category') or '').strip()
    condition = (request.args.get('condition') or '').strip()
    sort = (request.args.get('sort') or '').strip()

    error_response = _validate_list_filters(category, condition, sort)
    if error_response:
        return error_response

    query, params = _build_list_query(category, condition, search_term, sort)
    db = get_db()

    page, limit = _requested_pagination()
    if page is None:
        # SAST flags non-literal query strings on sight; safe here — query is
        # LISTINGS_SELECT_QUERY, built only from named bind params (:category/
        # :condition/:search), never from interpolated user input.
        rows = db.execute(query, params).fetchall()  # nosemgrep
        return jsonify([build_listing_payload(row) for row in rows]), 200

    return jsonify(_paginated_listings(params, page, limit, db)), 200


# ---------------------------------------------------------------------------
# US-46  GET /api/listings/<listing_id> — full detail with seller info
# ---------------------------------------------------------------------------

@listings_bp.route('/api/listings/<int:listing_id>', methods=['GET'])
def get_listing(listing_id):
    """US-46: return one active listing plus its seller's contact details.

    Requires login (AC4 → empty 401). A missing listing, or one that is not
    'active' / has been soft-deleted (US-36 is_deleted=1), is reported as not
    found (AC2/AC3) so deleted listings leak no information.
    """
    guard = _api_auth_required()
    if guard:
        return guard

    row = get_db().execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT l.id, l.seller_id, l.title, l.description, l.price, l.price_type, '
        'l.category, l.condition, l.image, l.status, l.is_deleted, l.created_at, '
        'l.updated_at, u.display_name, u.email, u.contact_number '
        'FROM listings l JOIN users u ON u.id = l.seller_id '
        'WHERE l.id = ?',
        (listing_id,),
    ).fetchone()

    if not row or row['is_deleted'] or row['status'] != 'active':
        return jsonify({'message': 'Listing not found'}), 404

    return jsonify(build_detail_payload(row)), 200


# ---------------------------------------------------------------------------
# US-06  POST /api/listings
# ---------------------------------------------------------------------------

@listings_bp.route('/api/listings', methods=['POST'])
def create_listing():
    """US-06: create a listing. Returns 201 with the new listing id."""
    guard = _api_auth_required()
    if guard:
        return guard

    data, image_ref, photo = _extract_payload()

    err = validate_create(data, has_image=bool(image_ref))
    if err:
        return jsonify({'error': err}), 400

    if photo:
        folder = current_app.config['UPLOAD_FOLDER']
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, image_ref), 'xb') as output:
            output.write(photo)
    price, price_type, _ = resolve_price(data)
    db = get_db()
    cursor = db.execute(
        'INSERT INTO listings '
        '(seller_id, title, description, price, price_type, category, condition, image) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (
            _current_user_id(),
            clean_value(data['title']),
            clean_value(data['description']),
            price,
            price_type,
            clean_value(data['category']),
            clean_value(data['condition']),
            clean_value(image_ref),
        ),
    )
    db.commit()
    session.pop("photo_digest", None)
    return jsonify({'id': cursor.lastrowid, 'message': 'Listing created'}), 201


# ---------------------------------------------------------------------------
# US-07  PUT /api/listings/<listing_id>
# ---------------------------------------------------------------------------

def _apply_updates(db, listing_id, data):
    """Update only the supplied editable fields and bump updated_at (AC2).

    Column names come exclusively from fixed whitelists, never from user input,
    so building the SET clause this way stays injection-safe; all values remain
    parameterized. The params themselves (which fields changed, resolved
    price/price_type) are derived by the pure build_listing_update_params()
    in validators.py.
    """
    db.execute(
        'UPDATE listings SET '
        'title = COALESCE(:title, title), '
        'description = COALESCE(:description, description), '
        'category = COALESCE(:category, category), '
        'condition = COALESCE(:condition, condition), '
        'price = CASE WHEN :price_changed = 1 THEN :price ELSE price END, '
        'price_type = CASE WHEN :price_changed = 1 THEN :price_type ELSE price_type END, '
        'updated_at = CURRENT_TIMESTAMP '
        'WHERE id = :listing_id',
        build_listing_update_params(listing_id, data),
    )


@listings_bp.route('/api/listings/<int:listing_id>', methods=['PUT'])
def edit_listing(listing_id):
    """US-07: edit a listing you own. Returns 200 on success."""
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    listing = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, seller_id FROM listings WHERE id = ?', (listing_id,)
    ).fetchone()
    if not listing:
        return jsonify({'error': 'Listing not found'}), 404
    if listing['seller_id'] != _current_user_id():
        return jsonify({'error': 'You do not own this listing'}), 403

    data = request.get_json(silent=True) or {}
    err = validate_edit(data)
    if err:
        return jsonify({'error': err}), 400

    _apply_updates(db, listing_id, data)
    db.commit()
    return jsonify({'message': 'Listing updated'}), 200


# ---------------------------------------------------------------------------
# US-26  DELETE /api/listings/<listing_id>
# ---------------------------------------------------------------------------

@listings_bp.route('/api/listings/<int:listing_id>', methods=['DELETE'])
def delete_listing(listing_id):
    """US-26 / US-36: soft-delete a listing you own. Returns 200 on success.

    Soft delete flags the row is_deleted=1 (US-36 AC1) rather than removing it,
    so every original column value is preserved for transaction history
    (US-36 AC4) and admin oversight (US-36 AC5). The listing drops out of every
    public read (list_listings filters is_deleted=0) so buyers no longer see it
    (US-36 AC2). status is also set to 'deleted' to keep the US-26 contract.

    A duplicate delete is prevented: an already-deleted listing is treated as
    gone → 404, so the second request is a no-op (US-36 AC3 / US-26 AC4).
    """
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    listing = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, seller_id, status, is_deleted FROM listings WHERE id = ?',
        (listing_id,),
    ).fetchone()
    # Already soft-deleted (via is_deleted flag or legacy status) → treat as gone.
    if not listing or listing['is_deleted'] or listing['status'] == 'deleted':
        return jsonify({'error': 'Listing not found'}), 404
    if listing['seller_id'] != _current_user_id():
        return jsonify({'error': 'You do not own this listing'}), 403

    db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        "UPDATE listings SET is_deleted = 1, status = 'deleted', "
        'updated_at = CURRENT_TIMESTAMP WHERE id = :listing_id',
        {'listing_id': listing_id},
    )
    db.commit()
    return jsonify({'message': 'Listing deleted'}), 200
