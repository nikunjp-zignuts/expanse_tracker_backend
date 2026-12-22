from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.category import EntryType
from app.models.user import User
from app.schemas.budget import BudgetCreate, BudgetOut, BudgetUpdate
from app.services.budget import (
    create_budget,
    delete_budget,
    get_duplicate_budget,
    get_user_budget,
    get_user_budget_out,
    list_budgets,
    update_budget,
)
from app.services.category import get_user_category

router = APIRouter(prefix="/budgets", tags=["budgets"])


def _validate_expense_category(db: Session, user_id: int, category_id: int) -> None:
    category = get_user_category(db, user_id=user_id, category_id=category_id)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    if category.type != EntryType.EXPENSE.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Budgets can only be set for expense categories",
        )


@router.get("", response_model=list[BudgetOut])
def read_budgets(
    month: int | None = Query(default=None, ge=1, le=12),
    year: int | None = Query(default=None, ge=2000, le=2100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BudgetOut]:
    return list_budgets(db, user_id=current_user.id, month=month, year=year)


@router.get("/{budget_id}", response_model=BudgetOut)
def read_budget(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetOut:
    budget = get_user_budget_out(db, user_id=current_user.id, budget_id=budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found")
    return budget


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
def create_new_budget(
    payload: BudgetCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetOut:
    _validate_expense_category(db, current_user.id, payload.category_id)
    duplicate = get_duplicate_budget(
        db, current_user.id, payload.category_id, payload.month, payload.year
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget for this category, month, and year already exists",
        )
    return create_budget(db, user_id=current_user.id, data=payload)


@router.patch("/{budget_id}", response_model=BudgetOut)
def edit_budget(
    budget_id: int,
    payload: BudgetUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BudgetOut:
    budget = get_user_budget(db, user_id=current_user.id, budget_id=budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found")

    target_category_id = (
        payload.category_id if payload.category_id is not None else budget.category_id
    )
    target_month = payload.month if payload.month is not None else budget.month
    target_year = payload.year if payload.year is not None else budget.year

    if payload.category_id is not None:
        _validate_expense_category(db, current_user.id, target_category_id)

    duplicate = get_duplicate_budget(
        db,
        current_user.id,
        target_category_id,
        target_month,
        target_year,
        exclude_id=budget.id,
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A budget for this category, month, and year already exists",
        )
    return update_budget(db, budget=budget, data=payload)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_budget(
    budget_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    budget = get_user_budget(db, user_id=current_user.id, budget_id=budget_id)
    if budget is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Budget not found")
    delete_budget(db, budget=budget)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
