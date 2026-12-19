"""Validation utilities for the Listings epic (US-06 Create, US-07 Edit).

Pure functions — no Flask or DB imports — so they are unit-testable in
isolation and shared by both the create (POST) and edit (PUT) handlers.

Each validator returns an error string (suitable for an HTTP 400 body) or
None when the value is acceptable.
"""

# Accepted listing categories. AC3 of US-06 requires the API to state these
# back to the caller when an invalid category is submitted.
VALID_CATEGORIES = (
    'Textbooks',
    'Electronics',
    'Furniture',
    'Clothing',
    'Stationery',
    'Lab Equipment',
    'Others',
)

# Accepted item conditions (US-06/AC4, exact wording from the user story).
VALID_CONDITIONS = ('New', 'Like New', 'Good', 'Fair')

# How a listing is priced. 'fixed' carries a positive numeric price; 'free' and
# 'swap' ("Swap Only") are the non-numeric options the requirement allows and
# store a price of 0. Missing/blank price_type defaults to 'fixed'.
VALID_PRICE_TYPES = ('fixed', 'free', 'swap')
DEFAULT_PRICE_TYPE = 'fixed'

# Fields a seller must supply when creating a listing. Price is handled
# separately (see resolve_price) because it is optional for free/swap listings,
# and image is handled separately because it can arrive as an uploaded file.
REQUIRED_CREATE_FIELDS = ('title', 'description', 'category', 'condition')

# Maximum lengths for text fields (A05:2025 — bounds input to prevent abuse).
MAX_TITLE_LENGTH = 100
MAX_DESCRIPTION_LENGTH = 2000

# Fields a seller may change when editing (US-07 — image is not editable here).
# price/price_type are validated together via resolve_price.
EDITABLE_FIELDS = ('title', 'description', 'price', 'category', 'condition')

# Accepted sort options (US-27). Each maps to a safe ORDER BY clause built only
# from these fixed strings — the caller's raw ?sort= value is NEVER interpolated
# into SQL, so this stays injection-safe. A stable tie-breaker on id keeps the
# order deterministic when two rows share a price/timestamp.
SORT_CLAUSES = {
    'price_asc': 'price ASC, id DESC',
    'price_desc': 'price DESC, id DESC',
    'date_desc': 'created_at DESC, id DESC',
    'date_asc': 'created_at ASC, id ASC',
}

# Order used when no ?sort= is supplied — newest first (matches US-16 behaviour).
DEFAULT_SORT = 'date_desc'


def _is_blank(value):
    """True if value is None or an empty/whitespace-only string."""
    if value is None:
        return True
    return isinstance(value, str) and value.strip() == ''


def validate_category(value):
    """Return an error if category is not in the accepted list, else None."""
    if value not in VALID_CATEGORIES:
        return 'category must be one of: ' + ', '.join(VALID_CATEGORIES)
    return None


def validate_condition(value):
    """Return an error if condition is not in the accepted list, else None."""
    if value not in VALID_CONDITIONS:
        return 'condition must be one of: ' + ', '.join(VALID_CONDITIONS)
    return None


def validate_sort(value):
    """Return an error if *value* is not a supported sort option, else None (US-27).

    Blank/omitted is acceptable — the caller falls back to DEFAULT_SORT. Any
    non-empty value that is not a known key is rejected with the valid options
    listed (US-27/AC4).
    """
    if not value:
        return None
    if value not in SORT_CLAUSES:
        return 'sort must be one of: ' + ', '.join(SORT_CLAUSES)
    return None


def normalize_price(value):
    """Coerce *value* to a positive float rounded to 2 dp.

    Returns (price, None) on success or (None, error_string) on failure.
    Accepts ints, floats, and numeric strings (form fields arrive as strings).
    Rejects booleans explicitly so JSON `true` is never stored as price 1.
    """
    if isinstance(value, bool):
        return None, 'price must be a positive number'
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None, 'price must be a positive number'
    if price <= 0:
        return None, 'price must be a positive number'
    return round(price, 2), None


def _normalize_price_type(value):
    """Return the lowercased price_type, defaulting blank/None to 'fixed'."""
    if value is None:
        return DEFAULT_PRICE_TYPE
    if isinstance(value, str):
        return value.strip().lower() or DEFAULT_PRICE_TYPE
    return value


def validate_price_type(value):
    """Return an error if price_type is not a supported option, else None."""
    if value not in VALID_PRICE_TYPES:
        return 'price_type must be one of: ' + ', '.join(VALID_PRICE_TYPES)
    return None


def resolve_price(data):
    """Resolve the (price, price_type) pair from a create/edit payload.

    Returns (price, price_type, None) on success or (None, None, error) on
    failure. 'free' and 'swap' listings ignore any numeric price and store 0;
    'fixed' (the default) requires a positive number, reusing normalize_price.
    """
    price_type = _normalize_price_type(data.get('price_type'))
    err = validate_price_type(price_type)
    if err:
        return None, None, err

    if price_type in ('free', 'swap'):
        return 0.0, price_type, None

    price, err = normalize_price(data.get('price'))
    if err:
        return None, None, err
    return price, DEFAULT_PRICE_TYPE, None


