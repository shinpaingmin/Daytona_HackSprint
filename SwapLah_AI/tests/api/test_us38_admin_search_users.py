"""API tests — Admin Search and Filter Users — US-38 (AC1-AC7).

GET /api/admin/users with optional ?q=, ?status= and ?role=.

This is a JSON endpoint, so assertions read the parsed `users` list rather
than the raw response text — the response may legitimately echo the query
back in a metadata field, which would make a substring check on the body
pass or fail for the wrong reason.
"""
from app.db import get_db
from tests.conftest import seed_account, login_session

ADMIN_ID = 1


def _ids(resp):
    """Ids from the parsed users list — never from the raw response text."""
    return [u['id'] for u in resp.get_json()['users']]


def _names(resp):
    return [u['display_name'] for u in resp.get_json()['users']]


def _seed_population(app):
    """A fixed cast covering both statuses and both roles.

    id 1  Admin One    admin@...        240001A  admin    active
    id 2  Alice Tan    alice@...        240002B  student  active
    id 3  Bob Lim      bob@...          240003C  student  suspended
    id 4  ALICIA WONG  alicia@...       240004D  student  active
    id 5  Charlie Ng   charlie@...      249999Z  admin    suspended
    """
    with app.app_context():
        db = get_db()
        seed_account(db, 1, email='admin@mymail.nyp.edu.sg',
                     display_name='Admin One', is_admin=1, student_id='240001A')
        seed_account(db, 2, email='alice@mymail.nyp.edu.sg',
                     display_name='Alice Tan', student_id='240002B')
        seed_account(db, 3, email='bob@mymail.nyp.edu.sg',
                     display_name='Bob Lim', student_id='240003C',
                     account_status='suspended')
        seed_account(db, 4, email='alicia@mymail.nyp.edu.sg',
                     display_name='ALICIA WONG', student_id='240004D')
        seed_account(db, 5, email='charlie@mymail.nyp.edu.sg',
                     display_name='Charlie Ng', is_admin=1,
                     student_id='249999Z', account_status='suspended')


# ---------------------------------------------------------------------------
# AC1 — substring search over display name, email and student id
# ---------------------------------------------------------------------------

