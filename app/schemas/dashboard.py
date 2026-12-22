from decimal import Decimal

from pydantic import BaseModel


class CategoryBreakdownItem(BaseModel):
    category_id: int | None
    category_name: str
    total: Decimal
    percentage: float


class DashboardSummaryOut(BaseModel):
    month: int
    year: int
    total_income: Decimal
    total_expense: Decimal
    net_balance: Decimal
    expense_by_category: list[CategoryBreakdownItem]


class MonthlyTrendItem(BaseModel):
    year: int
    month: int
    total_income: Decimal
    total_expense: Decimal
    net_balance: Decimal
