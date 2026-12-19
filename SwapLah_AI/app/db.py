"""Database connection helpers and schema initialization.

Only MY table (reviews) is defined here. Stubs for teammates' tables
are provided so this standalone skeleton can run locally. Replace the
stub CREATE TABLE statements with the real schema once you pull the repo
and read Bhargavi's + Phyu's migration files.
"""
import sqlite3
import click
from flask import current_app, g


def get_db():
    """Return (or create) a per-request DB connection."""
    if 'db' not in g:
        db_path = current_app.config['DATABASE']
        is_uri = db_path.startswith('file:')
        g.db = sqlite3.connect(db_path, uri=is_uri)
        g.db.row_factory = sqlite3.Row
    return g.db


def close_db(e=None):  # pylint: disable=unused-argument
    """Close the per-request DB connection (registered as teardown_appcontext)."""
    db = g.pop('db', None)
    if db is not None:
        db.close()


def _create_users_table(db):
    """Create users table (Bhargavi's auth table)."""
    db.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id      TEXT    UNIQUE NOT NULL,
            first_name      TEXT    NOT NULL,
            last_name       TEXT    NOT NULL,
            display_name    TEXT    NOT NULL,
            email           TEXT    UNIQUE NOT NULL,
            contact_number  TEXT    NOT NULL,
            password_hash   TEXT    NOT NULL
        )
    """)


def _create_offers_table(db):
    """Create offers table (Phyu's offers table)."""
    db.execute("""
        CREATE TABLE IF NOT EXISTS offers (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            listing_id      INTEGER NOT NULL,
            buyer_id        INTEGER NOT NULL,
            offer_type      TEXT NOT NULL CHECK(offer_type IN ('price', 'swap')),
            price_offer     REAL,
            swap_listing_id INTEGER,
            status          TEXT NOT NULL DEFAULT 'pending'
                            CHECK(status IN ('pending', 'accepted', 'rejected')),
            created_at      TEXT NOT NULL DEFAULT (datetime('now')),
            updated_at      TEXT NOT NULL DEFAULT (datetime('now')),
            FOREIGN KEY (listing_id) REFERENCES listings(id),
            FOREIGN KEY (buyer_id) REFERENCES users(id),
            FOREIGN KEY (swap_listing_id) REFERENCES listings(id)
        )
    """)


def _create_transactions_table(db):
    """Create transactions table (Phyu's table + reviews integration)."""
    db.execute("""
        CREATE TABLE IF NOT EXISTS transactions (
            id              INTEGER PRIMARY KEY AUTOINCREMENT,
            offer_id        INTEGER,
            listing_id      INTEGER NOT NULL,
            seller_id       INTEGER NOT NULL,
            buyer_id        INTEGER NOT NULL,
            transaction_type TEXT,
            amount          REAL,
            status          TEXT NOT NULL DEFAULT 'PENDING',
            transaction_date TEXT DEFAULT (datetime('now')),
            FOREIGN KEY (offer_id) REFERENCES offers(id),
            FOREIGN KEY (listing_id) REFERENCES listings(id),
            FOREIGN KEY (seller_id) REFERENCES users(id),
            FOREIGN KEY (buyer_id) REFERENCES users(id)
        )
    """)


def _create_indexes(db):
    """Create database indexes for performance."""
    db.executescript("""
        CREATE INDEX IF NOT EXISTS idx_offers_listing
            ON offers(listing_id);
        CREATE INDEX IF NOT EXISTS idx_offers_buyer
            ON offers(buyer_id);
        CREATE INDEX IF NOT EXISTS idx_offers_status
            ON offers(status);
        CREATE INDEX IF NOT EXISTS idx_transactions_seller
            ON transactions(seller_id);
        CREATE INDEX IF NOT EXISTS idx_transactions_buyer
            ON transactions(buyer_id);
    """)


def _create_stub_tables(db):
    """Merged schemas from all team members."""
    _create_users_table(db)
    _create_offers_table(db)
    _create_transactions_table(db)
    _create_indexes(db)


def _create_reviews_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS reviews (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER NOT NULL REFERENCES transactions(id),
            reviewer_id    INTEGER NOT NULL REFERENCES users(id),
            reviewee_id    INTEGER NOT NULL REFERENCES users(id),
            rating         INTEGER NOT NULL CHECK(rating BETWEEN 1 AND 5),
            comment        TEXT,
            created_at     TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(transaction_id, reviewer_id)
        )
    """)


def _create_review_responses_table(db):
    """One public seller response per review (US-39).

    UNIQUE(review_id) enforces the one-response-per-review rule at the
    database level (US-39 AC3 / DoD) — the route's 409 pre-check is a
    courtesy; the constraint is the guarantee. responder_id is recorded for
    audit even though it always equals the review's reviewee_id today.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS review_responses (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            review_id     INTEGER NOT NULL UNIQUE REFERENCES reviews(id),
            responder_id  INTEGER NOT NULL REFERENCES users(id),
            response_text TEXT    NOT NULL,
            created_at    TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _create_review_reports_table(db):
    """Reports against a review (US-50) — distinct from listing `reports`.

    UNIQUE(review_id, reporter_id) enforces one report per user per review at
    the database level (US-50 AC4 / DoD). Review reports keep their own table
    rather than overloading the listing `reports` table (whose listing_id is
    NOT NULL and whose admin actions are listing-specific).
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS review_reports (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            review_id    INTEGER NOT NULL REFERENCES reviews(id),
            reporter_id  INTEGER NOT NULL REFERENCES users(id),
            reason       TEXT    NOT NULL,
            description  TEXT    NOT NULL,
            status       TEXT    NOT NULL DEFAULT 'PENDING',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(review_id, reporter_id)
        )
    """)


