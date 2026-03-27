# App Desk Automation Assistant

App Desk is a Python-based desktop assistant that helps candidates discover, organize, and apply to Ausbildung and job opportunities across major German job boards. It keeps personal dossiers on-device, normalizes listings from many portals, and powers an auto-apply workflow with detailed telemetry.

## Features (Planned)
- Secure dossier vault for CVs, certificates, and motivation letters stored locally with encryption, managed via the Documents tab.
- Unified search across LinkedIn, Indeed, Ausbildung.de, Jooble.de, Arbeitsagentur Jobbörse, and other German portals via modular connectors.
- Result deduplication and ranking with filters for role, location, and requirements.
- Auto-apply engine that fills forms, uploads documents, and logs outcomes/screenshots for review, surfaced via the Applications tab queue monitor.
- PySide6 desktop dashboard with tabs for documents, search, and application queue monitoring.
- Modern light UI with consistent card layout, accent color, and reusable theme primitives.

## Project Structure
```
src/appdesk/
  app.py                  # GUI entry point
  config.py               # global settings and paths
  schemas.py              # shared Pydantic models
  logging_config.py       # structured logging setup
  ui/                     # Qt widgets + view models
  core/                   # domain logic (documents, search, auto apply, storage)
  ...
```

## Getting Started
1. **Install dependencies** (Poetry recommended):
   ```powershell
   poetry install
   ```
2. **Run Playwright browsers** (first time only):
   ```powershell
   poetry run playwright install
   ```
3. **Launch the desktop app**:
   ```powershell
   poetry run appdesk
   ```

### Debugging / VS Code Task
- Use the built-in **Run AppDesk** task (`Terminal > Run Task > Run AppDesk`) to start the UI via `.venv\Scripts\python.exe -m appdesk`.
- For step-by-step debugging, create a VS Code launch config that points at the `appdesk.app:main` entry point and ensure the `.venv` interpreter is selected.

## Development
- Code style: `ruff` and `black` (configured via Poetry dev-dependencies).
- Tests: `pytest` (`tests/` directory).
- UI theming lives in `src/appdesk/ui/theme.py`; adjust palette + QSS there for global styling.
- Automation connectors should inherit from `core.search.connectors.base.BaseConnector` and be registered in `core.search.connectors.registry`.
- Auto-apply workers execute inside Playwright contexts and should record structured telemetry events via `core.tasks.job_queue`.

## Security Notes
- All personal files remain on the user's machine; encryption utilities live in `core.security.encryption`.
- Never store credentials unencrypted; use OS keyring integration (future work).
- Respect each platform's terms of service; connectors include throttling and manual-review fallbacks.

## Roadmap
1. Implement dossier vault with encryption + metadata extraction.
2. Build search manager with two reference connectors (e.g., Ausbildung.de, Indeed).
3. Add PySide6 dashboard with live search and queue monitoring.
4. Implement auto-apply workflow with retry policies and CAPTCHA hand-off.
5. Harden security, add logs dashboard, and extend connector catalog.
