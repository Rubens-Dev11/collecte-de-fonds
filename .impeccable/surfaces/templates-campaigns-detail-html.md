---
version: 1
slug: "templates-campaigns-detail-html"
primary_target: "templates/campaigns/detail.html"
related_targets: ["templates/core/home.html","templates/base.html","static/css/app.css"]
---

Mode: Persuade (home, cagnotte page) with an Operate core (the contribution card must be fast and obvious).

## Direction contract

THESIS: The cagnotte is a printed circuit board. Every confirmed contribution is a component soldered on the board, every payment route a copper trace from the donor's country connector to the association's account. It refuses the category default (cover photo, green progress bar, white cards, heart icon).

OWN-WORLD: Solder-mask green field (#0B4D33 family, committed 40–60% of the first viewport), silkscreen white labels and designators (U1, C-047, J3), copper/ENIG gold reserved for live money (raised amount, the chosen route, the primary action), red LED only for errors. One uniform trace weight for traces, outlines and icons. Statuses are marks: filled pad = confirmed, hollow ring = pending, cross = failed, triangle = review. Real payment brand logos sit on pads.

STORY: The donor sees, from their own country, the exact path their money takes (pay in CAD by card → provider collects → association account → public register), trusts it because every line of the register is visible, and contributes in under a minute.

FIRST VIEWPORT: Left 7 columns: the green board, country connectors on its left edge routing traces to chip "U1 — Cagnotte générale"; the total raised in large copper type is the one element allowed to break the grid; 10 LEDs light per 10 % of the goal; contributor count, country count, days left in silkscreen. Right 5 columns: the "Contribuer" datasheet card: pay from (country), amount with presets, method pads with logos, preview line "Vous apparaîtrez : …", copper primary action. Chosen route solid, other routes dashed; choosing a country re-routes the highlighted trace once (reduced motion: instant).

FORM: Circuit imprimé (PCB), position 7 on the ordered list (tontine ledger, pagne, Mobile Money kiosk, CFA banknote, remittance slip, departures board, PCB); seed key 97437141. Decision page closed unanswered; proceeded with the assigned direction.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
