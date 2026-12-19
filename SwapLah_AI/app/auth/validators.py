"""Validation functions for authentication and profile updates.

Pure functions — no Flask, session, or DB imports — so they are
unit-testable in isolation. routes.py owns all DB access, hashing, and
Flask request/session/JWT handling.
"""
import re

NYP_EMAIL_RE = re.compile(r'^[^@]+@mymail\.nyp\.edu\.sg$', re.IGNORECASE)
CONTACT_NUMBER_RE = re.compile(r'^[89]\d{7}$')

IMMUTABLE_IDENTITY_FIELDS = ('email', 'student_id')
OTHER_IMMUTABLE_FIELDS = ('user_id', 'role', 'created_at', 'password', 'password_hash')

REQUIRED_REGISTER_FIELDS = (
    'student_id', 'first_name', 'last_name',
    'display_name', 'email', 'contact_number', 'password',
)


def validate_registration(data):
    """Validate a registration payload (US-01). (error_message, http_status)
    or (None, None) if valid.
    """
    for field in REQUIRED_REGISTER_FIELDS:
        if not str(data.get(field, '')).strip():
            return f'{field} is required', 400

    if not NYP_EMAIL_RE.match(data['email'].strip()):
        return 'Only NYP email addresses (@mymail.nyp.edu.sg) are accepted.', 400

    if len(data['password']) < 8:
        return 'Password must be at least 8 characters.', 400

    if len(re.sub(r'\D', '', data['contact_number'])) < 8:
        return 'Contact Number must be at least 8 digits.', 400

    return None, None


def reject_immutable_fields(data):
    """Return a 403 error message if *data* tries to touch an identity field
    (US-21/US-44), else None.
    """
    if any(field in data for field in IMMUTABLE_IDENTITY_FIELDS):
        return 'Email and Student ID cannot be modified.'
    for field in OTHER_IMMUTABLE_FIELDS:
        if field in data:
            return f'{field} cannot be modified.'
    return None


def profile_validation_errors(data, require_all_fields=False):
    """Return field-specific validation errors for editable profile data.

    Args:
        data: the raw request JSON body
        require_all_fields: True for US-21's full-payload update; False for
            US-44's partial update, where only display_name/contact_number
            are always required.

    Returns:
        dict: {field: error_message}, empty if the payload is valid
    """
    if not isinstance(data, dict):
        return {'body': 'Request body must be a JSON object.'}

    errors = {}
    required_fields = ('first_name', 'last_name', 'display_name', 'contact_number')
    labels = {
        'first_name': 'First Name',
        'last_name': 'Last Name',
        'display_name': 'Display Name',
        'contact_number': 'Contact Number',
    }
    for field in required_fields:
        is_required = require_all_fields or field in ('display_name', 'contact_number')
        if is_required and field not in data:
            errors[field] = f'{labels[field]} is required.'
        elif field in data and not str(data[field]).strip():
            errors[field] = f'{labels[field]} is required.'

    display_name = str(data.get('display_name', '')).strip()
    if display_name and len(display_name) > 50:
        errors['display_name'] = 'Display Name must not exceed 50 characters.'

    contact_number = str(data.get('contact_number', '')).strip()
    if contact_number and not CONTACT_NUMBER_RE.match(contact_number):
        errors['contact_number'] = 'Invalid contact number.'
    return errors


def validate_profile_update(data):
    """Validate a US-21 profile-update payload. (error_message, http_status)
    or (None, None) if valid.
    """
    errors = profile_validation_errors(data)
    if errors:
        return next(iter(errors.values())), 400
    return None, None
