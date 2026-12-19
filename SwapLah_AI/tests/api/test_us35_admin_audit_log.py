"""API tests — Admin Audit Log — US-35 (AC1-AC7).

GET /api/admin/audit-log plus the five logging hooks that write to it
(US-05 remove/dismiss, US-08 suspend/reinstate, US-28 restore).

The AC4 tests are the important ones: every rejected action (403 admin-target
suspend, 409 already-active restore, 404 missing listing) must leave the audit
row count unchanged. Isolated in-memory DB per test.
"""
from app.db import get_db
from tests.conftest import seed_account, seed_listing, seed_report, login_session

ADMIN_ID = 1
STUDENT_ID = 2
ADMIN2_ID = 3
LISTING_ID = 10
REPORT_ID = 20


def _seed_admin(db, user_id=ADMIN_ID, display_name='Admin One'):
    seed_account(db, user_id, email=f'admin{user_id}@mymail.nyp.edu.sg',
                 display_name=display_name, is_admin=1,
                 student_id=f'99{user_id:04d}A')


def _seed_student(db, user_id=STUDENT_ID, display_name='Alice Tan',
                  status='active'):
    seed_account(db, user_id, email=f'user{user_id}@mymail.nyp.edu.sg',
                 display_name=display_name, account_status=status,
                 student_id=f'24{user_id:04d}A')


def _audit_rows(app):
    """Read the audit trail straight from the DB, newest first."""
    with app.app_context():
        return get_db().execute(
            'SELECT * FROM admin_actions ORDER BY id'
        ).fetchall()


def _audit_count(app):
    with app.app_context():
        return get_db().execute(
            'SELECT COUNT(*) AS c FROM admin_actions'
        ).fetchone()['c']


# ---------------------------------------------------------------------------
# AC1 — each entry shows admin name, action type, target description, timestamp
# ---------------------------------------------------------------------------

def test_us35_ac1_entry_has_admin_action_target_and_timestamp(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db, display_name='Admin One')
        _seed_student(db, display_name='Alice Tan')
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')

    resp = client.get('/api/admin/audit-log')
    assert resp.status_code == 200
    entries = resp.get_json()['audit_log']
    assert len(entries) == 1

    entry = entries[0]
    assert entry['admin_name'] == 'Admin One'          # acting admin
    assert entry['action_type'] == 'SUSPEND_USER'      # action type
    assert entry['action_label'] == 'Suspended user'   # human-readable
    assert entry['target_type'] == 'user'
    assert entry['target_id'] == STUDENT_ID
    assert entry['target_label'] == 'Alice Tan'        # target description
    assert entry['performed_at']                       # timestamp present


