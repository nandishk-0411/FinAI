"""Live MCP gateway: Agents 2 to 4 and the officer workbench call tools only through here, over a
real `fastmcp.Client` session to the in-process KYCBOT server (never a direct function call).

Gate 1 and Gate 2 and the `mcp_traces` row are applied inside the server's tool wrapper, so a
call made through this client is checked and recorded exactly like one from any other MCP client.
"""

import asyncio
import contextvars
import json
import queue
import threading
from typing import Any

from finai.gates import GateError
from finai.mcp_server import KycbotTools, build_server


class McpBlocked(GateError):
    """A gate refused the call; the reason is the gate's message."""


def _run(coro):
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    box: dict[str, Any] = {}  # called from inside a running loop: use a worker thread
    ctx = contextvars.copy_context()  # keeps the trusted principal across the thread hop

    def go():
        try:
            box["r"] = ctx.run(asyncio.run, coro)
        except BaseException as e:  # noqa: BLE001
            box["e"] = e

    t = threading.Thread(target=go)
    t.start()
    t.join()
    if "e" in box:
        raise box["e"]
    return box["r"]


class McpGateway:
    """Every call runs in its own event loop. A FastMCP server keeps asyncio locks, which only work
    inside one loop: two overlapping calls on one server could wait for each other for ever. So a
    server is lent to one call at a time, and a further one is built when all are in use."""

    IDLE = 8  # servers kept for reuse; more may exist while more calls overlap

    def __init__(self, tools: KycbotTools):
        self.tools, self.server = tools, build_server(tools)
        self._free: queue.LifoQueue = queue.LifoQueue(self.IDLE)
        self._free.put(self.server)

    def _exchange(self, tool: str, args: dict, caller: str):
        try:
            server = self._free.get_nowait()
        except queue.Empty:
            server = build_server(self.tools)
        try:
            out = _run(self._call(server, tool, args, caller))
        except McpBlocked:  # a refusal is a normal answer: the server is fine
            self._give_back(server)
            raise
        self._give_back(server)  # after any other error the server is dropped
        return out

    def _give_back(self, server) -> None:
        try:
            self._free.put_nowait(server)
        except queue.Full:
            pass

    async def _call(self, server, tool: str, args: dict, caller: str):
        from fastmcp import Client
        from fastmcp.exceptions import ToolError

        async with Client(server) as c:
            try:
                res = await c.call_tool(tool, {**args, "caller": caller})
            except ToolError as e:
                raise McpBlocked(
                    str(e).removeprefix("Error calling tool '" + tool + "': ")
                ) from None
        data = getattr(res, "data", None)
        if data is None and getattr(res, "structured_content", None) is not None:
            data = res.structured_content
        if data is None:
            data = json.loads(res.content[0].text)
        return data

    def call(self, tool: str, args: dict, caller: str = "agent", principal=None) -> Any:
        """`principal` is the signed-in User, supplied by server code only. It is bound to a context
        variable the tools read; no argument a model can write can set or override it."""
        from finai.mcp_server import PRINCIPAL

        token = PRINCIPAL.set(principal)
        try:
            data = self._exchange(tool, args, caller)
        finally:
            PRINCIPAL.reset(token)
        if isinstance(data, dict) and set(data) == {"result"}:  # fastmcp wraps non-object returns
            data = data["result"]
        return data
