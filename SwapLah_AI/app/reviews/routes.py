"""Route handlers for the Reviews & Trust epic.

US-09  GET  /api/users/<seller_id>/reviews         — view ratings + reviews
US-10  GET  /users/<seller_id>/profile             — seller profile page
US-19/US-29  POST /api/reviews                     — submit a review
US-20  (extends US-09 via ?sort= and ?rating=)
US-29  GET  /transactions/<transaction_id>/review  — leave-review form page
US-30  (extends US-09/US-10 with per-star rating breakdown; suspended
        sellers' profiles return 404)
US-39  POST /api/reviews/<review_id>/response      — seller's one public
        response per review (rendered beneath the review on the profile)
US-40  GET  /reviews/pending                       — my transactions still
        awaiting a review from me, linking to the US-29 form
US-49  (profile rating summary: average/count/empty-state delivered under
        US-09/US-10; this sprint adds the empty-state review count)
US-50  POST /api/reviews/<review_id>/report        — report an inappropriate
        review (surfaced to admins on the US-45 reports panel)

Auth pattern (matches Bhargavi's auth epic):
  API endpoints  → 401 empty body when unauthenticated
  Page routes    → redirect to /login when unauthenticated
  Session key confirmed as session['user_id'] (app/auth/routes.py login()).

Integration: the offers epic records an accepted deal as
     transactions.status='completed' (app/offers/routes.py); the reviews
     test plan refers to it as 'ACCEPTED'. REVIEWABLE_STATUSES accepts both.
"""
import sqlite3

from flask import request, jsonify, session, redirect, render_template

from app.db import get_db
from . import reviews_bp
from .utils import (
    calculate_average_rating,
    calculate_rating_breakdown,
    parse_review_filters,
    enforce_review_authorisation,
    check_duplicate_review,
    validate_response_text,
    validate_review_report,
    REVIEW_REPORT_REASONS,
    evaluate_transaction_reviewability,
    validate_submit_review_body,
    build_review_list,
    evaluate_response_authorisation,
    evaluate_report_authorisation,
)


# ---------------------------------------------------------------------------
# Auth helpers — replace with Bhargavi's decorators once her code is read
# ---------------------------------------------------------------------------

def _current_user_id():
    """Return the logged-in user's id, or None."""
    return session.get('user_id')


def _api_auth_required():
    """Return (empty 401 response) if not logged in, else None."""
    if not _current_user_id():
        return '', 401
    return None


def _page_auth_required():
    """Redirect to /login if not logged in, else None.

    Uses a hardcoded path so tests don't require Bhargavi's auth blueprint.
    TODO: replace '/login' with url_for('auth.login') once blueprint name confirmed.
    """
    if not _current_user_id():
        return redirect('/login')
    return None


# ---------------------------------------------------------------------------
# Shared DB helpers
# ---------------------------------------------------------------------------

def _user_exists(db, user_id):
    row = db.execute('SELECT id FROM users WHERE id = ?', (user_id,)).fetchone()
    return row is not None


def _fetch_reviews(db, seller_id, sort, rating):
    """Query reviews for *seller_id* with optional sort + rating filter.

    LEFT JOINs the seller's response (US-39) so each row carries
    response_text/response_date (NULL when the review has no response yet).
    """
    base = (
        'SELECT r.id, r.reviewer_id, r.rating, r.comment, r.created_at, '
        '       u.display_name AS reviewer_name, '
        '       rr.response_text, rr.created_at AS response_date '
        'FROM reviews r '
        'JOIN users u ON u.id = r.reviewer_id '
        'LEFT JOIN review_responses rr ON rr.review_id = r.id '
        'WHERE r.reviewee_id = ?'
    )
    params = [seller_id]
    if rating is not None:
        base += ' AND r.rating = ?'
        params.append(rating)
    if sort == 'oldest':
        # Tiebreak on id so reviews created in the same second have a stable
        # order (created_at has 1-second resolution).
        base += ' ORDER BY r.created_at ASC, r.id ASC'
    else:
        base += ' ORDER BY r.created_at DESC, r.id DESC'
    # base is built only from static literal fragments appended above; rating
    # and sort never get interpolated into the string — they go through the
    # ?/params list. Safe despite SAST flagging non-literal query strings.
    return db.execute(base, params).fetchall()  # nosemgrep


