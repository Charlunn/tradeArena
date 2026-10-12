# Project guidance

This repository is a Qinghai electricity-market **simulation**, not the production trading platform.

## Interface style

- The user-provided sanitized static extraction from 17 MHTML originals is recorded in `REFERENCE_STRUCTURE.md`. Preserve its table column order, quantity labels and reference dimensions in future UI work. The originals have not been rendered here; do not claim visual fidelity from static extraction, upload originals, or impose their 1024px login minimum width on mobile.

- Use `页面结构源/*.mhtml` as the visual and information-architecture reference for future UI work.
- First reproduce each supplied page's hierarchy, spacing, density, tabs, filters, modal placement, and table columns. Keep the first viewport visually close to its corresponding MHTML screenshot; avoid replacing source-style tables with generic dashboards or cards.
- Additional user-supplied captures at `C:/Users/Lenovo/Desktop/登录.mhtml`, `融合交易快速交易.mhtml`, and `融合交易快速撤销.mhtml` govern the login screen, blue full-width fusion trading shell, per-period blue/red icon actions, and the 580px trade / 70vw cancel dialogs. Keep these controls in every future fusion-table iteration.
- Keep the simulation distinction concise: one visible `模拟训练` badge in the common shell and synthetic content. Add simulation-only controls inside the nearest source-style workflow or a compact training dialog.
- Keep the common shell: dark blue top bar and left navigation, light tab and breadcrumb rows, white work area, blue primary actions, compact filters, and dense table views for hourly market data.
- Keep the simulation sidebar focused on fusion-trading workflows. Put administrator accounts, room setup, start/progression, and administration only in the separate management page, reached through the discreet top-right account menu. Do not put administrator links, tabs, cards, or controls in the simulation workspace. Hide experimental scenario/production modules until requested; do not restore certificate processing, company registration, hotline, address, or unrelated source-platform menus.
- After login, route to `管理`. An administrator creates a training room, creates member accounts, chooses direct subject assignment or grants self-selection, then starts the match. Members can trade only from their assigned or selected subject.
- When no page is selected, show the source-shaped training home with room status, own recent orders and working shortcuts. Keep only implemented, supported workflows in the sidebar. The explicit fusion-trading page retains per-period blue quick-trade and red quick-cancel controls. Keep simulation-only controls in the training workflow, and preserve the supplied trade and cancel modal proportions.
- Clearly show `仿真` and `非真实交易平台` in the shell. Use synthetic names, prices and settlement values; do not reproduce the real platform logo, organization identity, account details, or authority cues.
- Keep functional controls connected to the existing arena APIs and versioned rule engine. A navigation item should open a working section or explain the missing prerequisite.
- Verify changed flows in a browser at desktop and narrow widths after restarting the service when server code changes.

## Main files

- Action counting: one atomic batch declaration of 1–24 unique periods for one delivery day costs one opportunity; each quick declaration costs one. Cancellation is restricted to one delivery day and period per request and costs one opportunity; cancelling 24 periods costs 24. Invalid batches do not place orders or consume opportunities. Preserve this rule in server enforcement, replay and UI.

- `static/index.html`, `static/simulation.css`, `static/simulation.js`: single-player shell and market presentation.
- `static/app.js`: existing match, order, scenario, and settlement behavior.
- `static/login.html`, `static/manage.html`, `static/room.html`: account entry, match management, and shared fusion-trading UI.
- `static/reference-components.css`, `static/room-reference.css`: MHTML-derived component rules and the sole simulation layout stylesheet. Regenerate captured component rules with `scripts/extract_reference_ui.py`; preserve source CSS order. Do not restore the former stacked room stylesheets.
- `arena/management.py`, `arena/server.py`: account and subject permissions, static routes, and API server.
