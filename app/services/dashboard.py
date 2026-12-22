import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.category import Category, EntryType
from app.models.transaction import Transaction
from app.schemas.dashboard import (
    CategoryBreakdownItem,
    DashboardSummaryOut,
    MonthlyTrendItem,
)


def _month_date_range(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def _shift_month(year: int, month: int, delta: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + delta
    return total // 12, (total % 12) + 1


def get_dashboard_summary(
    db: Session,
    user_id: int,
    year: int,
    month: int,
) -> DashboardSummaryOut:
    start_date, end_date = _month_date_range(year, month)

    totals_stmt = select(
        func.coalesce(
            func.sum(case((Transaction.type == EntryType.INCOME.value, Transaction.amount), else_=0)),
            Decimal("0.00"),
        ),
        func.coalesce(
            func.sum(case((Transaction.type == EntryType.EXPENSE.value, Transaction.amount), else_=0)),
            Decimal("0.00"),
        ),
    ).where(
        Transaction.user_id == user_id,
        Transaction.transaction_date >= start_date,
        Transaction.transaction_date <= end_date,
    )
    raw_income, raw_expense = db.execute(totals_stmt).one()
    total_income = Decimal(raw_income).quantize(Decimal("0.01"))
    total_expense = Decimal(raw_expense).quantize(Decimal("0.01"))
    net_balance = (total_income - total_expense).quantize(Decimal("0.01"))

    breakdown_stmt = (
        select(
            Category.id,
            func.coalesce(Category.name, "Uncategorized").label("category_name"),
            func.sum(Transaction.amount).label("total"),
        )
        .select_from(Transaction)
        .outerjoin(Category, Category.id == Transaction.category_id)
        .where(
            Transaction.user_id == user_id,
            Transaction.type == EntryType.EXPENSE.value,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(Category.id, Category.name)
        .order_by(func.sum(Transaction.amount).desc())
    )
    rows = db.execute(breakdown_stmt).all()
    expense_by_category: list[CategoryBreakdownItem] = []
    for cat_id, cat_name, raw_total in rows:
        cat_total = Decimal(raw_total).quantize(Decimal("0.01"))
        pct = round(float(cat_total / total_expense * 100), 2) if total_expense > 0 else 0.0
        expense_by_category.append(
            CategoryBreakdownItem(
                category_id=cat_id,
                category_name=cat_name,
                total=cat_total,
                percentage=pct,
            )
        )

    return DashboardSummaryOut(
        month=month,
        year=year,
        total_income=total_income,
        total_expense=total_expense,
        net_balance=net_balance,
        expense_by_category=expense_by_category,
    )


def get_monthly_trends(
    db: Session,
    user_id: int,
    months: int = 6,
    ref_date: date | None = None,
) -> list[MonthlyTrendItem]:
    today = ref_date or date.today()
    month_keys = [_shift_month(today.year, today.month, -offset) for offset in range(months - 1, -1, -1)]
    first_year, first_month = month_keys[0]
    last_year, last_month = month_keys[-1]
    start_date, _ = _month_date_range(first_year, first_month)
    _, end_date = _month_date_range(last_year, last_month)

    yr_expr = func.extract("year", Transaction.transaction_date)
    mo_expr = func.extract("month", Transaction.transaction_date)
    stmt = (
        select(
            yr_expr.label("yr"),
            mo_expr.label("mo"),
            func.coalesce(
                func.sum(
                    case((Transaction.type == EntryType.INCOME.value, Transaction.amount), else_=0)
                ),
                Decimal("0.00"),
            ).label("income"),
            func.coalesce(
                func.sum(
                    case((Transaction.type == EntryType.EXPENSE.value, Transaction.amount), else_=0)
                ),
                Decimal("0.00"),
            ).label("expense"),
        )
        .where(
            Transaction.user_id == user_id,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .group_by(yr_expr, mo_expr)
    )
    grouped: dict[tuple[int, int], tuple[Decimal, Decimal]] = {}
    for yr, mo, raw_inc, raw_exp in db.execute(stmt).all():
        grouped[(int(yr), int(mo))] = (
            Decimal(raw_inc).quantize(Decimal("0.01")),
            Decimal(raw_exp).quantize(Decimal("0.01")),
        )

    items: list[MonthlyTrendItem] = []
    for yr, mo in month_keys:
        inc, exp = grouped.get((yr, mo), (Decimal("0.00"), Decimal("0.00")))
        items.append(
            MonthlyTrendItem(
                year=yr,
                month=mo,
                total_income=inc,
                total_expense=exp,
                net_balance=(inc - exp).quantize(Decimal("0.01")),
            )
        )
    return items
