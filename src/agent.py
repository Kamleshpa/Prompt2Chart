from datetime import datetime, timedelta
from decimal import Decimal
import json
import re


def _column_meta(schema: dict):
    return schema.get("columns_meta", [])


def _first_by_type(schema: dict, col_type: str):
    for col in _column_meta(schema):
        if col.get("type") == col_type:
            return col.get("name")
    return None


def _first_text_column(schema: dict):
    for col in _column_meta(schema):
        if col.get("type") == "text":
            return col.get("name")
    return schema.get("columns", [None])[0]


def _is_id_like(column_name: str):
    if not column_name:
        return False
    low = column_name.lower()
    id_markers = ["id", "uuid", "guid", "txn", "transaction", "reference", "ref", "sku", "code"]
    if low.endswith("_id") or low == "id":
        return True
    return any(marker in low for marker in id_markers)


def _resolve_date_window(prompt: str):
    lower = prompt.lower()
    now = datetime.utcnow().date()

    if "last 1 year" in lower or "last one year" in lower or "last year" in lower or "last 12 months" in lower:
        return (now - timedelta(days=365)).isoformat(), now.isoformat()

    month_match = re.search(r"last\s+(\d+)\s+months?", lower)
    if month_match:
        months = int(month_match.group(1))
        return (now - timedelta(days=30 * months)).isoformat(), now.isoformat()

    return None, None


def _tokenize(text: str):
    return re.findall(r"[a-z0-9]+", (text or "").lower())


def _column_prompt_score(prompt: str, col: dict):
    prompt_tokens = set(_tokenize(prompt))
    name_tokens = set(_tokenize(col.get("name", "")))
    desc_tokens = set(_tokenize(col.get("description", "")))
    tag_tokens = set(_tokenize(" ".join(col.get("semantic_tags", []))))
    overlap = len(prompt_tokens & name_tokens) * 4
    overlap += len(prompt_tokens & tag_tokens) * 3
    overlap += len(prompt_tokens & desc_tokens) * 2
    return overlap


def _best_dimension_column(prompt: str, schema: dict):
    best = None
    best_score = -1
    for col in _column_meta(schema):
        name = col.get("name")
        if col.get("type") != "text":
            continue
        score = _column_prompt_score(prompt, col)
        if _is_id_like(name):
            score -= 4
        else:
            score += 1
        if score > best_score:
            best_score = score
            best = name
    return best or _first_text_column(schema)


def _best_numeric_column(prompt: str, schema: dict):
    best = None
    best_score = -1
    for col in _column_meta(schema):
        if col.get("type") != "number":
            continue
        score = _column_prompt_score(prompt, col)
        if score > best_score:
            best_score = score
            best = col.get("name")
    return best or _first_by_type(schema, "number")


def _table_name(schema: dict):
    return schema.get("table_name", "data")


def _date_columns(schema: dict):
    return [c.get("name") for c in _column_meta(schema) if c.get("type") == "date" and c.get("name")]


def sanitize_plan(candidate: dict, prompt: str, schema: dict):
    if not isinstance(candidate, dict):
        raise ValueError("LLM returned invalid plan type.")

    sql = candidate.get("sql")
    chart = candidate.get("chart")
    if not isinstance(sql, str) or not sql.strip():
        raise ValueError("LLM plan missing sql.")
    if not isinstance(chart, dict):
        chart = {}

    plan = {
        "intent": candidate.get("intent", "generic"),
        "assistant_message": candidate.get("assistant_message"),
        "planner_source": "llm",
        "query_spec": {"sql": sql.strip()},
        "chart": {
            "title": chart.get("title") or prompt.strip().capitalize(),
            "x_key": chart.get("x_key") or "label",
            "y_key": "value",
            "show": bool(chart.get("show", True)),
        },
    }
    return plan


