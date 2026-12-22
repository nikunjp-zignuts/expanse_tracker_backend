import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.deps import get_current_user
from app.models.category import EntryType
from app.models.transaction import Transaction
from app.models.user import User
from app.schemas.transaction import TransactionCreate, TransactionOut, TransactionUpdate
from app.services.category import get_user_category
from app.services.transaction import (
    create_transaction,
    delete_transaction,
    get_user_transaction,
    list_transactions,
    update_transaction,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


def _validate_category(
    db: Session,
    user_id: int,
    category_id: int | None,
    entry_type: EntryType,
) -> None:
    if category_id is None:
        return
    category = get_user_category(db, user_id=user_id, category_id=category_id)
    if category is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Category not found")
    if category.type != entry_type.value:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Category type does not match transaction type",
        )


@router.get("", response_model=list[TransactionOut])
def read_transactions(
    type: EntryType | None = Query(default=None),
    category_id: int | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[Transaction]:
    return list_transactions(
        db=db,
        user_id=current_user.id,
        entry_type=type,
        category_id=category_id,
        start_date=start_date,
        end_date=end_date,
        skip=skip,
        limit=limit,
    )


def _csv_safe(value: str | None) -> str:
    if value is None:
        return ""
    if value and value[0] in ("=", "+", "-", "@"):
        return f"'{value}"
    return value


@router.get("/export")
def export_transactions_csv(
    type: EntryType | None = Query(default=None),
    category_id: int | None = Query(default=None),
    start_date: date | None = Query(default=None),
    end_date: date | None = Query(default=None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> StreamingResponse:
    rows = list_transactions(
        db=db,
        user_id=current_user.id,
        entry_type=type,
        category_id=category_id,
        start_date=start_date,
        end_date=end_date,
        skip=0,
        limit=10000,
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["id", "date", "type", "category", "amount", "description"])
    for tx in rows:
        writer.writerow(
            [
                tx.id,
                tx.transaction_date.isoformat(),
                tx.type,
                _csv_safe(tx.category.name if tx.category else ""),
                f"{tx.amount:.2f}",
                _csv_safe(tx.description),
            ]
        )
    buffer.seek(0)
    return StreamingResponse(
        iter([buffer.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="transactions.csv"'},
    )


@router.get("/{transaction_id}", response_model=TransactionOut)
def read_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Transaction:
    tx = get_user_transaction(db, user_id=current_user.id, transaction_id=transaction_id)
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    return tx


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_new_transaction(
    payload: TransactionCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Transaction:
    _validate_category(db, current_user.id, payload.category_id, payload.type)
    return create_transaction(db, user_id=current_user.id, data=payload)


@router.patch("/{transaction_id}", response_model=TransactionOut)
def edit_transaction(
    transaction_id: int,
    payload: TransactionUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Transaction:
    tx = get_user_transaction(db, user_id=current_user.id, transaction_id=transaction_id)
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")

    updates = payload.model_dump(exclude_unset=True)
    target_category_id = updates["category_id"] if "category_id" in updates else tx.category_id
    target_type = payload.type if payload.type is not None else EntryType(tx.type)
    _validate_category(db, current_user.id, target_category_id, target_type)

    return update_transaction(db, transaction=tx, data=payload)


@router.delete("/{transaction_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_transaction(
    transaction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> Response:
    tx = get_user_transaction(db, user_id=current_user.id, transaction_id=transaction_id)
    if tx is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transaction not found")
    delete_transaction(db, transaction=tx)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
