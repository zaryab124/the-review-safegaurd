# Review Ingestion Service (`services/review-ingestion`)

Modular ingestion boundary responsible for normalizing customer reviews from supported review platforms into tenant-scoped domain records.

## Phase 0 Adapter Status
- **Development Adapter (`DevelopmentReviewIngestionAdapter`)**: Active when `INGESTION_ADAPTER_MODE=dev_adapter`. Produces clearly labeled synthetic test records (`is_synthetic=True`) so ingestion pipelines and queues can be verified locally without external platform credentials.
- **Production Connectors (Planned Phase 1+)**: Google Business Profile API, Yelp Fusion/Partner APIs, and manual CSV/webhook connectors.
