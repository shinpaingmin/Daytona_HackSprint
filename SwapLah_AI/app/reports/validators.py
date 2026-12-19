"""Validation functions for reports.

Pure functions — take plain values already extracted from the request
body or an already-fetched DB row, and return an error string (or list)
or None. routes.py owns all DB access, Flask session/request handling,
and response-code selection.
"""

REQUIRED_FIELDS = ('listing_id', 'reason', 'description')
APPROVED_REPORT_REASONS = (
    'Spam',
    'Inappropriate Content',
    'Fraud',
    'Misleading Information',
    'Other',
)

# Maximum length for the report description field (A05:2025).
MAX_REPORT_DESCRIPTION_LENGTH = 1000

NO_REPORTS_MESSAGE = 'You have not submitted any reports.'


def validate_report_required_fields(data):
    """Return the required fields missing from data (AC3).

    Args:
        data: the raw request JSON body

    Returns:
        list[str]: names of missing fields, empty if none are missing
    """
    return [field for field in REQUIRED_FIELDS if not data.get(field)]


def validate_report_reason(reason):
    """Return an error if reason is not one of the approved options (AC5).

    Args:
        reason: the reason string submitted with the report

    Returns:
        str or None
    """
    if reason not in APPROVED_REPORT_REASONS:
        return 'Invalid reason. Please select a valid option.'
    return None


def validate_report_description(description):
    """Return an error if description exceeds the max length (A05:2025).

    Args:
        description: the report's free-text description

    Returns:
        str or None
    """
    if len(str(description)) > MAX_REPORT_DESCRIPTION_LENGTH:
        return f'Description must not exceed {MAX_REPORT_DESCRIPTION_LENGTH} characters'
    return None


def validate_report_ownership(listing_seller_id, current_user_id):
    """Return an error if the reporter owns the listing being reported (AC6).

    Args:
        listing_seller_id: the listing's seller_id
        current_user_id: the id of the user submitting the report

    Returns:
        str or None
    """
    if listing_seller_id == current_user_id:
        return 'You cannot report your own listing.'
    return None


def serialize_report(row):
    """Convert a joined reports row into the API response shape.

    Pure function — dict-like row in, plain dict out.
    """
    # Intentionally distinct from admin.utils.serialize_report (that one also
    # carries reporter_name for the admin queue); the small overlap is expected.
    # pylint: disable=duplicate-code
    return {
        'id': row['id'],
        'listing_id': row['listing_id'],
        'listing_title': row['listing_title'],
        'reporter_id': row['reporter_id'],
        'reason': row['reason'],
        'description': row['description'],
        'status': row['status'],
        'submitted_at': row['submitted_at'],
    }


def build_reports_response(reports):
    """Shape a user's submitted-reports list into the API response (US-18).

    Pure function — plain list of dicts in, plain envelope dict out.

    Args:
        reports: list of report dicts, already sorted newest-first

    Returns:
        dict: {"reports": list} or {"message": str, "reports": []} when empty
    """
    if not reports:
        return {'message': NO_REPORTS_MESSAGE, 'reports': []}
    return {'reports': reports}
