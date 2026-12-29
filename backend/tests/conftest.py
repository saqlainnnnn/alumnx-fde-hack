import os

# Set before the app is imported, so tests never touch a real database.
TEST_DATABASE = "postgresql://postgres:local@127.0.0.1:5544/alumnx_test"
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", TEST_DATABASE)
os.environ["COOKIE_SECURE"] = "false"

import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402

from app import replies  # noqa: E402
from app.main import app  # noqa: E402

replies.SECONDS_BETWEEN_WORDS = 0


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