def _create_listings_table(db):
    """Schema for the Listings epic (US-06 Create, US-07 Edit).

    Owned by Shafiya. `seller_id` references users(id) (Bhargavi's auth table).
    `updated_at` is bumped explicitly on edit (US-07/AC2) — SQLite does not
    auto-update it. `image` is NOT NULL because every listing must carry an
    image per US-06/AC1.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS listings (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            seller_id   INTEGER NOT NULL REFERENCES users(id),
            title       TEXT    NOT NULL,
            description TEXT    NOT NULL,
            price       REAL    NOT NULL,
            category    TEXT    NOT NULL,
            condition   TEXT    NOT NULL,
            image       TEXT    NOT NULL,
            status      TEXT    NOT NULL DEFAULT 'active',
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _migrate_listings_columns(db):
    """Add the soft-delete flag to the listings table (US-36).

    The listings table predates US-36, so `is_deleted` is added here rather
    than in the CREATE TABLE. A soft-deleted listing keeps every original
    column value and is simply flagged is_deleted=1, so its record survives
    for transaction history (US-36 AC4) and admin oversight (US-36 AC5).
    ALTER ... ADD COLUMN with a constant default backfills existing rows
    (is_deleted=0). Idempotent: only adds the column when it is missing.
    """
    existing = {row['name'] for row in db.execute('PRAGMA table_info(listings)').fetchall()}
    if 'is_deleted' not in existing:
        db.execute('ALTER TABLE listings ADD COLUMN is_deleted INTEGER NOT NULL DEFAULT 0')
    # price_type distinguishes a numeric price from the non-numeric options the
    # requirement allows — "Free" and "Swap Only". A 'fixed' listing carries a
    # positive `price`; 'free'/'swap' listings store price 0 and are shown by
    # their label instead. Backfills existing rows to 'fixed'.
    if 'price_type' not in existing:
        db.execute("ALTER TABLE listings ADD COLUMN price_type TEXT NOT NULL DEFAULT 'fixed'")


def _migrate_transactions_columns(db):
    """Add swap_listing_id to transactions (US-23 AC2).

    A swap deal's counter-item lives on the originating offer
    (offers.swap_listing_id), but the transaction record itself should carry
    it directly so transaction history can be read without joining back to a
    (possibly since-superseded) offer row. Nullable — price transactions
    leave it NULL. Idempotent: only adds the column when it is missing.
    """
    existing = {row['name'] for row in db.execute('PRAGMA table_info(transactions)').fetchall()}
    if 'swap_listing_id' not in existing:
        db.execute('ALTER TABLE transactions ADD COLUMN swap_listing_id INTEGER')


def _migrate_admin_columns(db):
    """Add the Admin epic's columns to the users table (US-08).

    Bhargavi's users table predates the Admin epic, so `is_admin` and
    `account_status` are added here. ALTER ... ADD COLUMN with a constant
    default is safe and fills existing rows (is_admin=0, status='active').
    Idempotent: only adds a column that is missing.
    """
    existing = {row['name'] for row in db.execute('PRAGMA table_info(users)').fetchall()}
    if 'is_admin' not in existing:
        db.execute('ALTER TABLE users ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0')
    if 'account_status' not in existing:
        db.execute(
            "ALTER TABLE users ADD COLUMN account_status TEXT NOT NULL DEFAULT 'active'"
        )


def _create_reports_table(db):
    """Reports against a listing (US-05 Admin Review Reports).

    status is 'PENDING' or 'RESOLVED'. A report references Shafiya's listings
    and Bhargavi's users. US-05 'remove' sets listings.status='removed' (which
    the public listings query hides) and resolves the report.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS reports (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            listing_id   INTEGER NOT NULL REFERENCES listings(id),
            reporter_id  INTEGER NOT NULL REFERENCES users(id),
            reason       TEXT    NOT NULL,
            description  TEXT    NOT NULL,
            status       TEXT    NOT NULL DEFAULT 'PENDING',
            submitted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _create_token_blacklist_table(db):
    """Revoked JWTs (US-34 logout).

    A row means the token identified by `jti` must be rejected even if its
    signature and expiry are otherwise valid. `expires_at` mirrors the JWT's
    own exp claim so old rows can eventually be purged.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS token_blacklist (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            jti         TEXT    UNIQUE NOT NULL,
            user_id     INTEGER NOT NULL REFERENCES users(id),
            created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            expires_at  TIMESTAMP NOT NULL
        )
    """)


