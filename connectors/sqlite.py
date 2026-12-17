#!/usr/bin/env python3
"""SQLite connector — local database, no network, no key.

Moved here from the old MCP client. Same database file
(``mcp_database.db`` in the project root) and same behavior, plus an
honest ``describe_tables`` implementation (the old code declared the tool
but always ran the caller's SQL instead).
"""

import os
import sqlite3
from typing import Any, Dict

from connectors.base import BaseConnector


class SqliteDatabaseConnector(BaseConnector):
    name = "sqlite_database"
    label = "SQLite / Local DB"
    category = "Database & Storage"
    description = "Query, inspect, and update a local SQLite database. No network, no key."
    api_key_env = []
    tools = [
        {
            "name": "execute_query",
            "description": "Execute SELECT or DML query on connected SQLite database.",
            "inputSchema": {
                "type": "object",
                "properties": {
                    "sql": {"type": "string", "description": "SQL statement to execute."},
                },
            },
        },
        {
            "name": "describe_tables",
            "description": "List tables and column schemas in database.",
            "inputSchema": {"type": "object", "properties": {}},
        },
    ]

    @property
    def _db_path(self) -> str:
        return os.path.join(self.base_dir, "mcp_database.db")

    def _connect(self):
        conn = sqlite3.connect(self._db_path)
        cursor = conn.cursor()
        cursor.execute(
            "CREATE TABLE IF NOT EXISTS system_logs "
            "(id INTEGER PRIMARY KEY AUTOINCREMENT, event TEXT, "
            "timestamp DATETIME DEFAULT CURRENT_TIMESTAMP, status TEXT);"
        )
        return conn, cursor

    def call_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        if tool_name == "describe_tables":
            try:
                conn, cursor = self._connect()
                cursor.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name;"
                )
                tables = [row[0] for row in cursor.fetchall()]
                schema = {}
                for table in tables:
                    cursor.execute(f'PRAGMA table_info("{table}")')
                    schema[table] = [row[1] for row in cursor.fetchall()]
                conn.close()
                return {
                    "success": True, "server": "SQLite DB MCP", "tool": tool_name,
                    "message": f"🗄️ [SQLITE MCP CLIENT] Database has {len(tables)} table(s).",
                    "data": {"database": self._db_path, "tables": schema},
                }
            except Exception as e:
                return {"error": True, "server": "SQLite DB MCP",
                        "message": f"❌ [SQLITE MCP ERROR] Failed to describe tables: {e}"}

        sql = arguments.get("sql") or "SELECT name FROM sqlite_master WHERE type='table';"
        try:
            conn, cursor = self._connect()
            cursor.execute(sql)
            sql_upper = sql.strip().upper()
            if sql_upper.startswith(("SELECT", "PRAGMA", "EXPLAIN")):
                rows = cursor.fetchall()
                cols = [desc[0] for desc in cursor.description] if cursor.description else []
                conn.close()
                return {
                    "success": True, "server": "SQLite DB MCP", "tool": tool_name,
                    "message": f"🗄️ [SQLITE MCP CLIENT] Executed real query on '{os.path.basename(self._db_path)}' ({len(rows)} rows returned).",
                    "data": {"query": sql, "database": self._db_path, "columns": cols, "rows": rows},
                }
            conn.commit()
            affected = cursor.rowcount
            conn.close()
            return {
                "success": True, "server": "SQLite DB MCP", "tool": tool_name,
                "message": f"🗄️ [SQLITE MCP CLIENT] Executed DML statement on '{os.path.basename(self._db_path)}'.",
                "data": {"query": sql, "database": self._db_path, "rows_affected": affected},
            }
        except Exception as e:
            return {"error": True, "server": "SQLite DB MCP",
                    "message": f"❌ [SQLITE MCP ERROR] Failed to execute query '{sql}': {e}"}
