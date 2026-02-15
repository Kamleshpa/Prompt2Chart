import json
import logging
import os
import re
import time
from datetime import date, datetime
from decimal import Decimal
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from src.agent import (
    build_assistant_message,
    build_fallback_plan,
    build_query_plan,
    round_response_rows,
    sanitize_plan,
    should_show_chart,
)
from src.llm import OpenAIPlanner
from src.mcp_client import MCPClient
from src.storage import Storage
from src.seed_data import ensure_sample_datasets


ROOT_DIR = Path(__file__).parent
WEB_DIR = ROOT_DIR / "web"
DATA_DIR = ROOT_DIR / "data"
LOG_DIR = ROOT_DIR / "logs"
DB_PATH = DATA_DIR / "dashboard.db"
LOG_PATH = LOG_DIR / "app.log"


class DashboardHandler(SimpleHTTPRequestHandler):
    mcp_client = None
    storage = None
    llm_planner = None
    active_dataset = None
    data_dir = None
    logger = None

    def __init__(self, *args, directory=None, **kwargs):
        super().__init__(*args, directory=str(WEB_DIR), **kwargs)

    @staticmethod
    def _json_default(value):
        if isinstance(value, (datetime, date)):
            return value.isoformat()
        if isinstance(value, Decimal):
            return float(value)
        return str(value)

    def _send_json(self, payload, status=HTTPStatus.OK):
        body = json.dumps(payload, default=self._json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        content_length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(content_length) if content_length else b"{}"
        return json.loads(raw.decode("utf-8"))

    @classmethod
    def _list_datasets(cls):
        if cls.data_dir is None:
            return []
        return sorted([p.name for p in cls.data_dir.glob("*.csv") if p.is_file()])

    @classmethod
    def _set_active_dataset(cls, dataset_name: str):
        datasets = cls._list_datasets()
        if dataset_name not in datasets:
            raise ValueError(f"Dataset not found: {dataset_name}")
        cls.active_dataset = dataset_name
        cls.storage.set_active_dataset(dataset_name)
        cls.mcp_client.set_csv_path(cls.data_dir / dataset_name)

    def _active_schema(self):
        return self.mcp_client.get_schema()

    def _handle_list_datasets(self):
        try:
            datasets = self._list_datasets()
            if not datasets:
                return self._send_json({"error": "No CSV datasets found in data directory."}, HTTPStatus.BAD_REQUEST)

            if self.active_dataset not in datasets:
                self._set_active_dataset(datasets[0])
            schema = self._active_schema()
            return self._send_json(
                {
                    "datasets": datasets,
                    "active_dataset": self.active_dataset,
                    "schema": schema,
                    "llm_enabled": self.llm_planner.is_enabled(),
                }
            )
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_select_dataset(self):
        try:
            payload = self._read_json()
            dataset_name = payload.get("dataset", "").strip()
            if not dataset_name:
                return self._send_json({"error": "dataset is required."}, HTTPStatus.BAD_REQUEST)
            if "/" in dataset_name or "\\" in dataset_name:
                return self._send_json({"error": "Invalid dataset name."}, HTTPStatus.BAD_REQUEST)

            self._set_active_dataset(dataset_name)
            return self._send_json({"active_dataset": self.active_dataset})
        except ValueError as exc:
            return self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_chat(self):
        try:
            payload = self._read_json()
            prompt = payload.get("prompt", "").strip()
            if not prompt:
                return self._send_json({"error": "Prompt is required."}, HTTPStatus.BAD_REQUEST)

            started = time.time()
            schema = self._active_schema()
            plan = build_query_plan(prompt, schema, llm_planner=self.llm_planner)
            query_spec = plan["query_spec"]
            if "sql" in query_spec:
                query_spec["sql"] = self.mcp_client.normalize_sql(query_spec["sql"])
            validation_fallback_reason = None
            repair_attempted = False
            repair_succeeded = False
            try:
                self.mcp_client.validate_query_spec(query_spec)
            except ValueError as exc:
                validation_fallback_reason = str(exc)
                # Try one LLM repair pass before deterministic fallback.
                if plan.get("planner_source") == "llm" and self.llm_planner and self.llm_planner.is_enabled():
                    repair_attempted = True
                    repaired = self.llm_planner.repair_plan(
                        prompt=prompt,
                        schema=schema,
                        invalid_sql=query_spec.get("sql", ""),
                        db_error=validation_fallback_reason,
                    )
                    if repaired:
                        try:
                            repaired_plan = sanitize_plan(repaired, prompt, schema)
                            repaired_plan["planner_source"] = "llm_repaired"
                            if "sql" in repaired_plan["query_spec"]:
                                repaired_plan["query_spec"]["sql"] = self.mcp_client.normalize_sql(
                                    repaired_plan["query_spec"]["sql"]
                                )
                            self.mcp_client.validate_query_spec(repaired_plan["query_spec"])
                            plan = repaired_plan
                            query_spec = repaired_plan["query_spec"]
                            repair_succeeded = True
                        except ValueError:
                            repair_succeeded = False

                if not repair_succeeded:
                    plan = build_fallback_plan(prompt, schema)
                    query_spec = plan["query_spec"]
                    if "sql" in query_spec:
                        query_spec["sql"] = self.mcp_client.normalize_sql(query_spec["sql"])
                    self.mcp_client.validate_query_spec(query_spec)

            rows = self.mcp_client.aggregate_csv(query_spec)
            rows = round_response_rows(rows, decimals=2)
            chart_cfg = plan["chart"]
            assistant_message = build_assistant_message(plan, rows)
            chart_show = should_show_chart(prompt, rows, chart_cfg)

            response = {
                "assistant_message": assistant_message,
                "planner_source": plan.get("planner_source", "fallback"),
                "query_spec": query_spec,
                "chart": {
                    "title": chart_cfg["title"],
                    "x_key": chart_cfg["x_key"],
                    "y_key": chart_cfg["y_key"],
                    "show": chart_show,
                    "rows": rows,
                },
                "dataset": self.active_dataset,
            }

            if self.logger:
                llm_debug = self.llm_planner.debug_state() if self.llm_planner else {}
                self.logger.info(
                    "chat_request prompt=%s dataset=%s planner=%s validation_fallback_reason=%s repair_attempted=%s repair_succeeded=%s",
                    prompt,
                    self.active_dataset,
                    response["planner_source"],
                    validation_fallback_reason,
                    repair_attempted,
                    repair_succeeded,
                )
                self.logger.info("llm_debug=%s", json.dumps(llm_debug, ensure_ascii=True))
                self.logger.info("executed_query_spec=%s", json.dumps(query_spec, ensure_ascii=True))
                self.logger.info("executed_sql=%s", query_spec.get("sql"))
                self.logger.info(
                    "execution_stats rows=%s elapsed_ms=%s",
                    len(rows),
                    int((time.time() - started) * 1000),
                )

            return self._send_json(response)
        except ValueError as exc:
            return self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_create_pin(self):
        try:
            payload = self._read_json()
            prompt = payload.get("prompt", "").strip()
            chart = payload.get("chart", {})
            query_spec = payload.get("query_spec", {})
            layout = payload.get("layout") or {}

            if not prompt or not chart or not query_spec:
                return self._send_json(
                    {"error": "prompt, chart, and query_spec are required."},
                    HTTPStatus.BAD_REQUEST,
                )

            self.mcp_client.validate_query_spec(query_spec)
            pin_id = self.storage.create_pin(
                dataset_name=self.active_dataset,
                prompt=prompt,
                chart=chart,
                query_spec=query_spec,
                layout=layout,
            )
            return self._send_json({"pin_id": pin_id}, HTTPStatus.CREATED)
        except ValueError as exc:
            return self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_update_pin_layout(self):
        try:
            payload = self._read_json()
            pin_id = int(payload.get("pin_id"))
            layout = payload.get("layout", {})
            if not isinstance(layout, dict):
                return self._send_json({"error": "layout must be an object."}, HTTPStatus.BAD_REQUEST)

            updated = self.storage.update_pin_layout(
                dataset_name=self.active_dataset,
                pin_id=pin_id,
                layout=layout,
            )
            if not updated:
                return self._send_json({"error": "Pin not found."}, HTTPStatus.NOT_FOUND)
            return self._send_json({"ok": True})
        except (ValueError, TypeError):
            return self._send_json({"error": "pin_id must be a valid integer."}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_delete_pin(self, pin_id: int):
        try:
            deleted = self.storage.delete_pin(dataset_name=self.active_dataset, pin_id=pin_id)
            if not deleted:
                return self._send_json({"error": "Pin not found."}, HTTPStatus.NOT_FOUND)
            return self._send_json({"ok": True})
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def _handle_list_pins(self):
        try:
            pins = self.storage.list_pins(dataset_name=self.active_dataset)
            hydrated = []
            for pin in pins:
                try:
                    rows = self.mcp_client.aggregate_csv(pin["query_spec"])
                    chart = pin["chart"]
                    chart["rows"] = rows
                    pin["chart"] = chart
                except Exception as exc:
                    chart = pin["chart"]
                    chart["rows"] = []
                    chart["error"] = f"Unable to refresh pinned query: {exc}"
                    pin["chart"] = chart
                hydrated.append(pin)
            return self._send_json({"pins": hydrated})
        except Exception as exc:
            return self._send_json({"error": f"Unexpected server error: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/chat":
            return self._handle_chat()
        if parsed.path == "/api/pins":
            return self._handle_create_pin()
        if parsed.path == "/api/pins/layout":
            return self._handle_update_pin_layout()
        if parsed.path == "/api/datasets/select":
            return self._handle_select_dataset()
        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/pins":
            return self._handle_list_pins()
        if parsed.path == "/api/datasets":
            return self._handle_list_datasets()
        if parsed.path == "/":
            self.path = "/index.html"
        return super().do_GET()

    def do_DELETE(self):
        parsed = urlparse(self.path)
        match = re.match(r"^/api/pins/(\d+)$", parsed.path)
        if match:
            return self._handle_delete_pin(int(match.group(1)))
        return self._send_json({"error": "Not found"}, HTTPStatus.NOT_FOUND)


def main():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ensure_sample_datasets(DATA_DIR)

    logger = logging.getLogger("ai_dashboard")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    file_handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    file_handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    logger.addHandler(stream_handler)
    logger.addHandler(file_handler)

    datasets = sorted([p.name for p in DATA_DIR.glob("*.csv") if p.is_file()])
    if not datasets:
        raise RuntimeError("No CSV datasets available.")

    mcp_client = MCPClient(csv_path=DATA_DIR / datasets[0])
    storage = Storage(DB_PATH)
    storage.init()
    llm_planner = OpenAIPlanner()

    DashboardHandler.mcp_client = mcp_client
    DashboardHandler.storage = storage
    DashboardHandler.llm_planner = llm_planner
    DashboardHandler.data_dir = DATA_DIR
    DashboardHandler.logger = logger
    persisted = storage.get_active_dataset()
    if persisted in datasets:
        DashboardHandler.active_dataset = persisted
    else:
        DashboardHandler.active_dataset = datasets[0]
    DashboardHandler._set_active_dataset(DashboardHandler.active_dataset)

    host = "127.0.0.1"
    port = int(os.getenv("PORT", "8001"))
    httpd = ThreadingHTTPServer((host, port), DashboardHandler)
    print(f"AI Dashboard running at http://{host}:{port}")
    print(f"Active dataset: {DashboardHandler.active_dataset}")
    if llm_planner.is_enabled():
        print(f"LLM planner enabled with model {llm_planner.model}")
    else:
        print("LLM planner disabled (set OPENAI_API_KEY to enable dynamic planning)")
    print("Press Ctrl+C to stop.")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down...")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
