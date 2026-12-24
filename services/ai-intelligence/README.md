# AI Intelligence Service (`services/ai-intelligence`)

Provides suspicious review detection, policy violation classification, and evidence cue extraction powered by the Gemini API.

## Adapter Modes
- **`production` (`GeminiIntelligenceProvider`)**: Uses the official `google-genai` SDK with structured JSON schema output. Requires `GEMINI_API_KEY` and refuses to run silently with missing credentials.
- **`dev_adapter` (`DevelopmentIntelligenceAdapter`)**: Deterministic local development adapter used when `GEMINI_API_KEY` is unavailable. Clearly tags every response with `adapter_mode="dev_adapter"` and never simulates a live Gemini API response.
