from typing import Protocol

from .contracts import DeliveryReceipt, NotificationMessage


class NotificationDispatcher(Protocol):
    adapter_name: str
    adapter_mode: str

    async def dispatch(self, message: NotificationMessage) -> DeliveryReceipt: ...


class DevelopmentNotificationAdapter:
    """Explicitly labeled development adapter for local Phase 0 workflows.

    Captures outbound notifications in-memory without invoking external SMTP,
    SMS, or webhook endpoints.
    """

    adapter_name = "DevelopmentNotificationAdapter"
    adapter_mode = "dev_adapter"

    def __init__(self) -> None:
        self.sent_messages: list[NotificationMessage] = []

    async def dispatch(self, message: NotificationMessage) -> DeliveryReceipt:
        self.sent_messages.append(message)
        return DeliveryReceipt(
            tenant_id=message.tenant_id,
            channel=message.channel,
            recipient=message.recipient,
            adapter_name=self.adapter_name,
            adapter_mode=self.adapter_mode,
            delivered_externally=False,
            note=(
                "Captured by DevelopmentNotificationAdapter only; no external "
                "email or webhook was sent."
            ),
        )