def _create_active_sessions_table(db):
    """Tracks per-token last activity for the 30-min inactivity timeout (US-24).

    One row per live JWT (keyed by jti). require_jwt bumps last_activity_at
    on every authenticated request; if a token goes idle past the configured
    timeout, the row is deleted and the jti is blacklisted so it can't be
    replayed even though its signature/exp are still technically valid.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS active_sessions (
            jti              TEXT PRIMARY KEY,
            user_id          INTEGER NOT NULL REFERENCES users(id),
            last_activity_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)


def _create_admin_actions_table(db):
    """Immutable audit trail of admin moderation actions (US-35).

    One row per completed action. `admin_id` is always resolved from the
    server session, never from request data, so attribution cannot be
    spoofed. `target_label` snapshots a human-readable description of the
    target (listing title, user display name) at the time of the action so
    the log stays readable even after the target row changes or is deleted.
    """
    db.execute("""
        CREATE TABLE IF NOT EXISTS admin_actions (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id     INTEGER NOT NULL REFERENCES users(id),
            action_type  TEXT    NOT NULL,
            target_type  TEXT    NOT NULL,
            target_id    INTEGER NOT NULL,
            target_label TEXT    NOT NULL,
            performed_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)


def init_db():
    """Create all tables (idempotent — uses IF NOT EXISTS)."""
    db = get_db()
    _create_stub_tables(db)
    _create_reviews_table(db)
    _create_review_responses_table(db)
    _create_review_reports_table(db)
    _create_listings_table(db)
    _migrate_listings_columns(db)
    _migrate_transactions_columns(db)
    _migrate_admin_columns(db)
    _create_reports_table(db)
    _create_token_blacklist_table(db)
    _create_active_sessions_table(db)
    _create_admin_actions_table(db)
    db.commit()


def init_app(app):
    """Register DB teardown and CLI command with the app."""
    app.teardown_appcontext(close_db)
    app.cli.add_command(_init_db_command)


@click.command('init-db')
def _init_db_command():
    """CLI: flask init-db"""
    init_db()
    click.echo('Database initialised.')
