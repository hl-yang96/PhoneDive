"""Small exact-decimal calculator for agent-requested checks. No expression evaluation."""

import re
from decimal import Decimal
from statistics import median

PATTERN = re.compile(
    r"C (sum|median|mean|min|max|product|difference) ([0-9. -]{1,520})"
)


def calculate(command):
    match = PATTERN.fullmatch(command)
    if not match:
        raise ValueError("invalid arithmetic request")
    values = match[2].split()
    if (
        not values
        or len(values) > 32
        or not all(re.fullmatch(r"-?\d{1,10}(?:\.\d{1,4})?", v) for v in values)
    ):
        raise ValueError("invalid decimal")
    numbers = [Decimal(x) for x in values]
    op = match[1]
    if op in ("difference", "product") and len(numbers) != 2:
        raise ValueError("two inputs required")
    result = {
        "sum": lambda: sum(numbers),
        "median": lambda: median(numbers),
        "min": lambda: min(numbers),
        "max": lambda: max(numbers),
        "mean": lambda: sum(numbers) / len(numbers),
        "product": lambda: numbers[0] * numbers[1],
        "difference": lambda: numbers[0] - numbers[1],
    }[op]()
    return format(result.normalize(), "f")
