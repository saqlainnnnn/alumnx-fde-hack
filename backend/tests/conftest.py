import json
import os

# Set before the app is imported, so tests never touch a real database.
TEST_DATABASE = "postgresql://postgres:local@127.0.0.1:5544/alumnx_test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", TEST_DATABASE)
os.environ["COOKIE_SECURE"] = "false"
# Tests use a fake Gemini, so they are free and never need a real key.
os.environ["GEMINI_API_KEY"] = "test-key"
# No test can reach the real jobs portal.
os.environ["ALUMNX_MCP_URL"] = ""
os.environ["KNOWLEDGE_CACHE_ENABLED"] = "false"
# Tests run background jobs themselves, one at a time.
os.environ["WORKER_COUNT"] = "0"

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from google.genai import types  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app import gemini, knowledge  # noqa: E402
from app.main import app  # noqa: E402


class FakeGemini:
    """Stands in for the Gemini client and remembers what it was sent."""

    def __init__(self):
        self.models = self
        self.caches = self
        self.reply = ["The Standard plan ", "costs ₹20,060."]
        self.error = None
        self.cache_error = None
        self.requests = []
        self.plan = json.dumps(
            {
                "tools": ["answer_from_kb"],
                "question_without_jobs": None,
                "job_search": None,
                "category": "fees_plans",
                "goals": None,
            }
        )
        self.plan_error = None
        self.plan_requests = []
        self.cache_requests = 0
        self.wait_for = None

    async def generate_content_stream(self, model, contents, config):
        self.requests.append({"model": model, "contents": contents, "config": config})
        return self.chunks()

    async def generate_content(self, model, contents, config):
        self.plan_requests.append({"model": model, "contents": contents, "config": config})
        if self.plan_error:
            raise self.plan_error
        content = types.Content(role="model", parts=[types.Part(text=self.plan)])
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=700, candidates_token_count=30
        )
        return types.GenerateContentResponse(
            candidates=[types.Candidate(content=content)], usage_metadata=usage
        )

    async def chunks(self):
        if self.wait_for:
            await self.wait_for.wait()
        for text in self.reply:
            content = types.Content(role="model", parts=[types.Part(text=text)])
            yield types.GenerateContentResponse(candidates=[types.Candidate(content=content)])
        usage = types.GenerateContentResponseUsageMetadata(
            prompt_token_count=8000,
            cached_content_token_count=7000,
            candidates_token_count=150,
            thoughts_token_count=50,
        )
        yield types.GenerateContentResponse(usage_metadata=usage)
        if self.error:
            raise self.error

    async def create(self, model, config):
        self.cache_requests += 1
        if self.cache_error:
            raise self.cache_error
        return types.CachedContent(name="cachedContents/test")


@pytest.fixture(autouse=True)
def fake_gemini(monkeypatch):
    fake = FakeGemini()
    monkeypatch.setattr(gemini, "get_client", lambda: fake)
    monkeypatch.setattr(knowledge, "get_client", lambda: fake)
    return fake


@pytest_asyncio.fixture
async def running_app():
    async with app.router.lifespan_context(app):
        await app.state.pool.execute("TRUNCATE users CASCADE")
        yield app


@pytest_asyncio.fixture
async def new_client(running_app):
    """Makes separate browsers, each with its own cookies."""
    clients = []

    def make() -> AsyncClient:
        client = AsyncClient(transport=ASGITransport(running_app), base_url="http://test")
        clients.append(client)
        return client

    yield make
    for client in clients:
        await client.aclose()


@pytest_asyncio.fixture
async def signed_in(new_client):
    """Makes a browser that is already signed in."""

    async def make(email: str) -> AsyncClient:
        client = new_client()
        credentials = {"email": email, "password": "correct-horse"}
        response = await client.post("/api/auth/signup", json=credentials)
        assert response.status_code == 201
        return client

    return make
