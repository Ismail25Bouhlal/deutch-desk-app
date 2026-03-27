# Hybrid Connector Strategy

## Data Sources & Order
1. **Arbeitsagentur Jobbörse API (jobsuche.api.bund.de)**
   - Use official public REST endpoints (no scraping) for keyword + location searches.
   - Handle pagination, filter parameters, and structured JSON translation to `JobListing`.
2. **Kimeta.de (Scraping)**
   - Headless Playwright scraping (no login) with polite delays and DOM parsing.
   - Detect pagination and standardize metadata.
3. **Ausbildung.de (Scraping)**
   - Headless scraping with Ausbildung-specific filters, capturing apply URLs + requirements.
4. **Indeed (Scraping + Anti-bot)**
   - Headless Playwright with throttling, randomized headers, optional proxy slots.
   - Surface CAPTCHAs/errors to the UI.
5. **Jooble.de (Scraping + Anti-bot)**
   - Aggregated listings with Cloudflare hurdles; rely on headless Playwright plus consent handling.
6. **LinkedIn (Scraping + Login)**
   - Requires credential storage, login automation, session refresh, CAPTCHA/manual fallback.
   - Export only publicly visible metadata.

## Credential & Login Management
- New Dashboard "Connections" panel listing each platform with status and a "Login" button.
- Clicking "Login" opens a modal requesting username/password (stored encrypted with `EncryptionManager`).
- Playwright runs headless auth flow, updates connector status, and emits success/failure toast.
- Arbeitsagentur API key (if needed) managed in same panel.

## Next Implementation Steps
1. Extend connector base classes with capability flags (`requires_login`, `supports_api`).
2. Add credential store (encrypted JSON) + service for retrieving/updating credentials.
3. Build dashboard Connections widget with status badges and login buttons.
4. Implement Arbeitsagentur API connector and wire into new orchestrator.
5. Add scraping connectors one by one following priority order.