def test_us38_ac1_search_matches_display_name_substring(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=Tan')
    assert resp.status_code == 200
    assert _ids(resp) == [2]                  # substring, not exact match


def test_us38_ac1_search_matches_email_substring(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=bob@')
    assert _ids(resp) == [3]


def test_us38_ac1_search_matches_student_id_substring(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=249999')
    assert _ids(resp) == [5]


def test_us38_ac1_search_spanning_multiple_users(client, app):
    """'ali' hits Alice (name) and ALICIA (name) — and nobody else."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=ali')
    assert _ids(resp) == [2, 4]


# ---------------------------------------------------------------------------
# AC2 — case-insensitive
# ---------------------------------------------------------------------------

def test_us38_ac2_search_is_case_insensitive_lowercase_term(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?q=alice')) == [2]


def test_us38_ac2_search_is_case_insensitive_uppercase_term(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?q=ALICE')) == [2]


def test_us38_ac2_lowercase_term_matches_uppercase_stored_value(client, app):
    """'alicia' must find the row stored as 'ALICIA WONG' (LOWER on both sides)."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _names(client.get('/api/admin/users?q=alicia')) == ['ALICIA WONG']


def test_us38_ac2_mixed_case_term_matches(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?q=aLiCiA')) == [4]


# ---------------------------------------------------------------------------
# AC3 — status filter
# ---------------------------------------------------------------------------

def test_us38_ac3_status_active_only(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?status=active')
    assert _ids(resp) == [1, 2, 4]
    assert all(u['account_status'] == 'active' for u in resp.get_json()['users'])


def test_us38_ac3_status_suspended_only(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?status=suspended')
    assert _ids(resp) == [3, 5]
    assert all(u['account_status'] == 'suspended'
               for u in resp.get_json()['users'])


# ---------------------------------------------------------------------------
# AC4 — role filter
# ---------------------------------------------------------------------------

def test_us38_ac4_role_admin_only(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?role=admin')
    assert _ids(resp) == [1, 5]
    assert all(u['is_admin'] is True for u in resp.get_json()['users'])


def test_us38_ac4_role_student_only(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?role=student')
    assert _ids(resp) == [2, 3, 4]
    assert all(u['is_admin'] is False for u in resp.get_json()['users'])


# ---------------------------------------------------------------------------
# AC5 — filters compose with AND
# ---------------------------------------------------------------------------

def test_us38_ac5_status_and_role_compose(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    # admin AND suspended -> Charlie only (Admin One is admin but active).
    assert _ids(client.get('/api/admin/users?role=admin&status=suspended')) == [5]


def test_us38_ac5_search_and_status_compose(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    # 'ali' matches ids 2 and 4; both are active, so status=suspended empties it.
    assert _ids(client.get('/api/admin/users?q=ali&status=active')) == [2, 4]
    assert _ids(client.get('/api/admin/users?q=ali&status=suspended')) == []


def test_us38_ac5_all_three_compose(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=ali&status=active&role=student')
    assert _ids(resp) == [2, 4]

    # Same search, but no admin matches 'ali' -> empty.
    resp = client.get('/api/admin/users?q=ali&status=active&role=admin')
    assert _ids(resp) == []


# ---------------------------------------------------------------------------
# AC6 — no-match message, and ONLY when a filter was applied
# ---------------------------------------------------------------------------

def test_us38_ac6_no_match_returns_exact_message(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=zzzznotarealuser')
    assert resp.status_code == 200
    body = resp.get_json()
    assert body['users'] == []
    assert body['message'] == 'No users match your search.'


def test_us38_ac6_message_absent_on_unfiltered_request(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users').get_json()
    assert len(body['users']) == 5
    assert 'message' not in body


def test_us38_ac6_message_absent_on_unfiltered_request_with_no_users(client, app):
    """The plain page never shows the no-match text, even with an empty table.

    Only the acting admin exists here, so the list is non-empty; the point is
    that an unfiltered request carries no message regardless of result size.
    """
    with app.app_context():
        seed_account(get_db(), ADMIN_ID, display_name='Admin One', is_admin=1)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users').get_json()
    assert 'message' not in body


def test_us38_ac6_message_absent_when_filter_matches(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?q=alice').get_json()
    assert len(body['users']) == 1
    assert 'message' not in body


def test_us38_ac6_message_present_for_each_filter_kind(client, app):
    """A no-match on status or role alone also carries the message."""
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, display_name='Admin One', is_admin=1,
                     student_id='240001A')
    login_session(client, ADMIN_ID)

    # No suspended users exist, and no students exist.
    for query in ('status=suspended', 'role=student'):
        body = client.get(f'/api/admin/users?{query}').get_json()
        assert body['users'] == []
        assert body['message'] == 'No users match your search.'


# ---------------------------------------------------------------------------
# AC7 — non-admin blocked even with parameters supplied
# ---------------------------------------------------------------------------

def test_us38_ac7_non_admin_gets_403_with_params(client, app):
    _seed_population(app)
    login_session(client, 2)                  # Alice, a student

    resp = client.get('/api/admin/users?q=alice&status=active&role=student')
    assert resp.status_code == 403
    assert resp.get_json()['error'] == 'Admin access required'


def test_us38_ac7_unauthenticated_gets_401_with_params(client, app):
    _seed_population(app)

    assert client.get('/api/admin/users?q=alice').status_code == 401


# ---------------------------------------------------------------------------
# Regression — the unfiltered endpoint is unchanged
# ---------------------------------------------------------------------------

def test_us38_regression_no_params_returns_all_users(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users')
    assert resp.status_code == 200
    assert _ids(resp) == [1, 2, 3, 4, 5]      # all users, ordered by id


def test_us38_regression_no_params_response_shape_unchanged(client, app):
    """Only the `users` key on an unfiltered request — no extra metadata."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users').get_json()
    assert set(body) == {'users'}
    assert set(body['users'][0]) == {
        'id', 'student_id', 'display_name', 'email', 'is_admin',
        'account_status',
    }


def test_us38_regression_empty_params_behave_as_unfiltered(client, app):
    """?q=&status=&role= is the same as supplying nothing."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?q=&status=&role=').get_json()
    assert [u['id'] for u in body['users']] == [1, 2, 3, 4, 5]
    assert 'message' not in body


def test_us38_regression_suspend_still_works_from_filtered_view(client, app):
    """Acting on a user found through a filtered list still works end to end."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    # Find Alice through a filtered view...
    resp = client.get('/api/admin/users?q=alice&status=active')
    assert _ids(resp) == [2]

    # ...then suspend her.
    assert client.post('/api/admin/users/2/suspend').status_code == 200

    # She now shows under the suspended filter and not the active one.
    assert 2 in _ids(client.get('/api/admin/users?status=suspended'))
    assert 2 not in _ids(client.get('/api/admin/users?status=active'))


def test_us38_regression_reinstate_still_works_from_filtered_view(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get('/api/admin/users?q=bob&status=suspended')
    assert _ids(resp) == [3]

    assert client.post('/api/admin/users/3/reinstate').status_code == 200
    assert 3 in _ids(client.get('/api/admin/users?status=active'))


# ---------------------------------------------------------------------------
# SQL injection — the term is bound, never concatenated
# ---------------------------------------------------------------------------

def test_us38_sql_injection_term_is_treated_as_literal_text(client, app):
    """' OR '1'='1 must match nothing and leave the users table intact."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get("/api/admin/users?q=' OR '1'='1")
    assert resp.status_code == 200
    # Bound as text: it matches no display name / email / student id, and
    # crucially does NOT short-circuit the WHERE into returning everything.
    assert _ids(resp) == []
    assert resp.get_json()['message'] == 'No users match your search.'

    # The table is intact — all five rows still present.
    with app.app_context():
        count = get_db().execute(
            'SELECT COUNT(*) AS c FROM users'
        ).fetchone()['c']
    assert count == 5


def test_us38_sql_injection_drop_table_attempt_is_inert(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    resp = client.get("/api/admin/users?q='; DROP TABLE users; --")
    assert resp.status_code == 200
    assert _ids(resp) == []

    with app.app_context():
        # The table still exists and still holds every row.
        count = get_db().execute(
            'SELECT COUNT(*) AS c FROM users'
        ).fetchone()['c']
    assert count == 5

    # And the endpoint still works afterwards.
    assert _ids(client.get('/api/admin/users')) == [1, 2, 3, 4, 5]


def test_us38_sql_injection_in_status_and_role_params(client, app):
    """Injection through the filter params is rejected by the allow-list."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    for query in ("status=active' OR '1'='1", "role=admin'; DROP TABLE users; --"):
        resp = client.get(f'/api/admin/users?{query}')
        assert resp.status_code == 200
        # Unrecognised value -> ignored -> behaves as unfiltered.
        assert _ids(resp) == [1, 2, 3, 4, 5]

    with app.app_context():
        count = get_db().execute('SELECT COUNT(*) AS c FROM users').fetchone()['c']
    assert count == 5


def test_us38_search_term_with_sql_wildcards_is_literal(client, app):
    """A bare % must not act as a match-everything wildcard."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    # No stored value contains a literal '%', so this matches nothing.
    assert _ids(client.get('/api/admin/users?q=%25')) == []
    assert client.get('/api/admin/users?q=%25').get_json()['message'] == (
        'No users match your search.'
    )


def test_us38_search_underscore_is_literal_not_single_char_wildcard(client, app):
    """'a_ice' must not match 'Alice' — _ is a LIKE wildcard if unescaped."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?q=a_ice')) == []


def test_us38_search_finds_a_literal_underscore_when_one_exists(client, app):
    """Positive control for the escaping: a real _ in the data is findable."""
    with app.app_context():
        db = get_db()
        seed_account(db, ADMIN_ID, display_name='Admin One', is_admin=1,
                     student_id='240001A')
        seed_account(db, 9, email='odd@mymail.nyp.edu.sg',
                     display_name='Odd_Name', student_id='240009X')
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?q=odd_name')) == [9]


# ---------------------------------------------------------------------------
# Unknown filter values are ignored, not applied
# ---------------------------------------------------------------------------

def test_us38_unknown_status_value_is_ignored(client, app):
    """?status=deleted must behave as unfiltered, not return a wrong set."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?status=deleted').get_json()
    assert [u['id'] for u in body['users']] == [1, 2, 3, 4, 5]
    assert 'message' not in body           # not a filtered request


def test_us38_unknown_role_value_is_ignored(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?role=superuser').get_json()
    assert [u['id'] for u in body['users']] == [1, 2, 3, 4, 5]
    assert 'message' not in body


def test_us38_unknown_value_ignored_but_valid_sibling_still_applies(client, app):
    """A bad status must not disable a good role filter alongside it."""
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?status=deleted&role=admin')) == [1, 5]


def test_us38_filter_values_are_case_insensitive(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    assert _ids(client.get('/api/admin/users?status=ACTIVE')) == [1, 2, 4]
    assert _ids(client.get('/api/admin/users?role=Admin')) == [1, 5]


def test_us38_whitespace_only_search_is_ignored(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?q=%20%20').get_json()
    assert [u['id'] for u in body['users']] == [1, 2, 3, 4, 5]
    assert 'message' not in body


def test_us38_unknown_query_param_is_ignored(client, app):
    _seed_population(app)
    login_session(client, ADMIN_ID)

    body = client.get('/api/admin/users?sort=email&page=2').get_json()
    assert [u['id'] for u in body['users']] == [1, 2, 3, 4, 5]
    assert 'message' not in body
