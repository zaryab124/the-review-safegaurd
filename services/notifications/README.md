# Notifications Service (`services/notifications`)

Dispatches tenant-scoped alerts (suspicious review flags, evidence checklists, report status changes) through pluggable channel adapters.

## Phase 0 Adapter Status
- **Development Adapter (`DevelopmentNotificationAdapter`)**: Active when `NOTIFICATION_ADAPTER_MODE=dev_adapter`. Records structured delivery receipts without pretending to dispatch external emails/webhooks.
