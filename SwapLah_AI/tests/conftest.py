"""Shared pytest fixtures for all test suites.

Isolation strategy: each test gets its own named in-memory SQLite DB via the
shared-cache URI (file:uuid?mode=memory&cache=shared).  Multiple connections
within one process can see the same data — so seed helpers and the Flask test
client both reach the same DB without needing to share a connection object.
The DB is destroyed automatically when the last connection closes at teardown.
"""
import uuid
import pytest

from app import create_app
from app.db import get_db, init_db


# ---------------------------------------------------------------------------
# Core fixtures
# ---------------------------------------------------------------------------

@pytest.fixture()
def app():
    """Isolated Flask app wired to a fresh in-memory SQLite DB."""
    db_name = uuid.uuid4().hex
    test_app = create_app({
        'TESTING': True,
        'DATABASE': f'file:{db_name}?mode=memory&cache=shared',
        'SECRET_KEY': 'test-secret-key',
    })
    with test_app.app_context():
        init_db()
        yield test_app


@pytest.fixture()
def client(app):  # pylint: disable=redefined-outer-name
    return app.test_client()


@pytest.fixture()
def auth_client(app, client):  # pylint: disable=redefined-outer-name
    """Test client pre-authenticated as user_id=1 (buyer by default).

    TODO: replace session key 'user_id' with whatever Bhargavi's auth
    actually stores — check her session login handler.
    """
    with client.session_transaction() as sess:
        sess['user_id'] = 1
    return client


# ---------------------------------------------------------------------------
# Seed helpers — call inside `with app.app_context()` blocks in tests
# ---------------------------------------------------------------------------

def seed_user(db, user_id, display_name='Test User', email=None,
              student_id=None, first_name='Test', last_name='User',
              contact_number='91234567'):
    """Insert a minimal user row."""
    db.execute(
        'INSERT INTO users '
        '(id, student_id, first_name, last_name, display_name, email, contact_number, password_hash) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
        (
            user_id,
            student_id or f'S{user_id:07d}A',
            first_name,
            last_name,
            display_name,
            email or f'user{user_id}@mymail.nyp.edu.sg',
            contact_number,
            'hashed_pw',
        ),
    )
    db.commit()


def seed_transaction(db, txn_id, buyer_id, seller_id, status='ACCEPTED',
                     listing_id=1, transaction_date=None):
    """Insert a transaction row.  status='ACCEPTED' is the valid state for reviews.

    *listing_id* / *transaction_date* (US-40) let tests point the transaction
    at a seeded listing and control its date for ordering assertions; defaults
    keep the original behaviour (listing 1, DB-default timestamp).
    """
    if transaction_date is not None:
        db.execute(
            'INSERT INTO transactions '
            '(id, listing_id, buyer_id, seller_id, status, transaction_date) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (txn_id, listing_id, buyer_id, seller_id, status, transaction_date),
        )
    else:
        db.execute(
            'INSERT INTO transactions (id, listing_id, buyer_id, seller_id, status) '
            'VALUES (?, ?, ?, ?, ?)',
            (txn_id, listing_id, buyer_id, seller_id, status),
        )
    db.commit()


def seed_listing(db, listing_id, seller_id, title='Test Item',
                 description='A gently used test item', price=10.0,
                 category='Textbooks', condition='Good', image='item.jpg',
                 status='active', timestamp='2020-01-01 00:00:00', is_deleted=0):
    """Insert a listing row directly (bypasses route logic for test setup).

    *timestamp* seeds both created_at and updated_at to a fixed time in the
    past so US-07/AC2 can assert that an edit bumps updated_at to a newer value
    (CURRENT_TIMESTAMP only has 1-second resolution).

    *is_deleted* (US-36) seeds the soft-delete flag so tests can set up an
    already-deleted listing without going through the DELETE route.
    """
    db.execute(
        'INSERT INTO listings '
        '(id, seller_id, title, description, price, category, condition, '
        'image, status, created_at, updated_at, is_deleted) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (listing_id, seller_id, title, description, price, category, condition,
         image, status, timestamp, timestamp, is_deleted),
    )
    db.commit()


def seed_review(db, txn_id, reviewer_id, reviewee_id, rating, comment=None,
                created_at=None):
    """Insert a review row directly (bypasses route logic for test setup).

    Pass created_at (ISO string e.g. '2026-01-01 10:00:00') to control sort order
    in tests — otherwise SQLite uses CURRENT_TIMESTAMP which has 1-second resolution
    and multiple inserts in the same test will share the same timestamp.
    """
    if created_at is not None:
        db.execute(
            'INSERT INTO reviews '
            '(transaction_id, reviewer_id, reviewee_id, rating, comment, created_at) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (txn_id, reviewer_id, reviewee_id, rating, comment, created_at),
        )
    else:
        db.execute(
            'INSERT INTO reviews '
            '(transaction_id, reviewer_id, reviewee_id, rating, comment) '
            'VALUES (?, ?, ?, ?, ?)',
            (txn_id, reviewer_id, reviewee_id, rating, comment),
        )
    db.commit()


# ---------------------------------------------------------------------------
# Admin-epic seed/login helpers (US-05, US-08) — append-only.
# seed_account writes the admin columns (added by the db.py migration) and a
# real bcrypt password so the login flow (US-08 AC3) can be exercised.
# ---------------------------------------------------------------------------

def seed_account(db, user_id, email=None, display_name='User',
                 password='password1', is_admin=0,
                 account_status='active', student_id=None,
                 first_name='First', last_name='Last'):
    """Insert a full users row including admin columns + a bcrypt password."""
    import bcrypt
    pw_hash = bcrypt.hashpw(
        password.encode('utf-8'), bcrypt.gensalt()
    ).decode('utf-8')
    db.execute(
        'INSERT INTO users '
        '(id, student_id, first_name, last_name, display_name, email, '
        ' contact_number, password_hash, is_admin, account_status) '
        'VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)',
        (
            user_id,
            student_id or f'24{user_id:04d}A',
            first_name, last_name, display_name,
            email or f'user{user_id}@mymail.nyp.edu.sg',
            '91234567', pw_hash, is_admin, account_status,
        ),
    )
    db.commit()


def seed_report(db, report_id, listing_id, reporter_id, reason='Spam',
                description='bad listing', status='PENDING', submitted_at=None):
    """Insert a report row (optionally with an explicit submitted_at).

    Pass submitted_at (e.g. '2026-06-11 10:00:00') to control sort order in
    US-18 tests — otherwise SQLite's CURRENT_TIMESTAMP has 1-second resolution
    and rapid inserts share a timestamp.
    """
    if submitted_at is not None:
        db.execute(
            'INSERT INTO reports '
            '(id, listing_id, reporter_id, reason, description, status, submitted_at) '
            'VALUES (?, ?, ?, ?, ?, ?, ?)',
            (report_id, listing_id, reporter_id, reason, description, status,
             submitted_at),
        )
    else:
        db.execute(
            'INSERT INTO reports '
            '(id, listing_id, reporter_id, reason, description, status) '
            'VALUES (?, ?, ?, ?, ?, ?)',
            (report_id, listing_id, reporter_id, reason, description, status),
        )
    db.commit()


def login_session(client, user_id):
    """Authenticate the test client as *user_id* by setting the session key."""
    with client.session_transaction() as sess:
        sess['user_id'] = user_id