def _rating_summary(db, seller_id):
    """Overall average (1 dp), total count and per-star breakdown (US-30).

    Computed across ALL of a seller's reviews, independently of any sort/rating
    filter, so the headline trust metrics stay stable when the displayed list
    is filtered (US-09 AC1/AC5, US-30 AC1/AC2).
    """
    rows = db.execute(
        'SELECT rating FROM reviews WHERE reviewee_id = ?', (seller_id,)
    ).fetchall()
    return calculate_average_rating(rows), len(rows), calculate_rating_breakdown(rows)


# ---------------------------------------------------------------------------
# US-09 + US-20  GET /api/users/<seller_id>/reviews
# ---------------------------------------------------------------------------

@reviews_bp.route('/api/users/<int:seller_id>/reviews', methods=['GET'])
def get_seller_reviews(seller_id):
    """US-09/AC6 + US-20: authenticated users view a seller's reviews."""
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    if not _user_exists(db, seller_id):
        return jsonify({'error': 'Seller not found'}), 404

    sort, rating, err = parse_review_filters(request.args)
    if err:
        return jsonify({'error': err}), 400

    # average + count + breakdown = ALL reviews (overall trust metrics);
    # list = filtered view
    average, total, breakdown = _rating_summary(db, seller_id)
    rows = _fetch_reviews(db, seller_id, sort, rating)

    return jsonify({
        'average_rating': average,
        'review_count': total,
        'rating_breakdown': breakdown,
        'reviews': build_review_list(rows),
    }), 200


# ---------------------------------------------------------------------------
# US-10  GET /users/<seller_id>/profile
# ---------------------------------------------------------------------------

@reviews_bp.route('/users/<int:seller_id>/profile', methods=['GET'])
def seller_profile(seller_id):
    """US-10/AC5 + US-30: page route — unauthenticated users are redirected
    to /login; a suspended seller's profile is not viewable (US-30 AC5)."""
    guard = _page_auth_required()
    if guard:
        return guard

    db = get_db()
    # SAST rule below flags any Flask-request value reaching db.execute(),
    # even when only bound as a `?` parameter (as here and below). See
    # SECURITY_FINDINGS_LOG.md.
    seller = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, display_name, account_status FROM users WHERE id = ?',
        (seller_id,),
    ).fetchone()
    if not seller:
        return 'Not found', 404
    if seller['account_status'] != 'active':
        # US-30 AC5: suspended (or otherwise deactivated) seller → 404.
        return 'This user is no longer active.', 404

    # Reuse the same query + filter logic as the US-09 API (DRY). A page should
    # not 400 on a stray query string, so invalid params fall back to defaults.
    sort, rating, err = parse_review_filters(request.args)
    if err:
        sort, rating = 'newest', None
    average, total, breakdown = _rating_summary(db, seller_id)
    rows = _fetch_reviews(db, seller_id, sort, rating)

    return render_template(
        'reviews/seller_profile.html',
        seller=dict(seller),
        reviews=[dict(r) for r in rows],
        average_rating=average,
        review_count=total,
        rating_breakdown=breakdown,
        report_reasons=REVIEW_REPORT_REASONS,
    )


# ---------------------------------------------------------------------------
# US-19  POST /api/reviews
# ---------------------------------------------------------------------------

def _get_transaction(db, transaction_id):
    return db.execute(
        'SELECT id, buyer_id, seller_id, status FROM transactions WHERE id = ?',
        (transaction_id,),
    ).fetchone()


def _authorise_review(db, transaction_id, reviewer_id):
    """Validate transaction access for US-19. Returns (reviewee_id, error_tuple_or_None).

    The two checks needing only the fetched row (exists? completed?) are the
    pure evaluate_transaction_reviewability(); participant authorisation and
    duplicate detection stay here since the latter needs a DB call, and this
    order keeps that call from ever running needlessly.
    """
    transaction = _get_transaction(db, transaction_id)
    error = evaluate_transaction_reviewability(transaction)
    if error:
        message, status_code = error
        return None, (jsonify({'error': message}), status_code)

    reviewee_id = enforce_review_authorisation(transaction, reviewer_id)
    if reviewee_id is None:
        return None, (jsonify({'error': 'You are not a participant in this transaction'}), 403)
    if check_duplicate_review(db, transaction_id, reviewer_id):
        return None, (jsonify({'error': 'You have already reviewed this transaction'}), 409)
    return reviewee_id, None


