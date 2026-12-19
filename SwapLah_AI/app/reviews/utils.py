"""Rating calculation and query-param validation utilities.

Used by US-09, US-10, US-20, US-29, US-30, US-39, US-40.
"""
from decimal import Decimal, ROUND_HALF_UP

VALID_SORT_VALUES = frozenset({'newest', 'oldest'})
VALID_RATING_VALUES = frozenset({1, 2, 3, 4, 5})
MAX_RESPONSE_LENGTH = 500

# US-50: reason dropdown options for reporting a review. Mirrors the story
# wording ("abusive, fake, or off-topic") plus the reports epic's catch-alls.
REVIEW_REPORT_REASONS = (
    'Abusive or Harassment',
    'Fake Review',
    'Off-topic',
    'Spam',
    'Other',
)
MAX_REPORT_DESCRIPTION_LENGTH = 1000  # matches the listing-reports limit


def calculate_average_rating(reviews):
    """Return float average rounded to 1 dp (half-up rounding), or None.

    Returns None for an empty list so callers can render 'N/A' / 'No ratings yet.'
    Uses Decimal to avoid banker's rounding from bare round() — that would break
    boundary tests like ratings [4, 3, 5] → expected 4.0.
    Includes ALL reviews regardless of reviewer role (AC5).
    """
    if not reviews:
        return None
    total = sum(r['rating'] for r in reviews)
    avg = Decimal(total) / Decimal(len(reviews))
    return float(avg.quantize(Decimal('0.1'), rounding=ROUND_HALF_UP))


def calculate_rating_breakdown(reviews):
    """Return per-star counts {5: n, 4: n, 3: n, 2: n, 1: n} (US-30 AC1/AC2).

    Every tier is always present (zero-filled) so callers can render the full
    5→1 breakdown without key checks. Like the average, it counts ALL reviews;
    ratings outside 1–5 cannot occur (DB CHECK constraint) but are ignored
    defensively rather than crashing the profile page.
    """
    breakdown = {star: 0 for star in (5, 4, 3, 2, 1)}
    for review in reviews:
        if review['rating'] in breakdown:
            breakdown[review['rating']] += 1
    return breakdown


def parse_review_filters(args):
    """Parse and validate ?sort= and ?rating= query params (US-20).

    Returns (sort, rating_int_or_None, error_str_or_None).
    error_str is None when all params are valid.
    Invalid values must return 400 (never 500) — validated here before DB touch.
    """
    sort = args.get('sort', 'newest')
    rating_raw = args.get('rating')

    if sort not in VALID_SORT_VALUES:
        return None, None, f"sort must be one of {sorted(VALID_SORT_VALUES)}"

    # An EMPTY rating param means "no filter", not an invalid value: the
    # profile page's filter form always submits rating= (the "All ratings"
    # option) alongside sort=, and treating '' as invalid silently reset the
    # whole filter set to defaults — which made the sort dropdown a no-op.
    # Caught by the US-20 Selenium test once it ran against the real page.
    if rating_raw:
        if not rating_raw.isdigit() or int(rating_raw) not in VALID_RATING_VALUES:
            return None, None, "rating must be an integer between 1 and 5"
        return sort, int(rating_raw), None

    return sort, None, None


# ---------------------------------------------------------------------------
# Review submission helpers (US-19)
# ---------------------------------------------------------------------------

def validate_rating(rating):
    """True if *rating* is an integer between 1 and 5 (US-19 AC5).

    Rejects bool explicitly (``isinstance(True, int)`` is True in Python) and any
    non-int such as a float, so JSON ``true`` / ``3.5`` are never stored as a rating.
    """
    return (
        isinstance(rating, int)
        and not isinstance(rating, bool)
        and 1 <= rating <= 5
    )


def enforce_review_authorisation(transaction, reviewer_id):
    """Return the reviewee's id if *reviewer_id* is a participant, else None (US-19 AC4).

    A buyer reviews the seller and a seller reviews the buyer; the reviewee is the
    other party. None means the reviewer is neither participant.
    """
    if reviewer_id == transaction['buyer_id']:
        return transaction['seller_id']
    if reviewer_id == transaction['seller_id']:
        return transaction['buyer_id']
    return None


def check_duplicate_review(db, transaction_id, reviewer_id):
    """True if *reviewer_id* has already reviewed *transaction_id* (US-19 AC6)."""
    row = db.execute(
        'SELECT 1 FROM reviews WHERE transaction_id = ? AND reviewer_id = ?',
        (transaction_id, reviewer_id),
    ).fetchone()
    return row is not None


