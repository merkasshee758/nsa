# Design kit reference (copied, not written for this project)

These files are copied unchanged from the Open Design Agent Kit:
https://github.com/feimacode/open-design-agent-kit (MIT, Copyright 2026 Iven Xu).
Its craft docs and design systems come from https://github.com/nexu-io/open-design and are licensed Apache-2.0.
Keep this notice with the files.

What is here:
- craft/: rules for product screens, dashboards, type, colour, states, forms, wording, accessibility, and avoiding a generic "AI" look.
- airbnb/: the Airbnb-inspired design system (calendar, booking panel, radius, spacing, shadows) with tokens.css.
- glassmorphism/: the frosted-glass design system (soft blue-grey page, translucent cards) with tokens.css.

How NSA Task Force uses them: docs/DESIGN.md picks values from these. Structure and spacing follow craft/product-ui.md and the Airbnb system; the frosted look follows glassmorphism. Where they disagree, docs/DESIGN.md decides.

## The full library

library/ is the complete Open Design content library from the same kit (same licences as above):
- library/design-systems/ : 198 design systems, each with DESIGN.md and tokens.css (airbnb, glassmorphism, dashboard, bento, booking-ios and more)
- library/skills/ : 197 skills; for this app the useful ones are app-shell, app-table, app-form, app-detail, app-settings, app-search, shadcn-ui, ui-skills, web-design-guidelines, design-review
- library/design-templates/ and library/examples/ : working templates and examples (dashboard, live-dashboard, mobile-app and more) to reuse instead of inventing
- library/craft/ : all craft rule docs
Copies of the most relevant files are also in craft/, airbnb/ and glassmorphism/ for quick reading.
