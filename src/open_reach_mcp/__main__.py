"""Entry point: run the Open Reach MCP server over stdio (v1 transport).

Invoke via ``python -m open_reach_mcp`` or the ``open-reach-mcp`` console script.
"""

from __future__ import annotations

from open_reach_mcp.server import mcp


def main() -> None:
    """Run the FastMCP server on the stdio transport."""
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