def test_us35_ac1_all_five_action_types_are_logged(client, app):
    """One of each: remove, dismiss, suspend, reinstate, restore."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
        seed_listing(db, LISTING_ID, STUDENT_ID, title='Physics Textbook')
        seed_listing(db, 11, STUDENT_ID, title='Deleted Lamp', is_deleted=1,
                     status='deleted')
        seed_report(db, REPORT_ID, LISTING_ID, STUDENT_ID)
        seed_report(db, 21, LISTING_ID, STUDENT_ID)
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/reports/{REPORT_ID}/remove')
    client.post('/api/admin/reports/21/dismiss')
    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')
    client.post(f'/api/admin/users/{STUDENT_ID}/reinstate')
    client.post('/api/admin/listings/11/restore')

    logged = [r['action_type'] for r in _audit_rows(app)]
    assert logged == [
        'REMOVE_LISTING', 'DISMISS_REPORT', 'SUSPEND_USER',
        'REINSTATE_USER', 'RESTORE_LISTING',
    ]


# ---------------------------------------------------------------------------
# AC2 — attribution comes from the session, not from request data
# ---------------------------------------------------------------------------

def test_us35_ac2_admin_id_comes_from_session(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db, ADMIN_ID, display_name='Admin One')
        _seed_admin(db, ADMIN2_ID, display_name='Admin Two')
        _seed_student(db)
    login_session(client, ADMIN2_ID)          # acting as Admin Two
    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')

    rows = _audit_rows(app)
    assert len(rows) == 1
    assert rows[0]['admin_id'] == ADMIN2_ID   # session user, not the other admin


def test_us35_ac2_body_cannot_spoof_the_acting_admin(client, app):
    """A forged admin_id in the request body must be ignored."""
    with app.app_context():
        db = get_db()
        _seed_admin(db, ADMIN_ID, display_name='Admin One')
        _seed_admin(db, ADMIN2_ID, display_name='Admin Two')
        _seed_student(db)
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/users/{STUDENT_ID}/suspend',
                json={'admin_id': ADMIN2_ID, 'user_id': 999})

    rows = _audit_rows(app)
    assert rows[0]['admin_id'] == ADMIN_ID    # session wins over the body
    assert rows[0]['target_id'] == STUDENT_ID  # URL wins over the body


# ---------------------------------------------------------------------------
# AC3 — newest first
# ---------------------------------------------------------------------------

def test_us35_ac3_ordered_newest_first(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
    login_session(client, ADMIN_ID)

    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')     # oldest
    client.post(f'/api/admin/users/{STUDENT_ID}/reinstate')   # newest

    entries = client.get('/api/admin/audit-log').get_json()['audit_log']
    assert [e['action_type'] for e in entries] == [
        'REINSTATE_USER', 'SUSPEND_USER',
    ]
    # Descending on the sort key itself, not just insertion order.
    assert entries[0]['performed_at'] >= entries[1]['performed_at']
    assert entries[0]['id'] > entries[1]['id']


# ---------------------------------------------------------------------------
# AC4 — rejected actions are NEVER logged (the three negative tests)
# ---------------------------------------------------------------------------

def test_us35_ac4_rejected_admin_suspend_403_logs_nothing(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db, ADMIN_ID)
        _seed_admin(db, ADMIN2_ID, display_name='Admin Two')
    login_session(client, ADMIN_ID)
    before = _audit_count(app)

    resp = client.post(f'/api/admin/users/{ADMIN2_ID}/suspend')
    assert resp.status_code == 403
    assert _audit_count(app) == before        # unchanged


def test_us35_ac4_rejected_restore_of_active_listing_409_logs_nothing(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
        seed_listing(db, LISTING_ID, STUDENT_ID, is_deleted=0, status='active')
    login_session(client, ADMIN_ID)
    before = _audit_count(app)

    resp = client.post(f'/api/admin/listings/{LISTING_ID}/restore')
    assert resp.status_code == 409
    assert _audit_count(app) == before        # unchanged


def test_us35_ac4_rejected_restore_of_missing_listing_404_logs_nothing(client, app):
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)
    before = _audit_count(app)

    resp = client.post('/api/admin/listings/999/restore')
    assert resp.status_code == 404
    assert _audit_count(app) == before        # unchanged


def test_us35_ac4_other_rejections_log_nothing(client, app):
    """404s and 409s on the report/user endpoints are also never logged."""
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
        seed_listing(db, LISTING_ID, STUDENT_ID)
        seed_report(db, REPORT_ID, LISTING_ID, STUDENT_ID, status='RESOLVED')
    login_session(client, ADMIN_ID)

    assert client.post('/api/admin/reports/999/remove').status_code == 404
    assert client.post('/api/admin/reports/999/dismiss').status_code == 404
    assert client.post('/api/admin/users/999/suspend').status_code == 404
    assert client.post('/api/admin/users/999/reinstate').status_code == 404
    # Already-resolved report -> 409 on both actions.
    assert client.post(f'/api/admin/reports/{REPORT_ID}/remove').status_code == 409
    assert client.post(f'/api/admin/reports/{REPORT_ID}/dismiss').status_code == 409

    assert _audit_count(app) == 0


def test_us35_ac4_non_admin_action_attempt_logs_nothing(client, app):
    """A non-admin blocked by @admin_required never reaches the log."""
    with app.app_context():
        db = get_db()
        _seed_student(db)
        _seed_student(db, 4, display_name='Bob')
    login_session(client, STUDENT_ID)

    assert client.post('/api/admin/users/4/suspend').status_code == 403
    assert _audit_count(app) == 0


# ---------------------------------------------------------------------------
# AC5 — empty state
# ---------------------------------------------------------------------------

def test_us35_ac5_empty_log_exact_message(client, app):
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/audit-log')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['audit_log'] == []
    assert body['message'] == 'No admin actions recorded.'


def test_us35_ac5_message_absent_once_an_action_exists(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/users/{STUDENT_ID}/suspend')

    body = client.get('/api/admin/audit-log').get_json()
    assert len(body['audit_log']) == 1
    assert 'message' not in body


# ---------------------------------------------------------------------------
# AC6 — non-admin blocked (HTTP 403)
# ---------------------------------------------------------------------------

def test_us35_ac6_non_admin_gets_403(client, app):
    with app.app_context():
        _seed_student(get_db())
    login_session(client, STUDENT_ID)

    resp = client.get('/api/admin/audit-log')
    assert resp.status_code == 403
    assert resp.get_json()['error'] == 'Admin access required'


# ---------------------------------------------------------------------------
# AC7 — unauthenticated blocked (HTTP 401, this repo's API convention)
# ---------------------------------------------------------------------------

def test_us35_ac7_unauthenticated_gets_401(client):
    resp = client.get('/api/admin/audit-log')
    assert resp.status_code == 401


def test_us35_ac7_suspended_admin_gets_401(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
    login_session(client, ADMIN_ID)
    with app.app_context():
        db = get_db()
        db.execute("UPDATE users SET account_status = 'suspended' WHERE id = ?",
                   (ADMIN_ID,))
        db.commit()

    assert client.get('/api/admin/audit-log').status_code == 401


# ---------------------------------------------------------------------------
# Target labels snapshot the target at action time
# ---------------------------------------------------------------------------

def test_us35_target_label_snapshots_listing_title(client, app):
    with app.app_context():
        db = get_db()
        _seed_admin(db)
        _seed_student(db)
        seed_listing(db, LISTING_ID, STUDENT_ID, title='Physics Textbook')
        seed_report(db, REPORT_ID, LISTING_ID, STUDENT_ID)
    login_session(client, ADMIN_ID)
    client.post(f'/api/admin/reports/{REPORT_ID}/remove')

    rows = _audit_rows(app)
    assert rows[0]['target_type'] == 'listing'
    assert rows[0]['target_id'] == LISTING_ID
    assert rows[0]['target_label'] == 'Physics Textbook'


def test_us35_audit_log_is_read_only_over_http(client, app):
    """No write verb is exposed on the audit-log endpoint."""
    with app.app_context():
        _seed_admin(get_db())
    login_session(client, ADMIN_ID)

    for verb in (client.post, client.put, client.delete, client.patch):
        assert verb('/api/admin/audit-log').status_code == 405
