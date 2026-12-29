import pytest

from app import chats


async def start_chat(client) -> str:
    return (await client.post("/api/conversations")).json()["id"]


async def test_message_and_reply_are_saved(signed_in):
    client = await signed_in("asha@example.com")
    url = f"/api/conversations/{await start_chat(client)}/messages"
    response = await client.post(url, json={"content": "Hello"})
    assert response.text.startswith("event: saved")
    assert response.text.count("event: text") > 5
    assert "event: done" in response.text

    messages = (await client.get(url)).json()
    assert [message["role"] for message in messages] == ["user", "assistant"]
    assert messages[0]["content"] == "Hello"
    assert (await client.get("/api/conversations")).json()[0]["title"] == "Hello"


async def test_user_message_survives_a_failed_reply(signed_in, monkeypatch):
    async def broken_reply():
        raise RuntimeError("AI is down")
        yield

    monkeypatch.setattr(chats, "stream_reply", broken_reply)
    client = await signed_in("asha@example.com")
    url = f"/api/conversations/{await start_chat(client)}/messages"
    response = await client.post(url, json={"content": "Hello"})
    assert "event: error" in response.text
    assert "AI is down" not in response.text
    assert [message["content"] for message in (await client.get(url)).json()] == ["Hello"]


async def test_users_cannot_reach_each_others_chats(signed_in):
    asha = await signed_in("asha@example.com")
    ravi = await signed_in("ravi@example.com")
    url = f"/api/conversations/{await start_chat(asha)}/messages"
    assert (await ravi.get(url)).status_code == 404
    assert (await ravi.post(url, json={"content": "Hi"})).status_code == 404
    assert (await ravi.get("/api/conversations")).json() == []
    assert (await asha.get(url)).json() == []


async def test_chats_need_a_sign_in(new_client):
    assert (await new_client().get("/api/conversations")).status_code == 401
    assert (await new_client().post("/api/conversations")).status_code == 401


@pytest.mark.parametrize("content", ["", "   ", "x" * 4001])
async def test_bad_messages_are_rejected(signed_in, content):
    client = await signed_in("asha@example.com")
    url = f"/api/conversations/{await start_chat(client)}/messages"
    assert (await client.post(url, json={"content": content})).status_code == 422
    assert (await client.get(url)).json() == []


async def test_messages_load_in_pages(signed_in, running_app):
    client = await signed_in("asha@example.com")
    conversation_id = await start_chat(client)
    await running_app.state.pool.execute(
        """
        INSERT INTO messages (conversation_id, role, content)
        SELECT $1, 'user', number::text FROM generate_series(1, 35) AS number
        """,
        conversation_id,
    )
    url = f"/api/conversations/{conversation_id}/messages"
    newest = (await client.get(url)).json()
    older = (await client.get(url, params={"before": newest[0]["id"]})).json()
    contents = [int(message["content"]) for message in older + newest]
    assert contents == list(range(1, 36))


async def test_health(new_client):
    assert (await new_client().get("/health")).json() == {"status": "ok"}
