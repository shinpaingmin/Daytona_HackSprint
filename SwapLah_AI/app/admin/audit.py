"""Admin Audit Log — US-35 (REST/JSON, admin-only).

    GET /api/admin/audit-log    list every recorded admin action, newest first

Auth matches the app's API convention (session['user_id'], see admin/routes.py):
  not logged in / suspended -> 401 (empty body)
  logged in but not admin   -> 403 (JSON error)

Rows are written by record_admin_action() (app/admin/utils.py), called from the
five moderation endpoints (US-05 remove/dismiss, US-08 suspend/reinstate, US-28
restore). Each call sits on its handler's success path, below every rejection
branch, so a refused action never appears here (AC4).

This endpoint is read-only: there is no route to create, edit or delete an
audit row, so the trail cannot be rewritten through the API.

All SQL is parameterized (DoD: no string-built queries).
"""
from flask import jsonify

from app.db import get_db
from . import admin_bp
from .routes import admin_required
from .utils import serialize_admin_action, build_audit_log_payload

# AC3: newest first. id DESC breaks ties because CURRENT_TIMESTAMP only has
# 1-second resolution, so several actions in the same second would otherwise
# come back in an arbitrary order.
AUDIT_LOG_QUERY = (
    'SELECT a.id, a.admin_id, a.action_type, a.target_type, a.target_id, '
    '       a.target_label, a.performed_at, '
    '       u.display_name AS admin_name '
    'FROM admin_actions a '
    'JOIN users u ON u.id = a.admin_id '
    'ORDER BY a.performed_at DESC, a.id DESC'
)


@admin_bp.route('/api/admin/audit-log', methods=['GET'])
@admin_required
def audit_log():
    """US-35 AC1/AC3/AC5: the full admin audit trail, newest action first.

    AC1: each entry carries the acting admin's display name, the action type
         (plus a human-readable label), a description of the target, and the
         timestamp.
    AC3: ordered by performed_at descending.
    AC5: empty trail returns an empty list plus the exact empty-state message.
    AC6/AC7: access control is supplied by @admin_required (403 for a
         non-admin, 401 when unauthenticated or suspended).
    """
    rows = get_db().execute(AUDIT_LOG_QUERY).fetchall()
    payload = build_audit_log_payload([serialize_admin_action(r) for r in rows])
    return jsonify(payload), 200
