"""Dev/test data seeder — `python seed_dev.py`

Populates the local SQLite database with demo accounts, listings, a completed
transaction and a review so a freshly-cloned repo shows real, **loginable**
data immediately. This is how the team shares a consistent dataset: the .db
file itself is NOT committed to git (see .gitignore) because it is a binary
that causes merge conflicts and would ship hashed passwords into the repo.
Instead, everyone runs this script once after cloning.

Key properties:
  * Schema comes from the app itself (create_app -> init_db), so this seeder
    can never drift out of sync with app/db.py.
  * Idempotent — re-running never creates duplicates (keyed on the unique
    email / student_id, and on (seller_id, title) for listings).
  * Every demo account shares DEMO_PASSWORD below, so teammates log straight in.

DO NOT run this against real/production data.
"""
import bcrypt

from app import create_app
from app.db import get_db

# Password shared by every demo account (meets the 8-char minimum in US-01).
DEMO_PASSWORD = 'Password123'

# Per-product images live in uploads/ (committed to git) so every teammate
# sees the same, name-matching pictures — set on each DEMO_LISTINGS row below.

# (student_id, first, last, display, email, contact_number, is_admin)
DEMO_USERS = [
    ('250001A',  'Alice',            'Tan',         'Alice',   '250001a@mymail.nyp.edu.sg', '90000002', 0),
    ('250002B',  'Bob',              'Lim',         'Bob',     '250002b@mymail.nyp.edu.sg', '90000003', 0),
    ('250003C',  'Charlie',          'Ng',          'Charlie', '250003c@mymail.nyp.edu.sg', '90000004', 0),
]

# (owner_email, title, description, price, price_type, category, condition, image)
# Each image is a name-matching picture committed under uploads/.
DEMO_LISTINGS = [
    ('250001a@mymail.nyp.edu.sg', 'Engineering Maths Textbook',
     'Barely used, no markings inside.', 25.0, 'fixed', 'Textbooks', 'Like New',
     'seed_textbook.svg'),
    ('250001a@mymail.nyp.edu.sg', 'Casio FX-991EX Calculator',
     'Scientific calculator, works perfectly.', 15.0, 'fixed', 'Electronics', 'Good',
     'seed_calculator.svg'),
    ('250002b@mymail.nyp.edu.sg', 'Study Desk Lamp',
     'Adjustable LED lamp, giving away for free.', 0.0, 'free', 'Furniture', 'Good',
     'seed_lamp.svg'),
    ('250002b@mymail.nyp.edu.sg', 'Lab Coat (Size M)',
     'Clean lab coat, happy to swap for size L.', 0.0, 'swap', 'Lab Equipment', 'Good',
     'seed_labcoat.svg'),
    ('250003c@mymail.nyp.edu.sg', 'A4 Notebook Bundle',
     'Five unused A4 notebooks.', 5.0, 'fixed', 'Stationery', 'New',
     'seed_notebook.svg'),
]


def _hash(password):
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def seed_users(db):
    """Insert demo users if their email is not already taken."""
    for student_id, first, last, display, email, contact, is_admin in DEMO_USERS:
        exists = db.execute('SELECT 1 FROM users WHERE email = ?', (email,)).fetchone()
        if exists:
            continue
        db.execute(
            'INSERT INTO users (student_id, first_name, last_name, display_name, '
            'email, contact_number, password_hash, is_admin) '
            'VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (student_id, first, last, display, email, contact, _hash(DEMO_PASSWORD), is_admin),
        )


def _user_id(db, email):
    row = db.execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone()
    return row['id'] if row else None


def seed_listings(db):
    """Insert demo listings, skipping any this owner already has by title."""
    for owner_email, title, desc, price, price_type, category, condition, image in DEMO_LISTINGS:
        seller_id = _user_id(db, owner_email)
        if seller_id is None:
            continue
        existing = db.execute(
            'SELECT id FROM listings WHERE seller_id = ? AND title = ?',
            (seller_id, title),
        ).fetchone()
        if existing:
            # Keep the demo listing's picture in sync if it was seeded earlier
            # with a different (e.g. placeholder) image.
            db.execute(
                'UPDATE listings SET image = ? WHERE id = ?', (image, existing['id'])
            )
            continue
        db.execute(
            'INSERT INTO listings (seller_id, title, description, price, price_type, '
            'category, condition, image) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
            (seller_id, title, desc, price, price_type, category, condition, image),
        )


def seed_transaction_and_review(db):
    """One completed sale + review so ratings pages show real data."""
    alice, bob = _user_id(db, '250001a@mymail.nyp.edu.sg'), _user_id(db, '250002b@mymail.nyp.edu.sg')
    if alice is None or bob is None:
        return
    listing = db.execute(
        "SELECT id FROM listings WHERE seller_id = ? AND title = 'Study Desk Lamp'", (bob,)
    ).fetchone()
    if listing is None:
        return
    listing_id = listing['id']

    txn = db.execute(
        'SELECT id FROM transactions WHERE listing_id = ? AND buyer_id = ? AND seller_id = ?',
        (listing_id, alice, bob),
    ).fetchone()
    if txn is None:
        cur = db.execute(
            "INSERT INTO transactions (listing_id, buyer_id, seller_id, status) "
            "VALUES (?, ?, ?, 'ACCEPTED')",
            (listing_id, alice, bob),
        )
        txn_id = cur.lastrowid
    else:
        txn_id = txn['id']

    already = db.execute(
        'SELECT 1 FROM reviews WHERE transaction_id = ? AND reviewer_id = ?', (txn_id, alice)
    ).fetchone()
    if not already:
        db.execute(
            'INSERT INTO reviews (transaction_id, reviewer_id, reviewee_id, rating, comment) '
            'VALUES (?, ?, ?, ?, ?)',
            (txn_id, alice, bob, 5, 'Great seller, item exactly as described!'),
        )


def main():
    app = create_app()  # create_app() runs init_db(), guaranteeing the schema exists.
    with app.app_context():
        db = get_db()
        seed_users(db)
        seed_listings(db)
        seed_transaction_and_review(db)
        db.commit()

        users = db.execute('SELECT COUNT(*) c FROM users').fetchone()['c']
        listings = db.execute('SELECT COUNT(*) c FROM listings').fetchone()['c']

    print('Seeded the database with demo data.')
    print(f'  Users total:    {users}')
    print(f'  Listings total: {listings}')
    print()
    print('Accounts:')
    print('  250001a@ (Alice) / 250002b@ (Bob) / 250003c@ (Charlie) mymail.nyp.edu.sg')
    print(f'  Password (for freshly-seeded accounts): {DEMO_PASSWORD}')
    print('  (accounts that already existed keep their original password)')


if __name__ == '__main__':
    main()
