import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.budget import Budget
from app.models.category import EntryType
from app.models.transaction import Transaction
from app.schemas.budget import BudgetCreate, BudgetOut, BudgetUpdate
from app.schemas.category import CategoryOut


def _month_date_range(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _compute_spent_for_budget(db: Session, budget: Budget) -> Decimal:
    start_date, end_date = _month_date_range(budget.year, budget.month)
    stmt = select(func.coalesce(func.sum(Transaction.amount), Decimal("0.00"))).where(
        Transaction.user_id == budget.user_id,
        Transaction.category_id == budget.category_id,
        Transaction.type == EntryType.EXPENSE.value,
        Transaction.transaction_date >= start_date,
        Transaction.transaction_date <= end_date,
    )
    result = db.scalar(stmt)
    return Decimal(result).quantize(Decimal("0.01")) if result is not None else Decimal("0.00")


def _to_budget_out(budget: Budget, spent: Decimal) -> BudgetOut:
    remaining = (budget.amount - spent).quantize(Decimal("0.01"))
    percent_used = round(float(spent / budget.amount * 100), 2) if budget.amount > 0 else 0.0
    return BudgetOut(
        id=budget.id,
        category_id=budget.category_id,
        category=CategoryOut.model_validate(budget.category),
        amount=budget.amount,
        month=budget.month,
        year=budget.year,
        spent=spent,
        remaining=remaining,
        percent_used=percent_used,
        created_at=budget.created_at,
        updated_at=budget.updated_at,
    )


def list_budgets(
    db: Session,
    user_id: int,
    month: int | None = None,
    year: int | None = None,
) -> list[BudgetOut]:
    stmt = select(Budget).options(selectinload(Budget.category)).where(Budget.user_id == user_id)
    if month is not None:
        stmt = stmt.where(Budget.month == month)
    if year is not None:
        stmt = stmt.where(Budget.year == year)
    stmt = stmt.order_by(Budget.year.desc(), Budget.month.desc(), Budget.id.asc())
    budgets = list(db.scalars(stmt).all())
    if not budgets:
        return []

    # Aggregate spent amounts in a single query across the requested budgets
    tx_stmt = (
        select(
            Transaction.category_id,
            func.extract("year", Transaction.transaction_date).label("yr"),
            func.extract("month", Transaction.transaction_date).label("mo"),
            func.coalesce(func.sum(Transaction.amount), Decimal("0.00")).label("total"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.type == EntryType.EXPENSE.value,
            Transaction.category_id.in_({b.category_id for b in budgets}),
        )
        .group_by(
            Transaction.category_id,
            func.extract("year", Transaction.transaction_date),
            func.extract("month", Transaction.transaction_date),
        )
    )
    if year is not None:
        tx_stmt = tx_stmt.where(func.extract("year", Transaction.transaction_date) == year)
    if month is not None:
        tx_stmt = tx_stmt.where(func.extract("month", Transaction.transaction_date) == month)

    spent_map: dict[tuple[int, int, int], Decimal] = {}
    for category_id, yr, mo, total in db.execute(tx_stmt).all():
        if category_id is not None:
            spent_map[(category_id, int(yr), int(mo))] = Decimal(total).quantize(Decimal("0.01"))

    return [
        _to_budget_out(b, spent_map.get((b.category_id, b.year, b.month), Decimal("0.00")))
        for b in budgets
    ]


def get_user_budget(db: Session, user_id: int, budget_id: int) -> Budget | None:
    stmt = (
        select(Budget)
        .options(selectinload(Budget.category))
        .where(Budget.id == budget_id, Budget.user_id == user_id)
    )
    return db.scalar(stmt)


def get_user_budget_out(db: Session, user_id: int, budget_id: int) -> BudgetOut | None:
    budget = get_user_budget(db, user_id, budget_id)
    if budget is None:
        return None
    spent = _compute_spent_for_budget(db, budget)
    return _to_budget_out(budget, spent)


def get_duplicate_budget(
    db: Session,
    user_id: int,
    category_id: int,
    month: int,
    year: int,
    exclude_id: int | None = None,
) -> Budget | None:
    stmt = select(Budget).where(
        Budget.user_id == user_id,
        Budget.category_id == category_id,
        Budget.month == month,
        Budget.year == year,
    )
    if exclude_id is not None:
        stmt = stmt.where(Budget.id != exclude_id)
    return db.scalar(stmt)


def create_budget(db: Session, user_id: int, data: BudgetCreate) -> BudgetOut:
    budget = Budget(
        user_id=user_id,
        category_id=data.category_id,
        amount=data.amount,
        month=data.month,
        year=data.year,
    )
    db.add(budget)
    db.commit()
    return get_user_budget_out(db, user_id, budget.id)  # type: ignore[return-value]


def update_budget(db: Session, budget: Budget, data: BudgetUpdate) -> BudgetOut:
    updates = data.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if value is not None:
            setattr(budget, field, value)
    db.commit()
    return get_user_budget_out(db, budget.user_id, budget.id)  # type: ignore[return-value]


def delete_budget(db: Session, budget: Budget) -> None:
    db.delete(budget)
    db.commit()
