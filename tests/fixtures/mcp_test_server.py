"""Tiny stdio and Streamable HTTP MCP server used by tests/test_mcp.py."""

import asyncio
from contextlib import asynccontextmanager
import hmac
import socket
from typing import Any, AsyncIterator

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

def build_server() -> MCPServer:
    """Create a fresh test MCPServer instance with all fixture tools registered."""
    srv = MCPServer("smartcore-test")

    @srv.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def add(a: int, b: int) -> int:
        """Add two numbers."""
        return a + b

    @srv.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def echo(text: str) -> str:
        """Echo text back."""
        return text

    @srv.tool(annotations=ToolAnnotations(destructiveHint=True))
    def write_note(note: str) -> str:
        """Pretend to store a note (needs approval)."""
        return f"stored: {note}"

    @srv.tool()
    async def slow(seconds: float = 30.0) -> str:
        """Sleep for a while (used to test cancellation)."""
        await asyncio.sleep(seconds)
        return "finished"

    @srv.tool(annotations=ToolAnnotations(readOnlyHint=True))
    def boom() -> str:
        """Always fails."""
        raise RuntimeError("kaboom")

    return srv


server = build_server()


class HeaderAuthMiddleware:
    """ASGI middleware enforcing a static header value and recording HTTP requests."""

    def __init__(self, app: Any, *, header_name: str, expected_value: str) -> None:
        self.app = app
        self.header_name = header_name.lower()
        self.expected_value = expected_value
        self.requests: list[dict[str, Any]] = []

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http":
            await self.app(scope, receive, send)
            return

        headers = {
            k.decode("latin1").lower(): v.decode("latin1")
            for k, v in scope.get("headers", [])
        }
        authorized = hmac.compare_digest(
            headers.get(self.header_name, ""),
            self.expected_value,
        )
        record: dict[str, Any] = {
            "method": scope.get("method", ""),
            "path": scope.get("path", ""),
            "headers": headers,
            "authorized": authorized,
            "status": None,
        }
        self.requests.append(record)

        if not authorized:
            record["status"] = 401
            await send(
                {
                    "type": "http.response.start",
                    "status": 401,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": b'{"error":"unauthorized"}'})
            return

        async def _tracking_send(message: dict[str, Any]) -> None:
            if message.get("type") == "http.response.start":
                record["status"] = message.get("status")
            await send(message)

        await self.app(scope, receive, _tracking_send)


@asynccontextmanager
async def run_streamable_http_server(
    *,
    header_name: str = "authorization",
    expected_value: str,
    streamable_http_path: str = "/mcp",
) -> AsyncIterator[tuple[str, HeaderAuthMiddleware]]:
    """Run an offline loopback uvicorn server exposing a fresh `build_server().streamable_http_app`."""
    import uvicorn

    http_server = build_server()
    inner_app = http_server.streamable_http_app(streamable_http_path=streamable_http_path)
    middleware = HeaderAuthMiddleware(
        inner_app,
        header_name=header_name,
        expected_value=expected_value,
    )
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    sock.listen(128)
    port = sock.getsockname()[1]

    config = uvicorn.Config(
        middleware,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        lifespan="on",
        timeout_graceful_shutdown=1,
    )
    uvicorn_server = uvicorn.Server(config)
    uvicorn_server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    serve_task = asyncio.create_task(uvicorn_server.serve(sockets=[sock]))
    try:
        while not uvicorn_server.started:
            if serve_task.done():
                exc = serve_task.exception()
                raise RuntimeError(f"Test uvicorn server exited early: {exc!r}")
            await asyncio.sleep(0.02)
        yield f"http://127.0.0.1:{port}{streamable_http_path}", middleware
    finally:
        uvicorn_server.should_exit = True
        try:
            await asyncio.wait_for(serve_task, timeout=5.0)
        except asyncio.TimeoutError:
            serve_task.cancel()
            try:
                await serve_task
            except BaseException:  # noqa: BLE001
                pass
        finally:
            sock.close()


if __name__ == "__main__":
    server.run()