@reviews_bp.route('/api/reviews', methods=['POST'])
def submit_review():
    """US-19: submit a review for a finalised transaction ('completed'/'ACCEPTED')."""
    guard = _api_auth_required()
    if guard:
        return guard

    reviewer_id = _current_user_id()
    data = request.get_json(silent=True)

    err = validate_submit_review_body(data)
    if err:
        return jsonify({'error': err}), 400

    db = get_db()
    reviewee_id, auth_err = _authorise_review(db, data['transaction_id'], reviewer_id)
    if auth_err:
        return auth_err

    try:
        db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
            'INSERT INTO reviews '
            '(transaction_id, reviewer_id, reviewee_id, rating, comment) '
            'VALUES (?, ?, ?, ?, ?)',
            (data['transaction_id'], reviewer_id, reviewee_id,
             data['rating'], data.get('comment')),
        )
        db.commit()
    except sqlite3.IntegrityError:
        # Backstop for a race that slips past check_duplicate_review (the
        # UNIQUE(transaction_id, reviewer_id) constraint catches it). Roll
        # back so the failed INSERT's transaction releases its lock.
        db.rollback()
        return jsonify({'error': 'You have already reviewed this transaction'}), 409
    return jsonify({'message': 'Review submitted successfully'}), 201


# ---------------------------------------------------------------------------
# US-29  GET /transactions/<transaction_id>/review — leave-review form page
# ---------------------------------------------------------------------------

@reviews_bp.route('/transactions/<int:transaction_id>/review', methods=['GET'])
def leave_review_page(transaction_id):
    """US-29: form page to review the other party of one transaction.

    Only renders the form; the submit itself goes through POST /api/reviews,
    which stays the single source of truth for status/duplicate/rating rules
    (those errors are shown inline by the page's JS on submit).
    """
    guard = _page_auth_required()
    if guard:
        return guard

    db = get_db()
    transaction = _get_transaction(db, transaction_id)
    if not transaction:
        return 'Transaction not found', 404

    reviewee_id = enforce_review_authorisation(transaction, _current_user_id())
    if reviewee_id is None:
        return 'You are not a participant in this transaction', 403

    reviewee = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, display_name FROM users WHERE id = ?', (reviewee_id,)
    ).fetchone()

    return render_template(
        'reviews/leave_review.html',
        transaction_id=transaction_id,
        reviewee=dict(reviewee) if reviewee else
        {'id': reviewee_id, 'display_name': 'this user'},
    )


# ---------------------------------------------------------------------------
# US-39  POST /api/reviews/<review_id>/response — seller responds to a review
# ---------------------------------------------------------------------------

@reviews_bp.route('/api/reviews/<int:review_id>/response', methods=['POST'])
def submit_review_response(review_id):
    """US-39: the reviewed seller posts their single public response.

    AC1 201 saved · AC2 403 not the reviewee · AC3 409 already responded ·
    AC4/AC5 400 empty/too long · AC6 401 anon. AC3 is enforced purely by the
    UNIQUE(review_id) constraint — no read-then-write window to race.
    """
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    review = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, reviewee_id FROM reviews WHERE id = ?', (review_id,)
    ).fetchone()
    error = evaluate_response_authorisation(review, _current_user_id())
    if error:
        message, status_code = error
        return jsonify({'error': message}), status_code

    data = request.get_json(silent=True) or {}
    err = validate_response_text(data.get('response_text'))
    if err:
        return jsonify({'error': err}), 400

    try:
        db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
            'INSERT INTO review_responses (review_id, responder_id, response_text) '
            'VALUES (?, ?, ?)',
            (review_id, _current_user_id(), data['response_text'].strip()),
        )
        db.commit()
    except sqlite3.IntegrityError:
        # UNIQUE(review_id) — the database-level one-response-per-review
        # rule (US-39 AC3 / DoD) — rejected a duplicate response. Roll back
        # so the failed INSERT's transaction releases its lock.
        db.rollback()
        return jsonify({'error': 'Only one response is permitted per review'}), 409
    return jsonify({'message': 'Response posted successfully'}), 201


# ---------------------------------------------------------------------------
# US-40  GET /reviews/pending — my transactions still awaiting my review
# ---------------------------------------------------------------------------

