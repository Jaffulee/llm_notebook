from typing import Any, Callable


FunctionRenderer = Callable[[list[str]], str]


def _date_add_expression(args: list[str]) -> str:
    unit = args[2].strip("'").upper()
    return f"({args[0]} + ({args[1]} * INTERVAL 1 {unit}))"


FUNCTION_CATALOG: dict[str, dict[str, Any]] = {
    "date_trunc": {
        "category": "date",
        "description": "Truncate a date or timestamp to a calendar grain such as month or year.",
        "arguments": [
            {
                "name": "part",
                "kind": "literal",
                "description": "Date part: day, week, month, quarter, or year.",
                "allowed_values": ["day", "week", "month", "quarter", "year"],
            },
            {"name": "date", "kind": "column", "description": "Date or timestamp column."},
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
            {"name": "date", "kind": "column", "description": "Date or timestamp column."},
            {"name": "amount", "kind": "number", "description": "Number of units to add."},
            {
                "name": "part",
                "kind": "literal",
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
            {"name": "left", "kind": "expression", "description": "Left numeric expression."},
            {"name": "right", "kind": "expression", "description": "Right numeric expression."},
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
            {"name": "value_1", "kind": "expression", "description": "First numeric expression."},
            {"name": "value_2", "kind": "expression", "description": "Second numeric expression."},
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
            {"name": "left", "kind": "expression", "description": "Left numeric expression."},
            {"name": "right", "kind": "expression", "description": "Value to subtract."},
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
                    "kind": arg["kind"],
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
        if spec_arg["kind"] == "number" and arg_type != "number":
            raise ValueError(f"Argument {spec_arg['name']} for {name} must use type number.")
        if "allowed_values" in spec_arg:
            value = str(raw_argument["value"]).lower()
            if value not in spec_arg["allowed_values"]:
                allowed = ", ".join(spec_arg["allowed_values"])
                raise ValueError(f"Argument {spec_arg['name']} for {name} must be one of: {allowed}.")


def render_function_expression(name: str, rendered_arguments: list[str]) -> str:
    key = name.strip().lower()
    renderer: FunctionRenderer = FUNCTION_CATALOG[key]["renderer"]
    return renderer(rendered_arguments)
