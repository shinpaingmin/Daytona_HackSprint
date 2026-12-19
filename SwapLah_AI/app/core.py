"""Core/system routes that are not tied to any feature epic.

Provides the assignment-required GET /api/health endpoint. This is foundational
scaffolding owned by the repo, not by a single user story — keep /api/health
stable because the CI pipeline uses it as a server smoke-check before UI tests.
"""
from flask import Blueprint, jsonify, session, redirect

core_bp = Blueprint('core', __name__)


@core_bp.route('/api/health', methods=['GET'])
def health():
    """Health check endpoint. Returns {"status": "ok"} per the assignment API spec."""
    return jsonify({'status': 'ok'}), 200


@core_bp.route('/', methods=['GET'])
def index():
    """Root route: send visitors to the dashboard if logged in, else login.

    Without this, GET / 404s, which also made every UI test's shared
    `_require_server()` helper (it probes BASE_URL's root) skip even when a
    dev server was up — see tests/ui/*.py.
    """
    return redirect('/dashboard' if session.get('user_id') else '/login')
