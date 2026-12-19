"""Report API endpoints — Reporting epic.

US-15  POST /api/reports        — report an inappropriate listing
US-18  GET  /api/reports/me     — view your own submitted reports

Auth matches the app's API convention (session['user_id'], see reviews/listings):
  not logged in -> 401 (empty body).
Reports are stored in the `reports` table (created by the Admin epic, app/db.py).
All SQL is parameterized (DoD: no string-built queries).
"""
from flask import request, jsonify, session

from app.db import get_db
from . import reports_bp
from .validators import (
    validate_report_required_fields,
    validate_report_reason,
    validate_report_description,
    validate_report_ownership,
    serialize_report,
    build_reports_response,
)

# Exact strings required by the acceptance criteria
LISTING_NOT_FOUND = 'Listing not found.'
REPORT_STATUS_PENDING = 'PENDING'
LISTING_STATUS_REMOVED = 'removed'


# ---------------------------------------------------------------------------
# Auth + serialization helpers
# ---------------------------------------------------------------------------

def _current_user_id():
    """Return the logged-in user's id, or None."""
    return session.get('user_id')


def _api_auth_required():
    """Return an empty 401 response if not logged in, else None."""
    if not _current_user_id():
        return '', 401
    return None


def _fetch_report(db, report_id):
    """Return one report joined to its listing title."""
    return db.execute(
        'SELECT rep.id, rep.listing_id, rep.reporter_id, rep.reason, '
        '       rep.description, rep.status, rep.submitted_at, '
        '       l.title AS listing_title '
        'FROM reports rep JOIN listings l ON l.id = rep.listing_id '
        'WHERE rep.id = ?',
        (report_id,),
    ).fetchone()


# ---------------------------------------------------------------------------
# US-15 — POST /api/reports
# ---------------------------------------------------------------------------

def _validate_listing(db, data):
    """Return (listing_row, error_tuple). One of the two is always None.

    Enforces AC3 (required fields), AC4 (listing exists / not removed),
    AC6 (not your own), AC5 (reason whitelist) — in that order. The actual
    rule for each is a pure function in validators.py; this only owns the
    DB fetch and response-code wiring.
    """
    missing = validate_report_required_fields(data)
    if missing:
        return None, (jsonify({
            'error': f"Missing required field(s): {', '.join(missing)}",
            'missing_fields': missing,
        }), 400)

    try:
        listing_id = int(data['listing_id'])
    except (ValueError, TypeError):
        return None, (jsonify({'error': LISTING_NOT_FOUND}), 404)

    listing = db.execute(
        'SELECT id, seller_id, status FROM listings WHERE id = ?', (listing_id,)
    ).fetchone()
    if listing is None or listing['status'] == LISTING_STATUS_REMOVED:
        return None, (jsonify({'error': LISTING_NOT_FOUND}), 404)

    validations = (
        (validate_report_ownership(listing['seller_id'], _current_user_id()), 403),
        (validate_report_reason(data['reason']), 400),
        (validate_report_description(data['description']), 400),
    )
    for error, status_code in validations:
        if error:
            return None, (jsonify({'error': error}), status_code)

    return listing, None


@reports_bp.route('/api/reports', methods=['POST'])
def submit_report():
    """US-15: submit a report against a listing (HTTP 201 on success)."""
    guard = _api_auth_required()
    if guard:
        return guard

    data = request.get_json(silent=True) or {}
    db = get_db()

    listing, err = _validate_listing(db, data)
    if err:
        return err

    cursor = db.execute(  # nosemgrep: python_flask_rule-flask-tainted-sql-string
        'INSERT INTO reports '
        '(listing_id, reporter_id, reason, description, status) '
        'VALUES (?, ?, ?, ?, ?)',
        (listing['id'], _current_user_id(), data['reason'],
         data['description'], REPORT_STATUS_PENDING),
    )
    db.commit()
    return jsonify({
        'message': 'Report submitted successfully.',
        'report': serialize_report(_fetch_report(db, cursor.lastrowid)),
    }), 201


# ---------------------------------------------------------------------------
# US-18 — GET /api/reports/me
# ---------------------------------------------------------------------------

@reports_bp.route('/api/reports/me', methods=['GET'])
def my_reports():
    """US-18: list the current user's own reports, newest first."""
    guard = _api_auth_required()
    if guard:
        return guard

    db = get_db()
    rows = db.execute(
        'SELECT rep.id, rep.listing_id, rep.reporter_id, rep.reason, '
        '       rep.description, rep.status, rep.submitted_at, '
        '       l.title AS listing_title '
        'FROM reports rep JOIN listings l ON l.id = rep.listing_id '
        'WHERE rep.reporter_id = ? '
        'ORDER BY rep.submitted_at DESC, rep.id DESC',
        (_current_user_id(),),
    ).fetchall()
    reports = [serialize_report(r) for r in rows]

    return jsonify(build_reports_response(reports)), 200
