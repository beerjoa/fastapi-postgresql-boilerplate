from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from tests.helpers import USER_A, USER_B, signup

pytestmark = pytest.mark.asyncio


async def test_list_serializes_utc_timestamps_without_changing_the_response(client):
    user = await signup(client, USER_A)
    response = await client.get("/api/v1/users")
    assert response.status_code == 200
    (row,) = response.json()["data"]
    assert row["id"] == user["id"]
    assert row["created_at"].endswith("Z")
    assert datetime.fromisoformat(row["created_at"]) == datetime.fromisoformat(user["user"]["created_at"])


async def test_list_zero_limit_returns_the_existing_empty_page_error(client):
    await signup(client, USER_A)
    response = await client.get("/api/v1/users", params={"limit": 0})
    assert response.status_code == 404
    assert response.json() == {
        "app_exception": "Response4XX",
        "context": {"reason": "There are no user lists matched filter."},
    }


@pytest.mark.parametrize("param", ["limit", "skip"])
async def test_list_negative_paging_preserves_the_plain_server_error(initialized_app, param):
    transport = ASGITransport(app=initialized_app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/api/v1/users", params={param: -1})
    assert response.status_code == 500
    assert response.headers["content-type"].startswith("text/plain")


async def test_public_list_runs_the_account_use_case_with_actual_paging(client, monkeypatch):
    from app.modules.accounts.application.dto import ListAccounts
    from app.modules.accounts.application.use_cases import AccountUseCases

    accounts = [await signup(client, user) for user in (USER_A, USER_B)]
    seen = []
    list_accounts = AccountUseCases.list_accounts

    async def observe(self, query):
        seen.append(query)
        return await list_accounts(self, query)

    monkeypatch.setattr(AccountUseCases, "list_accounts", observe)
    all_accounts = await client.get("/api/v1/users")
    page = await client.get("/api/v1/users", params={"skip": 1, "limit": 1})

    assert all_accounts.status_code == page.status_code == 200
    assert {row["id"] for row in all_accounts.json()["data"]} == {a["id"] for a in accounts}
    (row,) = page.json()["data"]
    assert row["id"] in {a["id"] for a in accounts}  # no guaranteed order
    assert seen == [ListAccounts(skip=0, limit=100), ListAccounts(skip=1, limit=1)]
