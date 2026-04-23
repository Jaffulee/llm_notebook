import os
import json
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
METADATA_DIR = BASE_DIR / "metadata"
DEFAULT_DB_PATH = DATA_DIR / "local_demo.duckdb"
DATA_DICTIONARY_PATH = METADATA_DIR / "data_dictionary.json"
SEED_CONFIG_PATH = METADATA_DIR / "seed_config.json"
RUNTIME_CONFIG_PATH = METADATA_DIR / "runtime_config.json"


def runtime_config_path() -> Path:
    return Path(os.getenv("DATABASE_EXPLORER_RUNTIME_CONFIG_PATH", str(RUNTIME_CONFIG_PATH)))


def db_path() -> Path:
    return Path(os.getenv("DATABASE_EXPLORER_DB_PATH", str(DEFAULT_DB_PATH)))


def int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(1, value)


def runtime_config(path: Path | None = None) -> dict[str, Any]:
    resolved_path = path or runtime_config_path()
    try:
        with resolved_path.open("r", encoding="utf-8") as handle:
            payload = json.load(handle)
    except FileNotFoundError:
        return {}
    if not isinstance(payload, dict):
        return {}
    return payload


def int_config(name: str, default: int) -> int:
    value = runtime_config().get(name, default)
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, parsed)


def bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def preview_rows() -> int:
    return int_config("user_preview_rows", 10)


def user_max_rows() -> int:
    return int_config("user_max_rows", 100)


def max_query_limit() -> int:
    return int_config("max_query_limit", user_max_rows())


def max_cell_chars() -> int:
    return int_config("user_max_cell_chars", 200)


def user_max_display_rows() -> int:
    return int_config("user_max_display_rows", 100)


def model_result_row_limit() -> int:
    return int_config("model_result_row_limit", 35)


def model_result_cell_limit() -> int:
    return int_config("model_result_cell_limit", 175)


def column_stats_enabled() -> bool:
    return bool_env("DB_ENABLE_COLUMN_STATS", False)


def strict_aggregation_validation() -> bool:
    return bool_env("DB_STRICT_AGGREGATIONS", False)


def join_templates_enabled() -> bool:
    return bool_env("DB_ENABLE_JOIN_TEMPLATES", True)


def model_value_policy_override() -> str | None:
    value = os.getenv("DB_MODEL_VALUE_POLICY")
    if value is None or not value.strip():
        return None
    normalized = value.strip().lower()
    if normalized not in {"real", "placeholder", "obfuscate"}:
        return None
    return normalized


def query_node_ttl_hours() -> int | None:
    value = os.getenv("DB_QUERY_NODE_TTL_HOURS")
    if value is None or not value.strip():
        return None
    try:
        parsed = int(value)
    except ValueError:
        return None
    return max(1, parsed)