# A review is only allowed once a deal is finalised. The offers epic writes
# transactions.status='completed'; the reviews test plan calls it 'ACCEPTED'.
# Accept both (case-insensitive) so reviews work end-to-end against the real
# offers flow while keeping the wiki/test contract valid.
REVIEWABLE_STATUSES = frozenset({'completed', 'accepted'})


def evaluate_transaction_reviewability(transaction):
    """Whether a transaction can be reviewed at all (US-19 AC1/AC2).

    Pure — takes the already-fetched transaction row (or None). Only covers
    the two checks that need nothing but the row itself; participant
    authorisation (enforce_review_authorisation) and duplicate detection
    (check_duplicate_review, which needs the DB) stay separate so their
    short-circuit order — and query count — is unchanged.

    Args:
        transaction: the transaction row, or None if it doesn't exist

    Returns:
        tuple: (error_message, status_code) or None if reviewable so far
    """
    if transaction is None:
        return 'Transaction not found', 404
    if str(transaction['status']).lower() not in REVIEWABLE_STATUSES:
        return 'Transaction is not completed', 400
    return None


def validate_comment(comment):
    """Error string for an invalid optional review comment, else None (US-19).

    Args:
        comment: the optional comment submitted with a review

    Returns:
        str or None
    """
    if comment is not None and not isinstance(comment, str):
        return 'comment must be a string'
    if isinstance(comment, str) and len(comment) > 500:
        return 'comment must not exceed 500 characters'
    return None


def validate_submit_review_body(data):
    """Validate the POST body for submit_review (US-19). Error string or None.

    Args:
        data: the raw request JSON body (may be falsy/None)

    Returns:
        str or None
    """
    if not data:
        return 'Request body must be JSON'
    if 'transaction_id' not in data:
        return 'transaction_id is required'
    if 'rating' not in data:
        return 'rating is required'
    if not validate_rating(data['rating']):
        return 'rating must be an integer between 1 and 5'
    return validate_comment(data.get('comment'))


def build_review_list(rows):
    """Shape a seller's review rows into the US-09 API response list.

    Pure function — dict-like rows in, plain dicts out. 'response' (US-39)
    is additive: None until the seller responds, then {'text', 'date'}.
    """
    return [
        {
            'reviewer_name': row['reviewer_name'],
            'rating': row['rating'],
            'date': row['created_at'],
            'comment': row['comment'] if row['comment'] else 'No comment.',
            'response': (
                {'text': row['response_text'], 'date': row['response_date']}
                if row['response_text'] is not None else None
            ),
        }
        for row in rows
    ]


def evaluate_response_authorisation(review, current_user_id):
    """Whether current_user_id may post a response to `review` (US-39 AC2).

    Pure — takes the already-fetched review row (or None).

    Returns:
        tuple: (error_message, status_code) or None if authorised
    """
    if review is None:
        return 'Review not found', 404
    if review['reviewee_id'] != current_user_id:
        return 'Only the reviewed seller may respond', 403
    return None


def evaluate_report_authorisation(review, current_user_id):
    """Whether current_user_id may report `review` (US-50 AC3).

    Pure — takes the already-fetched review row (or None).

    Returns:
        tuple: (error_message, status_code) or None if authorised
    """
    if review is None:
        return 'Review not found', 404
    if review['reviewer_id'] == current_user_id:
        return 'You cannot report your own review', 403
    return None


# ---------------------------------------------------------------------------
# Seller response helpers (US-39)
# ---------------------------------------------------------------------------

def validate_review_report(reason, description):
    """Return an error string for an invalid report body, or None (US-50 AC2).

    Reason must be one of the dropdown's REVIEW_REPORT_REASONS; description is
    required, non-empty after trimming, and capped at
    MAX_REPORT_DESCRIPTION_LENGTH (same bound as listing reports). Non-string
    inputs count as missing rather than crashing.
    """
    if not reason or reason not in REVIEW_REPORT_REASONS:
        return 'Please select a valid reason'
    if not isinstance(description, str) or not description.strip():
        return 'Description is required'
    if len(description.strip()) > MAX_REPORT_DESCRIPTION_LENGTH:
        return f'Description must be at most {MAX_REPORT_DESCRIPTION_LENGTH} characters'
    return None


def validate_response_text(text):
    """Return an error string for an invalid response body, or None if valid.

    US-39 AC4: whitespace-only or missing text is rejected.
    US-39 AC5: more than MAX_RESPONSE_LENGTH characters (after trimming the
    surrounding whitespace, which is never stored) is rejected. A non-string
    (JSON number/bool/null) counts as missing rather than crashing on .strip().
    """
    if not isinstance(text, str) or not text.strip():
        return 'Response text is required'
    if len(text.strip()) > MAX_RESPONSE_LENGTH:
        return f'Response must be at most {MAX_RESPONSE_LENGTH} characters'
    return None
