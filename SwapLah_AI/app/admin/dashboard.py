"""Admin Dashboard Overview — US-25 (REST/JSON, admin-only).

    GET /api/admin/dashboard   live marketplace stats + 5 most recent pending reports

Auth matches the app's API convention (session['user_id'], see admin/routes.py):
  not logged in / suspended -> 401 (empty body)
  logged in but not admin   -> 403 (JSON error)

All counts are read live from the DB on every request (US-25 AC4 — no caching).
All SQL is parameterized (DoD: no string-built queries).
"""
from flask import jsonify

from app.db import get_db
from . import admin_bp
from .routes import admin_required
from .utils import (
    REPORT_STATUS_PENDING,
    REPORT_STATUS_RESOLVED,
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_SUSPENDED,
    LISTING_STATUS_REMOVED,
    build_dashboard_payload,
)


def _count(db, sql, args=()):
    """Run a SELECT COUNT(*) AS c and return the integer count."""
    return db.execute(sql, args).fetchone()['c']


def _marketplace_stats(db):
    """US-25 AC1: the five live counts shown on the dashboard."""
    return {
        'pending_reports': _count(
            db, 'SELECT COUNT(*) AS c FROM reports WHERE status = ?',
            (REPORT_STATUS_PENDING,),
        ),
        'resolved_reports': _count(
            db, 'SELECT COUNT(*) AS c FROM reports WHERE status = ?',
            (REPORT_STATUS_RESOLVED,),
        ),
        # Regular (non-admin) users whose account is active.
        'active_users': _count(
            db,
            'SELECT COUNT(*) AS c FROM users '
            'WHERE account_status = ? AND is_admin = 0',
            (ACCOUNT_STATUS_ACTIVE,),
        ),
        'suspended_users': _count(
            db, 'SELECT COUNT(*) AS c FROM users WHERE account_status = ?',
            (ACCOUNT_STATUS_SUSPENDED,),
        ),
        # Active, non-deleted listings: excludes both soft-deleted (US-36
        # is_deleted=1) and admin-removed (US-05 status='removed') listings.
        'active_listings': _count(
            db,
            'SELECT COUNT(*) AS c FROM listings '
            'WHERE is_deleted = 0 AND status != ?',
            (LISTING_STATUS_REMOVED,),
        ),
    }


def _recent_pending_reports(db):
    """US-25 AC2: the 5 most recent PENDING reports, newest first.

    Each row carries the listing title, reporter display name, reason and
    submission date. A LEFT JOIN keeps a report visible even if its listing
    row was later removed.
    """
    rows = db.execute(
        'SELECT rep.id, rep.reason, rep.submitted_at, '
        '       l.title AS listing_title, '
        '       u.display_name AS reporter_name '
        'FROM reports rep '
        'JOIN users u ON u.id = rep.reporter_id '
        'LEFT JOIN listings l ON l.id = rep.listing_id '
        'WHERE rep.status = ? '
        'ORDER BY rep.submitted_at DESC, rep.id DESC '
        'LIMIT 5',
        (REPORT_STATUS_PENDING,),
    ).fetchall()
    return [
        {
            'id': r['id'],
            'listing_title': r['listing_title'],
            'reporter_name': r['reporter_name'],
            'reason': r['reason'],
            'submitted_at': r['submitted_at'],
        }
        for r in rows
    ]


@admin_bp.route('/api/admin/dashboard', methods=['GET'])
@admin_required
def dashboard_overview():
    """US-25 AC1/AC2/AC3/AC4: live stats + recent pending reports.

    AC4: every count is queried on each request (no caching).
    AC5/AC6: access control is supplied by @admin_required
    (403 for a non-admin, 401 when unauthenticated).
    """
    db = get_db()
    recent = _recent_pending_reports(db)
    payload = build_dashboard_payload(_marketplace_stats(db), recent)
    return jsonify(payload), 200
