
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def magnitude_to_scaled(value):
    """Example: 6.8 -> 68 (one decimal place)."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Invalid magnitude")

    if not number.is_finite() or not (0 <= number <= 10):
        raise ValueError("Magnitude outside allowed range")

    return int(
        (number * 10).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )


def confidence_to_bps(value):
    """Example: 0.775 -> 7750 basis points."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError("Invalid confidence")

    if not number.is_finite() or not (0 <= number <= 1):
        raise ValueError("Confidence must be between 0 and 1")

    return int(
        (number * 10000).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )
    )
