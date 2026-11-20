# 014: Design system: the Vercel DESIGN.md, plus status colours

**Context.** PLAN.md section 4 asks for one dense, tool-like DESIGN.md from awesome-design-md, copied to the repo root before W4. All 84 entries were read on 2026-11-20. Every file describes a company's marketing site, not its product app, and none specifies a data table. The review UI needs four things:
- a light canvas, because reviewers read scanned invoice pages;
- separate colours for accepted, needs review and failed;
- free fonts;
- a precise rather than playful look.

IBM (Carbon) met all four but was rejected by the project owner as too corporate.

**Choice.** `DESIGN.md` is the Vercel file, copied unchanged from `design-md/vercel/DESIGN.md` in VoltAgent/awesome-design-md. The project owner chose it on 2026-11-20. It gives a near-white canvas, ink text, a long grey scale, subtle shadows, and Geist / Geist Mono (both free). Geist Mono is for GSTINs, invoice numbers and amounts.

Status colours map onto the file's own tokens where it has them:
- **needs review:** `warning` (`#f5a623`, dots and the bounding-box highlight), `warning-soft` (badge and row background), `warning-deep` (text; 5.1:1 on white, 4.5:1 on `warning-soft`);
- **failed validator:** `error` / `error-soft` / `error-deep`.

The file uses blue for "success", which reads as a link, so one pair is added:

| Token | Value | Use |
|---|---|---|
| `positive` | `#167236` | accepted / validator passed text (6.0:1 on white, 5.2:1 on `positive-soft`) |
| `positive-soft` | `#dcf5e3` | accepted badge background |

The blue `success`/`link` stays a link and focus colour only. `mute` (`#888888`) is 3.5:1 on white, below WCAG AA for small text, so it is used for borders and placeholders, never for text; secondary text uses `body` (`#4d4d4d`, 8.5:1).

**Not used:**
- the marketing parts of the file (hero mesh gradients, showcase bands, logo strip, pricing);
- any Vercel logo, wordmark or other brand asset.

The field table and review queue are designed in the file's style (hairlines, grey scale, 14px body, mono for technical values), because the file specifies no table.

**Why.** Of the files that pass the four needs without a corporate look (Vercel, Cursor, Cal.com, claude.com), Vercel is the most precise. Its fonts are free, and its neutral greys let the status colours and bounding boxes stand out on invoice images. The one gap, no green for "accepted", is small and filled above.
