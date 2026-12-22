from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.category import EntryType
from app.schemas.category import CategoryOut


class TransactionCreate(BaseModel):
    category_id: int | None = None
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    type: EntryType
    description: str | None = Field(default=None, max_length=255)
    transaction_date: date


class TransactionUpdate(BaseModel):
    category_id: int | None = None
    amount: Decimal | None = Field(default=None, gt=0, max_digits=12, decimal_places=2)
    type: EntryType | None = None
    description: str | None = Field(default=None, max_length=255)
    transaction_date: date | None = None


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category_id: int | None
    category: CategoryOut | None = None
    amount: Decimal
    type: EntryType
    description: str | None
    transaction_date: date
    created_at: datetime
    updated_at: datetime
