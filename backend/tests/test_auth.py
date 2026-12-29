CREDENTIALS = {"email": "asha@example.com", "password": "correct-horse"}


async def test_sign_up_then_sign_out(new_client):
    client = new_client()
    response = await client.post("/api/auth/signup", json=CREDENTIALS)
    assert response.status_code == 201
    assert "password" not in response.text
    assert "HttpOnly" in response.headers["set-cookie"]
    assert (await client.get("/api/auth/me")).json()["email"] == "asha@example.com"

    old_cookie = client.cookies["session"]
    await client.post("/api/auth/signout")
    client.cookies.set("session", old_cookie)
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_sign_in_ignores_email_case(new_client):
    await new_client().post("/api/auth/signup", json=CREDENTIALS)
    credentials = {**CREDENTIALS, "email": "Asha@Example.com"}
    assert (await new_client().post("/api/auth/signin", json=credentials)).status_code == 200


async def test_wrong_password_and_unknown_email_look_the_same(new_client):
    await new_client().post("/api/auth/signup", json=CREDENTIALS)
    wrong = {**CREDENTIALS, "password": "wrong-password"}
    unknown = {**CREDENTIALS, "email": "nobody@example.com"}
    first = await new_client().post("/api/auth/signin", json=wrong)
    second = await new_client().post("/api/auth/signin", json=unknown)
    assert first.status_code == second.status_code == 401
    assert first.json() == second.json()


async def test_duplicate_email_is_rejected(new_client):
    await new_client().post("/api/auth/signup", json=CREDENTIALS)
    assert (await new_client().post("/api/auth/signup", json=CREDENTIALS)).status_code == 409


async def test_expired_session_is_rejected(signed_in, running_app):
    client = await signed_in("asha@example.com")
    await running_app.state.pool.execute("UPDATE sessions SET expires_at = now()")
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_sign_up_cannot_make_an_admin(new_client):
    response = await new_client().post("/api/auth/signup", json={**CREDENTIALS, "is_admin": True})
    assert response.json()["is_admin"] is False
