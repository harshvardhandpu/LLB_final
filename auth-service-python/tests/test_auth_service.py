"""Tests for the auth service, using mongomock instead of a real MongoDB."""
import os
import sys

import mongomock
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

os.environ.setdefault("JWT_SECRET_KEY", "test-only-signing-secret-with-at-least-32-bytes")
import app as auth_app  # noqa: E402


@pytest.fixture
def client(monkeypatch):
    fake_db = mongomock.MongoClient().db
    monkeypatch.setattr(auth_app.mongo, "db", fake_db, raising=False)
    auth_app.app.config["TESTING"] = True
    return auth_app.app.test_client()


def register(client, username="alice", email="alice@example.com", password="secret123"):
    return client.post("/api/auth/register", json={"username": username, "email": email, "password": password})


def test_health(client):
    assert client.get("/api/auth/health").get_json()["status"] == "healthy"


def test_register_login_me_flow(client):
    resp = register(client)
    assert resp.status_code == 201
    assert resp.get_json()["user"]["username"] == "alice"

    login = client.post("/api/auth/login", json={"username": "alice", "password": "secret123"})
    assert login.status_code == 200
    token = login.get_json()["token"]

    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    assert me.get_json()["user"]["email"] == "alice@example.com"


def test_password_is_hashed_not_stored(client):
    register(client)
    user = auth_app.mongo.db.users.find_one({"username": "alice"})
    assert "password" not in user
    assert user["password_hash"] != "secret123"


def test_duplicate_user_rejected(client):
    register(client)
    assert register(client).status_code == 409


def test_wrong_password_rejected(client):
    register(client)
    resp = client.post("/api/auth/login", json={"username": "alice", "password": "nope"})
    assert resp.status_code == 401


@pytest.mark.parametrize("body", [{}, {"username": "alice"}, {"password": "x"}])
def test_login_missing_fields_is_400_not_500(client, body):
    assert client.post("/api/auth/login", json=body).status_code == 400


def test_bad_json_is_400_not_500(client):
    resp = client.post("/api/auth/register", data="garbage", content_type="text/plain")
    assert resp.status_code == 400
    resp = client.post("/api/auth/login", data="garbage", content_type="text/plain")
    assert resp.status_code == 400


@pytest.mark.parametrize("body", [["alice"], {"username": 123, "email": "alice@example.com", "password": "secret123"},
                                  {"username": "alice", "email": "alice@example.com", "password": ["secret123"]}])
def test_auth_rejects_wrong_json_shapes(client, body):
    assert client.post("/api/auth/register", json=body).status_code == 400
    assert client.post("/api/auth/login", json=body).status_code == 400


def test_short_password_rejected(client):
    assert register(client, password="123").status_code == 400


def test_me_requires_token(client):
    assert client.get("/api/auth/me").status_code == 401


def test_save_and_list_analyses(client):
    token = register(client).get_json()["token"]
    other_user = register(client, "bob", "bob@example.com").get_json()
    headers = {"Authorization": f"Bearer {token}"}
    saved = client.post("/api/analyses", json={"fileName": "lease.txt", "document_length": 1234,
                                              "user_id": other_user["user"]["id"]}, headers=headers)
    assert saved.status_code == 201
    listed = client.get("/api/analyses", headers=headers).get_json()["analyses"]
    assert len(listed) == 1 and listed[0]["file_name"] == "lease.txt"

    other_headers = {"Authorization": f"Bearer {other_user['token']}"}
    assert client.get("/api/analyses", headers=other_headers).get_json()["analyses"] == []


def test_analysis_history_requires_token(client):
    assert client.get("/api/analyses").status_code == 401
    assert client.post("/api/analyses", json={"fileName": "lease.txt"}).status_code == 401


def test_save_analysis_requires_body(client):
    token = register(client).get_json()["token"]
    resp = client.post("/api/analyses", data="x", content_type="text/plain",
                       headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 400


def test_codex_status_and_review_are_off_by_default(client, monkeypatch):
    from codex_review import review_api
    monkeypatch.delenv('LLB_CODEX_REVIEW', raising=False)
    url = review_api.url_prefix
    assert client.get(url + '/status').status_code == 401
    assert client.post(url).status_code == 401
    headers = {'Authorization': 'Bearer ' + register(client).json['token']}
    assert client.get(url + '/status', headers=headers).json == {'available': False}
    assert client.post(url, headers=headers, json={'text': 'private text', 'consent': True}).status_code == 503


def test_codex_runs_only_after_opt_in_and_uses_selected_signer_role(client, monkeypatch):
    import codex_review

    calls = []
    monkeypatch.setattr(codex_review, 'codex_executable', lambda: '/usr/bin/codex')
    monkeypatch.setattr(codex_review, 'review_contract', lambda *args: calls.append(args) or [])
    token = register(client).json['token']
    headers = {'Authorization': f'Bearer {token}'}
    url = codex_review.review_api.url_prefix
    text = 'The Landlord may enter the apartment without notice.'

    assert client.get(url + '/status', headers=headers).json['available']
    assert client.post(url, headers=headers, json={'text': text, 'role': 'tenant'}).status_code == 400
    assert client.post(url, headers=headers, json={'text': 'a' * 65001, 'consent': True}).status_code == 413
    assert calls == []

    response = client.post(url, headers=headers, json={'text': text, 'role': 'tenant', 'consent': True})
    assert response.status_code == 200
    assert response.json == {'provider': 'codex', 'findings': []}
    assert calls == [('/usr/bin/codex', text, 'tenant')]


def test_codex_rejects_unsupported_quotes_and_preserves_exact_pdf_wording():
    import pytest
    from codex_review import ReviewError, grounded_findings

    document = '6.1 The Landlord may enter without\nadvance notice.'
    finding = {
        'title': 'Entry without notice',
        'priority': 'high',
        'excerpt': 'The Landlord may enter without advance notice.',
        'why_it_matters': 'The tenant cannot plan for routine visits.',
        'ask_before_signing': 'Can ordinary visits require written notice?',
    }
    unsupported = {**finding, 'excerpt': 'The Landlord may change the locks immediately.'}
    assert grounded_findings({'findings': [unsupported, finding, finding]}, document) == [finding]
    with pytest.raises(ReviewError, match='without verifiable'):
        grounded_findings({'findings': [unsupported]}, document)


def test_codex_provider_failure_is_explicit_and_releases_review_slot(client, monkeypatch):
    import codex_review

    monkeypatch.setattr(codex_review, 'codex_executable', lambda: '/usr/bin/codex')

    def unavailable(*_args):
        raise codex_review.ReviewError('Codex took too long to respond. Your local analysis is still available.')

    monkeypatch.setattr(codex_review, 'review_contract', unavailable)
    headers = {'Authorization': 'Bearer ' + register(client).json['token']}
    url = codex_review.review_api.url_prefix
    body = {'text': 'The landlord may enter without notice.', 'consent': True}
    failed = client.post(url, headers=headers, json=body)
    assert failed.status_code == 502
    assert 'local analysis is still available' in failed.json['error']
    monkeypatch.setattr(codex_review, 'review_contract', lambda *_args: [])
    assert client.post(url, headers=headers, json=body).status_code == 200
