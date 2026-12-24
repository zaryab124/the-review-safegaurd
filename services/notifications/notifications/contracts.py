from datetime import UTC, datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field


class NotificationChannel(StrEnum):
    EMAIL = "email"
    WEBHOOK = "webhook"
    IN_APP = "in_app"


class NotificationMessage(BaseModel):
    tenant_id: UUID
    channel: NotificationChannel
    recipient: str
    subject: str
    body: str
    metadata: dict[str, str] = Field(default_factory=dict)


class DeliveryReceipt(BaseModel):
    tenant_id: UUID
    channel: NotificationChannel
    recipient: str
    adapter_name: str
    adapter_mode: str
    delivered_externally: bool
    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    note: str
