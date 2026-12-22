from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.category import EntryType
from app.models.transaction import Transaction
from app.schemas.transaction import TransactionCreate, TransactionUpdate


def list_transactions(
    db: Session,
    user_id: int,
    entry_type: EntryType | None = None,
    category_id: int | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    skip: int = 0,
    limit: int = 50,
) -> list[Transaction]:
    stmt = (
        select(Transaction)
        .options(selectinload(Transaction.category))
        .where(Transaction.user_id == user_id)
    )
    if entry_type is not None:
        stmt = stmt.where(Transaction.type == entry_type.value)
    if category_id is not None:
        stmt = stmt.where(Transaction.category_id == category_id)
    if start_date is not None:
        stmt = stmt.where(Transaction.transaction_date >= start_date)
    if end_date is not None:
        stmt = stmt.where(Transaction.transaction_date <= end_date)
    stmt = (
        stmt.order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .offset(skip)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def get_user_transaction(db: Session, user_id: int, transaction_id: int) -> Transaction | None:
    stmt = (
        select(Transaction)
        .options(selectinload(Transaction.category))
        .where(Transaction.id == transaction_id, Transaction.user_id == user_id)
    )
    return db.scalar(stmt)


def create_transaction(db: Session, user_id: int, data: TransactionCreate) -> Transaction:
    tx = Transaction(
        user_id=user_id,
        category_id=data.category_id,
        amount=data.amount,
        type=data.type.value,
        description=data.description,
        transaction_date=data.transaction_date,
    )
    db.add(tx)
    db.commit()
    return get_user_transaction(db, user_id, tx.id)  # type: ignore[return-value]


def update_transaction(
    db: Session,
    transaction: Transaction,
    data: TransactionUpdate,
) -> Transaction:
    updates = data.model_dump(exclude_unset=True)
    for field, value in updates.items():
        if field == "type" and value is not None:
            setattr(transaction, field, value.value)
        else:
            setattr(transaction, field, value)
    db.commit()
    return get_user_transaction(db, transaction.user_id, transaction.id)  # type: ignore[return-value]


def delete_transaction(db: Session, transaction: Transaction) -> None:
    db.delete(transaction)
    db.commit()
