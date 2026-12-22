from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.user import User
from app.schemas.dashboard import DashboardSummaryOut, MonthlyTrendItem
from app.services.dashboard import get_dashboard_summary, get_monthly_trends

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/summary", response_model=DashboardSummaryOut)
def read_dashboard_summary(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> DashboardSummaryOut:
    today = date.today()
    return get_dashboard_summary(
        db=db,
        user_id=current_user.id,
        year=year or today.year,
        month=month or today.month,
    )


@router.get("/trends", response_model=list[MonthlyTrendItem])
def read_monthly_trends(
    months: int = Query(default=6, ge=1, le=24),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[MonthlyTrendItem]:
    return get_monthly_trends(db=db, user_id=current_user.id, months=months)
