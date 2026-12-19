"""Admin *screens* (server-rendered HTML) — US-45 reports, US-48 users.

The admin epic (Sprints 1-4) shipped as JSON only. These page routes render the
data server-side so the screens work with JavaScript disabled, and add a
plain-form POST fallback for every action. app/static/js/admin.js layers the
in-place (fetch-based) behaviour on top, calling the *existing* JSON endpoints
in app/admin/routes.py — those are left untouched.

Access control is enforced HERE, on every route, not by hiding a nav link
(US-45 AC7 / US-48 AC7):
  * unauthenticated  -> redirect to /login   (matches the app's page-route
                        convention: see auth.dashboard / auth.account_page)
  * authenticated non-admin, or a suspended account -> 403 Forbidden

The plain-form action routes live under /admin/... (NOT /api/...), so a normal
form-encoded POST is accepted; the /api/ CSRF content-type guard in
app/__init__.py only governs /api/ paths.
"""
from flask import render_template, redirect, session, abort, flash

from app.db import get_db
from app.reviews.routes import fetch_review_reports_for_admin  # US-50 AC6
from . import admin_bp
from .routes import _fetch_reports, _fetch_users
from .utils import ACCOUNT_STATUS_ACTIVE, resolve_admin_page_guard, flash_category
from .actions import (
    remove_reported_listing_action,
    dismiss_report_action,
    suspend_user_action,
    reinstate_user_action,
)

REPORTS_PATH = '/admin/reports'
USERS_PATH = '/admin/users'


# ---------------------------------------------------------------------------
# Access control (server-side)
# ---------------------------------------------------------------------------

def _active_admin(db):
    """Return the session user row iff they are an active admin, else None.

    A suspended account is treated as not-current so an admin (or user)
    suspended mid-session loses access on their next request.
    """
    uid = session.get('user_id')
    if uid is None:
        return None
    user = db.execute(
        'SELECT id, is_admin, account_status FROM users WHERE id = ?', (uid,)
    ).fetchone()
    if user is None or user['account_status'] != ACCOUNT_STATUS_ACTIVE:
        return None
    if not user['is_admin']:
        return None
    return user


def _guard_admin_page(db):
    """Return a response to short-circuit with, or None to allow the request.

    Unauthenticated visitors are redirected to /login; an authenticated
    non-admin (or suspended account) is refused with 403. Either way the
    screen is never rendered for a non-admin. The actual decision is the
    pure resolve_admin_page_guard(); this only supplies the two booleans
    it needs, short-circuiting the DB lookup when not even logged in.
    """
    is_logged_in = session.get('user_id') is not None
    is_active_admin = is_logged_in and _active_admin(db) is not None
    decision = resolve_admin_page_guard(is_logged_in, is_active_admin)
    if decision == 'login':
        return redirect('/login')
    if decision == 'forbidden':
        abort(403)
    return None


# ---------------------------------------------------------------------------
# US-45 — Admin Reports Management Screen
# ---------------------------------------------------------------------------

@admin_bp.route('/admin/reports', methods=['GET'])
def reports_page():
    """US-45 AC1/AC6/AC7: render every report; empty-state when none."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    return render_template(
        'admin/reports.html', reports=_fetch_reports(db), protected=True,
        review_reports=fetch_review_reports_for_admin(db),  # US-50 AC6
    )


@admin_bp.route('/admin/reports/<int:report_id>/remove', methods=['POST'])
def reports_remove_form(report_id):
    """US-45 AC2 plain-form fallback: remove the listing, resolve the report."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    ok, message, _status = remove_reported_listing_action(
        db, session['user_id'], report_id,
    )
    flash(message, flash_category(ok))
    return redirect(REPORTS_PATH)


@admin_bp.route('/admin/reports/<int:report_id>/dismiss', methods=['POST'])
def reports_dismiss_form(report_id):
    """US-45 AC3 plain-form fallback: resolve the report, keep the listing."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    ok, message, _status = dismiss_report_action(
        db, session['user_id'], report_id,
    )
    flash(message, flash_category(ok))
    return redirect(REPORTS_PATH)


# ---------------------------------------------------------------------------
# US-48 — Admin User Management Screen
# ---------------------------------------------------------------------------

@admin_bp.route('/admin/users', methods=['GET'])
def users_page():
    """US-48 AC1/AC2/AC7: render every user with the opposite-action control."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    return render_template(
        'admin/users.html', users=_fetch_users(db), protected=True,
    )


@admin_bp.route('/admin/users/<int:user_id>/suspend', methods=['POST'])
def users_suspend_form(user_id):
    """US-48 AC3 plain-form fallback: suspend a non-admin user."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    ok, message, _status = suspend_user_action(
        db, session['user_id'], user_id,
    )
    flash(message, flash_category(ok))
    return redirect(USERS_PATH)


@admin_bp.route('/admin/users/<int:user_id>/reinstate', methods=['POST'])
def users_reinstate_form(user_id):
    """US-48 AC4 plain-form fallback: reinstate a suspended user."""
    db = get_db()
    denied = _guard_admin_page(db)
    if denied is not None:
        return denied
    ok, message, _status = reinstate_user_action(
        db, session['user_id'], user_id,
    )
    flash(message, flash_category(ok))
    return redirect(USERS_PATH)


# ---------------------------------------------------------------------------
# Template helper: expose an `is_admin` flag to every template so the base
# layout can show admin-only nav links. Registered app-wide from this
# blueprint so app/__init__.py stays untouched. Access control does NOT rely
# on this — it only decides whether to *draw* the links.
# ---------------------------------------------------------------------------

@admin_bp.app_context_processor
def inject_is_admin():
    """Provide `is_admin` to all templates (defaults to False, fail-safe)."""
    uid = session.get('user_id')
    if uid is None:
        return {'is_admin': False}
    try:
        row = get_db().execute(
            'SELECT is_admin FROM users WHERE id = ?', (uid,)
        ).fetchone()
        return {'is_admin': bool(row['is_admin']) if row else False}
    except Exception:  # pylint: disable=broad-except
        # A template must never fail to render because of the nav flag.
        return {'is_admin': False}
