import time
import uuid

import jwt
import pytest

from tests.conftest import JWT_SECRET, error_code, query

PASSWORD = "correct horse battery"


def new_email():
    return f"{uuid.uuid4().hex}@example.com"


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def signup(api, email=None, password=PASSWORD):
    return api.post("/api/auth/signup", json={"email": email or new_email(), "password": password})


def test_signup_then_login_reach_the_same_user(api):
    email = new_email()
    created = signup(api, email)
    assert created.status_code == 201
    logged_in = api.post("/api/auth/login", json={"email": email.upper(), "password": PASSWORD})
    assert logged_in.status_code == 200
    subjects = {
        jwt.decode(r.json()["token"], JWT_SECRET, algorithms=["HS256"])["sub"]
        for r in (created, logged_in)
    }
    assert len(subjects) == 1


def test_password_is_stored_as_argon2id(api):
    email = new_email()
    signup(api, email)
    row = query("select password_hash, is_test from users where email = $1", email)[0]
    assert row["password_hash"].startswith("$argon2id$")
    assert row["is_test"] is False


def test_the_same_email_cannot_sign_up_twice(api):
    email = new_email()
    signup(api, email)
    again = signup(api, email.title())
    assert again.status_code == 409
    assert error_code(again) == "EMAIL_TAKEN"


def test_wrong_password_and_unknown_email_look_the_same(api):
    email = new_email()
    signup(api, email)
    wrong = api.post("/api/auth/login", json={"email": email, "password": "not the password"})
    unknown = api.post("/api/auth/login", json={"email": new_email(), "password": PASSWORD})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()


@pytest.mark.parametrize(
    "body",
    [
        {"email": "not-an-email", "password": PASSWORD},
        {"email": "a@example.com", "password": "short"},
        {"email": "a@example.com", "password": "x" * 129},
        {"email": "a@example.com"},
    ],
)
def test_bad_signup_is_refused_without_echoing_the_input(api, body):
    response = api.post("/api/auth/signup", json=body)
    assert response.status_code == 422
    assert error_code(response) == "INVALID_INPUT"
    assert body.get("password", PASSWORD) not in response.text


def claims(**changes):
    now = int(time.time())
    values = {"sub": str(uuid.uuid4()), "iat": now, "exp": now + 600} | changes
    return {k: v for k, v in values.items() if v is not None}


@pytest.mark.parametrize(
    "headers",
    [
        {},
        bearer("garbage"),
        bearer(jwt.encode(claims(), "another-secret-that-is-also-32-chars-long", "HS256")),
        bearer(jwt.encode(claims(), None, "none")),
        bearer(jwt.encode(claims(exp=1), JWT_SECRET, "HS256")),
        bearer(jwt.encode(claims(exp=None), JWT_SECRET, "HS256")),
        bearer(jwt.encode(claims(sub="not-a-uuid"), JWT_SECRET, "HS256")),
        bearer(jwt.encode(claims(), JWT_SECRET, "HS256")),
    ],
    ids=["missing", "garbage", "wrong-key", "unsigned", "expired", "no-expiry", "bad-id", "no-user"],
)
@pytest.mark.parametrize("path", ["/api/profile", "/api/restaurants", "/api/restaurants/R001/menu"])
def test_bad_tokens_are_refused(api, path, headers):
    response = api.get(path, headers=headers)
    assert response.status_code == 401
    assert error_code(response) == "UNAUTHENTICATED"


def test_a_new_user_must_finish_the_profile_before_searching(api):
    headers = bearer(signup(api).json()["token"])
    for path in ("/api/profile", "/api/restaurants", "/api/restaurants/R001/menu"):
        response = api.get(path, headers=headers)
        assert response.status_code == 409
        assert error_code(response) == "PROFILE_INCOMPLETE"