def _fetch_pending_reviews(db, user_id):
    """Completed transactions *user_id* participates in but has not reviewed.

    Participant + NOT EXISTS(my review) filtering happens server-side in this
    query (US-40 AC1/AC2/AC5). Statuses mirror REVIEWABLE_STATUSES — a deal
    the offers epic finalised as 'completed' (wiki: 'ACCEPTED').
    """
    return db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT t.id, t.transaction_date, l.title AS listing_title, '
        '       u.display_name AS other_party_name '
        'FROM transactions t '
        'JOIN listings l ON l.id = t.listing_id '
        'JOIN users u ON u.id = '
        '     CASE WHEN t.buyer_id = ? THEN t.seller_id ELSE t.buyer_id END '
        "WHERE (t.buyer_id = ? OR t.seller_id = ?) "
        "  AND lower(t.status) IN ('completed', 'accepted') "
        '  AND NOT EXISTS (SELECT 1 FROM reviews r '
        '                  WHERE r.transaction_id = t.id AND r.reviewer_id = ?) '
        'ORDER BY t.transaction_date DESC, t.id DESC',
        (user_id, user_id, user_id, user_id),
    ).fetchall()


@reviews_bp.route('/reviews/pending', methods=['GET'])
def pending_reviews_page():
    """US-40: page listing my not-yet-reviewed completed transactions.

    Each entry links to the US-29 form for that exact transaction (AC4);
    unauthenticated visitors are redirected to /login (AC6).
    """
    guard = _page_auth_required()
    if guard:
        return guard

    db = get_db()
    pending = _fetch_pending_reviews(db, _current_user_id())
    return render_template(
        'reviews/pending_reviews.html',
        pending=[dict(row) for row in pending],
    )


# ---------------------------------------------------------------------------
# US-50  POST /api/reviews/<review_id>/report — report an inappropriate review
# ---------------------------------------------------------------------------

@reviews_bp.route('/api/reviews/<int:review_id>/report', methods=['POST'])
def report_review(review_id):
    """US-50: report an abusive/fake/off-topic review to the admins.

    AC1 201 saved as PENDING · AC2 400 missing/invalid reason or description ·
    AC3 403 reporting your own review · AC4 409 duplicate (enforced purely by
    the UNIQUE(review_id, reporter_id) constraint — no read-then-write race) ·
    AC7 401 unauthenticated (the page hosting the form redirects to /login).
    The reported review stays visible and counted until an admin acts (AC5).
    """
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    review = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'SELECT id, reviewer_id FROM reviews WHERE id = ?', (review_id,)
    ).fetchone()
    error = evaluate_report_authorisation(review, _current_user_id())
    if error:
        message, status_code = error
        return jsonify({'error': message}), status_code

    data = request.get_json(silent=True) or {}
    err = validate_review_report(data.get('reason'), data.get('description'))
    if err:
        return jsonify({'error': err}), 400

    try:
        db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
            'INSERT INTO review_reports '
            '(review_id, reporter_id, reason, description) '
            'VALUES (?, ?, ?, ?)',
            (review_id, _current_user_id(), data['reason'],
             data['description'].strip()),
        )
        db.commit()
    except sqlite3.IntegrityError:
        # UNIQUE(review_id, reporter_id) — the database-level duplicate guard
        # (US-50 AC4 / DoD). Roll back so the failed INSERT's implicit
        # transaction releases its lock before the response goes out.
        db.rollback()
        return jsonify({'error': 'You have already reported this review'}), 409
    return jsonify({'message': 'Report submitted successfully.'}), 201


def fetch_review_reports_for_admin(db):
    """All review reports for the US-45 admin reports panel (US-50 AC6).

    Joined to the review and both users so the panel can show reporter id +
    name, the review id, its author, reason, description, timestamp and
    status. Newest first, mirroring the listing-reports queue. Called from
    app/admin/pages.py (display only — admin actions on review reports are a
    later story).
    """
    rows = db.execute(
        'SELECT vr.id, vr.review_id, vr.reporter_id, vr.reason, '
        '       vr.description, vr.status, vr.submitted_at, '
        '       reporter.display_name AS reporter_name, '
        '       author.display_name  AS review_author_name '
        'FROM review_reports vr '
        'JOIN reviews r ON r.id = vr.review_id '
        'JOIN users reporter ON reporter.id = vr.reporter_id '
        'JOIN users author  ON author.id  = r.reviewer_id '
        'ORDER BY vr.submitted_at DESC, vr.id DESC'
    ).fetchall()
    return [dict(row) for row in rows]
