"""
Pydantic-схемы для валидации входных и выходных данных.
"""
from typing import Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

RoleName = Literal["student", "cook", "courier", "admin"]


class UserCreate(BaseModel):
    email: EmailStr
    # Роли в схеме нет: при регистрации она всегда student.
    password: str = Field(min_length=8)
    phone: str | None = None

    @field_validator("password")
    @classmethod
    def password_fits_bcrypt(cls, value: str) -> str:
        # bcrypt учитывает только первые 72 байта пароля.
        if len(value.encode()) > 72:
            raise ValueError("Пароль длиннее 72 байт")
        return value


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    phone: str | None
    balance: float
    role: str
    is_blocked: bool


class RoleUpdate(BaseModel):
    role: RoleName


class BlockUpdate(BaseModel):
    is_blocked: bool


class LoginSchema(BaseModel):
    """Схема запроса на вход."""

    email: EmailStr
    password: str


class RefreshSchema(BaseModel):
    """Схема запроса на обновление токена / выход."""

    refresh_token: str


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class MenuItemCreate(BaseModel):
    name: str
    price: float
    category_id: int | None = None


class MenuItemUpdate(BaseModel):
    name: str | None = None
    price: float | None = None
    is_available: bool | None = None
    category_id: int | None = None


class MenuItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    price: float
    is_available: bool
    category_id: int | None = None


class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)


class CategoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


class CategoryMenuResponse(BaseModel):
    id: int
    name: str
    items: list[MenuItemResponse]


class OrderCreate(BaseModel):
    # user_id убран: кто делает заказ, сервер определяет по JWT.
    item_id: int
    quantity: int


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    user_id: int
    item_id: int
    quantity: int
    status: str


class DeliveryAssign(BaseModel):
    order_id: int
    # Курьер назначает себя сам (поле не нужно); администратор указывает курьера.
    courier_id: int | None = None


class DeliveryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_id: int
    courier_id: int | None
    status: str
