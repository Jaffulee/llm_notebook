from typing import Any, Callable


FunctionRenderer = Callable[[list[str]], str]


def _date_add_expression(args: list[str]) -> str:
    unit = args[2].strip("'").upper()
    return f"({args[0]} + ({args[1]} * INTERVAL 1 {unit}))"


FUNCTION_CATALOG: dict[str, dict[str, Any]] = {
    "sum": {
        "category": "aggregate_window",
        "description": "Sum a numeric expression. In db_derive_column, usually use with a window clause.",
        "arguments": [{"name": "value", "type": "expression", "description": "Numeric expression."}],
        "supports_window": True,
        "examples": [
            {
                "function": "sum",
                "arguments": [{"type": "derived", "value": "segment_revenue"}],
                "window": {"partition_by": [], "order_by": []},
                "alias": "total_revenue",
                "use_case": "After aggregating segment revenue, calculate the total across all segments.",
            }
        ],
        "renderer": lambda args: f"SUM({args[0]})",
    },
    "avg": {
        "category": "aggregate_window",
        "description": "Average a numeric expression. In db_derive_column, usually use with a window clause.",
        "arguments": [{"name": "value", "type": "expression", "description": "Numeric expression."}],
        "supports_window": True,
        "examples": [
            {
                "function": "avg",
                "arguments": [{"type": "derived", "value": "monthly_refund_total"}],
                "window": {"partition_by": [{"type": "derived", "value": "segment_name"}], "order_by": []},
                "alias": "avg_monthly_refunds",
            }
        ],
        "renderer": lambda args: f"AVG({args[0]})",
    },
    "min": {
        "category": "aggregate_window",
        "description": "Minimum of an expression. In db_derive_column, usually use with a window clause.",
        "arguments": [{"name": "value", "type": "expression", "description": "Expression."}],
        "supports_window": True,
        "examples": [],
        "renderer": lambda args: f"MIN({args[0]})",
    },
    "max": {
        "category": "aggregate_window",
        "description": "Maximum of an expression. In db_derive_column, usually use with a window clause.",
        "arguments": [{"name": "value", "type": "expression", "description": "Expression."}],
        "supports_window": True,
        "examples": [],
        "renderer": lambda args: f"MAX({args[0]})",
    },
    "count": {
        "category": "aggregate_window",
        "description": "Count rows or non-null values. Use value '*' for row counts.",
        "arguments": [{"name": "value", "type": "expression", "description": "Expression or *."}],
        "supports_window": True,
        "examples": [
            {
                "function": "count",
                "arguments": [{"type": "literal", "value": "*"}],
                "window": {"partition_by": [{"type": "column", "value": "customer_segments.segment_name"}]},
                "alias": "rows_in_segment",
            }
        ],
        "renderer": lambda args: "COUNT(*)" if args[0] == "'*'" else f"COUNT({args[0]})",
    },
    "count_distinct": {
        "category": "aggregate_window",
        "description": "Count distinct values. Window support depends on the SQL engine.",
        "arguments": [{"name": "value", "type": "expression", "description": "Expression."}],
        "supports_window": True,
        "examples": [],
        "renderer": lambda args: f"COUNT(DISTINCT {args[0]})",
    },
    "row_number": {
        "category": "window",
        "description": "Assign a row number within a window partition and order.",
        "arguments": [],
        "supports_window": True,
        "requires_window": True,
        "examples": [
            {
                "function": "row_number",
                "arguments": [],
                "window": {
                    "partition_by": [{"type": "column", "value": "customer_segments.segment_name"}],
                    "order_by": [{"value": "order_items.revenue", "direction": "desc"}],
                },
                "alias": "revenue_rank_in_segment",
            }
        ],
        "renderer": lambda args: "ROW_NUMBER()",
    },
    "rank": {
        "category": "window",
        "description": "Rank rows within a window partition and order, with gaps after ties.",
        "arguments": [],
        "supports_window": True,
        "requires_window": True,
        "examples": [],
        "renderer": lambda args: "RANK()",
    },
    "dense_rank": {
        "category": "window",
        "description": "Rank rows within a window partition and order, without gaps after ties.",
        "arguments": [],
        "supports_window": True,
        "requires_window": True,
        "examples": [],
        "renderer": lambda args: "DENSE_RANK()",
    },
    "date_trunc": {
        "category": "date",
        "description": "Truncate a date or timestamp to a calendar grain such as month or year.",
        "arguments": [
            {
                "name": "part",
                "type": "literal",
                "description": "Date part: day, week, month, quarter, or year.",
                "allowed_values": ["day", "week", "month", "quarter", "year"],
            },
            {"name": "date", "type": "column", "description": "Date or timestamp column."},
        ],
        "examples": [
            {
                "function": "date_trunc",
                "arguments": [
                    {"type": "literal", "value": "month"},
                    {"type": "column", "value": "orders.order_date"},
                ],
                "alias": "order_month",
                "use_case": "Group sales by month.",
            }
        ],
        "renderer": lambda args: f"DATE_TRUNC({args[0]}, {args[1]})",
    },
    "date_add": {
        "category": "date",
        "description": "Add an interval to a date or timestamp.",
        "arguments": [
            {"name": "date", "type": "column", "description": "Date or timestamp column."},
            {"name": "amount", "type": "number", "description": "Number of units to add."},
            {
                "name": "part",
                "type": "literal",
                "description": "Interval unit: day, week, month, or year.",
                "allowed_values": ["day", "week", "month", "year"],
            },
        ],
        "examples": [
            {
                "function": "date_add",
                "arguments": [
                    {"type": "column", "value": "orders.order_date"},
                    {"type": "number", "value": 30},
                    {"type": "literal", "value": "day"},
                ],
                "alias": "order_date_plus_30d",
            }
        ],
        "renderer": _date_add_expression,
    },
    "add": {
        "category": "math",
        "description": "Add two numeric expressions.",
        "arguments": [
            {"name": "left", "type": "expression", "description": "Left numeric expression."},
            {"name": "right", "type": "expression", "description": "Right numeric expression."},
        ],
        "examples": [
            {
                "function": "add",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "number", "value": 10},
                ],
                "alias": "revenue_plus_10",
            }
        ],
        "renderer": lambda args: f"({args[0]} + {args[1]})",
    },
    "add_many": {
        "category": "math",
        "description": "Add two or more numeric expressions. Use this instead of nesting add repeatedly.",
        "arguments": [
            {"name": "value_1", "type": "expression", "description": "First numeric expression."},
            {"name": "value_2", "type": "expression", "description": "Second numeric expression."},
        ],
        "variadic": True,
        "examples": [
            {
                "function": "add_many",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.unit_price"},
                    {"type": "number", "value": 10},
                ],
                "alias": "combined_numeric_value",
                "use_case": "Add several columns or constants in one derived column.",
            }
        ],
        "renderer": lambda args: "(" + " + ".join(args) + ")",
    },
    "subtract": {
        "category": "math",
        "description": "Subtract one numeric expression from another.",
        "arguments": [
            {"name": "left", "type": "expression", "description": "Left numeric expression."},
            {"name": "right", "type": "expression", "description": "Value to subtract."},
        ],
        "examples": [
            {
                "function": "subtract",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.unit_price"},
                ],
                "alias": "revenue_minus_unit_price",
                "use_case": "Revenue minus another numeric column. Use the same pattern for revenue - cost when a cost column exists.",
            }
        ],
        "renderer": lambda args: f"({args[0]} - {args[1]})",
    },
    "multiply": {
        "category": "math",
        "description": "Multiply two numeric expressions.",
        "arguments": [
            {"name": "left", "kind": "expression", "description": "Left numeric expression."},
            {"name": "right", "kind": "expression", "description": "Right numeric expression."},
        ],
        "examples": [
            {
                "function": "multiply",
                "arguments": [
                    {"type": "column", "value": "order_items.quantity"},
                    {"type": "column", "value": "order_items.unit_price"},
                ],
                "alias": "calculated_revenue",
            }
        ],
        "renderer": lambda args: f"({args[0]} * {args[1]})",
    },
    "divide": {
        "category": "math",
        "description": "Divide one numeric expression by another.",
        "arguments": [
            {"name": "numerator", "kind": "expression", "description": "Numerator."},
            {"name": "denominator", "kind": "expression", "description": "Denominator."},
        ],
        "examples": [
            {
                "function": "divide",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.quantity"},
                ],
                "alias": "revenue_per_unit",
            }
        ],
        "renderer": lambda args: f"({args[0]} / {args[1]})",
    },
    "safe_divide": {
        "category": "math",
        "description": "Divide one numeric expression by another and return NULL when the denominator is zero.",
        "arguments": [
            {"name": "numerator", "kind": "expression", "description": "Numerator."},
            {"name": "denominator", "kind": "expression", "description": "Denominator."},
        ],
        "examples": [
            {
                "function": "safe_divide",
                "arguments": [
                    {"type": "column", "value": "order_items.revenue"},
                    {"type": "column", "value": "order_items.quantity"},
                ],
                "alias": "revenue_per_unit",
            }
        ],
        "renderer": lambda args: f"({args[0]} / NULLIF({args[1]}, 0))",
    },
    "share_of_total": {
        "category": "math",
        "description": "Calculate a 0-1 share of the total for a numeric column or aggregate alias.",
        "arguments": [
            {
                "name": "value",
                "kind": "expression",
                "description": "Numeric column or aggregate alias, such as segment_revenue.",
            }
        ],
        "examples": [
            {
                "function": "share_of_total",
                "arguments": [{"type": "derived", "value": "segment_revenue"}],
                "alias": "revenue_share",
                "use_case": "After aggregating revenue by segment, calculate each segment's 0-1 share of total revenue.",
            }
        ],
        "renderer": lambda args: f"({args[0]} / NULLIF(SUM({args[0]}) OVER (), 0))",
    },
    "percent_of_total": {
        "category": "math",
        "description": "Calculate a 0-100 percentage of the total for a numeric column or aggregate alias.",
        "arguments": [
            {
                "name": "value",
                "kind": "expression",
                "description": "Numeric column or aggregate alias, such as segment_revenue.",
            }
        ],
        "examples": [
            {
                "function": "percent_of_total",
                "arguments": [{"type": "derived", "value": "segment_revenue"}],
                "alias": "revenue_percentage",
                "use_case": "After aggregating revenue by segment, calculate each segment's percent of total revenue.",
            }
        ],
        "renderer": lambda args: f"(100.0 * {args[0]} / NULLIF(SUM({args[0]}) OVER (), 0))",
    },
    "lower": {
        "category": "string",
        "description": "Lowercase text.",
        "arguments": [{"name": "text", "kind": "expression", "description": "Text expression."}],
        "examples": [
            {
                "function": "lower",
                "arguments": [{"type": "column", "value": "products.product_name"}],
                "alias": "product_name_lower",
            }
        ],
        "renderer": lambda args: f"LOWER({args[0]})",
    },
    "upper": {
        "category": "string",
        "description": "Uppercase text.",
        "arguments": [{"name": "text", "kind": "expression", "description": "Text expression."}],
        "examples": [
            {
                "function": "upper",
                "arguments": [{"type": "column", "value": "products.category"}],
                "alias": "category_upper",
            }
        ],
        "renderer": lambda args: f"UPPER({args[0]})",
    },
    "trim": {
        "category": "string",
        "description": "Remove leading and trailing whitespace.",
        "arguments": [{"name": "text", "kind": "expression", "description": "Text expression."}],
        "examples": [
            {
                "function": "trim",
                "arguments": [{"type": "column", "value": "products.category"}],
                "alias": "category_trimmed",
            }
        ],
        "renderer": lambda args: f"TRIM({args[0]})",
    },
    "concat": {
        "category": "string",
        "description": "Concatenate two or more text expressions.",
        "arguments": [
            {"name": "part_1", "kind": "expression", "description": "First text expression."},
            {"name": "part_2", "kind": "expression", "description": "Second text expression."},
        ],
        "variadic": True,
        "examples": [
            {
                "function": "concat",
                "arguments": [
                    {"type": "column", "value": "products.category"},
                    {"type": "literal", "value": " - "},
                    {"type": "column", "value": "products.product_name"},
                ],
                "alias": "category_product",
            }
        ],
        "renderer": lambda args: f"CONCAT({', '.join(args)})",
    },
}


