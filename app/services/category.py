from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.category import Category, EntryType
from app.schemas.category import CategoryCreate, CategoryUpdate


def list_categories(
    db: Session,
    user_id: int,
    category_type: EntryType | None = None,
) -> list[Category]:
    stmt = select(Category).where(Category.user_id == user_id)
    if category_type is not None:
        stmt = stmt.where(Category.type == category_type.value)
    stmt = stmt.order_by(Category.type.asc(), Category.name.asc())
    return list(db.scalars(stmt).all())


def get_user_category(db: Session, user_id: int, category_id: int) -> Category | None:
    stmt = select(Category).where(Category.id == category_id, Category.user_id == user_id)
    return db.scalar(stmt)


def get_category_by_name_and_type(
    db: Session,
    user_id: int,
    name: str,
    category_type: EntryType,
    exclude_id: int | None = None,
) -> Category | None:
    stmt = select(Category).where(
        Category.user_id == user_id,
        Category.name == name,
        Category.type == category_type.value,
    )
    if exclude_id is not None:
        stmt = stmt.where(Category.id != exclude_id)
    return db.scalar(stmt)


def create_category(db: Session, user_id: int, data: CategoryCreate) -> Category:
    category = Category(user_id=user_id, name=data.name, type=data.type.value)
    db.add(category)
    db.commit()
    db.refresh(category)
    return category


def update_category(db: Session, category: Category, data: CategoryUpdate) -> Category:
    if data.name is not None:
        category.name = data.name
    if data.type is not None:
        category.type = data.type.value
    db.commit()
    db.refresh(category)
    return category


def delete_category(db: Session, category: Category) -> None:
    db.delete(category)
    db.commit()
