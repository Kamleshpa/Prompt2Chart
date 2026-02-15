import json
import sqlite3
from pathlib import Path


class Storage:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)

    def _conn(self):
        return sqlite3.connect(self.db_path)

    def init(self):
        with self._conn() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS pinned_widgets (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dataset_name TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL,
                    chart_json TEXT NOT NULL,
                    query_spec_json TEXT NOT NULL,
                    layout_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS app_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            # Backward-compatible migration for older DBs without dataset_name.
            columns = conn.execute("PRAGMA table_info(pinned_widgets)").fetchall()
            column_names = {row[1] for row in columns}
            if "dataset_name" not in column_names:
                conn.execute("ALTER TABLE pinned_widgets ADD COLUMN dataset_name TEXT NOT NULL DEFAULT ''")
            if "layout_json" not in column_names:
                conn.execute("ALTER TABLE pinned_widgets ADD COLUMN layout_json TEXT NOT NULL DEFAULT '{}'")

    def create_pin(self, dataset_name: str, prompt: str, chart: dict, query_spec: dict, layout: dict | None = None):
        layout = layout or {}
        with self._conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO pinned_widgets (dataset_name, prompt, chart_json, query_spec_json, layout_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (dataset_name, prompt, json.dumps(chart), json.dumps(query_spec), json.dumps(layout)),
            )
            return cur.lastrowid

    def list_pins(self, dataset_name: str):
        with self._conn() as conn:
            rows = conn.execute(
                """
                SELECT id, dataset_name, prompt, chart_json, query_spec_json, layout_json, created_at
                FROM pinned_widgets
                WHERE dataset_name = ?
                ORDER BY id ASC
                """
                ,
                (dataset_name,),
            ).fetchall()

        output = []
        for row in rows:
            output.append(
                {
                    "id": row[0],
                    "dataset_name": row[1],
                    "prompt": row[2],
                    "chart": json.loads(row[3]),
                    "query_spec": json.loads(row[4]),
                    "layout": json.loads(row[5] or "{}"),
                    "created_at": row[6],
                }
            )
        return output

    def delete_pin(self, dataset_name: str, pin_id: int):
        with self._conn() as conn:
            cur = conn.execute(
                """
                DELETE FROM pinned_widgets
                WHERE id = ? AND dataset_name = ?
                """,
                (pin_id, dataset_name),
            )
            return cur.rowcount

    def update_pin_layout(self, dataset_name: str, pin_id: int, layout: dict):
        with self._conn() as conn:
            cur = conn.execute(
                """
                UPDATE pinned_widgets
                SET layout_json = ?
                WHERE id = ? AND dataset_name = ?
                """,
                (json.dumps(layout or {}), pin_id, dataset_name),
            )
            return cur.rowcount

    def set_active_dataset(self, dataset_name: str):
        with self._conn() as conn:
            conn.execute(
                """
                INSERT INTO app_settings (key, value)
                VALUES ('active_dataset', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (dataset_name,),
            )

    def get_active_dataset(self):
        with self._conn() as conn:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = 'active_dataset'"
            ).fetchone()
        return row[0] if row else None
