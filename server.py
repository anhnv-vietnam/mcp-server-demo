# server.py
"""
Minimal MCP Server (FastMCP) exposing exactly 1 tool:
\- get_current_time(timezone: str) -> JSON {timezone, iso_datetime, unix_timestamp}

Transport:
\- Streamable HTTP (FastMCP transport="http"), listening on 0.0.0.0:8000, MCP endpoint at /mcp.

Install:
  pip install fastmcp
Note: In slim containers (no system tz database), you may need:
  pip install tzdata
"""

from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastmcp import FastMCP
from fastmcp.exceptions import ToolError
from fastmcp.server.middleware import Middleware, MiddlewareContext

mcp = FastMCP("TimeServer")


class StripUnknownArgsMiddleware(Middleware):
    """
    Middleware chạy TRƯỚC khi tool được validate/executed và có thể sửa context.message.arguments. :contentReference[oaicite:1]{index=1}

    Nhiệm vụ: lọc bỏ mọi "arguments lạ" (key không nằm trong input schema của tool).
    Lý do cần: nhiều client/framework có thể tự gửi thêm field như toolCallId/sessionId,
    hoặc key kiểu "__proto__" / "foo" gây lỗi validate / gây rủi ro khi pass-through.
    """

    # Fallback (vẫn đúng với "schema input" vì tool này chỉ có đúng 1 param)
    _FALLBACK_ALLOWED = {"get_current_time": {"timezone"}}

    async def on_call_tool(self, context: MiddlewareContext, call_next):
        args = context.message.arguments
        if args is None:
            args = {}
        if not isinstance(args, dict):
            # Trả lỗi rõ ràng, không làm sập server
            raise ToolError("Invalid 'arguments': expected a JSON object (dictionary).")

        tool_name = context.message.name

        # Lấy allowed keys từ input_schema (FastMCP tool lưu schema dạng dict có 'properties') :contentReference[oaicite:2]{index=2}
        allowed_keys = set()
        try:
            tool = context.fastmcp_context.fastmcp.get_tool(tool_name)
            schema = getattr(tool, "input_schema", None)
            props = schema.get("properties", {}) if isinstance(schema, dict) else {}
            allowed_keys = set(props.keys()) if isinstance(props, dict) else set()
        except Exception:
            allowed_keys = set()

        if not allowed_keys:
            allowed_keys = self._FALLBACK_ALLOWED.get(tool_name, set())

        # Lọc bỏ key lạ: chỉ giữ keys nằm trong schema
        context.message.arguments = {k: v for k, v in args.items() if k in allowed_keys}

        return await call_next(context)


mcp.add_middleware(StripUnknownArgsMiddleware())


@mcp.tool()
def get_current_time(timezone: str) -> dict[str, object]:
    """
    Tool: nhận timezone (IANA TZ name, ví dụ 'Asia/Bangkok', 'UTC', 'America/Los_Angeles')
    và trả về thời gian hiện tại theo timezone đó.
    """
    try:
        tz = ZoneInfo(timezone)
    except ZoneInfoNotFoundError as e:
        # Lỗi dễ hiểu, không crash server
        raise ToolError(
            f"Invalid timezone '{timezone}'. Please use a valid IANA timezone, "
            "e.g. 'Asia/Bangkok', 'UTC', 'America/Los_Angeles'."
        ) from e

    now = datetime.now(tz=tz)
    return {
        "timezone": timezone,
        "iso_datetime": now.isoformat(),        # ISO 8601 có offset
        "unix_timestamp": int(now.timestamp()), # int
    }


if __name__ == "__main__":
    # Streamable HTTP transport, endpoint /mcp, listen 0.0.0.0:8000 :contentReference[oaicite:3]{index=3}
    mcp.run(transport="http", host="0.0.0.0", port=8000, path="/mcp")
