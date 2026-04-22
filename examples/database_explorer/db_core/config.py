import os
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parents[1]
DATA_DIR = BASE_DIR / "data"
METADATA_DIR = BASE_DIR / "metadata"
DEFAULT_DB_PATH = DATA_DIR / "local_demo.duckdb"
DATA_DICTIONARY_PATH = METADATA_DIR / "data_dictionary.json"
SEED_CONFIG_PATH = METADATA_DIR / "seed_config.json"


def db_path() -> Path:
    return Path(os.getenv("DATABASE_EXPLORER_DB_PATH", str(DEFAULT_DB_PATH)))


def int_env(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return max(1, value)


def bool_env(name: str, default: bool = False) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def preview_rows() -> int:
    return int_env("DB_USER_PREVIEW_ROWS", 10)


def user_max_rows() -> int:
    return int_env("DB_USER_MAX_ROWS", int_env("DB_MAX_QUERY_LIMIT", 100))


def max_query_limit() -> int:
    return user_max_rows()


def max_cell_chars() -> int:
    return int_env("DB_USER_MAX_CELL_CHARS", 200)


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
