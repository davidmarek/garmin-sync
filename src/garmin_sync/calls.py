"""Logs every tool call and ties what the caller sees to the log with a reference code."""

from __future__ import annotations

import json
import logging
import secrets
import time
from contextvars import ContextVar
from typing import Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from pydantic import ValidationError

from garmin_sync.errors import NextStep, Problem

_log = logging.getLogger(__name__)
_ref: ContextVar[str] = ContextVar("ref", default="-")

LONGEST_LOGGED_ARGUMENTS = 300


def current_ref() -> str:
    """The reference code of the tool call being handled."""
    return _ref.get()


class ReportingServer(MCPServer):
    """An MCP server whose failures all carry a reference code and a next step."""

    async def call_tool(self, name: str, arguments: dict[str, Any], context=None):
        token = _ref.set(secrets.token_hex(3))
        # JSON keeps line breaks in arguments from faking log lines.
        call = f"{json.dumps(name)} {json.dumps(arguments, default=str)}"[:LONGEST_LOGGED_ARGUMENTS]
        started = time.monotonic()
        try:
            result = await super().call_tool(name, arguments, context)
        except ToolError as error:
            message, next_step = _explain(error)
            level = logging.ERROR if next_step is NextStep.REPORT_BUG else logging.WARNING
            _log.log(
                level,
                "%s failed after %d ms: %s",
                call,
                (time.monotonic() - started) * 1000,
                message,
                exc_info=error if next_step is NextStep.REPORT_BUG else None,
            )
            raise ToolError(f"{message} {next_step} (ref {current_ref()})") from error
        else:
            _log.info("%s ok in %d ms", call, (time.monotonic() - started) * 1000)
            return result
        finally:
            _ref.reset(token)


def _explain(error: ToolError) -> tuple[str, NextStep]:
    cause = error.__cause__
    if isinstance(cause, Problem):
        return str(cause), cause.next_step
    if isinstance(cause, ValidationError):
        details = "; ".join(
            f"{'.'.join(map(str, item['loc']))}: {item['msg']}" for item in cause.errors()
        )
        return f"Invalid arguments: {details}.", NextStep.FIX_REQUEST
    if isinstance(error, UnexpectedToolError):
        return "Something went wrong inside the server.", NextStep.REPORT_BUG
    # The library's own refusals, such as an unknown tool.
    return f"{error}.", NextStep.FIX_REQUEST


def configure_logging() -> None:
    """Log to stderr with a time and the reference code of the current call on every line."""

    def add_ref(record: logging.LogRecord) -> bool:
        record.ref = current_ref()
        return True

    handler = logging.StreamHandler()
    handler.addFilter(add_ref)
    handler.setFormatter(
        logging.Formatter(
            "%(asctime)s %(levelname)s [%(ref)s] %(name)s: %(message)s", "%Y-%m-%dT%H:%M:%S%z"
        )
    )
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Calls are logged here already, with more detail than the library gives.
    logging.getLogger("mcp").setLevel(logging.WARNING)