def validate_create(data, has_image):
    """Validate a create-listing payload (US-06).

    Order matters: blank required fields (AC2) are reported before format
    errors so the caller learns what is missing first. *has_image* signals
    whether an image file or image reference accompanied the request.
    """
    if not data:
        return 'Request body is required'

    for field in REQUIRED_CREATE_FIELDS:
        if _is_blank(data.get(field)):
            return f'{field} is required'

    if not has_image:
        return 'image is required'

    # Length limits — prevent oversized input (A05:2025 / A06:2025).
    title = data.get('title', '')
    if isinstance(title, str) and len(title.strip()) > MAX_TITLE_LENGTH:
        return f'title must not exceed {MAX_TITLE_LENGTH} characters'
    description = data.get('description', '')
    if isinstance(description, str) and len(description.strip()) > MAX_DESCRIPTION_LENGTH:
        return f'description must not exceed {MAX_DESCRIPTION_LENGTH} characters'

    return (
        validate_category(data.get('category'))
        or validate_condition(data.get('condition'))
        or resolve_price(data)[2]
    )


def validate_edit(data):
    """Validate an edit-listing payload (US-07).

    Partial updates are allowed — only the supplied editable fields are
    validated — but at least one editable field must be present and no
    supplied field may be blank.
    """
    if not data:
        return 'Request body is required'

    # price_type counts as an editable field so a seller can switch a listing to
    # Free/Swap Only (or back) via the edit form.
    editable = EDITABLE_FIELDS + ('price_type',)
    provided = [f for f in editable if f in data]
    if not provided:
        return 'At least one field must be provided to update'

    # Blank-field check skips price/price_type — those are validated together
    # below, where a blank price is legitimate for a free/swap listing.
    for field in provided:
        if field in ('price', 'price_type'):
            continue
        if _is_blank(data.get(field)):
            return f'{field} cannot be blank'

    # Length limits — prevent oversized input (A05:2025 / A06:2025).
    if 'title' in data:
        title = data.get('title', '')
        if isinstance(title, str) and len(title.strip()) > MAX_TITLE_LENGTH:
            return f'title must not exceed {MAX_TITLE_LENGTH} characters'
    if 'description' in data:
        description = data.get('description', '')
        if isinstance(description, str) and len(description.strip()) > MAX_DESCRIPTION_LENGTH:
            return f'description must not exceed {MAX_DESCRIPTION_LENGTH} characters'

    # Validate field-specific rules
    validations = [
        ('category', validate_category(data.get('category')) if 'category' in data else None),
        ('condition', validate_condition(data.get('condition')) if 'condition' in data else None),
        ('price', resolve_price(data)[2] if ('price' in data or 'price_type' in data) else None),
    ]

    for _, error in validations:
        if error:
            return error

    return None


# ---------------------------------------------------------------------------
# Response shaping + pagination — pure functions extracted from routes.py so
# they're unit-testable without a database or Flask app context.
# ---------------------------------------------------------------------------

# Default listings shown per page when pagination is requested (US-47/AC2).
DEFAULT_PAGE_SIZE = 10


def clean_value(value):
    """Trim surrounding whitespace from string values; pass others through."""
    return value.strip() if isinstance(value, str) else value


def build_listing_payload(row):
    """Convert a listings row into the public API response shape."""
    return {
        'id': row['id'],
        'seller_id': row['seller_id'],
        'title': row['title'],
        'description': row['description'],
        'price': row['price'],
        'price_type': row['price_type'],
        'category': row['category'],
        'condition': row['condition'],
        'image': row['image'],
        'created_at': row['created_at'],
        'updated_at': row['updated_at'],
    }


def build_detail_payload(row):
    """US-46: list payload plus the seller's public contact details.

    The row is expected to carry the joined users columns (display_name, email,
    contact_number) alongside the listing columns.
    """
    payload = build_listing_payload(row)
    payload['seller'] = {
        'display_name': row['display_name'],
        'email': row['email'],
        'contact_number': row['contact_number'],
    }
    return payload


def resolve_positive_int(value, default):
    """Parse *value* to an int >= 1, falling back to *default* otherwise."""
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return parsed if parsed >= 1 else default


def resolve_pagination(page_arg, limit_arg):
    """Return (page, limit) if pagination was requested, else (None, None).

    Pagination is opt-in: only a request carrying ?page= or ?limit= gets the
    paged envelope (US-47). Without either param the endpoint returns the full
    array, preserving the US-16/17/27/37 contract the existing tests rely on.

    Args:
        page_arg: the raw '?page=' query value, or None if absent
        limit_arg: the raw '?limit=' query value, or None if absent

    Returns:
        tuple: (page: int or None, limit: int or None)
    """
    if page_arg is None and limit_arg is None:
        return None, None
    return (
        resolve_positive_int(page_arg, default=1),
        resolve_positive_int(limit_arg, default=DEFAULT_PAGE_SIZE),
    )


def build_listing_update_params(listing_id, data):
    """Derive the SQL params for a partial listing update (US-07 AC2).

    Only supplied fields are changed (COALESCE keeps the rest); price and
    price_type are resolved together whenever either is supplied, since a
    Free/Swap Only listing stores price 0.

    Args:
        listing_id: the listing's id
        data: the partial update payload (already passed validate_edit)

    Returns:
        dict: named params for the UPDATE listings ... query in routes.py
    """
    price_changed = 'price' in data or 'price_type' in data
    price = price_type = None
    if price_changed:
        price, price_type, _ = resolve_price(data)

    return {
        'title': clean_value(data['title']) if 'title' in data else None,
        'description': clean_value(data['description']) if 'description' in data else None,
        'category': clean_value(data['category']) if 'category' in data else None,
        'condition': clean_value(data['condition']) if 'condition' in data else None,
        'price': price,
        'price_type': price_type,
        'price_changed': 1 if price_changed else 0,
        'listing_id': listing_id,
    }
