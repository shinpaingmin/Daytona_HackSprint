"""Admin moderation *service* functions — US-45 / US-48 progressive-enhancement.

The Sprint 1-4 admin epic exposed these actions only as JSON endpoints
(app/admin/routes.py). Sprint 5 adds server-rendered admin *screens* (US-45
reports, US-48 users) that must also work with JavaScript disabled, so each
destructive action needs a plain-form fallback that performs the mutation and
redirects.

Rather than change the existing JSON handlers (teammates' API tests assert on
them verbatim), the plain-form routes call the functions here. The mutation
logic intentionally mirrors app/admin/routes.py so both paths behave
identically; the small duplication is the price of leaving the JSON contract
untouched.

Each function returns (ok, message, status):
  ok      -> True on success, False on a rejected action
  message -> a human-readable line for the flashed banner
  status  -> the HTTP status the equivalent JSON endpoint would return, so the
             form route can surface the same distinction (404 / 409 / 403)

All SQL is parameterized (DoD: no string-built queries). *admin_id* is always
supplied by the caller from the server session, never from request data
(US-35 AC2 — attribution is not spoofable).
"""
# pylint: disable=duplicate-code
from .utils import (
    record_admin_action,
    REPORT_STATUS_RESOLVED,
    LISTING_STATUS_REMOVED,
    ACCOUNT_STATUS_ACTIVE,
    ACCOUNT_STATUS_SUSPENDED,
    ADMIN_PROTECTED_MESSAGE,
    ACTION_REMOVE_LISTING,
    ACTION_DISMISS_REPORT,
    ACTION_SUSPEND_USER,
    ACTION_REINSTATE_USER,
    TARGET_TYPE_LISTING,
    TARGET_TYPE_USER,
    TARGET_TYPE_REPORT,
    check_report_actionable,
    check_user_exists,
    check_user_suspendable,
)

REPORT_ALREADY_RESOLVED = 'Report has already been resolved.'
REPORT_NOT_FOUND = 'Report not found.'
USER_NOT_FOUND = 'User not found.'

MSG_LISTING_REMOVED = 'Listing removed and report resolved.'
MSG_REPORT_DISMISSED = 'Report dismissed.'
MSG_USER_SUSPENDED = 'User suspended.'
MSG_USER_REINSTATED = 'User reinstated.'


def remove_reported_listing_action(db, admin_id, report_id):
    """US-45 AC2: remove the reported listing and resolve the report.

    Refuses (without mutating anything) if the report is missing (404) or
    already resolved (409) — so a failed action never claims success.
    """
    report = db.execute(
        'SELECT id, listing_id, status FROM reports WHERE id = ?', (report_id,)
    ).fetchone()
    result = check_report_actionable(report)
    if result == 'not_found':
        return False, REPORT_NOT_FOUND, 404
    if result == 'already_resolved':
        return False, REPORT_ALREADY_RESOLVED, 409

    db.execute(
        'UPDATE listings SET status = ? WHERE id = ?',
        (LISTING_STATUS_REMOVED, report['listing_id']),
    )
    db.execute(
        'UPDATE reports SET status = ? WHERE id = ?',
        (REPORT_STATUS_RESOLVED, report_id),
    )
    db.commit()

    listing = db.execute(
        'SELECT title FROM listings WHERE id = ?', (report['listing_id'],)
    ).fetchone()
    record_admin_action(
        db, admin_id, ACTION_REMOVE_LISTING, TARGET_TYPE_LISTING,
        report['listing_id'],
        listing['title'] if listing else f"Listing #{report['listing_id']}",
    )
    return True, MSG_LISTING_REMOVED, 200


def dismiss_report_action(db, admin_id, report_id):
    """US-45 AC3: resolve the report, leave the listing publicly visible."""
    report = db.execute(
        'SELECT id, status FROM reports WHERE id = ?', (report_id,)
    ).fetchone()
    result = check_report_actionable(report)
    if result == 'not_found':
        return False, REPORT_NOT_FOUND, 404
    if result == 'already_resolved':
        return False, REPORT_ALREADY_RESOLVED, 409

    db.execute(
        'UPDATE reports SET status = ? WHERE id = ?',
        (REPORT_STATUS_RESOLVED, report_id),
    )
    db.commit()

    record_admin_action(
        db, admin_id, ACTION_DISMISS_REPORT, TARGET_TYPE_REPORT,
        report_id, f'Report #{report_id}',
    )
    return True, MSG_REPORT_DISMISSED, 200


def suspend_user_action(db, admin_id, user_id):
    """US-48 AC3: suspend a non-admin user; refuse to suspend an admin (403)."""
    target = db.execute(
        'SELECT id, is_admin, display_name FROM users WHERE id = ?', (user_id,)
    ).fetchone()
    if check_user_exists(target) == 'not_found':
        return False, USER_NOT_FOUND, 404
    if check_user_suspendable(target) == 'admin_protected':
        return False, ADMIN_PROTECTED_MESSAGE, 403

    db.execute(
        'UPDATE users SET account_status = ? WHERE id = ?',
        (ACCOUNT_STATUS_SUSPENDED, user_id),
    )
    db.commit()

    record_admin_action(
        db, admin_id, ACTION_SUSPEND_USER, TARGET_TYPE_USER,
        user_id, target['display_name'],
    )
    return True, MSG_USER_SUSPENDED, 200


def reinstate_user_action(db, admin_id, user_id):
    """US-48 AC4: reinstate a suspended user (not a destructive action)."""
    target = db.execute(
        'SELECT id, display_name FROM users WHERE id = ?', (user_id,)
    ).fetchone()
    if check_user_exists(target) == 'not_found':
        return False, USER_NOT_FOUND, 404

    db.execute(
        'UPDATE users SET account_status = ? WHERE id = ?',
        (ACCOUNT_STATUS_ACTIVE, user_id),
    )
    db.commit()

    record_admin_action(
        db, admin_id, ACTION_REINSTATE_USER, TARGET_TYPE_USER,
        user_id, target['display_name'],
    )
    return True, MSG_USER_REINSTATED, 200
