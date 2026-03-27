# App Desk Architecture Overview

## Layers
1. **UI Layer (PySide6)**
   - `ui/main_window.py` hosts the tabbed dashboard.
   - Widgets request async work via signals routed into the asyncio event loop to keep the GUI responsive.
2. **Core Services**
   - `core/documents/vault.py`: manages encrypted dossier storage and metadata.
   - `core/search/manager.py`: orchestrates connector fan-out and deduplication.
   - `core/auto_apply/engine.py`: state machine that consumes application queue entries.
   - `core/tasks/job_queue.py`: generic async queue utility used by auto-apply workers.
3. **Applications Queue**
   - `core/auto_apply/engine.py`: threaded worker that simulates auto-apply while emitting status events.
   - `ui/widgets/applications.py`: monitors queue progress, lets users enqueue manual jobs, and displays logs.
4. **Connectors**
   - `core/search/connectors/base.py`: defines lifecycle hooks (`search`, `fetch_details`, `auto_apply`).
   - `core/search/connectors/registry.py`: dependency injection and discovery.
   - Individual connectors (e.g., `ausbildung`) encapsulate scraping + form automation logic using Playwright.
5. **Storage & Security**
   - `core/storage/database.py`: SQLite access layer with SQLAlchemy sessions.
   - `core/security/encryption.py`: Fernet-based encryption for on-disk assets.
   - `schemas.py`: Pydantic models shared across services.

## Data Flow
1. **Document Intake**
   - User adds files via Documents tab (future).
   - Files are encrypted with `EncryptionManager` and metadata persisted in SQLite.
2. **Job Search**
   - Keyword fan-out across connectors (async tasks).
   - Listings normalized to `JobListing` objects and deduped before reaching UI.
3. **Application Queue**
   - User selects listings/documents and enqueues them via the Applications tab.
   - Auto-apply engine processes queue items in a background thread and emits `AutoApplyEvent`s consumed by the UI for progress updates.
4. **Telemetry & Logging**
   - `logging_config` wires structured console logging.
   - Future work: persist logs/events to SQLite for audit trail.

## Extension Points
- **Connectors**: drop new module implementing `BaseConnector` and register with `ConnectorRegistry`.
- **Scoring/Routing**: extend `SearchManager._dedupe` to include ranking heuristics.
- **Security**: integrate OS keyring and secret rotation in `EncryptionManager`.
- **UI Tabs**: each tab can host QML widgets once PySide6 design is finalized.

## Async Model
- GUI runs in Qt loop; `_ensure_event_loop` keeps a singleton asyncio loop for connectors.
- Long-running work stays off the UI thread via `asyncio.create_task` + Playwright coroutines.
