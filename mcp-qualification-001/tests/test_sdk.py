import asyncio
from importlib.metadata import version
import pytest
from mcp import Client
from mcp.server import MCPServer


class Registry:
    """Experimental fixed local registry, not the production runtime."""
    def __init__(self):
        self.entries = {}

    def add(self, key, tool, handler):
        if key in self.entries:
            raise ValueError("duplicate connection")
        server = MCPServer(key)
        server.add_tool(handler, name=tool)
        self.entries[key] = server
        return server

    def remove(self, key):
        del self.entries[key]

    def get(self, key):
        return self.entries[key]


def count(amount: int) -> int:
    return amount + 1


def caption(text: str) -> str:
    return text.upper()


def multiply(quantity: int, factor: int) -> int:
    return quantity * factor


def fail() -> str:
    raise ValueError("synthetic failure")


def registry():
    r = Registry()
    r.add("alpha", "count", count)
    r.add("beta", "caption", caption)
    return r


def test_pinned_sdk():
    assert version("mcp") == "2.3.0"
    assert version("mcp-types") == "2.3.0"


@pytest.mark.parametrize("mode,expected", [("auto", "2026-07-28"), ("legacy", "2025-11-25")])
def test_register_third_without_recreating_existing(mode, expected):
    async def run():
        r = registry()
        a, b = r.get("alpha"), r.get("beta")
        async with Client(a, mode=mode) as ca, Client(b, mode=mode) as cb:
            assert ca.protocol_version == cb.protocol_version == expected
            assert [t.name for t in (await ca.list_tools()).tools] == ["count"]
            assert [t.name for t in (await cb.list_tools()).tools] == ["caption"]
            c = r.add("gamma", "multiply", multiply)
            assert a is r.get("alpha") and b is r.get("beta")
            async with Client(c, mode=mode) as cc:
                assert cc.protocol_version == expected
                assert [t.name for t in (await cc.list_tools()).tools] == ["multiply"]
                result = await cc.call_tool("multiply", {"quantity": 3, "factor": 7})
                assert not result.is_error and result.structured_content == {"result": 21}
            ra = await ca.call_tool("count", {"amount": 8})
            rb = await cb.call_tool("caption", {"text": "fixture"})
            assert not ra.is_error and ra.structured_content == {"result": 9}
            assert not rb.is_error and rb.structured_content == {"result": "FIXTURE"}
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_invalid_arguments_and_cross_tool(mode):
    async def run():
        r = registry()
        async with Client(r.get("alpha"), mode=mode) as c:
            bad = await c.call_tool("count", {"amount": "not-an-integer"})
            assert bad.is_error
            try:
                result = await c.call_tool("caption", {"text": "fixture"})
            except Exception as exc:
                from mcp.shared.exceptions import MCPError
                assert isinstance(exc, MCPError)
            else:
                assert result.is_error
    asyncio.run(run())


@pytest.mark.parametrize("mode", ["auto", "legacy"])
def test_failure_and_removal(mode):
    async def run():
        r = registry()
        c = r.add("gamma", "fail", fail)
        async with Client(c, mode=mode) as cc, Client(r.get("alpha"), mode=mode) as ca:
            result = await cc.call_tool("fail", {})
            assert result.is_error
            assert (await ca.call_tool("count", {"amount": 1})).structured_content == {"result": 2}
        r.remove("gamma")
        with pytest.raises(KeyError):
            r.get("gamma")
        with pytest.raises(ValueError):
            r.add("alpha", "duplicate", count)
        async with Client(r.get("beta"), mode=mode) as cb:
            assert (await cb.call_tool("caption", {"text":"ok"})).structured_content == {"result":"OK"}
    asyncio.run(run())
