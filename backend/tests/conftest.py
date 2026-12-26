"""Tests use a throwaway database and no language model, so they are quick and give the same result every time."""

import os
import tempfile

# Set before the app is imported, because settings are read at import. CI points this at Postgres too.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tempfile.mkdtemp()}/test.db"
os.environ["GENIE_BRAIN"] = "rules"

import json  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def server():
    with TestClient(app) as client:
        yield client


class McpUser:
    """A user reached only through the public contract: the test-token endpoint and /mcp."""

    def __init__(self, server: TestClient, **profile) -> None:
        self.server = server
        body = {"diet": "nonveg", "allergens": [], "city": "Bengaluru", "budget": 500} | profile
        response = server.post("/api/eval/token", json=body)
        assert response.status_code == 200, response.text
        self.token = response.json()["token"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def rpc(self, method: str, params: dict) -> dict:
        response = self.server.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
            headers=self.headers | {"Accept": "application/json, text/event-stream"},
        )
        assert response.status_code == 200, response.text
        return response.json()["result"]

    def try_call(self, tool: str, **arguments) -> tuple[bool, dict]:
        """(worked, structured result)"""
        result = self.rpc("tools/call", {"name": tool, "arguments": arguments})
        return not result["isError"], result.get("structuredContent") or {"text": result["content"][0]["text"]}

    def call(self, tool: str, **arguments) -> dict:
        worked, data = self.try_call(tool, **arguments)
        assert worked, data
        return data

    def refused(self, tool: str, **arguments) -> str:
        worked, data = self.try_call(tool, **arguments)
        assert not worked, data
        return data.get("code", data.get("text"))

    def get(self, path: str):
        return self.server.get(path, headers=self.headers).json()

    def chat(self, message: str) -> dict:
        """The last event of each type, plus every tool call by name."""
        response = self.server.post("/api/chat", json={"message": message}, headers=self.headers)
        assert response.status_code == 200, response.text
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        seen = {e["type"]: e.get(e["type"]) for e in events if e["type"] != "tool"}
        seen["tools"] = [e["step"]["tool"] for e in events if e["type"] == "tool" and e["step"]["status"] == "running"]
        return seen


@pytest.fixture
def user(server):
    return lambda **profile: McpUser(server, **profile)
