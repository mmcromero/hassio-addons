"""Official SDK against an actual local HTTP listener; no external connections."""
import asyncio
import socket
import pytest
import uvicorn
from mcp import Client
from mcp.server import MCPServer


@pytest.mark.parametrize("mode,expected", [("auto", "2026-07-28"), ("legacy", "2025-11-25")])
def test_streamable_http(mode, expected):
    async def run():
        mcp = MCPServer("fixture-http")
        @mcp.tool()
        def echo(value: str) -> str:
            """Echo a synthetic value."""
            return value
        app = mcp.streamable_http_app(json_response=True)
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind(("127.0.0.1", 0))
            sock.listen(8)
            port = sock.getsockname()[1]
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port,
                lifespan="on", log_level="warning", access_log=False))
            task = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(15):
                    while not server.started:
                        if task.done():
                            await task
                            raise RuntimeError("local HTTP server exited")
                        await asyncio.sleep(0.05)
                    async with Client(f"http://127.0.0.1:{port}/mcp", mode=mode) as client:
                        assert client.protocol_version == expected
                        assert [t.name for t in (await client.list_tools()).tools] == ["echo"]
                        reply = await client.call_tool("echo", {"value": "synthetic"})
                        assert not reply.is_error
                        assert reply.structured_content == {"result": "synthetic"}
            finally:
                server.should_exit = True
                await asyncio.wait_for(task, timeout=10)
    asyncio.run(run())