def list_functions() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "category": metadata["category"],
            "description": metadata["description"],
            "arguments": [
                {
                    "name": arg["name"],
                    "type": arg.get("type", arg.get("kind")),
                    "description": arg["description"],
                    **({"allowed_values": arg["allowed_values"]} if "allowed_values" in arg else {}),
                }
                for arg in metadata["arguments"]
            ],
            "examples": metadata.get("examples", []),
        }
        for name, metadata in sorted(FUNCTION_CATALOG.items())
    ]


def describe_function(name: str) -> dict[str, Any]:
    key = name.strip().lower()
    if key not in FUNCTION_CATALOG:
        available = ", ".join(sorted(FUNCTION_CATALOG))
        raise ValueError(f"Unknown function {name}. Available functions: {available}.")
    metadata = FUNCTION_CATALOG[key]
    return {
        "name": key,
        "category": metadata["category"],
        "description": metadata["description"],
        "arguments": metadata["arguments"],
        "variadic": metadata.get("variadic", False),
        "supports_window": metadata.get("supports_window", False),
        "requires_window": metadata.get("requires_window", False),
        "examples": metadata.get("examples", []),
    }


def validate_function_call(name: str, arguments: list[dict[str, Any]]) -> None:
    spec = describe_function(name)
    expected = len(spec["arguments"])
    if spec.get("variadic"):
        if len(arguments) < expected:
            raise ValueError(f"Function {name} expects at least {expected} arguments.")
    elif len(arguments) != expected:
        raise ValueError(f"Function {name} expects {expected} arguments, got {len(arguments)}.")

    for index, raw_argument in enumerate(arguments):
        arg_type = str(raw_argument.get("type", "")).lower()
        if arg_type not in {"column", "derived", "literal", "number"}:
            raise ValueError("Function arguments must use type column, derived, literal, or number.")
        if "value" not in raw_argument:
            raise ValueError("Function arguments must include a value.")

        spec_arg = spec["arguments"][min(index, expected - 1)]
        spec_arg_type = spec_arg.get("type", spec_arg.get("kind"))
        if spec_arg_type == "number" and arg_type != "number":
            raise ValueError(f"Argument {spec_arg['name']} for {name} must use type number.")
        if "allowed_values" in spec_arg:
            value = str(raw_argument["value"]).lower()
            if value not in spec_arg["allowed_values"]:
                allowed = ", ".join(spec_arg["allowed_values"])
                raise ValueError(f"Argument {spec_arg['name']} for {name} must be one of: {allowed}.")


def render_function_expression(name: str, rendered_arguments: list[str], window_clause: str | None = None) -> str:
    key = name.strip().lower()
    renderer: FunctionRenderer = FUNCTION_CATALOG[key]["renderer"]
    expression = renderer(rendered_arguments)
    if window_clause is not None:
        if not FUNCTION_CATALOG[key].get("supports_window", False):
            raise ValueError(f"Function {name} does not support a window clause.")
        expression += f" OVER ({window_clause})"
    elif FUNCTION_CATALOG[key].get("requires_window", False):
        raise ValueError(f"Function {name} requires a window clause.")
    return expression
