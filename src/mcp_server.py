import csv
import json
import re
from pathlib import Path

import duckdb


class MCPServer:
    def __init__(self, csv_path: Path):
        self.csv_path = Path(csv_path)
        self.table_name = "data"
        self.conn = duckdb.connect(database=":memory:")
        self._load_csv()

    def _load_csv(self):
        csv_file = str(self.csv_path).replace("'", "''")
        self.conn.execute(f"DROP VIEW IF EXISTS {self.table_name}")
        self.conn.execute(
            f"""
            CREATE VIEW {self.table_name} AS
            SELECT * FROM read_csv_auto('{csv_file}', HEADER=true, SAMPLE_SIZE=-1)
            """
        )

    def _schema_description_path(self):
        return self.csv_path.parent / "schema_descriptions" / f"{self.csv_path.stem}.schema.json"

    def _load_schema_descriptions(self):
        path = self._schema_description_path()
        if not path.exists():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            columns = payload.get("columns", {})
            return columns if isinstance(columns, dict) else {}
        except Exception:
            return {}

    def _sample_values(self, column_name: str):
        rows = self.conn.execute(
            f"""
            SELECT DISTINCT "{column_name}"
            FROM {self.table_name}
            WHERE "{column_name}" IS NOT NULL
            LIMIT 5
            """
        ).fetchall()
        values = []
        for row in rows:
            value = row[0]
            if value is None:
                continue
            text = str(value).strip()
            if text:
                values.append(text)
        return values

    def normalize_sql(self, sql: str):
        if not isinstance(sql, str):
            return sql
        out = sql
        # Normalize DATE_DIFF(end_date, start_date) -> date_diff('day', start_date, end_date)
        out = re.sub(
            r"(?i)date_diff\s*\(\s*([A-Za-z_][A-Za-z0-9_\"\.]*)\s*,\s*([A-Za-z_][A-Za-z0-9_\"\.]*)\s*\)",
            r"date_diff('day', \2, \1)",
            out,
        )
        # Normalize DATE_PART('day', end_date - start_date) -> date_diff('day', start_date, end_date)
        out = re.sub(
            r"(?i)date_part\s*\(\s*'day'\s*,\s*([A-Za-z_][A-Za-z0-9_\"\.]*)\s*-\s*([A-Za-z_][A-Za-z0-9_\"\.]*)\s*\)",
            r"date_diff('day', \2, \1)",
            out,
        )
        return out

    def _map_type(self, duck_type: str):
        t = (duck_type or "").upper()
        if any(x in t for x in ["INT", "DOUBLE", "DECIMAL", "FLOAT", "REAL", "HUGEINT", "BIGINT"]):
            return "number"
        if any(x in t for x in ["DATE", "TIME", "TIMESTAMP"]):
            return "date"
        return "text"

    def get_schema(self):
        table_info = self.conn.execute(f"DESCRIBE {self.table_name}").fetchall()
        columns = [row[0] for row in table_info]
        sample_rows = self.conn.execute(f"SELECT * FROM {self.table_name} LIMIT 5").fetchall()
        descriptions = self._load_schema_descriptions()

        profiles = []
        for row in table_info:
            name = row[0]
            dtype = row[1]
            described = descriptions.get(name, {})
            description = described.get("description", "")
            semantic_tags = described.get("semantic_tags", [])
            profiles.append(
                {
                    "name": name,
                    "type": self._map_type(dtype),
                    "description": description,
                    "semantic_tags": semantic_tags if isinstance(semantic_tags, list) else [],
                    "sample_values": self._sample_values(name),
                }
            )

        output_rows = []
        for raw in sample_rows:
            row_obj = {}
            for idx, col in enumerate(columns):
                row_obj[col] = raw[idx]
            output_rows.append(row_obj)

        return {"columns": columns, "sample_rows": output_rows, "columns_meta": profiles, "table_name": self.table_name}

    def validate_query_spec(self, query_spec: dict):
        if not isinstance(query_spec, dict):
            raise ValueError("query_spec must be a JSON object.")
        sql = self.normalize_sql((query_spec.get("sql") or "").strip())
        if not sql:
            raise ValueError("query_spec.sql is required.")

        sql_l = sql.lower().strip()
        forbidden = [
            " insert ",
            " update ",
            " delete ",
            " drop ",
            " alter ",
            " create ",
            " truncate ",
            " attach ",
            " detach ",
            " pragma ",
            " copy ",
            " install ",
            " load ",
        ]
        wrapped = f" {sql_l} "
        if not (sql_l.startswith("select") or sql_l.startswith("with")):
            raise ValueError("Only SELECT/CTE SQL statements are allowed.")
        if ";" in sql_l:
            raise ValueError("Multiple SQL statements are not allowed.")
        for token in forbidden:
            if token in wrapped:
                raise ValueError(f"Forbidden SQL keyword detected: {token.strip()}")

        try:
            self.conn.execute(f"EXPLAIN {sql}")
        except Exception as exc:
            raise ValueError(f"Invalid SQL: {exc}")

    def aggregate_csv(self, query_spec: dict):
        self.validate_query_spec(query_spec)
        sql = self.normalize_sql(query_spec["sql"])
        result = self.conn.execute(sql)
        cols = [desc[0] for desc in result.description]
        rows = result.fetchall()
        output = []
        for row in rows:
            obj = {}
            for idx, col in enumerate(cols):
                obj[col] = row[idx]
            output.append(obj)
        return output
