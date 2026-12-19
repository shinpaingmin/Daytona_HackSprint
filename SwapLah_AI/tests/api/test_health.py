"""API tests — GET /api/health (assignment-required endpoint).

Positive + negative path, in line with the rubric's API-test requirement.
Health is intentionally public (no auth) — it is a server smoke-check.
"""


def test_health_returns_ok(client):
    """Positive: health endpoint → 200 with {'status': 'ok'}."""
    resp = client.get('/api/health')
    assert resp.status_code == 200
    assert resp.get_json() == {'status': 'ok'}


def test_health_rejects_post(client):
    """Negative: POST is not allowed on the health endpoint → 405."""
    resp = client.post('/api/health')
    assert resp.status_code == 405