def build_fallback_plan(prompt: str, schema: dict):
    lower = prompt.lower()
    date_col = _first_by_type(schema, "date")
    numeric_col = _best_numeric_column(prompt, schema)
    text_col = _best_dimension_column(prompt, schema)
    date_from, date_to = _resolve_date_window(prompt)
    table = _table_name(schema)

    where_sql = ""
    if date_col and date_from and date_to:
        where_sql = f' WHERE "{date_col}" BETWEEN \'{date_from}\' AND \'{date_to}\''

    date_cols = _date_columns(schema)
    if any(k in lower for k in ["average", "avg", "mean"]) and "between" in lower and len(date_cols) >= 2:
        start_col = date_cols[0]
        end_col = date_cols[1]
        sql = (
            f'SELECT AVG(date_diff(\'day\', "{start_col}", "{end_col}")) AS value '
            f"FROM {table}{where_sql}"
        )
        return {
            "intent": "sql_summary",
            "planner_source": "fallback",
            "query_spec": {"sql": sql},
            "chart": {"title": "Average Result", "x_key": "label", "y_key": "value", "show": False},
        }

    if any(k in lower for k in ["highest", "highhest", "top", "most", "maximum"]) and text_col:
        metric_expr = f'SUM("{numeric_col}")' if numeric_col and any(
            k in lower for k in ["revenue", "sales", "amount", "price", "cost", "value"]
        ) else "COUNT(*)"
        sql = (
            f'SELECT "{text_col}" AS label, {metric_expr} AS value '
            f"FROM {table}{where_sql} "
            f'GROUP BY "{text_col}" '
            "ORDER BY value DESC "
            "LIMIT 1"
        )
        return {
            "intent": "sql_top_rank",
            "planner_source": "fallback",
            "query_spec": {"sql": sql},
            "chart": {"title": "Top Result", "x_key": "label", "y_key": "value", "show": True},
        }

    if any(k in lower for k in ["trend", "over time", "month", "monthly"]) and date_col:
        metric_expr = f'SUM("{numeric_col}")' if numeric_col and any(
            k in lower for k in ["revenue", "sales", "amount", "price", "cost", "value"]
        ) else "COUNT(*)"
        sql = (
            f'SELECT strftime("{date_col}", \'%Y-%m\') AS month, {metric_expr} AS value '
            f"FROM {table}{where_sql} "
            "GROUP BY month "
            "ORDER BY month ASC"
        )
        return {
            "intent": "sql_time_trend",
            "planner_source": "fallback",
            "query_spec": {"sql": sql},
            "chart": {"title": "Trend Over Time", "x_key": "month", "y_key": "value", "show": True},
        }

    return {
        "intent": "sql_summary",
        "planner_source": "fallback",
        "query_spec": {"sql": f"SELECT COUNT(*) AS value FROM {table}{where_sql}"},
        "chart": {"title": "Result Summary", "x_key": "bucket", "y_key": "value", "show": False},
    }


def build_query_plan(prompt: str, schema: dict, llm_planner=None):
    if llm_planner:
        candidate = llm_planner.build_plan(prompt=prompt, schema=schema)
        if candidate:
            try:
                return sanitize_plan(candidate, prompt, schema)
            except ValueError:
                pass
    return build_fallback_plan(prompt, schema)


def build_assistant_message(plan: dict, rows: list):
    if not rows:
        return "I could not find matching data for that question."

    if len(rows) == 1 and isinstance(rows[0], dict):
        row = rows[0]
        keys = list(row.keys())
        if keys == ["value"] or ("value" in row and len(keys) == 1):
            return f"The value is {_format_number(row.get('value'))}."
        dim_keys = [k for k in row.keys() if k != "value"]
        if dim_keys:
            return f"Top result: {row[dim_keys[0]]} ({_format_number(row.get('value', 0))})."

    custom_message = plan.get("assistant_message")
    if custom_message:
        return custom_message
    return "I ran a dynamic query based on your question and generated the result."


def should_show_chart(prompt: str, rows: list, chart_cfg: dict):
    """
    Presentation decision:
    - show chart for trend/time-series or multiple points
    - hide chart for single scalar result
    """
    if not rows:
        return False
    if not chart_cfg.get("show", True):
        return False

    lower = (prompt or "").lower()
    trend_words = ["trend", "over time", "monthly", "weekly", "daily", "yearly", "timeline"]

    if len(rows) == 1 and isinstance(rows[0], dict):
        keys = set(rows[0].keys())
        if keys == {"value"}:
            return False

    if any(w in lower for w in trend_words):
        return True
    return len(rows) > 1


def _format_number(value):
    if isinstance(value, float):
        return f"{value:.2f}"
    return value


def round_response_rows(rows: list, decimals: int = 2):
    rounded = []
    for row in rows:
        if not isinstance(row, dict):
            rounded.append(row)
            continue
        obj = {}
        for key, value in row.items():
            if isinstance(value, float):
                obj[key] = round(value, decimals)
            elif isinstance(value, Decimal):
                obj[key] = round(float(value), decimals)
            elif hasattr(value, "isoformat"):
                obj[key] = value.isoformat()
            else:
                obj[key] = value
        rounded.append(obj)
    return rounded


def strip_json_fence(text: str):
    raw = text.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    return raw.strip()


def parse_json(text: str):
    return json.loads(strip_json_fence(text))
