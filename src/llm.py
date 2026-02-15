import json
import os
from urllib import request

from src.agent import parse_json


class OpenAIPlanner:
    def __init__(self):
        self.api_key = os.getenv("OPENAI_API_KEY", "").strip()
        self.model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        self.last_content = None
        self.last_plan = None
        self.last_error = None

    def is_enabled(self):
        return bool(self.api_key)

    def _schema_summary(self, schema: dict):
        lines = []
        for col in schema.get("columns_meta", []):
            samples = ", ".join(col.get("sample_values", [])[:3])
            desc = col.get("description", "")
            tags = ", ".join(col.get("semantic_tags", [])[:4])
            lines.append(
                f"- {col.get('name')} ({col.get('type')}): desc={desc or 'n/a'}; "
                f"tags={tags or 'n/a'}; samples={samples}"
            )
        return "\n".join(lines)

    def _call_chat_json(self, system: str, user: str):
        payload = {
            "model": self.model,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        req = request.Request(
            "https://api.openai.com/v1/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        with request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        return content, parse_json(content)

    def build_plan(self, prompt: str, schema: dict):
        if not self.is_enabled():
            self.last_content = None
            self.last_plan = None
            self.last_error = "OPENAI_API_KEY missing"
            return None

        system = (
            "You are a data analytics query planner. "
            "Return ONLY strict JSON (no markdown) with keys: "
            "intent, assistant_message, sql, chart.\n"
            "SQL requirements:\n"
            "- Use table name data\n"
            "- Generate exactly one SELECT (or WITH ... SELECT) statement\n"
            "- No semicolons, no DDL/DML\n"
            "- Alias numeric aggregate/result column as value when possible\n"
            "chart format: "
            '{"title":"...","x_key":"...","y_key":"value","show":true|false}\n'
            "Use ONLY columns from schema. Treat column descriptions and semantic tags as strict meaning. "
            "If no chart is useful, set chart.show false."
        )
        user = (
            f"Question: {prompt}\n\n"
            f"Schema:\n{self._schema_summary(schema)}\n\n"
            "Return the best query plan for this dataset."
        )

        try:
            content, plan = self._call_chat_json(system, user)
            self.last_content = content
            self.last_plan = plan
            self.last_error = None
            return plan
        except Exception as exc:
            self.last_content = None
            self.last_plan = None
            self.last_error = str(exc)
            return None

    def repair_plan(self, prompt: str, schema: dict, invalid_sql: str, db_error: str):
        if not self.is_enabled():
            return None

        system = (
            "You are fixing a SQL query for DuckDB. "
            "Return ONLY strict JSON with keys: intent, assistant_message, sql, chart.\n"
            "Rules:\n"
            "- Keep same business intent\n"
            "- Use table name data\n"
            "- Return exactly one SELECT/CTE SQL query\n"
            "- No semicolons, no DDL/DML\n"
            "- Make SQL compatible with DuckDB\n"
            "- Alias numeric result as value when possible"
        )
        user = (
            f"Question: {prompt}\n\n"
            f"Schema:\n{self._schema_summary(schema)}\n\n"
            f"Invalid SQL:\n{invalid_sql}\n\n"
            f"DuckDB error:\n{db_error}\n\n"
            "Return a corrected JSON plan."
        )
        try:
            content, plan = self._call_chat_json(system, user)
            self.last_content = content
            self.last_plan = plan
            self.last_error = None
            return plan
        except Exception as exc:
            self.last_error = str(exc)
            return None

    def debug_state(self):
        return {
            "model": self.model,
            "last_error": self.last_error,
            "last_plan": self.last_plan,
            "last_content": self.last_content,
        }
