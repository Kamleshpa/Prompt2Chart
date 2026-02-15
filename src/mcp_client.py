from pathlib import Path

from src.mcp_server import MCPServer


class MCPClient:
    """
    Thin MCP client abstraction.
    For this MVP, it calls a local MCP server class directly.
    """

    def __init__(self, csv_path: Path):
        self.server = MCPServer(csv_path)

    def set_csv_path(self, csv_path: Path):
        self.server = MCPServer(csv_path)

    def get_schema(self):
        return self.server.get_schema()

    def validate_query_spec(self, query_spec: dict):
        return self.server.validate_query_spec(query_spec)

    def aggregate_csv(self, query_spec: dict):
        return self.server.aggregate_csv(query_spec)

    def normalize_sql(self, sql: str):
        return self.server.normalize_sql(sql)
