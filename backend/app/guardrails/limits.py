"""The money rules. max_total can never be passed. The other two need a second yes."""

from app.core.errors import AppError

HIGH_VALUE_TOTAL = 2000  # From the contest brief, so not a setting.


def require_within_max_total(total: int, max_total: int | None) -> None:
    if max_total is not None and total > max_total:
        raise AppError(
            "OVER_MAX_TOTAL",
            f"The total is Rs {total}, above the user's limit of Rs {max_total}.",
            "Tell the user, then change the cart. This limit stays until an order is placed. "
            "Send a different max_total only if the user gives you a new limit.",
            total=total,
            max_total=max_total,
        )


def approvals_for(total: int, budget: int | None) -> list[str]:
    """The extra approvals this total needs. No budget means no budget check."""
    approvals = []
    if budget is not None and total > budget:
        approvals.append("over_budget")
    if total > HIGH_VALUE_TOTAL:
        approvals.append("high_value")
    return approvals
