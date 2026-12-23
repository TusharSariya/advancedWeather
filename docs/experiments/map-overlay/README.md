# Map overlay integration

The local launcher now opens Map with a closed Layers drawer and a compact time strip. Open Layers with its button or pause the mouse over it, then pin it while configuring several variables. Graphs expands the timeline. Its handle supports dragging and arrow keys. Hide retains a recovery button. F or Focus map hides the controls, and Escape restores them. More contains the Explorer and Jupiter example.

The four overlay modules load through an allowlisted local route and share validated panel preferences. Map, Compare and Trip keep their existing weather selection. The main render loop preserves the overlay classes. Controls remain independently mounted when profiles redraw.

Run `poc/map/web/node_modules/.bin/playwright test -c poc/map/e2e/playwright.config.ts` after installing the committed dependencies. The composition cases measure visible map area by sampling the union of control rectangles at two-pixel spacing. Geographic labels and forecast markers are excluded. The desktop requirements are 85% in compact mode and 95% in focus mode. The suite also checks the selected hour, site and zoom across drawer, graphs and focus transitions. Other cases verify synthetic gaps, offline navigation and native slider controls.

The real-data cases require already retained local forecast records. No samples are acquired during these checks. Fixtures separately cover absent data and component preferences. Screenshots stay outside version control. Reverting this integration restores the previous layout while leaving the standalone components available.

Local composition verification at 320×680 and 390×844 measured approximately 69.5% and 72.1% visible map in compact mode, increasing to 93.3% and 94.9% in focus mode. Desktop measurements at 1366×768 and 1440×900 were at least 85.7% and 88.7% compact, and 97.1% and 97.5% focus. The legend size can vary with loaded layers. The mobile sheet reserves a separate row for controls and a bottom area for wrapped attribution. Expanded graphs scroll within the sheet.

The navigation regression exposed the Layers button covering the open More menu during loading. The open menu now rises above the drawer and status message. The focus recovery button stays accessible above it.
