from app.worker import run_next_job


async def start_chat(client) -> str:
    conversation = (await client.post("/api/conversations")).json()
    return f"/api/conversations/{conversation['id']}/messages"


async def ask(client, url: str, numbers: range) -> None:
    for number in numbers:
        await client.post(url, json={"content": f"Question {number}"})


def user_turns(request) -> list[str]:
    turns = [turn.parts[0].text for turn in request["contents"] if turn.role == "user"]
    return turns


async def test_short_chats_are_not_summarised(signed_in, running_app):
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), range(7))
    assert not await run_next_job(running_app.state.pool)


async def test_long_chat_uses_the_summary_without_losing_messages(
    signed_in, running_app, fake_gemini
):
    client = await signed_in("asha@example.com")
    url = await start_chat(client)
    await ask(client, url, range(9))
    # Not summarised yet, so every message is still sent in full.
    assert user_turns(fake_gemini.requests[-1])[0] == "Question 0"

    fake_gemini.reply = ["Asha knows Java."]
    assert await run_next_job(running_app.state.pool)
    prompt = fake_gemini.requests[-1]["contents"][0].parts[0].text
    assert "Question 0" in prompt and "Question 3" in prompt
    assert "Question 4" not in prompt

    await ask(client, url, range(9, 10))
    request = fake_gemini.requests[-1]
    assert "Asha knows Java." in request["contents"][-1].parts[-1].text
    # Nothing falls between the summary and the messages sent in full.
    assert user_turns(request) == [f"Question {number}" for number in range(4, 10)]


async def test_next_summary_builds_on_the_last_one(signed_in, running_app, fake_gemini):
    client = await signed_in("asha@example.com")
    url = await start_chat(client)
    fake_gemini.reply = ["Asha knows Java."]
    await ask(client, url, range(9))
    await run_next_job(running_app.state.pool)
    await ask(client, url, range(9, 12))
    await run_next_job(running_app.state.pool)
    prompt = fake_gemini.requests[-1]["contents"][0].parts[0].text
    assert "Asha knows Java." in prompt
    assert "Question 3" not in prompt and "Question 4" in prompt


async def test_summary_cost_belongs_to_the_chat_not_a_message(signed_in, running_app):
    client = await signed_in("asha@example.com")
    await ask(client, await start_chat(client), range(9))
    await run_next_job(running_app.state.pool)
    row = await running_app.state.pool.fetchrow("SELECT * FROM llm_calls WHERE stage = 'summary'")
    assert row["conversation_id"] is not None and row["message_id"] is None
