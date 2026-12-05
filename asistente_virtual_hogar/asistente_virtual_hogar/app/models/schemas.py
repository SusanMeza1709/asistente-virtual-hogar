from datetime import date, datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class PurchaseUnitCreate(BaseModel):
    unit: str = Field(..., min_length=1, max_length=30)
    conversion_factor: Optional[float] = Field(default=None, gt=0)
    conversion_is_variable: bool = False
    is_default: bool = False


class PurchaseUnitResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    unit: str
    conversion_factor: Optional[float]
    conversion_is_variable: bool
    is_default: bool


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    category: Optional[str] = Field(default=None, max_length=80)
    unit: str = Field(default="unidad", max_length=20)
    purchase_unit: Optional[str] = Field(default=None, max_length=30)
    conversion_factor: Optional[float] = Field(default=None, gt=0)
    conversion_is_variable: bool = False
    purchase_units: list[PurchaseUnitCreate] = Field(default_factory=list)
    stock_current: float = Field(default=0, ge=0)
    stock_minimum: float = Field(default=1, ge=0)
    location: Optional[str] = Field(default=None, max_length=50)
    expiration_date: Optional[date] = None


class ProductUpdate(BaseModel):
    category: Optional[str] = Field(default=None, max_length=80)
    unit: Optional[str] = Field(default=None, max_length=20)
    purchase_unit: Optional[str] = Field(default=None, max_length=30)
    conversion_factor: Optional[float] = Field(default=None, gt=0)
    conversion_is_variable: Optional[bool] = None
    purchase_units: Optional[list[PurchaseUnitCreate]] = None
    stock_current: Optional[float] = Field(default=None, ge=0)
    stock_minimum: Optional[float] = Field(default=None, ge=0)
    location: Optional[str] = Field(default=None, max_length=50)
    expiration_date: Optional[date] = None
    status: Optional[str] = Field(default=None, max_length=20)


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    category: Optional[str]
    unit: str
    purchase_unit: Optional[str]
    conversion_factor: Optional[float]
    conversion_is_variable: bool
    purchase_units: list[PurchaseUnitResponse] = Field(default_factory=list)
    stock_current: float
    stock_minimum: float
    location: Optional[str]
    expiration_date: Optional[date]
    status: str
    created_at: datetime
    updated_at: datetime


class PurchaseCreate(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=120)
    quantity: float = Field(..., gt=0)
    purchase_unit: Optional[str] = Field(default=None, max_length=30)
    inventory_quantity: Optional[float] = Field(default=None, gt=0)
    unit_price: Optional[float] = Field(default=None, ge=0)
    store: Optional[str] = Field(default=None, max_length=120)
    purchased_at: Optional[datetime] = None


class PurchaseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity: float
    purchase_unit: Optional[str]
    inventory_quantity: Optional[float]
    unit_price: Optional[float]
    store: Optional[str]
    purchased_at: datetime


class ConsumptionCreate(BaseModel):
    product_name: str = Field(..., min_length=1, max_length=120)
    quantity: float = Field(..., gt=0)
    consumed_at: Optional[datetime] = None
    note: Optional[str] = Field(default=None, max_length=255)


class ConsumptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    quantity: float
    consumed_at: datetime
    note: Optional[str]


class MemoryCreate(BaseModel):
    key: str = Field(..., min_length=1, max_length=120)
    value: str = Field(..., min_length=1)


class MemoryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    key: str
    value: str
    created_at: datetime
    updated_at: datetime


class ChatMessage(BaseModel):
    message: str = Field(..., min_length=1)
    conversation_id: UUID | None = None


class ChatResponse(BaseModel):
    reply: str
    conversation_id: UUID | None = None


class AlertItem(BaseModel):
    product_name: str
    current_stock: float
    minimum_stock: float
    unit: str
    reason: str
    expiration_date: Optional[date] = None
    days_until_expiration: Optional[int] = None
    suggested_action: Optional[str] = None


class ShoppingListItem(BaseModel):
    product_name: str
    needed_quantity: float
    unit: str
    reason: str


class ExpenseSummary(BaseModel):
    total_amount: float
    purchases_count: int
    items_with_price: int
    period_days: int


class AlertsResponse(BaseModel):
    low_stock: list[AlertItem]
    expiring_soon: list[AlertItem]
    expired: list[AlertItem]
    consume_first: list[AlertItem]
    shopping_list: list[ShoppingListItem]
