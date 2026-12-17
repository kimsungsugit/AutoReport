"""Shared design system for all AutoReport HTML renderers.

Provides CSS variables, component classes, animations, and dark-mode support.
Import `DESIGN_CSS` and embed it inside <style> tags of any HTML output.
"""
from __future__ import annotations


# ---------------------------------------------------------------------------
# SVG color palette (Python-side — inline SVG cannot use CSS var())
# ---------------------------------------------------------------------------
SVG_PALETTE = ["#264653", "#2a9d8f", "#e9c46a", "#f4a261", "#e76f51", "#6d597a"]
SVG_BG_DARK = "#12343b"          # matches --hero-a
SVG_STROKE = "#264653"           # default connector/arrow stroke
SVG_TEXT_DARK = "#1f2937"        # primary dark text on light fills
SVG_TEXT_DARKER = "#111827"      # count/label text
SVG_TEXT_LIGHT = "#fff"          # text on dark fills
SVG_TEXT_MUTED = "#4b5563"       # secondary/subtitle text
SVG_TEXT_ACCENT = "#7c2d12"      # warm brown accent text
SVG_IMPACT_STROKE = "#7c2d12"   # impact map connector color

# Subtitle tints (light pastel for each palette slot)
SVG_SUBTITLE_TINTS = ["#e6fffb", "#e6fffb", "#fef3c7", "#ffedd5", "#fee2e2", "#f3e8ff"]

# SVG subtitle labels on dark/light boxes
SVG_SUB_ON_DARK = "#dbeafe"      # subtitle on dark fills (blue tint)
SVG_SUB_ON_WARM = "#ffedd5"      # subtitle on warm/brown fills
SVG_META_LIGHT = "#e5e7eb"       # meta text on dark fills


def svg_text_color_for(fill: str) -> str:
    """Return appropriate text color for a given SVG fill background."""
    _DARK_FILLS = {"#264653", "#2a9d8f", "#6d597a", "#e76f51", "#12343b", "#7c2d12"}
    return SVG_TEXT_LIGHT if fill in _DARK_FILLS else SVG_TEXT_DARK


# ---------------------------------------------------------------------------
# Design tokens
# ---------------------------------------------------------------------------
DESIGN_CSS = r"""
/* ========================================================================
   AutoReport Design System v2
   ======================================================================== */

/* --- Tokens ----------------------------------------------------------- */
:root {
  /* palette – warm parchment */
  --bg: #f5efe4;
  --bg-deep: #ede5d6;
  --paper: #fffdf9;
  --paper-alt: #f9f3e9;
  --ink: #17212b;
  --muted: #5f6b76;
  --subtle: #9ca3af;
  --line: #ddd2c1;
  --line-light: #ece3d4;

  /* accent */
  --accent: #0f4c5c;
  --accent-hover: #0b3a48;
  --accent-2: #d17a22;
  --accent-2-hover: #b86a1c;

  /* hero gradient */
  --hero-a: #12343b;
  --hero-b: #2c6e63;
  --hero-glow: rgba(209, 122, 34, 0.18);

  /* semantic */
  --ok: #1b7a5c;
  --ok-bg: #d8f3dc;
  --ok-ink: #1b4332;
  --warn: #d17a22;
  --warn-bg: #fef3c7;
  --warn-ink: #92400e;
  --danger: #c92a2a;
  --danger-bg: #fee2e2;
  --danger-ink: #991b1b;
  --info: #0f4c5c;
  --info-bg: #e0f2fe;
  --info-ink: #075985;

  /* tone bars (card left accent) */
  --tone-daily: #0f4c5c;
  --tone-plan: #d17a22;
  --tone-jira: #6c5ce7;
  --tone-jira2: #b56576;
  --tone-weekly: #2a9d8f;
  --tone-monthly: #8f5f3f;

  /* highlight (warm orange accent) */
  --hl-bg: #fff1dd;
  --hl-bg-deep: #ffe3b8;
  --hl-border: #f59e0b;
  --hl-ink: #9a3412;
  --hl-ink-deep: #7c2d12;

  /* support (muted parchment) */
  --sup-bg: #f5efe5;
  --sup-border: #d6c6aa;

  /* status (purple) */
  --status-bg: #ede9fe;
  --status-ink: #5b21b6;
  --status-border: #ddd6fe;

  /* task board tints */
  --task-parent-a: #f0fafa;
  --task-parent-b: #e8f5f2;
  --task-child-a: #fff9ef;
  --task-child-b: #fbf1de;
  --task-result-a: #fff4f1;
  --task-result-b: #faece8;

  /* task link */
  --task-link-bg: #fff7ed;
  --task-link-border: #f5d0a9;

  /* radii */
  --r-sm: 12px;
  --r-md: 18px;
  --r-lg: 24px;
  --r-xl: 28px;
  --r-pill: 999px;

  /* shadows */
  --shadow-sm: 0 4px 12px rgba(23,33,43,0.06);
  --shadow-md: 0 14px 30px rgba(23,33,43,0.08);
  --shadow-lg: 0 24px 60px rgba(18,52,59,0.18);
  --shadow-inner: inset 0 1px 0 rgba(255,255,255,0.65);
  --shadow-glow: 0 0 60px var(--hero-glow);

  /* motion */
  --ease: cubic-bezier(0.22, 1, 0.36, 1);
  --dur-fast: 0.15s;
  --dur: 0.25s;
  --dur-slow: 0.5s;
}

/* --- Dark mode (toggle via data-theme or OS preference) --------------- */
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
    --bg: #0f1419;
    --bg-deep: #161c22;
    --paper: #1c2530;
    --paper-alt: #22303c;
    --ink: #e7e9ea;
    --muted: #8b98a5;
    --subtle: #6b7b8d;
    --line: #2f3b47;
    --line-light: #384956;
    --hero-a: #0d2a30;
    --hero-b: #1a4d44;
    --hero-glow: rgba(209, 122, 34, 0.12);
    --accent: #5eb8cc;
    --accent-hover: #7ec8d8;
    --accent-2: #e8a04c;
    --accent-2-hover: #f0b56a;
    --ok-bg: #0d3320;
    --ok-ink: #6ee7a8;
    --warn-bg: #3d2800;
    --warn-ink: #fbbf24;
    --danger-bg: #3b0d0d;
    --danger-ink: #fca5a5;
    --info-bg: #0a2e3e;
    --info-ink: #7dd3fc;
    --hl-bg: #3d2800;
    --hl-bg-deep: #4a3000;
    --hl-border: #b8860b;
    --hl-ink: #fbbf24;
    --hl-ink-deep: #f59e0b;
    --sup-bg: #22303c;
    --sup-border: #384956;
    --status-bg: #2e1065;
    --status-ink: #c4b5fd;
    --status-border: #4c1d95;
    --task-parent-a: #0d2a2a;
    --task-parent-b: #153333;
    --task-child-a: #2a2000;
    --task-child-b: #332800;
    --task-result-a: #2a1515;
    --task-result-b: #331a1a;
    --task-link-bg: #2a2000;
    --task-link-border: #6b4c1a;
    --shadow-sm: 0 4px 12px rgba(0,0,0,0.25);
    --shadow-md: 0 14px 30px rgba(0,0,0,0.35);
    --shadow-lg: 0 24px 60px rgba(0,0,0,0.45);
    --shadow-inner: inset 0 1px 0 rgba(255,255,255,0.04);
} }
/* Manual dark toggle — same vars as above */
[data-theme="dark"] {
  --bg: #0f1419; --bg-deep: #161c22; --paper: #1c2530; --paper-alt: #22303c;
  --ink: #e7e9ea; --muted: #8b98a5; --subtle: #6b7b8d; --line: #2f3b47; --line-light: #384956;
  --hero-a: #0d2a30; --hero-b: #1a4d44; --hero-glow: rgba(209,122,34,0.12);
  --accent: #5eb8cc; --accent-hover: #7ec8d8; --accent-2: #e8a04c; --accent-2-hover: #f0b56a;
  --ok-bg: #0d3320; --ok-ink: #6ee7a8; --ok: #22c55e; --err-bg: #3b0d0d; --err-ink: #fca5a5;
  --warn-bg: #3d2800; --warn-ink: #fbbf24; --danger-bg: #3b0d0d; --danger-ink: #fca5a5;
  --info-bg: #0a2e3e; --info-ink: #7dd3fc;
  --hl-bg: #3d2800; --hl-bg-deep: #4a3000; --hl-border: #b8860b; --hl-ink: #fbbf24; --hl-ink-deep: #f59e0b;
  --sup-bg: #22303c; --sup-border: #384956;
  --status-bg: #2e1065; --status-ink: #c4b5fd; --status-border: #4c1d95;
  --task-parent-a: #0d2a2a; --task-parent-b: #153333;
  --task-child-a: #2a2000; --task-child-b: #332800;
  --task-result-a: #2a1515; --task-result-b: #331a1a;
  --task-link-bg: #2a2000; --task-link-border: #6b4c1a;
  --shadow-sm: 0 4px 12px rgba(0,0,0,0.25); --shadow-md: 0 14px 30px rgba(0,0,0,0.35);
  --shadow-lg: 0 24px 60px rgba(0,0,0,0.45); --shadow-inner: inset 0 1px 0 rgba(255,255,255,0.04);
}

/* Manual light override (OS dark but user wants light) */
[data-theme="light"] {
  --bg: #f5efe4; --bg-deep: #ede5d6; --paper: #fffdf9; --paper-alt: #f9f3e9;
  --ink: #17212b; --muted: #5f6b76; --subtle: #9ca3af; --line: #ddd2c1; --line-light: #ece3d4;
  --hero-a: #12343b; --hero-b: #2c6e63; --hero-glow: rgba(209,122,34,0.18);
  --accent: #0f4c5c; --accent-hover: #0b3a48; --accent-2: #d17a22; --accent-2-hover: #b86a1c;
  --ok: #1b7a5c; --ok-bg: #d8f3dc; --ok-ink: #1b4332; --err-bg: #fee2e2; --err-ink: #991b1b;
  --warn-bg: #fef3c7; --warn-ink: #92400e; --danger-bg: #fee2e2; --danger-ink: #991b1b;
  --info-bg: #e0f2fe; --info-ink: #075985;
  --hl-bg: #fff1dd; --hl-bg-deep: #ffe3b8; --hl-border: #f59e0b; --hl-ink: #9a3412; --hl-ink-deep: #7c2d12;
  --sup-bg: #f5efe5; --sup-border: #d6c6aa;
  --status-bg: #ede9fe; --status-ink: #5b21b6; --status-border: #ddd6fe;
  --task-parent-a: #f0fafa; --task-parent-b: #e8f5f2;
  --task-child-a: #fff9ef; --task-child-b: #fbf1de;
  --task-result-a: #fff4f1; --task-result-b: #faece8;
  --task-link-bg: #fff7ed; --task-link-border: #f5d0a9;
  --shadow-sm: 0 4px 12px rgba(23,33,43,0.06); --shadow-md: 0 14px 30px rgba(23,33,43,0.08);
  --shadow-lg: 0 24px 60px rgba(18,52,59,0.18); --shadow-inner: inset 0 1px 0 rgba(255,255,255,0.65);
}

/* --- Theme toggle button ---------------------------------------------- */
.theme-toggle { position: fixed; top: 16px; right: 16px; z-index: 1001; padding: 8px 14px; border-radius: var(--r-pill); border: 1px solid var(--line); background: var(--paper); color: var(--ink); font-size: 13px; font-weight: 700; cursor: pointer; transition: all var(--dur) var(--ease); box-shadow: var(--shadow-sm); }
.theme-toggle:hover { background: var(--accent); color: #fff; border-color: var(--accent); }

/* --- Reset & base ----------------------------------------------------- */
*, *::before, *::after { box-sizing: border-box; }

body {
  margin: 0;
  font-family: "Segoe UI", "Noto Sans KR", system-ui, -apple-system, sans-serif;
  color: var(--ink);
  background:
    radial-gradient(ellipse 80% 50% at 20% -10%, rgba(44,110,99,0.22), transparent),
    radial-gradient(ellipse 60% 40% at 85% 5%, var(--hero-glow), transparent),
    var(--bg);
  line-height: 1.55;
  -webkit-font-smoothing: antialiased;
}

.wrap {
  max-width: 1380px;
  margin: 0 auto;
  padding: 32px 28px 60px;
}

/* --- Fade-in animation ------------------------------------------------ */
@keyframes fadeUp {
  from { opacity: 0; transform: translateY(18px); }
  to   { opacity: 1; transform: translateY(0); }
}
.anim-in {
  animation: fadeUp var(--dur-slow) var(--ease) both;
}
.anim-in:nth-child(2) { animation-delay: 0.06s; }
.anim-in:nth-child(3) { animation-delay: 0.12s; }
.anim-in:nth-child(4) { animation-delay: 0.18s; }
.anim-in:nth-child(5) { animation-delay: 0.24s; }
.anim-in:nth-child(6) { animation-delay: 0.30s; }

/* --- Hero ------------------------------------------------------------- */
.hero {
  position: relative;
  overflow: hidden;
  padding: 36px;
  background: linear-gradient(135deg, var(--hero-a), var(--hero-b));
  color: #fff;
  border-radius: var(--r-xl);
  box-shadow: var(--shadow-lg);
  margin-bottom: 26px;
}
.hero::before {
  content: "";
  position: absolute;
  inset: -40% -20% auto auto;
  width: 420px; height: 420px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(255,255,255,0.10), transparent 65%);
  pointer-events: none;
}
.hero::after {
  content: "";
  position: absolute;
  inset: auto auto -60px -80px;
  width: 300px; height: 300px;
  border-radius: 50%;
  background: radial-gradient(circle, rgba(209,122,34,0.15), transparent 60%);
  pointer-events: none;
}
.eyebrow {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.2em;
  text-transform: uppercase;
  padding: 7px 14px;
  border: 1px solid rgba(255,255,255,0.22);
  border-radius: var(--r-pill);
  margin-bottom: 14px;
  backdrop-filter: blur(4px);
  background: rgba(255,255,255,0.06);
}
.hero h1 {
  margin: 0 0 10px;
  font-size: clamp(28px, 4vw, 42px);
  line-height: 1.05;
  font-weight: 800;
}
.hero p {
  margin: 0;
  opacity: 0.92;
  max-width: 760px;
  font-size: 15px;
}
.hero-grid {
  display: grid;
  grid-template-columns: 2fr 1fr;
  gap: 20px;
  align-items: end;
}
.hero-kpis {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 12px;
}
.hero-kpi {
  background: rgba(255,255,255,0.08);
  border: 1px solid rgba(255,255,255,0.12);
  border-radius: var(--r-md);
  padding: 16px;
  backdrop-filter: blur(12px);
  transition: background var(--dur) var(--ease);
}
.hero-kpi:hover { background: rgba(255,255,255,0.14); }
.hero-kpi span {
  display: block;
  opacity: 0.8;
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  margin-bottom: 8px;
}
.hero-kpi strong {
  font-size: 28px;
  font-weight: 800;
}
.hero-links {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin-top: 20px;
}
.hero-links a {
  text-decoration: none;
  color: var(--hero-a);
  background: rgba(255,255,255,0.92);
  border: 1px solid rgba(255,255,255,0.35);
  padding: 11px 18px;
  border-radius: var(--r-pill);
  font-weight: 700;
  font-size: 13px;
  transition: all var(--dur) var(--ease);
}
.hero-links a:hover {
  background: #fff;
  transform: translateY(-1px);
  box-shadow: 0 6px 20px rgba(0,0,0,0.12);
}

/* --- Card ------------------------------------------------------------- */
.card {
  position: relative;
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  border-radius: var(--r-xl);
  padding: 24px;
  margin-bottom: 22px;
  box-shadow: var(--shadow-md);
  transition: box-shadow var(--dur) var(--ease), transform var(--dur) var(--ease);
}
.card:hover {
  box-shadow: var(--shadow-lg);
  transform: translateY(-2px);
}
.card::before {
  content: "";
  position: absolute;
  left: 0; top: 0; bottom: 0;
  width: 5px;
  border-radius: var(--r-xl) 0 0 var(--r-xl);
  background: var(--card-accent, var(--accent));
}
.tone-daily  { --card-accent: var(--tone-daily); }
.tone-plan   { --card-accent: var(--tone-plan); }
.tone-jira   { --card-accent: var(--tone-jira); }
.tone-jira2  { --card-accent: var(--tone-jira2); }
.tone-weekly { --card-accent: var(--tone-weekly); }
.tone-monthly{ --card-accent: var(--tone-monthly); }

.card-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 18px;
}
.card h2 {
  margin: 0 0 6px;
  font-size: 26px;
  line-height: 1.15;
  font-weight: 800;
}

/* --- Stats bar -------------------------------------------------------- */
.stats {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 18px;
}
.stats div {
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border-radius: var(--r-md);
  padding: 16px;
  border: 1px solid var(--line);
  box-shadow: var(--shadow-inner);
  transition: transform var(--dur-fast) var(--ease);
}
.stats div:hover { transform: scale(1.02); }
.stats span {
  display: block;
  color: var(--muted);
  font-size: 10px;
  font-weight: 700;
  margin-bottom: 8px;
  letter-spacing: 0.1em;
  text-transform: uppercase;
}
.stats strong {
  font-size: 28px;
  line-height: 1;
  font-weight: 800;
}

/* --- Panel (generic content box) -------------------------------------- */
.panel {
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  padding: 20px;
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  overflow: auto;
  box-shadow: var(--shadow-inner);
}
.panel h3 {
  margin: 0 0 12px;
  font-size: 17px;
  font-weight: 700;
}
.panel ul { margin: 0; padding-left: 20px; }
.panel li { margin-bottom: 8px; line-height: 1.5; }

/* --- Grid layouts ----------------------------------------------------- */
.grid-2 {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 16px;
  margin-bottom: 16px;
}
.grid-1-2 {
  display: grid;
  grid-template-columns: 1.2fr .8fr;
  gap: 16px;
  margin-bottom: 16px;
}
.grid-3 {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 16px;
  margin-bottom: 16px;
}
.stack { display: grid; gap: 16px; margin-bottom: 16px; }

/* --- Facet badges ----------------------------------------------------- */
.facet-group-inline { display: grid; gap: 8px; margin: 0 0 18px; }
.facet-strip { display: flex; gap: 10px; flex-wrap: wrap; }
.facet-badge {
  display: inline-flex;
  flex-direction: column;
  gap: 4px;
  padding: 12px 14px;
  border-radius: var(--r-md);
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  min-width: 170px;
  box-shadow: var(--shadow-inner);
  transition: transform var(--dur-fast) var(--ease);
}
.facet-badge:hover { transform: translateY(-1px); }
.facet-badge-primary {
  background: linear-gradient(180deg, var(--hl-bg), var(--hl-bg-deep));
  border-color: var(--hl-border);
}
.facet-badge-support {
  background: linear-gradient(180deg, var(--paper), var(--sup-bg));
  border-color: var(--sup-border);
}
.facet-badge strong {
  font-size: 12px;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  color: var(--hl-ink-deep);
}
.facet-badge em {
  font-style: normal;
  color: var(--muted);
  font-size: 12px;
  line-height: 1.45;
}

/* --- Task board (Jira-style) ------------------------------------------ */
.task-board {
  display: grid;
  grid-template-columns: 1.1fr 1fr 1fr;
  gap: 14px;
  margin: 0 0 18px;
}
.task-box {
  position: relative;
  border-radius: var(--r-lg);
  padding: 18px;
  border: 1px solid var(--line);
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  box-shadow: var(--shadow-inner);
}
.task-box.parent { background: linear-gradient(180deg, var(--task-parent-a), var(--task-parent-b)); }
.task-box.child  { background: linear-gradient(180deg, var(--task-child-a), var(--task-child-b)); }
.task-box.result { background: linear-gradient(180deg, var(--task-result-a), var(--task-result-b)); }
.task-box h4 {
  margin: 0 0 10px;
  font-size: 18px;
  line-height: 1.2;
  font-weight: 700;
}
.task-box p { margin: 0 0 10px; color: var(--muted); line-height: 1.5; }
.task-box ul { margin: 0; padding-left: 20px; }
.task-box li { margin-bottom: 8px; line-height: 1.5; }
.task-label {
  display: inline-block;
  margin-bottom: 10px;
  font-size: 10px;
  font-weight: 700;
  letter-spacing: 0.14em;
  text-transform: uppercase;
  color: var(--muted);
  background: rgba(255,255,255,0.6);
  border: 1px solid var(--line);
  border-radius: var(--r-pill);
  padding: 6px 10px;
}

/* --- Badges / pills --------------------------------------------------- */
.badge {
  display: inline-flex;
  align-items: center;
  padding: 7px 12px;
  border-radius: var(--r-pill);
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.06em;
  text-transform: uppercase;
  border: 1px solid var(--line);
  background: var(--paper);
}
.badge-ok   { background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-bg); }
.badge-warn { background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-bg); }

/* --- Mini chips (portfolio cards) ------------------------------------- */
.mini-chip {
  display: inline-flex;
  align-items: center;
  padding: 6px 10px;
  border-radius: var(--r-pill);
  font-size: 11px;
  font-weight: 700;
  border: 1px solid var(--line);
  background: var(--paper);
}
.mini-chip.primary { background: var(--hl-bg); border-color: var(--hl-border); color: var(--hl-ink); }
.mini-chip.support { background: var(--paper-alt); border-color: var(--sup-border); color: var(--muted); }

/* --- File link button ------------------------------------------------- */
.file-link {
  color: var(--accent);
  text-decoration: none;
  font-weight: 700;
  padding: 10px 16px;
  border-radius: var(--r-pill);
  background: var(--paper-alt);
  border: 1px solid var(--line);
  white-space: nowrap;
  font-size: 13px;
  transition: all var(--dur) var(--ease);
}
.file-link:hover {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
}

/* --- Actions bar ------------------------------------------------------ */
.actions {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
  margin: 0 0 20px;
}
.actions a, .btn {
  text-decoration: none;
  color: var(--accent);
  background: var(--paper-alt);
  border: 1px solid var(--line);
  padding: 10px 16px;
  border-radius: var(--r-pill);
  font-weight: 700;
  font-size: 13px;
  cursor: pointer;
  transition: all var(--dur) var(--ease);
}
.actions a:hover, .btn:hover {
  background: var(--accent);
  color: #fff;
  border-color: var(--accent);
  transform: translateY(-1px);
}

/* --- Checklist -------------------------------------------------------- */
.check-label {
  display: flex;
  gap: 10px;
  align-items: flex-start;
  cursor: pointer;
}
.check-input {
  position: absolute;
  opacity: 0;
  pointer-events: none;
}
.check-box {
  width: 20px; height: 20px;
  border: 2px solid var(--accent-2);
  border-radius: 6px;
  flex: 0 0 auto;
  margin-top: 2px;
  background: linear-gradient(180deg, var(--task-child-a), var(--task-child-b));
  transition: all var(--dur-fast) var(--ease);
}
.check-input:checked + .check-box {
  background: linear-gradient(180deg, var(--task-parent-a), var(--task-parent-b));
  border-color: var(--ok);
  position: relative;
}
.check-input:checked + .check-box::after {
  content: "";
  position: absolute;
  left: 5px; top: 1px;
  width: 5px; height: 10px;
  border: solid var(--ok-ink);
  border-width: 0 2.5px 2.5px 0;
  transform: rotate(45deg);
}
.check-text { flex: 1; }
.check-input:checked ~ .check-text {
  color: var(--muted);
  text-decoration: line-through;
}

/* --- Tables ----------------------------------------------------------- */
.table-wrap { overflow: auto; border-radius: var(--r-lg); border: 1px solid var(--line); }
table { width: 100%; border-collapse: collapse; background: var(--paper); }
th, td {
  padding: 12px 14px;
  border-bottom: 1px solid var(--line-light);
  text-align: left;
  vertical-align: top;
}
th {
  font-size: 11px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: var(--muted);
  background: var(--paper-alt);
  position: sticky;
  top: 0;
}
tr:hover td { background: rgba(15,76,92,0.03); }

/* --- Code ------------------------------------------------------------- */
code {
  background: var(--bg-deep);
  padding: 2px 7px;
  border-radius: 8px;
  font-size: 0.9em;
}

/* --- SVG charts ------------------------------------------------------- */
.chart-wrap {
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  padding: 22px;
}
.chart-wrap h3 { margin: 0 0 12px; font-size: 17px; font-weight: 700; }
.chart, .flow { width: 100%; height: auto; }

/* --- SVG light wrapper (stays light even in dark mode) ---------------- */
.chart-wrap--light {
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  padding: 22px;
}
.chart-wrap--light h3 { margin: 0 0 12px; font-size: 17px; font-weight: 700; }
/* Force light palette on chart wrappers even in dark mode (SVG readability) */
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .chart-wrap--light {
    background: linear-gradient(180deg, #f5f0e8, #ede5d6);
    color: #17212b;
    border-color: #ddd2c1;
  }
}
[data-theme="dark"] .chart-wrap--light {
  background: linear-gradient(180deg, #f5f0e8, #ede5d6);
  color: #17212b;
  border-color: #ddd2c1;
}

/* --- Detail panel (used in detail HTML) ------------------------------- */
.detail-panel {
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  border-radius: var(--r-lg);
  padding: 22px;
  box-shadow: var(--shadow-md);
}
.detail-panel h3 { margin: 0 0 12px; font-size: 20px; font-weight: 700; }
.detail-panel ul { margin: 0; padding-left: 20px; }
.detail-panel li { margin-bottom: 8px; line-height: 1.5; }

/* --- Tooltip ---------------------------------------------------------- */
[data-tooltip] {
  position: relative;
  cursor: help;
}
[data-tooltip]::after {
  content: attr(data-tooltip);
  position: absolute;
  bottom: calc(100% + 8px);
  left: 50%;
  transform: translateX(-50%) scale(0.96);
  padding: 8px 12px;
  border-radius: var(--r-sm);
  background: var(--ink);
  color: #fff;
  font-size: 12px;
  white-space: nowrap;
  pointer-events: none;
  opacity: 0;
  transition: opacity var(--dur-fast) var(--ease), transform var(--dur-fast) var(--ease);
}
[data-tooltip]:hover::after {
  opacity: 1;
  transform: translateX(-50%) scale(1);
}

/* --- Section titles --------------------------------------------------- */
.section-title {
  margin: 36px 0 14px;
  font-size: 26px;
  font-weight: 800;
  line-height: 1.15;
}
.section-copy {
  margin: 0 0 20px;
  color: var(--muted);
  line-height: 1.6;
  max-width: 720px;
}

/* --- Portfolio grid --------------------------------------------------- */
.portfolio-grid { display: grid; grid-template-columns: 1fr; gap: 20px; }
.project-board {
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  border: 1px solid var(--line);
  border-radius: var(--r-xl);
  padding: 24px;
  box-shadow: var(--shadow-md);
  margin-bottom: 20px;
}
.project-head {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  align-items: flex-start;
  margin-bottom: 18px;
}
.project-head h2 { margin: 0 0 6px; }
.project-head p { margin: 0; color: var(--muted); font-size: 13px; }
.project-links { display: flex; gap: 10px; flex-wrap: wrap; }
.project-links a {
  text-decoration: none;
  color: var(--accent);
  background: var(--paper-alt);
  border: 1px solid var(--line);
  padding: 10px 14px;
  border-radius: var(--r-pill);
  font-weight: 700;
  font-size: 13px;
  transition: all var(--dur) var(--ease);
}
.project-links a:hover {
  background: var(--accent);
  color: #fff;
}

/* --- Hero meta grid (detail report) ----------------------------------- */
.meta {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 12px;
  margin: 20px 0 0;
}
.meta div {
  background: rgba(255,255,255,.1);
  border: 1px solid rgba(255,255,255,.14);
  border-radius: var(--r-md);
  padding: 14px;
}
.meta span { display: block; font-size: 11px; text-transform: uppercase; letter-spacing: .08em; opacity: .8; margin-bottom: 8px; }
.meta strong { font-size: 22px; }
.mini-meta { margin: -4px 0 10px; color: var(--muted); font-size: 12px; }

/* --- Grid aliases ----------------------------------------------------- */
.grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.grid-wide { display: grid; grid-template-columns: 1.2fr .8fr; gap: 16px; margin-bottom: 16px; }
.chart-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 16px; }
.content-stack { display: grid; gap: 16px; margin-bottom: 16px; }

/* --- Image slots & evidence ------------------------------------------- */
.image-panel { grid-column: 1 / -1; }
.image-slots { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 14px; }
.image-slot {
  min-height: 240px;
  border: 2px dashed var(--line);
  border-radius: var(--r-lg);
  padding: 18px;
  background: linear-gradient(180deg, var(--paper), var(--paper-alt));
  display: flex; flex-direction: column; gap: 12px;
}
.image-slot span { display: block; font-size: 16px; font-weight: 700; margin-bottom: 4px; }
.image-slot small { color: var(--muted); line-height: 1.5; }
.evidence-meta strong { display: block; margin-bottom: 6px; font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--accent-2); }
.evidence-meta ul { margin: 0; padding-left: 18px; }
.evidence-meta li { margin-bottom: 6px; line-height: 1.45; }
.evidence-meta a { color: var(--accent); font-weight: 700; text-decoration: none; }
.evidence-placeholder { margin-top: auto; border: 1px dashed var(--line); border-radius: 14px; padding: 12px; font-size: 12px; color: var(--muted); background: rgba(255,255,255,.65); }

/* --- Timeline --------------------------------------------------------- */
.timeline { display: grid; gap: 14px; }
.timeline-step { display: grid; grid-template-columns: auto 1fr; gap: 14px; align-items: start; }
.timeline-marker { width: 34px; height: 34px; border-radius: 50%; background: var(--hero-a); color: #fff; display: flex; align-items: center; justify-content: center; font-weight: 700; }
.timeline-copy strong { display: block; margin-bottom: 4px; }
.timeline-copy span { color: var(--muted); font-size: 12px; }

/* --- Area cards ------------------------------------------------------- */
.area-section { margin-top: 16px; }
.area-stack { display: grid; gap: 14px; }
.area-card { border: 1px solid var(--line); border-radius: var(--r-lg); padding: 18px; background: linear-gradient(180deg, var(--paper), var(--paper-alt)); transition: transform var(--dur-fast) var(--ease); }
.area-card:hover { transform: translateY(-2px); }
.area-head { display: flex; justify-content: space-between; gap: 12px; align-items: flex-start; margin-bottom: 12px; }
.area-head h3 { margin: 0; font-size: 20px; }
.area-head span { color: var(--muted); font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; }
.area-badges { display: flex; gap: 8px; flex-wrap: wrap; margin: 0 0 12px; }
.area-grid { display: grid; grid-template-columns: 1fr 1fr 1fr; gap: 14px; }
.area-grid h4 { margin: 0 0 8px; font-size: 14px; color: var(--accent-2); text-transform: uppercase; letter-spacing: .06em; }
.area-grid ul { margin: 0; padding-left: 18px; }
.area-grid li { margin-bottom: 6px; line-height: 1.45; }

/* --- Mini badges (priority/impact/risk) ------------------------------- */
.mini-badge { display: inline-flex; align-items: center; padding: 7px 10px; border-radius: var(--r-pill); font-size: 11px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; border: 1px solid var(--line); background: var(--paper); }
.priority-high, .impact-high, .risk-high { background: var(--danger-bg); color: var(--danger-ink); border-color: var(--danger-bg); }
.priority-medium, .impact-medium, .risk-medium { background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-bg); }
.priority-low, .impact-low, .risk-low { background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-bg); }
.owner { background: var(--info-bg); color: var(--info-ink); border-color: var(--info-bg); }
.status { background: var(--status-bg); color: var(--status-ink); border-color: var(--status-border); }

/* --- Facet variants (detail report) ----------------------------------- */
.facet-groups { display: grid; gap: 14px; margin: 0 0 18px; }
.facet-group h3 { margin: 0 0 8px; font-size: 13px; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.facet { display: inline-flex; flex-direction: column; gap: 4px; min-width: 170px; padding: 12px 14px; border-radius: var(--r-md); border: 1px solid var(--line); background: linear-gradient(180deg, var(--paper), var(--paper-alt)); transition: transform var(--dur-fast) var(--ease); }
.facet:hover { transform: translateY(-1px); }
.facet-primary { background: linear-gradient(180deg, var(--hl-bg), var(--hl-bg-deep)); border-color: var(--hl-border); }
.facet-support { background: linear-gradient(180deg, var(--paper), var(--sup-bg)); border-color: var(--sup-border); }
.facet strong { font-size: 13px; text-transform: uppercase; color: var(--accent-2); }
.facet em { font-style: normal; color: var(--muted); font-size: 12px; line-height: 1.45; }

/* --- Facet chips (portfolio) ------------------------------------------ */
.facet-zone { display: grid; gap: 8px; margin: 0 0 14px; }
.facet-title { font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.facet-row { display: flex; gap: 8px; flex-wrap: wrap; }
.facet-chip { display: inline-flex; align-items: center; padding: 8px 10px; border-radius: var(--r-pill); font-size: 12px; font-weight: 700; border: 1px solid var(--line); max-width: 100%; overflow-wrap: anywhere; word-break: break-word; transition: transform var(--dur-fast) var(--ease); }
.facet-chip:hover { transform: translateY(-1px); }
.facet-chip.primary { background: var(--hl-bg); border-color: var(--hl-border); color: var(--hl-ink); }
.facet-chip.support { background: var(--paper-alt); border-color: var(--sup-border); color: var(--muted); }

/* --- State badges ----------------------------------------------------- */
.state { display: inline-flex; align-items: center; border-radius: var(--r-pill); padding: 6px 10px; font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; }
.state.done { background: var(--ok-bg); color: var(--ok-ink); }
.state.planned { background: var(--warn-bg); color: var(--warn-ink); }

/* --- Subtask row (dashboard) ------------------------------------------ */
.subtask-row { display: grid; grid-template-columns: auto 1fr auto; gap: 12px; align-items: start; }
.subtask-copy strong { display: block; margin-bottom: 4px; font-size: 14px; }
.subtask-copy span { display: block; color: var(--muted); font-size: 12px; }
.check { width: 26px; height: 26px; border-radius: 50%; display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line); background: var(--paper); color: var(--subtle); font-weight: 700; }
.check.done { background: var(--ok); border-color: var(--ok); color: #fff; }

/* --- Task columns (portfolio) ----------------------------------------- */
.task-col { min-width: 0; border: 1px solid var(--line); border-radius: var(--r-lg); padding: 18px; background: linear-gradient(180deg, var(--paper), var(--paper-alt)); }
.task-col.parent { background: linear-gradient(180deg, var(--task-parent-a), var(--task-parent-b)); }
.task-col.subtasks { background: linear-gradient(180deg, var(--task-child-a), var(--task-child-b)); }
.task-col.result { background: linear-gradient(180deg, var(--task-result-a), var(--task-result-b)); }
.task-col h3 { margin: 0 0 10px; font-size: 20px; line-height: 1.2; }
.task-col p { margin: 0 0 12px; color: var(--muted); line-height: 1.55; }
.task-col ul { margin: 0; padding-left: 20px; }
.task-col li { margin-bottom: 8px; line-height: 1.5; overflow-wrap: anywhere; word-break: break-word; }

/* --- Snapshot / source blocks ----------------------------------------- */
.snapshot-block { margin: 0 0 14px; padding: 12px 14px; border-radius: var(--r-md); background: rgba(255,255,255,.65); border: 1px solid var(--line); }
.snapshot-block ul { margin: 0; padding-left: 18px; }
.snapshot-block li { margin-bottom: 6px; line-height: 1.5; color: var(--muted); }
.source-box { margin: 0 0 14px; padding: 12px 14px; border-radius: var(--r-md); background: var(--paper-alt); border: 1px solid var(--line); }
.source-title { margin: 0 0 8px; font-size: 11px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.source-box ul { margin: 0; padding-left: 18px; }
.source-box li { margin-bottom: 6px; color: var(--muted); line-height: 1.5; }

/* --- Work type / task tags -------------------------------------------- */
.work-type { display: inline-flex; margin-bottom: 10px; padding: 8px 12px; border-radius: var(--r-pill); background: var(--hl-bg); border: 1px solid var(--hl-border); font-size: 12px; font-weight: 800; color: var(--hl-ink); }
.work-type-line { margin: 14px 0 8px; font-size: 13px; color: var(--muted); }
.task-tag { display: inline-block; margin-bottom: 10px; padding: 6px 10px; border-radius: var(--r-pill); border: 1px solid var(--line); background: rgba(255,255,255,.7); font-size: 11px; font-weight: 700; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); }
.task-links { display: flex; gap: 10px; flex-wrap: wrap; margin-top: 16px; }
.task-links a { text-decoration: none; color: var(--accent-2); background: var(--task-link-bg); border: 1px solid var(--task-link-border); padding: 9px 12px; border-radius: var(--r-pill); font-weight: 700; transition: all var(--dur) var(--ease); }
.task-links a:hover { background: var(--accent-2); color: #fff; }

/* --- Gantt chart ------------------------------------------------------ */
.gantt-wrap { margin: 0 0 18px; border: 1px solid var(--line); border-radius: var(--r-lg); overflow: hidden; background: var(--paper); }
.gantt-wrap svg { display: block; width: 100%; height: auto; }
.gantt-bar { rx: 4; ry: 4; }
.gantt-bar.done { fill: var(--ok); }
.gantt-bar.in-progress { fill: var(--accent); }
.gantt-bar.pending { fill: var(--line); }
.gantt-bar.overdue { fill: var(--err-bg); stroke: var(--err-ink); stroke-width: 1.5; }
.gantt-today { stroke: var(--err-ink); stroke-width: 2; stroke-dasharray: 6 3; }
.gantt-label { font-size: 12px; fill: var(--ink); font-weight: 600; }
.gantt-date { font-size: 10px; fill: var(--muted); }
.gantt-header { font-size: 11px; fill: var(--muted); font-weight: 700; }
.gantt-epic-band { fill: var(--paper-alt); stroke: var(--line); stroke-width: 0.5; }
.gantt-epic-band.no-epic { fill: var(--bg-deep); }
.gantt-epic-key { font-size: 11px; fill: var(--accent); font-weight: 800; }
.gantt-epic-summary { font-size: 12px; fill: var(--ink); font-weight: 600; }
.gantt-epic-count { font-size: 10px; fill: var(--muted); font-weight: 700; }

/* --- Jira live board (interactive) ------------------------------------ */
.jira-board { margin: 0 0 18px; border: 1px solid var(--line); border-radius: var(--r-lg); overflow: hidden; background: var(--paper); box-shadow: var(--shadow-md); }
.jira-board-header { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; background: linear-gradient(180deg, var(--hero-a), var(--hero-b)); color: #fff; border-bottom: 1px solid var(--line); }
.jira-board-header h3 { color: #fff; }
.jira-board-header .sprint-meta { color: rgba(255,255,255,0.9); font-size: 13px; }
.jira-board-header h3 { margin: 0; font-size: 16px; }
.jira-board-header .sprint-meta { font-size: 12px; color: var(--muted); }
.jira-board-actions { display: flex; gap: 8px; }
.jira-task { display: grid; grid-template-columns: auto 1fr auto; gap: 12px; align-items: center; padding: 12px 18px; border-bottom: 1px solid var(--line); transition: background var(--dur-fast) var(--ease); }
.jira-task:last-child { border-bottom: none; }
.jira-task:nth-child(even) { background: var(--paper-alt); }
.jira-task:hover { background: var(--bg-deep); }
.jira-task.subtask { padding-left: 48px; }
.jira-key { font-family: var(--mono); font-size: 12px; font-weight: 700; color: var(--accent); white-space: nowrap; }
.jira-summary { font-size: 14px; line-height: 1.4; }
.jira-date { font-size: 11px; color: var(--muted); white-space: nowrap; font-family: var(--mono); cursor: pointer; padding: 2px 6px; border-radius: 4px; transition: background var(--dur-fast) var(--ease), color var(--dur-fast) var(--ease); }
.jira-date:hover:not(.editing) { background: var(--paper-alt); color: var(--accent); }
.jira-date.overdue { color: var(--err-ink); font-weight: 700; }
.jira-date.editing { display: inline-flex; gap: 6px; align-items: center; cursor: default; padding: 0; background: transparent; }
.jira-date-input { font-family: var(--mono); font-size: 11px; padding: 3px 6px; border: 1px solid var(--line); border-radius: 4px; background: var(--paper); color: var(--ink); }
.jira-date-input:focus { outline: none; border-color: var(--accent); }
.jira-date-dash { color: var(--muted); font-size: 11px; }
.jira-btn.jira-date-save, .jira-btn.jira-date-cancel { padding: 3px 8px; font-size: 11px; }
.jira-task-actions { display: flex; gap: 6px; align-items: center; }
.jira-btn { display: inline-flex; align-items: center; gap: 4px; padding: 5px 10px; border-radius: var(--r-pill); border: 1px solid var(--line); background: var(--paper); font-size: 11px; font-weight: 700; cursor: pointer; transition: all var(--dur-fast) var(--ease); color: var(--ink); }
.jira-btn:hover { background: var(--accent); color: #fff; border-color: var(--accent); }
.jira-btn.complete:hover { background: var(--ok); border-color: var(--ok); }
.jira-btn.add:hover { background: var(--accent-2); border-color: var(--accent-2); }
.jira-status { display: inline-flex; align-items: center; padding: 4px 10px; border-radius: var(--r-pill); font-size: 11px; font-weight: 700; letter-spacing: .05em; text-transform: uppercase; }
.jira-status.in-progress { background: var(--info-bg); color: var(--accent); }
.jira-status.done { background: var(--ok-bg); color: var(--ok-ink); }
.jira-status.pending { background: var(--warn-bg); color: var(--warn-ink); }
.jira-board-footer { padding: 10px 18px; background: var(--paper-alt); border-top: 1px solid var(--line); text-align: center; }
.jira-board-empty { padding: 32px; text-align: center; color: var(--muted); font-size: 14px; }
.jira-toast { position: fixed; bottom: 24px; right: 24px; padding: 12px 20px; border-radius: var(--r-md); background: var(--ink); color: var(--paper); font-size: 13px; font-weight: 600; box-shadow: var(--shadow-lg); z-index: 1000; opacity: 0; transform: translateY(10px); transition: all .3s ease; }
.jira-toast.show { opacity: 1; transform: translateY(0); }
.jira-modal-overlay { position: fixed; inset: 0; background: rgba(0,0,0,.4); z-index: 999; display: flex; align-items: center; justify-content: center; }
.jira-modal { background: var(--paper); border-radius: var(--r-lg); padding: 24px; width: 420px; max-width: 90vw; box-shadow: var(--shadow-lg); }
.jira-modal h4 { margin: 0 0 14px; font-size: 16px; }
.jira-modal textarea, .jira-modal input { width: 100%; padding: 10px; border: 1px solid var(--line); border-radius: var(--r-md); font-size: 13px; font-family: inherit; resize: vertical; box-sizing: border-box; margin-bottom: 12px; }
.jira-modal .modal-actions { display: flex; gap: 8px; justify-content: flex-end; }
.jira-modal .field-group { margin-bottom: 10px; }
.jira-modal .field-group:last-of-type { margin-bottom: 16px; }
.jira-modal .field-label { display: block; font-size: 11px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase; color: var(--muted); margin-bottom: 4px; }
.jira-modal .field-group textarea, .jira-modal .field-group input { margin-bottom: 0; }
.jira-modal .field-group select { width: 100%; padding: 10px; border: 1px solid var(--line); border-radius: var(--r-md); font-size: 13px; font-family: inherit; background: var(--paper); color: var(--ink); box-sizing: border-box; }
.jira-modal .field-group select:focus { outline: none; border-color: var(--accent); }
.jira-modal .field-row { display: flex; gap: 8px; align-items: center; }
.jira-modal .field-row input { margin-bottom: 0; }
.jira-modal .field-row .field-dash { color: var(--muted); font-family: var(--mono); font-size: 12px; }
.jira-board-actions .jira-btn.new-issue { background: var(--paper); color: var(--accent); border-color: var(--accent); }
.jira-board-actions .jira-btn.new-issue:hover { background: var(--accent); color: #fff; }

/* --- Regenerate banner ------------------------------------------------ */
.regen-bar { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin: 0 0 14px; padding: 12px 16px; border: 1px solid var(--line); border-radius: var(--r-md); background: var(--paper-alt); }
.regen-bar .regen-label { font-size: 13px; font-weight: 700; color: var(--ink); }
.regen-bar .regen-help { font-size: 12px; color: var(--muted); flex: 1 1 auto; min-width: 0; }
.regen-bar .regen-btn { padding: 8px 16px; border: 1px solid var(--accent); border-radius: var(--r-md); background: var(--accent); color: #fff; font-size: 13px; font-weight: 700; cursor: pointer; transition: all var(--dur-fast) var(--ease); }
.regen-bar .regen-btn:hover:not(:disabled) { filter: brightness(1.1); }
.regen-bar .regen-btn:disabled { opacity: .55; cursor: not-allowed; }
.regen-bar .regen-btn.ghost { background: transparent; color: var(--accent); }
.regen-bar .regen-btn.ghost:hover:not(:disabled) { background: var(--accent); color: #fff; filter: none; }
.regen-progress { width: 100%; height: 6px; background: var(--line); border-radius: var(--r-pill); overflow: hidden; margin-top: 8px; display: none; }
.regen-progress.active { display: block; }
.regen-progress-fill { height: 100%; background: linear-gradient(90deg, var(--accent), var(--accent-2)); width: 30%; animation: regenSlide 1.6s ease-in-out infinite; }
@keyframes regenSlide { 0% { transform: translateX(-100%); } 100% { transform: translateX(400%); } }
.regen-status { font-size: 12px; color: var(--muted); margin-top: 6px; font-family: ui-monospace, SFMono-Regular, Consolas, monospace; }

/* --- Jira suggestion panel -------------------------------------------- */
.jira-suggestions { margin: 0 0 18px; border: 1px solid var(--line); border-radius: var(--r-lg); overflow: hidden; background: var(--paper); box-shadow: var(--shadow-md); }
.jira-suggestions-header { display: flex; justify-content: space-between; align-items: center; padding: 14px 18px; background: linear-gradient(180deg, var(--accent-2), var(--accent-2-hover)); color: #fff; border-bottom: 1px solid var(--line); }
.jira-suggestions-header h3 { color: #fff; }
.jira-suggestions-header .sprint-meta { color: rgba(255,255,255,0.8); }
.jira-suggestions-header h3 { margin: 0; font-size: 16px; }
.jira-suggestion { padding: 14px 18px; border-bottom: 1px solid var(--line); transition: background var(--dur-fast) var(--ease); }
.jira-suggestion:last-child { border-bottom: none; }
.jira-suggestion:hover { background: var(--paper-alt); }
.jira-suggestion.applied { opacity: .5; }
.suggestion-head { display: flex; align-items: center; gap: 10px; margin-bottom: 4px; flex-wrap: wrap; }
.suggestion-spacer { flex: 1 1 auto; min-width: 0; }
.suggestion-title { font-size: 13px; font-weight: 700; color: var(--ink); overflow-wrap: anywhere; word-break: break-word; }
.suggestion-subtitle { font-size: 12px; color: var(--muted); margin: 0 0 6px; padding-left: 2px; line-height: 1.4; overflow-wrap: anywhere; word-break: break-word; }
.suggestion-type { display: inline-flex; align-items: center; gap: 4px; padding: 3px 8px; border-radius: var(--r-pill); font-size: 10px; font-weight: 800; letter-spacing: .06em; text-transform: uppercase; }
.suggestion-type.comment { background: var(--info-bg); color: var(--accent); }
.suggestion-type.complete { background: var(--ok-bg); color: var(--ok-ink); }
.suggestion-type.add_subtask { background: var(--warn-bg); color: var(--warn-ink); }
.suggestion-type.transition { background: var(--info-bg); color: var(--accent); }
.confidence { display: inline-flex; padding: 2px 7px; border-radius: var(--r-pill); font-size: 10px; font-weight: 700; }
.confidence.high { background: var(--ok-bg); color: var(--ok-ink); }
.confidence.medium { background: var(--warn-bg); color: var(--warn-ink); }
.confidence.low { background: var(--paper-alt); color: var(--muted); }
.quality-score { display: inline-flex; align-items: center; padding: 2px 7px; border: 1px solid var(--line); border-radius: var(--r-pill); font-size: 10px; font-weight: 800; background: var(--paper-alt); color: var(--muted); }
.quality-score.ready { background: var(--ok-bg); border-color: var(--ok-bg); color: var(--ok-ink); }
.quality-score.review { background: var(--warn-bg); border-color: var(--warn-bg); color: var(--warn-ink); }
.quality-score.draft { background: var(--err-bg); border-color: var(--err-bg); color: var(--err-ink); }
.jira-suggestion.quality-blocked { border-left: 4px solid var(--warn); }
.quality-panel { margin: 8px 0; padding: 9px 10px; border: 1px solid var(--line); border-radius: var(--r-md); background: var(--paper-alt); font-size: 11px; color: var(--muted); }
.quality-panel strong { color: var(--ink); }
.quality-meta { display: flex; flex-wrap: wrap; gap: 8px 14px; }
.quality-blockers { margin: 6px 0 0; padding-left: 18px; color: var(--err-ink); }
.quality-blockers li { margin: 2px 0; }
.suggestion-reason { font-size: 12px; color: var(--muted); margin-bottom: 8px; }
.suggestion-text { width: 100%; padding: 8px 10px; border: 1px solid var(--line); border-radius: var(--r-md); font-size: 13px; font-family: inherit; resize: vertical; min-height: 40px; box-sizing: border-box; background: var(--paper); color: var(--ink); }
.suggestion-fields { display: flex; flex-direction: column; gap: 8px; margin-top: 4px; }
.suggestion-field-label { display: block; font-size: 10px; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--muted); margin-bottom: 3px; }
.suggestion-field-label .hint { color: var(--muted); font-weight: 500; text-transform: none; letter-spacing: 0; margin-left: 4px; opacity: .8; }
.suggestion-description { width: 100%; padding: 10px 12px; border: 1px solid var(--line); border-radius: var(--r-md); font-size: 13px; line-height: 1.65; font-family: inherit; resize: vertical; min-height: 96px; box-sizing: border-box; background: var(--paper); color: var(--ink); }
/* create_task/add_subtask carry the full structured Jira body (문제/범위/완료조건/
   검증/근거커밋 …) — 56px showed ~2 lines of a ~40-line document. Only these two
   open tall; comment/complete/transition ship an empty optional description and
   would otherwise render a large blank box. 크게 보기 covers the rest either way. */
.jira-suggestion[data-type="create_task"] .suggestion-description,
.jira-suggestion[data-type="add_subtask"] .suggestion-description { min-height: 240px; }
.suggestion-field-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; margin-bottom: 3px; }
.suggestion-field-head .suggestion-field-label { margin-bottom: 0; }
.jira-btn.suggestion-expand { padding: 2px 9px; font-size: 10px; letter-spacing: .04em; color: var(--muted); flex: 0 0 auto; }
.jira-btn.suggestion-expand:hover { background: var(--accent); color: #fff; border-color: var(--accent); }
/* 크게 보기 modal — wide/tall variant of .jira-modal for reading long descriptions. */
.jira-modal.desc-modal { width: 960px; max-width: 94vw; display: flex; flex-direction: column; max-height: 92vh; }
.desc-modal h4 { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.desc-modal h4 .desc-modal-key { font-family: var(--mono); font-size: 12px; color: var(--muted); font-weight: 600; }
.desc-modal-tabs { display: flex; gap: 6px; margin-bottom: 10px; }
.jira-btn.desc-tab.active { background: var(--accent); color: #fff; border-color: var(--accent); }
.desc-modal [hidden] { display: none !important; }
.desc-modal-text { flex: 1 1 auto; min-height: 45vh; line-height: 1.7; font-size: 13.5px; margin-bottom: 0 !important; }
.desc-preview { flex: 1 1 auto; min-height: 45vh; overflow: auto; padding: 14px 16px; border: 1px solid var(--line); border-radius: var(--r-md); background: var(--paper-alt); font-size: 13.5px; line-height: 1.75; color: var(--ink); }
.desc-preview h5 { margin: 16px 0 6px; font-size: 13px; font-weight: 800; letter-spacing: .02em; color: var(--accent); border-bottom: 1px solid var(--line); padding-bottom: 4px; }
.desc-preview h5:first-child { margin-top: 0; }
.desc-preview ul { margin: 4px 0 8px; padding-left: 20px; }
.desc-preview li { margin: 3px 0; }
.desc-preview p { margin: 4px 0 8px; white-space: pre-wrap; }
.desc-preview pre { margin: 8px 0 0; padding: 8px 10px; border-radius: var(--r-sm); background: var(--paper); border: 1px solid var(--line); font-family: var(--mono); font-size: 11px; color: var(--muted); white-space: pre-wrap; word-break: break-all; }
.desc-preview a { color: var(--accent); }
.desc-preview .desc-preview-empty { color: var(--muted); font-style: italic; }
.desc-modal .modal-actions { margin-top: 14px; }
/* 계획 작성 modal — big tasks with nested subtasks, previewed before any Jira write. */
.jira-modal.plan-modal { width: 1100px; }
.plan-toolbar { display: flex; gap: 12px; align-items: flex-end; flex-wrap: wrap; margin-bottom: 10px; }
.plan-toolbar .field-group { flex: 1 1 220px; margin-bottom: 0; }
.plan-toolbar-btns { display: flex; gap: 6px; }
.plan-toggle { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--ink); padding-bottom: 8px; white-space: nowrap; cursor: pointer; }
.plan-toggle input { margin: 0; width: auto; }
.plan-modal [disabled] { opacity: .6; cursor: not-allowed; }
.plan-modal [data-plan-json] { font-family: var(--mono); font-size: 12px; margin-bottom: 10px; }
.plan-body { flex: 1 1 auto; min-height: 40vh; overflow: auto; display: grid; grid-template-columns: minmax(0, 3fr) minmax(0, 2fr); gap: 12px; }
.plan-body .plan-preview[hidden] { display: none; }
.plan-body:has(.plan-preview[hidden]) { grid-template-columns: 1fr; }
.plan-task { border: 1px solid var(--line); border-left: 4px solid var(--accent); border-radius: var(--r-md); background: var(--paper-alt); padding: 10px 12px; margin-bottom: 10px; }
.plan-task-head { display: flex; gap: 6px; align-items: center; margin-bottom: 6px; }
.plan-task-head input[type="text"] { flex: 1 1 auto; margin-bottom: 0; }
.plan-task-head input[type="date"] { width: 140px; margin-bottom: 0; }
.plan-task-head .jira-btn { padding: 4px 8px; }
.plan-task-no { font-family: var(--mono); font-size: 11px; font-weight: 800; color: #fff; background: var(--accent); padding: 2px 8px; border-radius: 999px; flex-shrink: 0; }
.plan-task textarea, .plan-task > input[type="text"] { margin-bottom: 6px; }
.plan-subs { margin: 4px 0 6px 18px; }
.plan-sub { border: 1px dashed var(--line); border-radius: var(--r-sm); background: var(--paper); padding: 6px 8px; margin-bottom: 6px; }
.plan-sub input[type="text"] { margin-bottom: 4px; }
.plan-sub-mark { color: var(--muted); font-family: var(--mono); flex-shrink: 0; }
.plan-preview { padding: 12px 14px; border: 1px solid var(--line); border-radius: var(--r-md); background: var(--paper-alt); font-size: 13px; overflow: auto; }
.plan-preview-head { font-weight: 800; margin-bottom: 8px; color: var(--ink); }
.plan-preview-head .hint { font-weight: 500; color: var(--muted); }
.plan-errors { margin: 0 0 10px; padding: 8px 10px 8px 26px; background: var(--danger-bg); color: var(--danger-ink); border-radius: var(--r-sm); }
.plan-preview-lines { list-style: none; margin: 0; padding: 0; }
.plan-preview-lines li { display: flex; gap: 8px; align-items: baseline; padding: 4px 0; border-bottom: 1px solid var(--line-light); }
.plan-preview-lines li.sub { padding-left: 22px; color: var(--muted); }
.plan-preview-lines li > span:not([class]) { flex: 1 1 auto; min-width: 0; }
.plan-preview-lines li .plan-note { margin-left: auto; }
.plan-preview-lines li.fail { color: var(--danger-ink); }
.plan-preview-lines li.reused { opacity: .75; }
.plan-hint { margin: 0 0 8px; font-size: 12px; color: var(--muted); }
.plan-kind { font-family: var(--mono); font-size: 11px; font-weight: 700; color: var(--accent); flex-shrink: 0; }
.plan-preview-lines li.ok .plan-kind { color: var(--ok); }
.plan-period { font-family: var(--mono); font-size: 11px; color: var(--muted); flex-shrink: 0; }
.plan-note { font-size: 11px; white-space: nowrap; flex-shrink: 0; padding: 1px 6px; border-radius: 999px; background: var(--info-bg); color: var(--info-ink); }
.plan-note.fail { background: var(--danger-bg); color: var(--danger-ink); }
/* In-card body: the same rendered view as the modal preview, sized for a card.
   The raw wiki source stays one click away (원문 편집) — `h2.`/`*bullet*` markup
   is Jira syntax, not something a reviewer should have to read through. */
.suggestion-preview { min-height: 96px; max-height: 340px; }
.jira-suggestion[data-type="create_task"] .suggestion-preview,
.jira-suggestion[data-type="add_subtask"] .suggestion-preview { min-height: 240px; }
.jira-suggestion [hidden] { display: none !important; }
.suggestion-desc-tools { display: flex; align-items: center; gap: 5px; flex: 0 0 auto; }
.jira-btn.suggestion-edit-toggle { padding: 2px 9px; font-size: 10px; letter-spacing: .04em; color: var(--muted); flex: 0 0 auto; }
.jira-btn.suggestion-edit-toggle:hover { background: var(--accent); color: #fff; border-color: var(--accent); }
.suggestion-dates { margin-top: 8px; }
.suggestion-date-row { display: flex; gap: 8px; align-items: center; }
.suggestion-date-row .jira-date-input { flex: 0 0 auto; }
.suggestion-actions { display: flex; gap: 6px; margin-top: 8px; }
.suggestion-actions .jira-btn.approve { background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-bg); }
.suggestion-actions .jira-btn.approve:hover:not(:disabled) { background: var(--ok); color: #fff; }
.suggestion-actions .jira-btn.approve:disabled { cursor: not-allowed; opacity: .55; background: var(--paper-alt); color: var(--muted); border-color: var(--line); }
.suggestion-actions .jira-btn.reject { background: var(--paper-alt); color: var(--muted); }
.suggestion-actions .jira-btn.reject:hover { background: var(--err-bg); color: var(--err-ink); }
.suggestion-collapsed { display: none; }
.suggestion-toggle { cursor: pointer; color: var(--accent); font-size: 12px; font-weight: 600; background: none; border: none; padding: 4px 0; }

/* --- Subtask checklist (portfolio) ------------------------------------ */
.subtask-list { list-style: none; padding-left: 0; }
.subtask-item { list-style: none; margin-bottom: 12px; }
.subtask-item strong { display: block; margin-bottom: 4px; font-size: 14px; overflow-wrap: anywhere; word-break: break-word; }
.subtask-item span { display: block; color: var(--muted); font-size: 12px; overflow-wrap: anywhere; word-break: break-word; }

/* --- Links bar -------------------------------------------------------- */
.links { display: flex; gap: 12px; flex-wrap: wrap; }
.links a { text-decoration: none; color: var(--accent); background: var(--info-bg); border: 1px solid var(--line); padding: 10px 14px; border-radius: var(--r-pill); font-weight: 600; transition: all var(--dur) var(--ease); }
.links a:hover { background: var(--accent); color: #fff; }

/* --- Card head (portfolio) -------------------------------------------- */
.head { display: flex; justify-content: space-between; gap: 16px; align-items: flex-start; }
.head h2 { margin: 0 0 6px; }
.head p { margin: 0; color: var(--muted); font-size: 13px; }
.message { margin: 16px 0; line-height: 1.5; }
.summary-line { margin: 0 0 12px; line-height: 1.6; color: var(--ink); font-weight: 600; }
.mini-facets { display: flex; gap: 8px; flex-wrap: wrap; margin: 0 0 14px; }

/* --- Overview cards (history) ----------------------------------------- */
.overview { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; margin-bottom: 22px; }
.overview-card { background: var(--paper); border: 1px solid var(--line); border-radius: var(--r-lg); padding: 22px; box-shadow: var(--shadow-md); transition: transform var(--dur-fast) var(--ease); }
.overview-card:hover { transform: translateY(-2px); }
.overview-head { display: flex; justify-content: space-between; gap: 14px; align-items: flex-start; margin-bottom: 10px; }
.overview-head h2 { margin: 0 0 4px; }
.overview-head p { margin: 0; color: var(--muted); font-size: 13px; }
.overview-card ul { margin: 0 0 14px; padding-left: 18px; }
.overview-card li { margin-bottom: 6px; line-height: 1.5; }
.mini-status { padding: 8px 12px; border-radius: var(--r-pill); background: var(--warn-bg); border: 1px solid var(--sup-border); font-size: 12px; font-weight: 700; color: var(--warn-ink); }
.table-panel { background: var(--paper); border: 1px solid var(--line); border-radius: var(--r-xl); padding: 24px; box-shadow: var(--shadow-md); margin-bottom: 18px; overflow: auto; }
td a { color: var(--accent); font-weight: 700; text-decoration: none; }

/* --- Chart large ------------------------------------------------------ */
.chart-large { min-height: 320px; }

/* --- Accessibility ---------------------------------------------------- */
.check-input:focus-visible + .check-box {
  outline: 3px solid var(--accent);
  outline-offset: 2px;
}
code { overflow-wrap: anywhere; word-break: break-word; }
.panel li, .detail-panel li, .task-box li, .task-col li { overflow-wrap: anywhere; word-break: break-word; }
.check-label { min-height: 44px; padding: 4px 0; }
.actions a, .btn, .file-link { min-height: 44px; display: inline-flex; align-items: center; }
.skip-link {
  position: absolute; left: -9999px; top: auto;
  padding: 12px 18px; background: var(--accent); color: #fff;
  border-radius: var(--r-md); font-weight: 700; z-index: 999;
  text-decoration: none;
}
.skip-link:focus { left: 16px; top: 16px; }

/* --- Reduced motion --------------------------------------------------- */
@media (prefers-reduced-motion: reduce) {
  .anim-in { animation: none; }
  *, *::before, *::after { transition-duration: 0.01ms !important; }
}

/* --- Responsive ------------------------------------------------------- */
@media (max-width: 960px) {
  .hero-grid { grid-template-columns: 1fr; }
  .grid, .grid-2, .grid-1-2, .grid-wide { grid-template-columns: 1fr; }
  .grid-3 { grid-template-columns: 1fr; }
  .task-board { grid-template-columns: 1fr; }
  .stats { grid-template-columns: 1fr 1fr; }
  .card-head { flex-direction: column; align-items: flex-start; }
  .meta { grid-template-columns: 1fr 1fr; }
  .chart-grid { grid-template-columns: 1fr; }
  .image-slots { grid-template-columns: 1fr; }
  .area-grid { grid-template-columns: 1fr; }
  .overview { grid-template-columns: 1fr; }
}
@media (max-width: 600px) {
  .wrap { padding: 16px 12px 32px; }
  .hero { padding: 22px; }
  .stats { grid-template-columns: 1fr; }
  body { font-size: 15px; }
  .chart-wrap, .chart-wrap--light { overflow-x: auto; -webkit-overflow-scrolling: touch; }
  .chart, .flow { min-height: 180px; }
}

/* --- Print ------------------------------------------------------------ */
@media print {
  body { background: #fff; }
  .wrap { max-width: none; padding: 0; }
  .hero, .card, .panel, .detail-panel, .chart-wrap, .project-board {
    box-shadow: none;
    break-inside: avoid;
  }
  .actions a, .btn { border-color: #bbb; }
}

/* === Tab navigation (portfolio sectioning) === */
.tab-nav {
  display: flex;
  gap: 4px;
  padding: 6px;
  margin: 24px 0 28px;
  background: var(--paper);
  border: 1px solid var(--line);
  border-radius: 999px;
  box-shadow: var(--shadow-sm);
  flex-wrap: wrap;
}
.tab-button {
  flex: 1 1 auto;
  min-width: 140px;
  padding: 10px 20px;
  background: transparent;
  border: none;
  border-radius: 999px;
  font-size: 14px;
  font-weight: 700;
  color: var(--muted);
  cursor: pointer;
  transition: background var(--dur) var(--ease), color var(--dur) var(--ease);
  letter-spacing: .02em;
  font-family: inherit;
}
.tab-button:hover:not([aria-selected="true"]) {
  background: var(--paper-alt);
  color: var(--ink);
}
.tab-button[aria-selected="true"] {
  background: var(--accent);
  color: #fff;
  box-shadow: var(--shadow-sm);
}
.tab-button:focus-visible {
  outline: 2px solid var(--accent-2);
  outline-offset: 2px;
}
.tab-panel {
  display: none;
  animation: tabFadeIn .25s var(--ease);
}
.tab-panel.is-active {
  display: block;
}
@keyframes tabFadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to   { opacity: 1; transform: translateY(0); }
}
@media (max-width: 720px) {
  .tab-nav { flex-direction: column; padding: 4px; }
  .tab-button { min-width: 0; }
}
@media print {
  .tab-nav { display: none; }
  .tab-panel { display: block !important; page-break-inside: avoid; }
}

/* === Epic(큰틀) grouping for Jira board === */
.epic-group {
  margin: 14px 0 18px;
  padding: 14px 16px 6px;
  background: var(--paper-alt);
  border: 1px solid var(--line);
  border-left: 4px solid var(--accent);
  border-radius: 12px;
}
.epic-header {
  display: flex;
  gap: 10px;
  align-items: baseline;
  margin-bottom: 10px;
  font-size: 13px;
  flex-wrap: wrap;
}
.epic-key {
  font-family: ui-monospace, "Cascadia Mono", Menlo, Consolas, monospace;
  background: var(--accent);
  color: #fff;
  padding: 2px 10px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 700;
  letter-spacing: .02em;
  flex-shrink: 0;
}
.epic-summary {
  flex: 1 1 auto;
  font-weight: 700;
  color: var(--ink);
  font-size: 14px;
  min-width: 0;
}
.epic-count {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  flex-shrink: 0;
}
.epic-group.no-epic {
  border-left-color: var(--muted);
}
.epic-group.no-epic .epic-key {
  background: var(--muted);
}
.epic-group.no-epic .epic-summary {
  color: var(--muted);
  font-style: italic;
}
.epic-low-pill {
  display: inline-block;
  background: var(--bg-deep);
  color: var(--muted);
  border: 1px solid var(--line);
  border-radius: 999px;
  padding: 1px 8px;
  font-size: 11px;
  font-weight: 600;
  margin-left: 6px;
  flex-shrink: 0;
}
.epic-group.epic-group-done {
  opacity: 0.55;
}
.epic-group.epic-group-done .epic-key::after {
  content: " ✓";
  color: var(--ok);
  font-weight: 800;
}

/* === Jira draft review page (render_jira_draft_review.py) === */
.jr-wrap { max-width: 1080px; }
.jr-kpis { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 12px; margin-top: 22px; }
.jr-notice { margin: 0 0 20px; padding: 14px 18px; border-radius: var(--r-md); border: 1px solid var(--hl-border); background: var(--hl-bg); color: var(--hl-ink-deep); line-height: 1.6; }
.jr-nav { display: flex; flex-wrap: wrap; gap: 8px; margin: 0 0 6px; }
.jr-nav a { text-decoration: none; color: var(--accent); font-weight: 700; font-size: 13px; padding: 7px 14px; border: 1px solid var(--line); border-radius: var(--r-pill); background: var(--paper); }
.jr-nav a:hover { background: var(--hl-bg); border-color: var(--hl-border); color: var(--hl-ink); }
.jr-project { display: flex; align-items: center; flex-wrap: wrap; gap: 10px; margin: 30px 0 14px; font-size: 19px; font-weight: 800; }
.jr-count { color: var(--muted); font-size: 13px; font-weight: 600; }
.jr-head { display: flex; align-items: flex-start; gap: 12px; margin-bottom: 8px; }
.jr-no { flex-shrink: 0; width: 34px; height: 34px; border-radius: 50%; display: grid; place-items: center; font-weight: 800; font-size: 15px; background: var(--paper); border: 2px solid var(--card-accent, var(--accent)); color: var(--card-accent, var(--accent)); }
.jr-title { margin: 3px 0 0; font-size: 19px; font-weight: 800; line-height: 1.35; flex: 1 1 auto; }
.jr-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 14px 46px; }
.jr-period { font-family: ui-monospace, "Cascadia Mono", Menlo, Consolas, monospace; font-size: 13px; font-weight: 700; color: var(--muted); font-variant-numeric: tabular-nums; white-space: nowrap; }
.jr-label { display: block; font-size: 11px; font-weight: 800; letter-spacing: .08em; margin-bottom: 3px; }
.jr-desc { margin: 0 0 14px; padding-left: 22px; line-height: 1.65; }
.jr-desc li { margin-bottom: 5px; }
.jr-done { margin: 0; padding: 12px 16px; border-radius: var(--r-md); background: var(--ok-bg); color: var(--ok-ink); line-height: 1.6; }
.jr-reused { margin: 0 0 4px 46px; color: var(--muted); font-size: 14px; line-height: 1.6; }
.jr-subs-title { margin: 20px 0 10px; font-size: 12px; font-weight: 800; letter-spacing: .08em; color: var(--muted); }
.jr-subs { margin: 0; padding: 0; list-style: none; display: grid; gap: 10px; }
.jr-sub { border: 1px solid var(--line); border-radius: var(--r-md); background: var(--paper); padding: 14px 16px; }
.jr-sub-head { display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between; gap: 6px 12px; margin-bottom: 6px; }
.jr-sub-title { font-weight: 700; font-size: 15px; }
.jr-sub-desc { margin: 0 0 10px; color: var(--muted); line-height: 1.6; font-size: 14px; }
.jr-sub .jr-done { padding: 9px 12px; font-size: 14px; }
.jr-change { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin: 0 0 12px 46px; }
.jr-arrow { color: var(--muted); font-weight: 800; }
.jr-comment { margin: 0; padding: 10px 14px; border-radius: var(--r-md); background: var(--paper); border: 1px solid var(--line); line-height: 1.6; font-size: 14px; }
.jr-comment.none { color: var(--subtle); border-style: dashed; }
.jr-check { margin: 10px 0 0; padding: 10px 14px; border-radius: var(--r-md); background: var(--warn-bg); color: var(--warn-ink); font-size: 14px; line-height: 1.55; }
.jr-facts { margin: 0; padding: 0; list-style: none; display: grid; gap: 8px; }
.jr-facts li { display: grid; grid-template-columns: 96px 1fr; gap: 10px; line-height: 1.55; }
.jr-facts span { color: var(--muted); font-size: 12px; font-weight: 800; padding-top: 2px; }
.jr-ask { font-weight: 700; color: var(--danger-ink); }
.jr-review { display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-start; margin-top: 16px; padding-top: 14px; border-top: 1px dashed var(--line); }
.jr-review select, .jr-review textarea { font: inherit; font-size: 14px; color: var(--ink); background: var(--paper); border: 1px solid var(--line); border-radius: var(--r-sm); padding: 8px 10px; }
.jr-review textarea { flex: 1 1 320px; min-height: 40px; resize: vertical; }
.jr-bar { position: sticky; bottom: 14px; display: flex; flex-wrap: wrap; justify-content: space-between; align-items: center; gap: 12px; margin-top: 30px; padding: 12px 18px; border-radius: var(--r-lg); background: var(--paper); border: 1px solid var(--line); box-shadow: var(--shadow-md); }
.jr-bar span { color: var(--muted); font-size: 13px; }
.jr-bar .jira-btn { padding: 9px 18px; font-size: 13px; }
.jr-foot { margin: 26px 0 0; padding-left: 20px; color: var(--muted); font-size: 13px; line-height: 1.7; }
@media (max-width: 640px) {
  .jr-meta, .jr-reused, .jr-change { margin-left: 0; }
  .jr-facts li { grid-template-columns: 1fr; gap: 2px; }
}
@media print {
  .jr-review, .jr-bar, .jr-nav { display: none; }
}
"""

# ---------------------------------------------------------------------------
# Checklist persistence JS (localStorage based)
# ---------------------------------------------------------------------------
CHECKLIST_JS = r"""
<script>
(function () {
  const PREFIX = "autoreport-check:";
  document.querySelectorAll(".check-input[data-checklist-id]").forEach(function (el) {
    var key = PREFIX + el.dataset.checklistId;
    try { el.checked = window.localStorage.getItem(key) === "1"; } catch (e) {}
    el.addEventListener("change", function () {
      try { window.localStorage.setItem(key, el.checked ? "1" : "0"); } catch (e) {}
    });
  });
})();
</script>
"""

# ---------------------------------------------------------------------------
# Tab navigation JS (sessionStorage based active-tab persistence + keyboard nav)
# ---------------------------------------------------------------------------
TABS_JS = r"""
<script>
(function () {
  function activate(group, tab) {
    var buttons = document.querySelectorAll('.tab-button[data-tab-group="' + group + '"]');
    var panels  = document.querySelectorAll('.tab-panel[data-tab-group="' + group + '"]');
    buttons.forEach(function (btn) {
      var on = btn.dataset.tab === tab;
      btn.setAttribute('aria-selected', on ? 'true' : 'false');
      btn.tabIndex = on ? 0 : -1;
    });
    panels.forEach(function (panel) {
      var on = panel.dataset.tab === tab;
      panel.classList.toggle('is-active', on);
      if (on) { panel.removeAttribute('hidden'); } else { panel.setAttribute('hidden', ''); }
    });
    try { sessionStorage.setItem('autoreport-tab:' + group, tab); } catch (e) {}
  }

  document.querySelectorAll('.tab-nav').forEach(function (nav) {
    var group = nav.dataset.tabGroup || 'default';
    var buttons = Array.from(nav.querySelectorAll('.tab-button'));
    buttons.forEach(function (btn, idx) {
      btn.addEventListener('click', function () { activate(group, btn.dataset.tab); });
      btn.addEventListener('keydown', function (e) {
        if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight' && e.key !== 'Home' && e.key !== 'End') return;
        e.preventDefault();
        var next = idx;
        if (e.key === 'ArrowLeft')  next = (idx - 1 + buttons.length) % buttons.length;
        if (e.key === 'ArrowRight') next = (idx + 1) % buttons.length;
        if (e.key === 'Home')       next = 0;
        if (e.key === 'End')        next = buttons.length - 1;
        buttons[next].focus();
        activate(group, buttons[next].dataset.tab);
      });
    });
    var saved = null;
    try { saved = sessionStorage.getItem('autoreport-tab:' + group); } catch (e) {}
    if (saved && nav.querySelector('.tab-button[data-tab="' + saved + '"]')) {
      activate(group, saved);
    }
  });
})();
</script>
"""


# --- 킴스 허브 (한 화면 대시보드) ------------------------------------------------
HUB_CSS = r"""
/* 킴스 허브 · 폰 승인 포털 공용 토큰: 계기판 경고등(telltale) 색 의미를 그대로 쓴다.
   파랑=진행(상향등), 주황=곧/주의, 빨강=지연·실패, 초록=완료·정상 */
.hub-body, .portal-body {
  --ops-bg: #eceff3;
  --ops-panel: #ffffff;
  --ops-sunken: #f4f6f9;
  --ops-ink: #18212c;
  --ops-muted: #5d6a7a;
  --ops-faint: #8e9aa8;
  --ops-line: #dfe4ea;
  --ops-line-strong: #c6cfd9;
  --ops-on-solid: #ffffff;
  --ops-weekend: #f6f8fa;
  --ops-logo-bg: #0f4c5c;
  --ops-logo-dot: #d17a22;
  --ops-logo-k: #ffffff;
  --ops-beam: #2d5bff;
  --ops-beam-ink: #1e45d4;
  --ops-beam-soft: #e8eeff;
  --ops-amber: #f2a900;
  --ops-amber-ink: #8a5a00;
  --ops-amber-soft: #fff3d6;
  --ops-red: #e5484d;
  --ops-red-ink: #b42328;
  --ops-red-soft: #fdebec;
  --ops-green: #1f9e64;
  --ops-green-ink: #12704a;
  --ops-green-soft: #e2f5eb;
  --ops-shadow: 0 1px 2px rgba(24, 33, 44, 0.06), 0 8px 24px rgba(24, 33, 44, 0.06);
  --ops-shadow-sm: 0 1px 2px rgba(24, 33, 44, 0.12);
  --ops-font: "IBM Plex Sans KR", "Segoe UI", "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif;
  margin: 0;
  background: var(--ops-bg);
  color: var(--ops-ink);
  font-family: var(--ops-font);
  font-size: 13px;
  line-height: 1.5;
  font-variant-numeric: tabular-nums;
  word-break: keep-all;
  overflow-wrap: anywhere;
  -webkit-font-smoothing: antialiased;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) .hub-body, :root:not([data-theme="light"]) .portal-body {/*OPS_DARK*/}
}
:root[data-theme="dark"] .hub-body, :root[data-theme="dark"] .portal-body {/*OPS_DARK*/}
.hub-body *, .portal-body * { box-sizing: border-box; }
.hub-body :focus-visible, .portal-body :focus-visible { outline: 2px solid var(--ops-beam); outline-offset: 2px; }

/* 로고 (앱 아이콘과 같은 모양) */
.hub-logo { width: 28px; height: 28px; flex: none; display: block; }
.hub-logo-bg { fill: var(--ops-logo-bg); }
.hub-logo-dot { fill: var(--ops-logo-dot); }
.hub-logo-k { fill: var(--ops-logo-k); }

/* 상단 바 */
.hub-body { height: 100vh; height: 100dvh; display: flex; flex-direction: column; overflow: hidden; }
.hub-top {
  display: flex; align-items: center; gap: 20px; padding: 10px 20px;
  background: var(--ops-panel); border-bottom: 1px solid var(--ops-line);
}
.hub-brand { display: flex; align-items: center; gap: 10px; min-width: 0; }
.hub-title { font-size: 17px; font-weight: 700; letter-spacing: -0.01em; line-height: 1.2; margin: 0; }
.hub-sub { margin: 0; font-size: 12px; color: var(--ops-muted); white-space: nowrap; }
.hub-spacer { flex: 1; }
.hub-actions { display: flex; gap: 6px; align-items: center; }

/* 경고등 KPI */
.hub-kpis { display: flex; gap: 6px; flex-wrap: wrap; }
.hub-kpi {
  display: inline-flex; align-items: center; gap: 8px; height: 34px; padding: 0 12px 0 11px;
  border-radius: 999px; background: var(--ops-sunken); border: 1px solid var(--ops-line);
  transition: background-color 0.3s ease, border-color 0.3s ease;
}
.hub-lamp { width: 8px; height: 8px; border-radius: 50%; background: var(--ops-line-strong); flex: none; transition: background-color 0.3s ease, box-shadow 0.3s ease; }
.hub-kpi-label { font-size: 12px; color: var(--ops-muted); white-space: nowrap; }
.hub-kpi-num { font-size: 15px; font-weight: 700; line-height: 1; }
.hub-kpi--red { background: var(--ops-red-soft); border-color: transparent; }
.hub-kpi--red .hub-lamp { background: var(--ops-red); box-shadow: 0 0 0 3px var(--ops-red-soft), 0 0 10px var(--ops-red); }
.hub-kpi--red .hub-kpi-num { color: var(--ops-red-ink); }
.hub-kpi--amber { background: var(--ops-amber-soft); border-color: transparent; }
.hub-kpi--amber .hub-lamp { background: var(--ops-amber); box-shadow: 0 0 0 3px var(--ops-amber-soft), 0 0 10px var(--ops-amber); }
.hub-kpi--amber .hub-kpi-num { color: var(--ops-amber-ink); }
.hub-kpi--beam .hub-lamp { background: var(--ops-beam); box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.hub-kpi--green .hub-lamp { background: var(--ops-green); }

/* 버튼 */
.hub-btn {
  display: inline-flex; align-items: center; justify-content: center; gap: 6px; height: 32px; padding: 0 12px;
  border-radius: 8px; border: 1px solid var(--ops-line-strong); background: var(--ops-panel); color: var(--ops-ink);
  font: 600 13px/1 var(--ops-font); cursor: pointer; text-decoration: none; white-space: nowrap;
  transition: border-color 0.15s ease, background-color 0.15s ease, color 0.15s ease;
}
.hub-btn:hover { border-color: var(--ops-ink); }
.hub-btn:disabled { opacity: 0.45; cursor: not-allowed; }
.hub-btn-icon { width: 16px; height: 16px; flex: none; fill: none; stroke: currentColor; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.hub-btn--primary { background: var(--ops-beam); border-color: var(--ops-beam); color: var(--ops-on-solid); }
.hub-btn--primary:hover { background: var(--ops-beam-ink); border-color: var(--ops-beam-ink); color: var(--ops-on-solid); }
.hub-btn--ok { background: var(--ops-green); border-color: var(--ops-green); color: var(--ops-on-solid); }
.hub-btn--ok:hover { background: var(--ops-green-ink); border-color: var(--ops-green-ink); color: var(--ops-on-solid); }
.hub-btn--quiet { background: transparent; border-color: transparent; color: var(--ops-muted); }
.hub-btn--quiet:hover { color: var(--ops-ink); background: var(--ops-sunken); border-color: transparent; }
.hub-btn--ghost { background: var(--ops-panel); }

/* 보드: 카드를 띄우지 않고 한 장의 패널을 가는 선으로 나눈다 */
.hub-grid {
  flex: 1; min-height: 0; margin: 14px 20px 20px;
  display: grid; gap: 1px; background: var(--ops-line);
  border: 1px solid var(--ops-line); border-radius: 14px; overflow: hidden; box-shadow: var(--ops-shadow);
  grid-template-columns: minmax(0, 1.3fr) minmax(0, 1fr) minmax(320px, 0.95fr);
  grid-template-rows: auto minmax(0, 1fr);
  grid-template-areas: "gantt gantt today" "approve status today";
}
.hub-card { background: var(--ops-panel); padding: 14px 18px; display: flex; flex-direction: column; min-height: 0; }
.hub-card-head { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; min-height: 28px; }
.hub-card-title { font-size: 14px; font-weight: 700; margin: 0; }
.hub-card-meta { font-size: 12px; color: var(--ops-muted); }
.hub-scroll { overflow: auto; min-height: 0; flex: 1; scrollbar-width: thin; }
.hub-area-gantt { grid-area: gantt; }
.hub-area-gantt .hub-scroll { flex: none; max-height: 46vh; }
.hub-area-today { grid-area: today; background: var(--ops-sunken); }
.hub-area-approve { grid-area: approve; }
.hub-area-status { grid-area: status; }

/* 세그먼트 버튼 */
.hub-seg { display: inline-flex; padding: 2px; border-radius: 8px; background: var(--ops-sunken); border: 1px solid var(--ops-line); }
.hub-seg .hub-chip-btn { height: 24px; padding: 0 10px; border: 0; border-radius: 6px; background: transparent; color: var(--ops-muted); font: 600 12px/1 var(--ops-font); cursor: pointer; }
.hub-seg .hub-chip-btn[aria-pressed="true"] { background: var(--ops-panel); color: var(--ops-ink); box-shadow: var(--ops-shadow-sm); }

/* 상태 칩 */
.hub-chip {
  display: inline-flex; align-items: center; gap: 6px; min-height: 22px; padding: 2px 8px; border-radius: 6px;
  font-size: 12px; font-weight: 600; background: var(--ops-sunken); color: var(--ops-muted); white-space: nowrap;
}
.hub-chip--ok, .hub-chip--warn, .hub-chip--danger { white-space: normal; text-align: left; }
.hub-chip--ok::before, .hub-chip--warn::before, .hub-chip--danger::before { content: ""; width: 6px; height: 6px; border-radius: 50%; flex: none; align-self: flex-start; margin-top: 6px; }
.hub-chip--ok { background: var(--ops-green-soft); color: var(--ops-green-ink); }
.hub-chip--ok::before { background: var(--ops-green); }
.hub-chip--warn { background: var(--ops-amber-soft); color: var(--ops-amber-ink); }
.hub-chip--warn::before { background: var(--ops-amber); }
.hub-chip--danger { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.hub-chip--danger::before { background: var(--ops-red); }

/* 목록 */
.hub-list { list-style: none; margin: 0; padding: 0; }
.hub-item {
  display: grid; grid-template-columns: 84px minmax(0, 1fr) auto; gap: 10px; align-items: center;
  padding: 9px 0; border-bottom: 1px solid var(--ops-line);
}
.hub-item:last-child { border-bottom: 0; }
.hub-item-key { display: inline-flex; align-items: center; gap: 6px; font-size: 12px; font-weight: 600; color: var(--ops-muted); text-decoration: none; white-space: nowrap; }
.hub-item-key::before { content: ""; width: 6px; height: 6px; border-radius: 50%; background: var(--ops-line-strong); flex: none; }
.hub-item--overdue .hub-item-key { color: var(--ops-red-ink); }
.hub-item--overdue .hub-item-key::before { background: var(--ops-red); }
.hub-item--today .hub-item-key { color: var(--ops-amber-ink); }
.hub-item--today .hub-item-key::before { background: var(--ops-amber); }
.hub-item-text { font-size: 13px; line-height: 1.4; overflow: hidden; text-overflow: ellipsis; }
.hub-item-sub { display: block; font-size: 12px; color: var(--ops-muted); margin-top: 1px; }
.hub-item-actions { display: flex; gap: 6px; }
.hub-section-label { display: flex; align-items: baseline; gap: 6px; font-size: 12px; font-weight: 700; color: var(--ops-ink); margin: 16px 0 2px; }
.hub-section-label:first-child { margin-top: 0; }
.hub-section-count { font-weight: 600; color: var(--ops-muted); }
.hub-empty { font-size: 13px; color: var(--ops-muted); padding: 8px 0; margin: 0; }
.hub-link { color: inherit; text-decoration: none; }
.hub-link:hover { color: var(--ops-beam-ink); text-decoration: underline; text-underline-offset: 2px; }

/* 자동화 상태 */
.hub-stat-row { display: flex; justify-content: space-between; align-items: flex-start; gap: 12px; font-size: 13px; padding: 8px 0; border-bottom: 1px solid var(--ops-line); }
.hub-stat-row:last-child { border-bottom: 0; }
.hub-stat-label { white-space: nowrap; flex-shrink: 0; color: var(--ops-muted); padding-top: 2px; }
.hub-stat-value { font-weight: 700; }
.hub-meter-track { fill: var(--ops-sunken); stroke: var(--ops-line); }
.hub-meter-bar { fill: var(--ops-beam); }
.hub-meter-bar--warn { fill: var(--ops-amber); }
.hub-meter-bar--danger { fill: var(--ops-red); }
.hub-usage-bar { fill: var(--ops-line-strong); }
.hub-usage-bar--today { fill: var(--ops-beam); }

/* 간트: 신호 트레이스처럼 가는 막대 */
.hub-gantt { width: 100%; display: block; font-family: var(--ops-font); }
.hub-gantt-label { font-size: 12px; fill: var(--ops-ink); }
.hub-gantt-label--epic { font-weight: 700; }
.hub-gantt-key { fill: var(--ops-muted); font-weight: 600; }
.hub-gantt-grid { stroke: var(--ops-line); stroke-width: 1; }
.hub-gantt-weekend { fill: var(--ops-weekend); }
.hub-gantt-month { font-size: 11px; font-weight: 700; fill: var(--ops-muted); }
.hub-gantt-row-line { stroke: var(--ops-line); stroke-width: 1; opacity: 0.6; }
.hub-gantt-today { stroke: var(--ops-amber); stroke-width: 1.5; }
.hub-gantt-today-flag { fill: var(--ops-amber); }
.hub-gantt-today-text { font-size: 10px; font-weight: 700; fill: var(--ops-on-solid); }
.hub-bar { rx: 5px; ry: 5px; }
.hub-bar--epic { fill: var(--ops-ink); opacity: 0.16; rx: 2px; ry: 2px; }
.hub-bar--pending { fill: var(--ops-faint); }
.hub-bar--in_progress { fill: var(--ops-beam); }
.hub-bar--done { fill: var(--ops-green); opacity: 0.5; }
.hub-bar--overdue { fill: var(--ops-red); }
/* 간트 막대 끌기: 가운데는 기간 옮기기, 오른쪽 끝은 마감 바꾸기 */
.hub-bar--link { cursor: pointer; }
.hub-bar--drag { cursor: grab; touch-action: none; }
.hub-bar--resize { cursor: ew-resize; }
.hub-bar--dragging { cursor: grabbing; opacity: 0.75; }
.hub-gantt-drag-label { font-size: 11px; font-weight: 700; fill: var(--ops-beam-ink); }
.hub-gantt-confirm { margin: 0 0 10px; }

/* 주간보고 초안 보기 */
.hub-weekly-page { height: auto; overflow: auto; }
.hub-weekly { max-width: 860px; margin: 20px auto 40px; padding: 24px 32px; background: var(--ops-panel); border: 1px solid var(--ops-line); border-radius: 14px; box-shadow: var(--ops-shadow); line-height: 1.7; }
.hub-weekly h1 { font-size: 20px; margin: 0 0 12px; letter-spacing: -0.01em; }
.hub-weekly h2 { font-size: 15px; margin: 22px 0 6px; padding-top: 14px; border-top: 1px solid var(--ops-line); }
.hub-weekly h3 { font-size: 14px; margin: 14px 0 4px; color: var(--ops-beam-ink); }
.hub-weekly ul { margin: 0; padding-left: 18px; }
.hub-weekly p { margin: 6px 0; }
a.hub-chip { text-decoration: none; }
a.hub-chip:hover { text-decoration: underline; text-underline-offset: 2px; }
button.hub-chip { border: 0; font: inherit; font-size: 12px; cursor: pointer; }
button.hub-chip:hover { text-decoration: underline; text-underline-offset: 2px; }
.hub-progress { font-variant-numeric: tabular-nums; }
.hub-progress::before { content: ""; display: inline-block; width: 6px; height: 6px; margin-right: 6px; border-radius: 50%; background: var(--ops-beam); vertical-align: 1px; }
.hub-progress--warn { color: var(--ops-amber-ink); }
.hub-progress--warn::before { background: var(--ops-amber); }

/* 명령 칸: 머리글 안, 확인 카드는 바로 아래에 뜬다 */
.hub-cmd {
  position: relative; flex: 1 1 180px; min-width: 180px; max-width: 440px; display: flex; align-items: center; gap: 8px;
  height: 34px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--ops-line-strong); background: var(--ops-sunken);
}
.hub-cmd:focus-within { border-color: var(--ops-beam); box-shadow: 0 0 0 3px var(--ops-beam-soft); background: var(--ops-panel); }
.hub-cmd .hub-btn-icon { flex: none; stroke: var(--ops-muted); }
.hub-cmd-input { flex: 1; min-width: 0; border: 0; background: transparent; color: var(--ops-ink); font: 500 13px/1 var(--ops-font); outline: none; }
.hub-cmd-input::placeholder { color: var(--ops-faint); }
.hub-cmd-warn { margin: 6px 0 0; color: var(--ops-amber-ink); }
.hub-cmd-actions { display: flex; gap: 8px; margin-top: 10px; }

/* 필요할 때만 여는 창: 연차·출장, 문서 기록부 */
.hub-dialog {
  width: min(920px, calc(100vw - 40px)); max-height: calc(100vh - 60px); padding: 0; border: 1px solid var(--ops-line-strong);
  border-radius: 16px; background: var(--ops-panel); color: var(--ops-ink); box-shadow: var(--ops-shadow);
}
.hub-dialog[open] { display: flex; flex-direction: column; }
.hub-dialog::backdrop { background: rgba(15, 18, 24, 0.42); }
.hub-dialog-head { display: flex; align-items: center; gap: 10px; padding: 14px 18px; border-bottom: 1px solid var(--ops-line); }
.hub-dialog-list { padding: 4px 18px 8px; min-height: 0; flex: 1; }
.hub-dialog-foot { margin: 0; padding: 10px 18px 14px; color: var(--ops-muted); font-size: 12px; border-top: 1px solid var(--ops-line); }
.hub-leave-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); border-bottom: 1px solid var(--ops-line); }
.hub-leave-kpi { display: flex; flex-direction: column; gap: 2px; padding: 12px 18px; border-right: 1px solid var(--ops-line); }
.hub-leave-kpi:last-child { border-right: 0; }
.hub-leave-kpi strong { font-size: 18px; font-weight: 700; font-variant-numeric: tabular-nums; }
.hub-year { display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 14px 16px; padding: 14px 18px; border-bottom: 1px solid var(--ops-line); }
.hub-month-label { display: block; margin-bottom: 4px; font-size: 11px; font-weight: 600; color: var(--ops-muted); }
.hub-month-grid { display: grid; grid-template-columns: repeat(7, 1fr); gap: 2px; }
.hub-day { aspect-ratio: 1; border-radius: 2px; background: var(--ops-sunken); }
.hub-day--pad { background: transparent; }
.hub-day--weekend { background: var(--ops-weekend); }
.hub-day--annual { background: var(--ops-beam); }
.hub-day--half { background: linear-gradient(135deg, var(--ops-beam) 50%, var(--ops-beam-soft) 50%); }
.hub-day--quarter { background: linear-gradient(135deg, var(--ops-beam) 25%, var(--ops-beam-soft) 25%); }
.hub-day--trip { background: var(--ops-green); }
.hub-day--pending { outline: 1.5px dashed var(--ops-amber); outline-offset: -1px; opacity: 0.75; }
.hub-doc-meta { margin-top: 28px; padding-top: 16px; border-top: 1px solid var(--ops-line); font-size: 13px; color: var(--ops-muted); }
.hub-doc-meta code { font-size: 12px; word-break: break-all; }
@media (max-width: 760px) { .hub-year { grid-template-columns: repeat(3, minmax(0, 1fr)); } .hub-leave-kpis { grid-template-columns: repeat(2, 1fr); } }

/* 토스트 (사용자 동작에 대한 응답만) */
.hub-toast {
  position: fixed; right: 20px; bottom: 20px; max-width: 380px; padding: 12px 16px; border-radius: 10px;
  background: var(--ops-ink); color: var(--ops-panel); font-size: 13px; box-shadow: var(--ops-shadow);
  opacity: 0; transform: translateY(8px); transition: opacity 0.2s ease, transform 0.2s ease; pointer-events: none; z-index: 10;
}
.hub-toast--show { opacity: 1; transform: translateY(0); }
@media (prefers-reduced-motion: reduce) {
  .hub-body *, .portal-body * { transition: none !important; }
}
@media (max-width: 1100px), (max-height: 620px) {
  .hub-body { height: auto; overflow: visible; }
  .hub-top { flex-wrap: wrap; }
  .hub-grid { grid-template-columns: 1fr; grid-template-rows: auto; grid-template-areas: "today" "gantt" "approve" "status"; margin: 12px; }
  .hub-area-gantt { min-height: 360px; }
}
/* 허브 챗: 오른쪽에서 여는 창. 넓은 화면에서는 보드를 밀고, 좁으면 위에 덮는다 */
.hub-chat {
  position: fixed; top: 0; right: 0; bottom: 0; z-index: 30; width: min(420px, 100vw);
  display: flex; flex-direction: column; background: var(--ops-panel);
  border-left: 1px solid var(--ops-line-strong); box-shadow: var(--ops-shadow);
}
.hub-chat[hidden] { display: none; }
.hub-chat-head { display: flex; align-items: center; gap: 10px; padding: 12px 16px; border-bottom: 1px solid var(--ops-line); }
.hub-chat-log { list-style: none; margin: 0; padding: 14px 16px; flex: 1; min-height: 0; overflow: auto; display: flex; flex-direction: column; gap: 10px; scrollbar-width: thin; }
.hub-chat-msg { display: flex; flex-direction: column; gap: 6px; max-width: 92%; }
.hub-chat-msg--user { align-self: flex-end; align-items: flex-end; }
.hub-chat-msg--assistant, .hub-chat-msg--system { align-self: flex-start; }
.hub-chat-bubble { padding: 8px 12px; border-radius: 12px; font-size: 13px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
.hub-chat-msg--user .hub-chat-bubble { background: var(--ops-beam); color: var(--ops-on-solid); border-bottom-right-radius: 4px; }
.hub-chat-msg--assistant .hub-chat-bubble { background: var(--ops-sunken); color: var(--ops-ink); border-bottom-left-radius: 4px; }
.hub-chat-msg--system .hub-chat-bubble { padding: 0 2px; background: transparent; color: var(--ops-muted); font-size: 12px; }
.hub-chat-msg--wait .hub-chat-bubble { color: var(--ops-muted); }
.hub-chat-via { padding-left: 4px; font-size: 11px; color: var(--ops-faint); }
.hub-chat-link { color: var(--ops-beam-ink); }
.hub-chat-msg--user .hub-chat-link { color: var(--ops-on-solid); }
.hub-chat-card { padding: 12px 14px; border-radius: 12px; border: 1px solid var(--ops-line-strong); background: var(--ops-panel); box-shadow: var(--ops-shadow-sm); }
.hub-chat-card-title { display: block; font-size: 13px; }
.hub-chat-card-detail { margin: 4px 0 0; font-size: 12px; color: var(--ops-muted); }
.hub-chat-card-result { margin: 8px 0 0; font-size: 12px; font-weight: 600; color: var(--ops-green-ink); }
.hub-chat-card-result--fail { color: var(--ops-red-ink); }
.hub-chat-tips { display: flex; gap: 6px; padding: 10px 16px 0; overflow-x: auto; scrollbar-width: none; border-top: 1px solid var(--ops-line); }
.hub-chat-tip {
  flex: none; height: 26px; padding: 0 10px; border-radius: 999px; border: 1px solid var(--ops-line-strong);
  background: var(--ops-panel); color: var(--ops-muted); font: 600 12px/1 var(--ops-font); cursor: pointer;
}
.hub-chat-tip:hover { color: var(--ops-ink); border-color: var(--ops-ink); }
.hub-chat-form { display: flex; gap: 8px; padding: 10px 16px 14px; }
.hub-chat-input {
  flex: 1; min-width: 0; height: 34px; padding: 0 12px; border-radius: 10px; border: 1px solid var(--ops-line-strong);
  background: var(--ops-sunken); color: var(--ops-ink); font: 500 13px/1 var(--ops-font);
}
.hub-chat-input:focus { outline: none; border-color: var(--ops-beam); box-shadow: 0 0 0 3px var(--ops-beam-soft); background: var(--ops-panel); }
.hub-chat-input::placeholder { color: var(--ops-faint); }
@media (min-width: 1440px) { .hub-body.hub-chat-open { padding-right: 420px; } }
/* 밝은 화면·어두운 화면 전환 단추: 지금 화면의 반대 모양을 보여 준다 */
.hub-theme-btn { width: 32px; padding: 0; }
.hub-theme-sun, .hub-theme-moon { display: none; }
:root[data-theme="dark"] .hub-theme-sun { display: block; }
:root:not([data-theme="dark"]) .hub-theme-moon { display: block; }

/* 리포트 화면: 허브와 같은 한 장 패널, 프로젝트마다 30일 커밋 신호 트레이스 */
.hub-body.rep-page { height: auto; min-height: 100vh; overflow: visible; }
.rep-main { width: 100%; max-width: 1320px; margin: 0 auto; padding: 16px 20px 40px; display: flex; flex-direction: column; gap: 16px; }
.rep-summary, .rep-board {
  display: grid; gap: 1px; background: var(--ops-line); border: 1px solid var(--ops-line);
  border-radius: 14px; overflow: hidden; box-shadow: var(--ops-shadow);
}
.rep-summary { grid-template-columns: repeat(5, minmax(0, 1fr)); }
.rep-stat { background: var(--ops-panel); padding: 14px 18px; display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.rep-stat-label { font-size: 12px; color: var(--ops-muted); }
.rep-stat-num { font-size: 26px; font-weight: 700; line-height: 1.1; letter-spacing: -0.02em; }
.rep-stat-sub { font-size: 12px; color: var(--ops-muted); }
.rep-up { color: var(--ops-green-ink); }
.rep-down { color: var(--ops-amber-ink); }
.rep-add { color: var(--ops-green-ink); }
.rep-del { color: var(--ops-red-ink); }
.rep-board { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.rep-proj { background: var(--ops-panel); padding: 16px 18px 18px; display: flex; flex-direction: column; gap: 12px; min-width: 0; }
.rep-proj--quiet { background: var(--ops-sunken); }
.rep-proj:last-child:nth-child(odd) { grid-column: 1 / -1; }
.rep-proj-head { display: flex; align-items: center; gap: 10px; min-height: 28px; }
.rep-proj-name { font-size: 16px; font-weight: 700; margin: 0; letter-spacing: -0.01em; }
.rep-proj-meta { display: flex; flex-wrap: wrap; gap: 6px; }
.rep-nums { display: flex; align-items: baseline; gap: 20px; flex-wrap: wrap; }
.rep-big { font-size: 34px; font-weight: 700; line-height: 1; letter-spacing: -0.03em; }
.rep-big-unit { margin-left: 4px; font-size: 13px; font-weight: 600; color: var(--ops-muted); letter-spacing: 0; }
.rep-num { font-size: 13px; color: var(--ops-muted); }
.rep-num strong { font-size: 15px; color: var(--ops-ink); }
.rep-trace { width: 100%; height: 44px; display: block; }
.rep-tick { fill: var(--ops-line-strong); }
.rep-tick--in { fill: var(--ops-beam); }
.rep-tick--zero { fill: var(--ops-line); }
.rep-tick-today { fill: var(--ops-amber); }
.rep-trace-axis { display: flex; justify-content: space-between; margin-top: 2px; font-size: 11px; color: var(--ops-faint); }
.rep-cols { display: grid; grid-template-columns: minmax(0, 0.85fr) minmax(0, 1.15fr); gap: 20px; }
.rep-sub-title { margin: 0 0 6px; font-size: 12px; font-weight: 700; color: var(--ops-ink); }
.rep-areas, .rep-commits, .rep-jira { list-style: none; margin: 0; padding: 0; }
.rep-areas { display: flex; flex-direction: column; gap: 7px; }
.rep-area { display: grid; grid-template-columns: minmax(0, 1fr) 36px; gap: 2px 8px; align-items: center; font-size: 12px; }
.rep-area-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rep-area-count { text-align: right; color: var(--ops-muted); font-variant-numeric: tabular-nums; }
.rep-area-bar { grid-column: 1 / -1; width: 100%; height: 4px; display: block; }
.rep-area-track { fill: var(--ops-sunken); }
.rep-area-fill { fill: var(--ops-beam); }
.rep-commit { display: grid; grid-template-columns: 40px minmax(0, 1fr); gap: 8px; padding: 5px 0; border-bottom: 1px solid var(--ops-line); font-size: 12px; }
.rep-commit:last-child { border-bottom: 0; }
.rep-commit-date { color: var(--ops-faint); font-variant-numeric: tabular-nums; }
.rep-commit-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rep-key { display: inline-flex; align-items: center; margin-right: 4px; padding: 0 5px; border-radius: 4px; background: var(--ops-beam-soft); color: var(--ops-beam-ink); font-size: 11px; font-weight: 600; text-decoration: none; white-space: nowrap; }
a.rep-key:hover { text-decoration: underline; text-underline-offset: 2px; }
.rep-jira { display: flex; flex-direction: column; gap: 5px; font-size: 12px; }
.rep-jira-item { display: flex; gap: 6px; align-items: baseline; min-width: 0; }
.rep-jira-text { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.rep-jira-item--late .rep-key { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.rep-jira-end { margin-left: auto; padding-left: 8px; color: var(--ops-muted); white-space: nowrap; }
.rep-jira-item--late .rep-jira-end { color: var(--ops-red-ink); }
.rep-switch {
  display: inline-flex; align-items: center; gap: 8px; padding: 4px 6px; border: 0; border-radius: 8px;
  background: transparent; color: var(--ops-muted); font: 600 12px/1 var(--ops-font); cursor: pointer;
}
.rep-switch:hover { color: var(--ops-ink); background: var(--ops-sunken); }
.rep-switch:disabled { opacity: 0.5; cursor: wait; }
.rep-switch-track { position: relative; width: 32px; height: 18px; flex: none; border-radius: 999px; background: var(--ops-line-strong); transition: background-color 0.15s ease; }
.rep-switch-track::after {
  content: ""; position: absolute; top: 2px; left: 2px; width: 14px; height: 14px; border-radius: 50%;
  background: var(--ops-panel); box-shadow: var(--ops-shadow-sm); transition: transform 0.15s ease;
}
.rep-switch[aria-checked="true"] .rep-switch-track { background: var(--ops-green); }
.rep-switch[aria-checked="true"] .rep-switch-track::after { transform: translateX(14px); }
.rep-skipped { background: var(--ops-panel); border: 1px solid var(--ops-line); border-radius: 14px; padding: 14px 18px; }
.rep-skip-row { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--ops-line); font-size: 13px; }
.rep-skip-row:last-child { border-bottom: 0; }
.rep-note { margin: 4px 0 0; font-size: 12px; color: var(--ops-muted); }
.rep-loading { grid-column: 1 / -1; margin: 0; padding: 40px 18px; background: var(--ops-panel); text-align: center; color: var(--ops-muted); }
@media (max-width: 1100px) {
  .rep-board { grid-template-columns: 1fr; }
  .rep-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .rep-stat:last-child:nth-child(odd) { grid-column: 1 / -1; }
}
@media (max-width: 640px) {
  .rep-main { padding: 12px; }
  .rep-cols { grid-template-columns: 1fr; }
  .rep-big { font-size: 28px; }
}
"""

# 어두운 화면 토큰은 한 번만 적고, OS 설정을 따를 때와 직접 고른 때 둘 다에 쓴다.
OPS_DARK_TOKENS = """
    --ops-bg: #131b24;
    --ops-panel: #1a2430;
    --ops-sunken: #16202b;
    --ops-ink: #e6ecf2;
    --ops-muted: #98a6b6;
    --ops-faint: #6b7a8b;
    --ops-line: #263443;
    --ops-line-strong: #36475a;
    --ops-on-solid: #0f1620;
    --ops-weekend: rgba(255, 255, 255, 0.025);
    --ops-beam: #7b96ff;
    --ops-beam-ink: #a9bbff;
    --ops-beam-soft: rgba(123, 150, 255, 0.16);
    --ops-amber: #ffbf3c;
    --ops-amber-ink: #ffd27a;
    --ops-amber-soft: rgba(255, 191, 60, 0.14);
    --ops-red: #ff6b6e;
    --ops-red-ink: #ff9d9f;
    --ops-red-soft: rgba(255, 107, 110, 0.15);
    --ops-green: #4cc98a;
    --ops-green-ink: #8ae0b4;
    --ops-green-soft: rgba(76, 201, 138, 0.14);
    --ops-shadow: 0 1px 2px rgba(0, 0, 0, 0.3), 0 8px 24px rgba(0, 0, 0, 0.25);
    --ops-shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.4);
    color-scheme: dark;
  """
HUB_CSS = HUB_CSS.replace("/*OPS_DARK*/", OPS_DARK_TOKENS)

# 킴스 허브·리포트 화면: 첫 그림 전에 저장해 둔 밝기(없으면 OS 설정)를 적용하고,
# data-theme-toggle 단추를 누르면 바꿔서 저장한다.
THEME_BOOT_JS = (
    "(function(){var t;try{t=localStorage.getItem('opsTheme')}catch(e){}"
    "if(t!=='light'&&t!=='dark'){t=window.matchMedia&&matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'}"
    "var d=document.documentElement;d.setAttribute('data-theme',t);"
    "document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-theme-toggle]');if(!b)return;"
    "var n=d.getAttribute('data-theme')==='dark'?'light':'dark';d.setAttribute('data-theme',n);"
    "try{localStorage.setItem('opsTheme',n)}catch(x){}});})();"
)

THEME_BUTTON = (
    '<button class="hub-btn hub-btn--quiet hub-theme-btn" type="button" data-theme-toggle '
    'aria-label="밝은 화면과 어두운 화면 바꾸기" title="밝은 화면과 어두운 화면 바꾸기">'
    '<svg class="hub-btn-icon hub-theme-moon" viewBox="0 0 16 16" aria-hidden="true"><path d="M13.2 9.6A5.6 5.6 0 0 1 6.4 2.8a5.6 5.6 0 1 0 6.8 6.8z"/></svg>'
    '<svg class="hub-btn-icon hub-theme-sun" viewBox="0 0 16 16" aria-hidden="true"><circle cx="8" cy="8" r="2.8"/>'
    '<path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1"/></svg>'
    '</button>'
)


# 폰·워치 승인 포털(Cloudflare Worker) 화면. scripts/build_portal_assets.py 가
# full_head("킴스 허브", HUB_CSS + PORTAL_CSS) 를 cloudflare/portal/src/head.js 로 내보낸다.
PORTAL_CSS = r"""
.portal-body { height: 100vh; height: 100dvh; overflow: hidden; display: flex; flex-direction: column; }
.portal-top { background: var(--ops-panel); border-bottom: 1px solid var(--ops-line); padding: 12px 16px 14px; }
.portal-top-row { display: flex; align-items: center; justify-content: space-between; gap: 10px; max-width: 960px; margin: 0 auto; }
.portal-brand { display: flex; align-items: center; gap: 10px; }
.portal-kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 6px; margin: 12px auto 0; max-width: 960px; }
.portal-kpis .hub-kpi { height: auto; min-width: 0; padding: 8px 9px; border-radius: 12px; flex-direction: column; align-items: flex-start; gap: 4px; }
.portal-kpi-top { display: flex; align-items: center; gap: 6px; }
.portal-kpis .hub-kpi-num { font-size: 20px; }
.portal-main { flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 12px; padding: 12px; width: 100%; max-width: 960px; margin: 0 auto; }
.portal-card { background: var(--ops-panel); border: 1px solid var(--ops-line); border-radius: 16px; padding: 14px 16px; display: flex; flex-direction: column; min-height: 0; }
.portal-card--grow { flex: 1 1 0; min-height: 168px; }
.portal-card--fit { flex: 0 1 auto; min-height: 0; box-shadow: var(--ops-shadow); }
/* 제목을 누르면 그 칸만 크게 본다 (폰에서 한 칸씩) */
.portal-focus { all: unset; cursor: pointer; display: inline-flex; align-items: center; gap: 6px; border-radius: 6px; }
.portal-focus:focus-visible { outline: 2px solid var(--ops-beam); outline-offset: 2px; }
.portal-focus::after { content: ""; width: 7px; height: 7px; border-right: 2px solid var(--ops-muted); border-bottom: 2px solid var(--ops-muted); transform: rotate(-45deg); margin-left: 2px; }
.portal-focus[aria-pressed="true"]::after { transform: rotate(135deg); margin-top: 3px; }
.portal-main[data-focus] .portal-card { display: none; }
.portal-main[data-focus="pending"] .portal-card--pending,
.portal-main[data-focus="today"] .portal-card--today,
.portal-main[data-focus="ask"] .portal-card--ask { display: flex; flex: 1 1 0; min-height: 0; }
/* 폰에서 질문: 답은 줄바꿈을 살리고, 접힌 상태에서는 최근 답만 보이게 높이를 줄인다 */
.portal-ask-form { display: flex; gap: 8px; margin-top: 10px; }
.portal-ask-form .hub-chat-input { height: 44px; font-size: 15px; }
.portal-ask-send { flex: none; width: 76px; }
.portal-qa-list { max-height: 32vh; margin-top: 6px; }
.portal-main[data-focus="ask"] .portal-qa-list { max-height: none; flex: 1; }
.portal-qa { padding: 10px 0; border-bottom: 1px solid var(--ops-line); }
.portal-qa:last-child { border-bottom: 0; }
.portal-qa-q { font-size: 14px; font-weight: 600; line-height: 1.45; }
.portal-qa-a { margin: 4px 0 2px; font-size: 14px; line-height: 1.55; white-space: pre-wrap; overflow-wrap: anywhere; }
.portal-qa-meta { font-size: 12px; color: var(--ops-muted); }
.portal-qa--wait .portal-qa-a { color: var(--ops-muted); }
/* 지표 화면: 30일 막대, 오늘 막대만 진하게 */
.portal-body--scroll { height: auto; min-height: 100vh; overflow: visible; }
.portal-metric { gap: 8px; }
.portal-metric-num { font-size: 26px; font-weight: 700; letter-spacing: -0.02em; display: flex; align-items: baseline; gap: 10px; flex-wrap: wrap; }
.portal-metric-sub { font-size: 13px; font-weight: 500; color: var(--ops-muted); letter-spacing: 0; }
.portal-metric-chart { width: 100%; height: 72px; display: block; }
.portal-metric-bar { fill: var(--ops-beam-soft); }
.portal-metric-bar--today { fill: var(--ops-beam); }
.portal-metric-axis { display: flex; justify-content: space-between; font-size: 11px; color: var(--ops-faint); }
.portal-back { display: flex; align-items: center; justify-content: center; text-decoration: none; }
.portal-foot-link { color: var(--ops-beam-ink); }
.portal-card--ok { border-color: var(--ops-green); }
.portal-card--warn { border-color: var(--ops-amber); }
.portal-message { margin: 0; font-size: 15px; line-height: 1.65; }
.portal-ticket { padding: 12px 0 14px; border-bottom: 1px solid var(--ops-line); }
.portal-ticket:first-child { padding-top: 2px; }
.portal-ticket:last-child { border-bottom: 0; padding-bottom: 2px; }
.portal-ticket-meta { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.portal-ticket-key { font-size: 13px; font-weight: 700; color: var(--ops-beam-ink); }
.portal-ticket-title { font-size: 16px; font-weight: 600; line-height: 1.4; margin: 6px 0 2px; letter-spacing: -0.01em; }
.portal-ticket-change { font-size: 14px; color: var(--ops-muted); }
.portal-ticket-change b { color: var(--ops-ink); font-weight: 700; }
.portal-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 12px; }
.portal-actions--single { grid-template-columns: 1fr; }
.portal-btn { height: 48px; font-size: 15px; border-radius: 12px; }
.portal-btn--danger { background: var(--ops-panel); border-color: var(--ops-line-strong); color: var(--ops-red-ink); }
.portal-btn--danger:hover { border-color: var(--ops-red); background: var(--ops-red-soft); color: var(--ops-red-ink); }
.portal-foot { font-size: 12px; color: var(--ops-muted); text-align: center; padding: 4px 12px 14px; }
.portal-main--single { max-width: 560px; }
@media (max-height: 560px) { .portal-body { height: auto; overflow: visible; } }
@media (min-width: 900px) {
  .portal-main { flex-direction: row; align-items: stretch; }
  .portal-main--single { flex-direction: column; align-items: stretch; justify-content: flex-start; padding-top: 40px; }
  .portal-main--single .portal-card--fit { flex: 0 0 auto; }
  .portal-card--grow, .portal-card--fit { flex: 1 1 0; min-height: 0; }
}
"""


# 킴스 허브 통합 앱(scripts/kims_app.py). PC 허브 /hub 와 폰·웹 포털 / 이 같은 화면을 쓴다.
# 한 화면에 요약이 다 보이게(페이지 스크롤 없음) 칸 높이를 화면에 맞추고, 자세한 내용은 눌러서 시트로 본다.
APP_CSS = r"""
.kh {
  --kh-violet: #6c4ff0; --kh-violet-ink: #4f33cc; --kh-violet-soft: #efebff;
  --kh-radius: 16px; --kh-row: 54px; --kh-grow: 36px; --kh-label: 248px;
  --kh-ease: cubic-bezier(.2, .8, .2, 1);
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) .kh { --kh-violet: #a08bff; --kh-violet-ink: #c9bdff; --kh-violet-soft: rgba(160, 139, 255, 0.16); } }
:root[data-theme="dark"] .kh { --kh-violet: #a08bff; --kh-violet-ink: #c9bdff; --kh-violet-soft: rgba(160, 139, 255, 0.16); }
/* 기존 허브의 좁은 화면 규칙(높이 auto, 스크롤)을 이기고 늘 한 화면에 고정한다 */
.hub-body.kh { height: 100vh; height: 100dvh; overflow: hidden; display: flex; flex-direction: column; }
.kh svg { stroke: currentColor; fill: none; stroke-width: 1.6; stroke-linecap: round; stroke-linejoin: round; }
.kh .hub-logo { width: 30px; height: 30px; }
.kh .hub-logo * { stroke: none; }
.kh .hub-logo-bg { fill: var(--ops-logo-bg); }
.kh .hub-logo-dot { fill: var(--ops-logo-dot); }
.kh .hub-logo-k { fill: var(--ops-logo-k); }
.kh[data-mode="cloud"] .kh-pc-only { display: none; }

/* 틀: 폰은 위 머리 + 아래 탭, 넓은 화면은 왼쪽 레일 */
.kh-app { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr) auto; grid-template-areas: "top" "main" "nav"; }
.kh-top { grid-area: top; display: flex; align-items: center; gap: 14px; padding: 10px 14px; background: var(--ops-panel); border-bottom: 1px solid var(--ops-line); min-width: 0; }
.kh-brand { display: flex; align-items: center; gap: 10px; min-width: 0; text-decoration: none; color: inherit; border-radius: 10px; }
.kh-brand-text { display: flex; flex-direction: column; min-width: 0; }
.kh-title { font-size: 17px; font-weight: 700; letter-spacing: -0.03em; line-height: 1.15; }
.kh-sub { font-size: 11.5px; color: var(--ops-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-top-actions { display: flex; gap: 6px; align-items: center; margin-left: auto; flex: none; }
.kh-icon-btn { all: unset; box-sizing: border-box; width: 36px; height: 36px; display: inline-grid; place-items: center; border-radius: 11px; border: 1px solid var(--ops-line); background: var(--ops-panel); color: var(--ops-ink); cursor: pointer; transition: background-color .15s, border-color .15s; }
.kh-icon-btn svg { width: 16px; height: 16px; }
.kh-icon-btn:hover { background: var(--ops-sunken); border-color: var(--ops-line-strong); }
.kh-icon-btn:disabled { opacity: .35; cursor: default; }
.kh-icon-btn--sm { width: 30px; height: 30px; border-radius: 9px; }
.kh-icon-btn--sm svg { width: 14px; height: 14px; }
.kh-icon-btn.is-spin svg { animation: kh-spin .8s linear infinite; }
.kh .hub-theme { height: 36px; border-radius: 11px; }
@keyframes kh-spin { to { transform: rotate(360deg); } }

/* 경고등 */
.kh-lamps { display: flex; gap: 6px; min-width: 0; }
.kh-lamps--top { display: none; }
.kh-lamps--home { flex: none; overflow: hidden; }
.kh-lamp { flex: 1 1 0; min-width: 0; display: inline-flex; align-items: center; gap: 6px; height: 34px; padding: 0 10px; border-radius: 999px; background: var(--ops-panel); border: 1px solid var(--ops-line); font-size: 12px; color: var(--ops-muted); text-decoration: none; white-space: nowrap; transition: border-color .15s; }
.kh-lamp span { overflow: hidden; text-overflow: ellipsis; }
.kh-lamp b { margin-left: auto; font-size: 15px; font-weight: 700; color: var(--ops-ink); }
.kh-lamp:hover { border-color: var(--ops-line-strong); }
.kh-lamp-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--ops-line-strong); flex: none; }
.kh-lamp--red .kh-lamp-dot { background: var(--ops-red); box-shadow: 0 0 0 3px var(--ops-red-soft); }
.kh-lamp--amber .kh-lamp-dot { background: var(--ops-amber); box-shadow: 0 0 0 3px var(--ops-amber-soft); }
.kh-lamp--beam .kh-lamp-dot { background: var(--ops-beam); box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.kh-lamp--violet .kh-lamp-dot { background: var(--kh-violet); box-shadow: 0 0 0 3px var(--kh-violet-soft); }
.kh-lamp--green .kh-lamp-dot { background: var(--ops-green); box-shadow: 0 0 0 3px var(--ops-green-soft); }

/* 탭 */
.kh-nav { grid-area: nav; display: grid; grid-template-columns: repeat(8, minmax(0, 1fr)); background: var(--ops-panel); border-top: 1px solid var(--ops-line); padding: 4px 4px calc(4px + env(safe-area-inset-bottom)); }
.kh-nav-item { display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 3px; padding: 6px 0 5px; border-radius: 12px; color: var(--ops-faint); text-decoration: none; font-size: 11px; font-weight: 600; transition: color .15s, background-color .15s; }
.kh-nav-icon { position: relative; display: grid; place-items: center; width: 40px; height: 26px; border-radius: 999px; transition: background-color .2s var(--kh-ease); }
.kh-nav-icon svg { width: 21px; height: 21px; stroke-width: 1.7; }
.kh-nav-item:hover { color: var(--ops-muted); }
.kh-nav-item[aria-current="page"] { color: var(--ops-beam-ink); }
.kh-nav-item[aria-current="page"] .kh-nav-icon { background: var(--ops-beam-soft); }
.kh-nav-item[aria-current="page"] svg { stroke-width: 2; }
.kh-nav-badge { position: absolute; top: -3px; right: 0; min-width: 16px; height: 16px; padding: 0 4px; border-radius: 999px; background: var(--ops-red); color: var(--ops-on-solid); font-size: 10px; font-style: normal; font-weight: 700; line-height: 16px; text-align: center; box-shadow: 0 0 0 2px var(--ops-panel); }
.kh-nav-badge[hidden] { display: none; }

/* 본문과 화면 */
.kh-main { grid-area: main; position: relative; min-height: 0; overflow: hidden; }
.kh-view { position: absolute; inset: 0; display: none; flex-direction: column; gap: 10px; padding: 12px; min-height: 0; }
.kh-view.is-active { display: flex; animation: kh-in .26s var(--kh-ease); }
@keyframes kh-in { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
.kh-vhead { display: flex; align-items: center; gap: 8px 10px; flex-wrap: wrap; flex: none; min-width: 0; }
.kh-vtitle { margin: 0; font-size: 19px; font-weight: 700; letter-spacing: -0.03em; white-space: nowrap; }
.kh-vnote { font-size: 12px; color: var(--ops-muted); min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; flex: 1 1 120px; }
.kh-back { display: inline-grid; place-items: center; width: 32px; height: 32px; border-radius: 10px; color: var(--ops-ink); border: 1px solid var(--ops-line); background: var(--ops-panel); }
.kh-back svg { width: 15px; height: 15px; }
.kh-stepper { display: inline-flex; align-items: center; gap: 4px; }
.kh-seg { display: inline-flex; gap: 2px; padding: 3px; border-radius: 12px; background: var(--ops-sunken); border: 1px solid var(--ops-line); max-width: 100%; overflow: hidden; }
.kh-seg button { all: unset; box-sizing: border-box; display: inline-flex; align-items: center; gap: 5px; height: 28px; padding: 0 10px; border-radius: 9px; font-size: 12.5px; font-weight: 600; color: var(--ops-muted); cursor: pointer; white-space: nowrap; transition: background-color .15s, color .15s; }
.kh-seg button b { font-size: 11px; font-weight: 700; color: var(--ops-faint); }
.kh-seg button[aria-pressed="true"] { background: var(--ops-panel); color: var(--ops-ink); box-shadow: var(--ops-shadow-sm); }
.kh-seg button[aria-pressed="true"] b { color: var(--ops-beam-ink); }
.kh-filters { display: inline-flex; gap: 4px; flex-wrap: wrap; }
.kh-filter { all: unset; box-sizing: border-box; display: inline-flex; align-items: center; gap: 6px; height: 30px; padding: 0 10px; border-radius: 999px; border: 1px solid var(--ops-line); background: var(--ops-panel); font-size: 12px; font-weight: 600; color: var(--ops-ink); cursor: pointer; }
.kh-filter[aria-pressed="false"] { color: var(--ops-faint); background: transparent; }
.kh-filter[aria-pressed="false"] .kh-dot { background: var(--ops-line-strong); box-shadow: none; }
.kh-search { flex: 1 1 140px; min-width: 0; max-width: 280px; height: 34px; padding: 0 12px; border-radius: 11px; border: 1px solid var(--ops-line); background: var(--ops-panel); color: var(--ops-ink); font: inherit; font-size: 13px; }
.kh-search:focus { border-color: var(--ops-beam); outline: none; box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.kh-pager { margin-left: auto; display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ops-muted); flex: none; }
.kh-pg { min-width: 40px; text-align: center; font-weight: 600; color: var(--ops-ink); }
.kh-count { color: var(--ops-faint); }
.kh-legend { display: none; gap: 10px; font-size: 11.5px; color: var(--ops-muted); }
.kh-legend span { display: inline-flex; align-items: center; gap: 5px; }

/* 점·칩·배지 */
.kh-dot { width: 8px; height: 8px; border-radius: 50%; flex: none; background: var(--ops-line-strong); display: inline-block; }
.kh-dot--red { background: var(--ops-red); }
.kh-dot--amber { background: var(--ops-amber); }
.kh-dot--beam { background: var(--ops-beam); }
.kh-dot--soft { background: var(--ops-beam-soft); box-shadow: inset 0 0 0 1.5px var(--ops-beam); }
.kh-dot--green { background: var(--ops-green); }
.kh-dot--violet { background: var(--kh-violet); }
.kh-chip { display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: 7px; font-size: 11.5px; font-weight: 600; background: var(--ops-sunken); color: var(--ops-muted); white-space: nowrap; flex: none; }
.kh-chip--red { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.kh-chip--amber { background: var(--ops-amber-soft); color: var(--ops-amber-ink); }
.kh-chip--beam, .kh-chip--soft { background: var(--ops-beam-soft); color: var(--ops-beam-ink); }
.kh-chip--green { background: var(--ops-green-soft); color: var(--ops-green-ink); }
.kh-chip--violet { background: var(--kh-violet-soft); color: var(--kh-violet-ink); }
.kh-soft { color: var(--ops-muted); font-weight: 400; }
.kh-link { color: var(--ops-beam-ink); font-weight: 600; text-decoration: none; margin-left: 6px; }
.kh-link:hover { text-decoration: underline; }
.kh-warn { color: var(--ops-amber-ink); font-size: 12px; margin: 4px 0 0; }
.kh-ext { width: 36px; height: 36px; border-radius: 10px; display: grid; place-items: center; flex: none; font-size: 9.5px; font-weight: 700; letter-spacing: 0.02em; background: var(--ops-sunken); color: var(--ops-muted); }
.kh-ext--mini { width: 26px; height: 18px; border-radius: 5px; font-size: 8.5px; display: inline-grid; margin-right: 6px; vertical-align: -3px; }
.kh-ext--doc { background: var(--ops-beam-soft); color: var(--ops-beam-ink); }
.kh-ext--xls { background: var(--ops-green-soft); color: var(--ops-green-ink); }
.kh-ext--ppt { background: var(--ops-amber-soft); color: var(--ops-amber-ink); }
.kh-ext--pdf { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.kh-ext--hwp, .kh-ext--gw { background: var(--kh-violet-soft); color: var(--kh-violet-ink); }
.kh-meter { display: block; height: 6px; border-radius: 3px; background: var(--ops-sunken); overflow: hidden; }
.kh-meter i { display: block; height: 100%; width: var(--v); background: var(--ops-beam); border-radius: inherit; }

/* 홈: 여섯 칸이 한 화면에 다 들어간다 */
.kh-home { flex: 1; min-height: 0; display: grid; gap: 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); grid-template-rows: repeat(3, minmax(0, 1fr)); }
.kh-tile { position: relative; display: flex; flex-direction: column; min-height: 0; min-width: 0; padding: 12px 14px 10px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); color: inherit; text-decoration: none; overflow: hidden; transition: border-color .2s, box-shadow .2s, transform .2s var(--kh-ease); }
.kh-tile::before { content: ""; position: absolute; left: 0; top: 14px; bottom: 14px; width: 3px; border-radius: 0 3px 3px 0; background: transparent; }
.kh-tile--red::before { background: var(--ops-red); }
.kh-tile--amber::before { background: var(--ops-amber); }
.kh-tile--violet::before { background: var(--kh-violet); }
.kh-tile:hover { border-color: var(--ops-line-strong); box-shadow: var(--ops-shadow); }
.kh-tile:active { transform: scale(0.985); }
.kh-tile-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.kh-tile-label { font-size: 12.5px; font-weight: 700; color: var(--ops-muted); letter-spacing: -0.01em; }
.kh-tile-go { display: inline-grid; place-items: center; width: 22px; height: 22px; border-radius: 7px; color: var(--ops-faint); transition: background-color .15s, color .15s, transform .2s var(--kh-ease); }
.kh-tile-go svg { width: 13px; height: 13px; }
.kh-tile:hover .kh-tile-go { background: var(--ops-sunken); color: var(--ops-ink); transform: translateX(2px); }
.kh-tile-num { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 6px; margin-top: 2px; font-size: 30px; font-weight: 700; letter-spacing: -0.04em; line-height: 1.15; }
.kh-tile-num small { font-size: 12px; font-weight: 500; color: var(--ops-muted); letter-spacing: 0; }
.kh-tile--red .kh-tile-num { color: var(--ops-red-ink); }
.kh-tile-list { position: relative; flex: 1; min-height: 0; margin: 8px 0 0; padding: 0; list-style: none; overflow: hidden; }
.kh-tile-row { display: flex; align-items: center; gap: 8px; height: 30px; font-size: 13px; border-top: 1px solid var(--ops-line); }
.kh-tile-row:first-child { border-top: 0; }
.kh-tile-row[hidden] { display: none; }
.kh-tile-row--muted { color: var(--ops-faint); }
.kh-txt { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.kh-txt b { font-weight: 700; }
.kh-meta { flex: none; font-size: 11.5px; color: var(--ops-muted); }
.kh-tile-foot { flex: none; min-height: 16px; font-size: 11.5px; font-weight: 600; color: var(--ops-beam-ink); }
.kh-tile-meter { display: flex; flex-direction: column; gap: 5px; font-size: 11.5px; color: var(--ops-muted); margin-top: 6px; flex: none; }

/* 목록: 화면 높이에 맞춰 쪽으로 나눈다 */
.kh-list { position: relative; flex: 1; min-height: 0; margin: 0; padding: 0; list-style: none; overflow: hidden; background: var(--ops-panel); border: 1px solid var(--ops-line); border-radius: var(--kh-radius); }
.kh-list--two { --kh-row: 62px; }
.kh-list--tall { --kh-row: 118px; }
.kh-row { box-sizing: border-box; height: var(--kh-row); display: flex; align-items: center; gap: 12px; padding: 0 16px; border-bottom: 1px solid var(--ops-line); cursor: pointer; transition: background-color .12s; }
.kh-row:hover { background: var(--ops-sunken); }
.kh-row.is-sel { background: var(--ops-beam-soft); }
.kh-row-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
.kh-row-top { display: flex; gap: 8px; align-items: baseline; min-width: 0; }
.kh-row-from { flex: 1; min-width: 0; font-size: 12.5px; color: var(--ops-muted); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.kh-row-when { flex: none; font-size: 11.5px; color: var(--ops-faint); }
.kh-row-title { font-size: 14px; font-weight: 500; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.kh-row-sub { font-size: 12px; color: var(--ops-muted); overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.kh-row-side { flex: none; display: flex; flex-direction: column; align-items: flex-end; gap: 1px; font-size: 11.5px; color: var(--ops-muted); }
.kh-row-side b { font-size: 13px; color: var(--ops-ink); }
.kh-row-date { flex: none; width: 52px; display: flex; flex-direction: column; align-items: center; line-height: 1.1; }
.kh-row-date b { font-size: 19px; font-weight: 700; letter-spacing: -0.03em; }
.kh-row-date span { font-size: 10.5px; color: var(--ops-muted); }
.kh-row--mail.is-unread .kh-row-title { font-weight: 700; }
.kh-row--mail.is-unread .kh-row-from { color: var(--ops-ink); font-weight: 600; }
.kh-clip { width: 13px; height: 13px; margin-right: 4px; vertical-align: -2px; color: var(--ops-muted); }
.kh-empty { display: grid; place-items: center; height: 100%; margin: 0; padding: 24px; text-align: center; font-size: 13px; color: var(--ops-muted); line-height: 1.7; }
.kh-empty--big { font-size: 14px; grid-column: 1 / -1; grid-row: 1 / -1; }

/* 승인 카드 줄 */
.kh-appr { box-sizing: border-box; height: var(--kh-row); display: flex; align-items: center; gap: 14px; padding: 12px 16px; border-bottom: 1px solid var(--ops-line); }
.kh-appr-main { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.kh-appr-meta { display: flex; align-items: center; gap: 6px; font-size: 12px; color: var(--ops-muted); min-width: 0; white-space: nowrap; overflow: hidden; }
.kh-appr-title { font-size: 14.5px; font-weight: 600; line-height: 1.35; overflow: hidden; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }
.kh-appr-change { font-size: 12.5px; color: var(--ops-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-appr-change b { color: var(--ops-ink); }
.kh-appr-actions { display: flex; flex-direction: column; gap: 6px; flex: none; }

/* 버튼 */
.kh-btn { box-sizing: border-box; display: inline-flex; align-items: center; justify-content: center; gap: 6px; height: 38px; padding: 0 16px; border-radius: 11px; border: 1px solid var(--ops-line-strong); background: var(--ops-panel); color: var(--ops-ink); font: inherit; font-size: 13px; font-weight: 600; text-decoration: none; cursor: pointer; white-space: nowrap; transition: background-color .15s, border-color .15s, transform .1s; }
.kh-btn:hover { background: var(--ops-sunken); }
.kh-btn:active { transform: scale(0.97); }
.kh-btn:disabled { opacity: .45; cursor: default; }
.kh-btn--sm { height: 30px; padding: 0 11px; font-size: 12.5px; border-radius: 9px; }
.kh-btn--primary { background: var(--ops-beam); border-color: var(--ops-beam); color: var(--ops-on-solid); }
.kh-btn--primary:hover { background: var(--ops-beam-ink); border-color: var(--ops-beam-ink); }
.kh-btn--danger { color: var(--ops-red-ink); }
.kh-btn--danger:hover { background: var(--ops-red-soft); border-color: var(--ops-red); }
.kh-actions { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; align-items: center; }

/* 프로젝트 카드 */
.kh-cards { flex: 1; min-height: 0; display: grid; gap: 10px; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); grid-auto-rows: 200px; align-content: start; overflow: hidden; }
.kh-card { display: flex; flex-direction: column; gap: 6px; min-height: 0; padding: 14px 16px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); overflow: hidden; }
.kh-card-head { display: flex; align-items: center; justify-content: space-between; gap: 8px; }
.kh-card-head h3 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.02em; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kh-card-head > span { display: flex; gap: 4px; }
.kh-card-sub { margin: 0; font-size: 12px; color: var(--ops-muted); }
.kh-card-list { list-style: none; margin: 4px 0 0; padding: 0; display: flex; flex-direction: column; gap: 4px; min-height: 0; overflow: hidden; font-size: 12.5px; }
.kh-card-list li { display: flex; gap: 6px; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer; }
.kh-card-list li span { margin-left: auto; color: var(--ops-muted); flex: none; }
.kh-card-commit { color: var(--ops-muted); cursor: default; }
.kh-card-commit::before { content: "·"; margin-right: 2px; }

/* 캘린더 */
.kh-cal { flex: 1; min-height: 0; display: flex; flex-direction: column; border-radius: var(--kh-radius); overflow: hidden; }
.kh-cal--month, .kh-cal--week { background: var(--ops-panel); border: 1px solid var(--ops-line); }
.kh-cal-dow { flex: none; display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); border-bottom: 1px solid var(--ops-line); font-size: 11.5px; font-weight: 600; color: var(--ops-muted); }
.kh-cal-dow span { padding: 7px 8px; }
.kh-cal-dow span:first-child, .kh-cal-dow span:last-child { color: var(--ops-faint); }
.kh-cal-grid { flex: 1; min-height: 0; display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); grid-template-rows: repeat(6, minmax(0, 1fr)); }
.kh-cal-cell { all: unset; box-sizing: border-box; position: relative; display: flex; flex-direction: column; gap: 3px; min-width: 0; min-height: 0; padding: 4px 5px 3px; border-right: 1px solid var(--ops-line); border-bottom: 1px solid var(--ops-line); cursor: pointer; overflow: hidden; transition: background-color .12s; }
.kh-cal-cell:nth-child(7n) { border-right: 0; }
.kh-cal-cell:nth-last-child(-n+7) { border-bottom: 0; }
.kh-cal-cell:hover { background: var(--ops-sunken); }
.kh-cal-cell.is-off { background: var(--ops-weekend); }
.kh-cal-cell.is-out { color: var(--ops-faint); }
.kh-cal-cell.is-out .kh-cal-ev { opacity: .55; }
.kh-cal-num { flex: none; width: 24px; height: 24px; display: grid; place-items: center; border-radius: 50%; font-size: 12px; font-weight: 600; }
.kh-cal-cell.is-today .kh-cal-num { background: var(--ops-beam); color: var(--ops-on-solid); }
.kh-cal-evs { position: relative; flex: 1; min-height: 0; display: flex; flex-direction: column; gap: 2px; overflow: hidden; }
.kh-cal-ev { flex: none; height: 18px; padding: 0 6px; border-radius: 5px; font-size: 11px; line-height: 18px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; background: var(--ops-beam-soft); color: var(--ops-beam-ink); }
.kh-cal-ev[hidden] { display: none; }
.kh-cal-ev em, .kh-week-ev em { font-style: normal; font-weight: 700; margin-right: 3px; }
.kh-cal-ev--red { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.kh-cal-ev--violet { background: var(--kh-violet-soft); color: var(--kh-violet-ink); }
.kh-cal-ev--amber { background: var(--ops-amber-soft); color: var(--ops-amber-ink); }
.kh-cal-more { position: absolute; right: 5px; top: 6px; font-size: 10.5px; font-weight: 700; color: var(--ops-muted); }
.kh-week { flex: 1; min-height: 0; display: grid; grid-template-rows: repeat(7, minmax(0, 1fr)); }
.kh-week-row { all: unset; box-sizing: border-box; position: relative; display: flex; align-items: stretch; gap: 12px; min-height: 0; padding: 6px 14px 6px 10px; border-bottom: 1px solid var(--ops-line); cursor: pointer; overflow: hidden; }
.kh-week-row:last-child { border-bottom: 0; }
.kh-week-row:hover { background: var(--ops-sunken); }
.kh-week-row.is-off { background: var(--ops-weekend); }
.kh-week-date { flex: none; width: 44px; display: flex; flex-direction: column; align-items: center; justify-content: center; line-height: 1.1; }
.kh-week-date b { font-size: 20px; font-weight: 700; letter-spacing: -0.03em; }
.kh-week-date span { font-size: 11px; color: var(--ops-muted); }
.kh-week-row.is-today .kh-week-date b { color: var(--ops-beam-ink); }
.kh-week-evs { position: relative; flex: 1; min-width: 0; min-height: 0; display: flex; flex-wrap: wrap; align-content: center; gap: 4px 6px; overflow: hidden; padding-right: 26px; font-size: 12.5px; }
.kh-week-ev { display: inline-flex; align-items: center; gap: 6px; max-width: 100%; height: 26px; padding: 0 10px 0 8px; border-radius: 8px; background: var(--ops-sunken); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-week-ev[hidden] { display: none; }
.kh-week-row .kh-cal-more { top: 50%; transform: translateY(-50%); right: 12px; }

/* 간트 */
.kh-gantt { flex: 1; min-height: 0; display: flex; flex-direction: column; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); overflow: hidden; }
.kh-g-head { flex: none; display: grid; grid-template-columns: var(--kh-label) minmax(0, 1fr); height: 40px; border-bottom: 1px solid var(--ops-line); }
.kh-g-corner { display: flex; align-items: center; padding: 0 14px; font-size: 11.5px; font-weight: 600; color: var(--ops-muted); border-right: 1px solid var(--ops-line); }
.kh-g-scale { position: relative; overflow: hidden; }
.kh-g-tick { position: absolute; top: 0; bottom: 0; left: var(--x); padding: 6px 0 0 5px; border-left: 1px solid var(--ops-line); font-size: 11px; color: var(--ops-muted); white-space: nowrap; line-height: 1.2; }
.kh-g-tick small { display: block; font-size: 9.5px; color: var(--ops-faint); }
.kh-g-tick--month { top: auto; bottom: 0; height: 15px; padding: 0 0 0 5px; border-left-color: var(--ops-line-strong); font-weight: 700; color: var(--ops-ink); font-size: 10.5px; }
.kh-g-body { position: relative; flex: 1; min-height: 0; overflow: hidden; }
.kh-g-bg { position: absolute; top: 0; bottom: 0; left: var(--kh-label); right: 0; pointer-events: none; }
.kh-g-off { position: absolute; top: 0; bottom: 0; left: var(--x); width: var(--w); background: var(--ops-weekend); }
.kh-g-today { position: absolute; top: 0; bottom: 0; left: var(--x); width: var(--w); background: var(--ops-amber-soft); border-left: 2px solid var(--ops-amber); z-index: 1; }
.kh-g-row { position: relative; z-index: 2; display: grid; grid-template-columns: var(--kh-label) minmax(0, 1fr); height: var(--kh-grow); border-bottom: 1px solid var(--ops-line); }
.kh-g-label { all: unset; box-sizing: border-box; display: flex; align-items: center; gap: 7px; min-width: 0; padding: 0 12px; border-right: 1px solid var(--ops-line); background: var(--ops-panel); font-size: 12.5px; cursor: pointer; }
.kh-g-label:hover { background: var(--ops-sunken); }
.kh-g-label span { flex: 1; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
.kh-g-label em { flex: none; font-style: normal; font-size: 11px; color: var(--ops-faint); }
.kh-g-label em b { color: var(--ops-red-ink); }
.kh-g-row--epic .kh-g-label { font-weight: 600; }
.kh-g-row--task .kh-g-label { padding-left: 30px; color: var(--ops-ink); background: var(--ops-sunken); }
.kh-g-caret { width: 13px; height: 13px; flex: none; color: var(--ops-muted); transition: transform .2s var(--kh-ease); }
.kh-g-row.is-open .kh-g-caret { transform: rotate(90deg); }
.kh-g-track { position: relative; min-width: 0; }
.kh-g-bar { all: unset; box-sizing: border-box; position: absolute; top: 9px; bottom: 9px; left: var(--x); width: var(--w); min-width: 6px; border-radius: 7px; background: var(--ops-beam); cursor: pointer; display: flex; align-items: center; justify-content: flex-end; overflow: hidden; transition: filter .15s, transform .15s var(--kh-ease); }
.kh-g-bar:hover { filter: brightness(1.08); transform: scaleY(1.12); }
.kh-g-bar-txt { padding: 0 6px; font-size: 10px; font-weight: 700; color: var(--ops-on-solid); white-space: nowrap; }
.kh-g-bar--red { background: var(--ops-red); }
.kh-g-bar--amber { background: var(--ops-amber); }
.kh-g-bar--amber .kh-g-bar-txt { color: var(--ops-ink); }
.kh-g-bar--green { background: var(--ops-green); }
.kh-g-bar--soft { background: var(--ops-beam-soft); box-shadow: inset 0 0 0 1.5px var(--ops-beam); }
.kh-g-bar--soft .kh-g-bar-txt { color: var(--ops-beam-ink); }
.kh-g-bar--epic { top: 12px; bottom: 12px; background: var(--ops-line-strong); }
.kh-g-bar--epic .kh-g-bar-txt { color: var(--ops-ink); font-size: 9.5px; }
.kh-g-bar--epic-late { background: var(--ops-red-soft); box-shadow: inset 0 0 0 1.5px var(--ops-red); }
.kh-g-bar.is-cut-l { border-top-left-radius: 0; border-bottom-left-radius: 0; }
.kh-g-bar.is-cut-r { border-top-right-radius: 0; border-bottom-right-radius: 0; }
.kh-g-out { position: absolute; top: 50%; transform: translateY(-50%); padding: 3px 8px; border: 1px solid var(--ops-line); border-radius: 999px; background: var(--ops-panel); font: inherit; font-size: 11px; font-weight: 600; color: var(--ops-muted); white-space: nowrap; cursor: pointer; }
.kh-g-out:hover { color: var(--ops-beam-ink); border-color: var(--ops-beam); }
.kh-gantt { -webkit-user-select: none; user-select: none; -webkit-touch-callout: none; }
.kh-picks { display: flex; flex-direction: column; gap: 2px; margin: 8px 0 4px; }
.kh-pick { display: flex; align-items: center; gap: 10px; padding: 9px 4px; border-bottom: 1px solid var(--ops-line); cursor: pointer; }
.kh-pick input { width: 18px; height: 18px; flex: none; accent-color: var(--ops-beam); }
.kh-pick span { flex: 1; min-width: 0; }
.kh-pick em { font-style: normal; font-size: 12px; color: var(--ops-faint); white-space: nowrap; }
.kh-g-out--l { left: 6px; }
.kh-g-out--r { right: 6px; }
.kh-g-nodate { position: absolute; top: 50%; left: 8px; transform: translateY(-50%); font-size: 11px; color: var(--ops-faint); }

/* 메일 */
.kh-split { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); gap: 10px; }
.kh-reader { display: none; min-height: 0; flex-direction: column; padding: 22px 26px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); overflow: hidden; }
.kh-reader-head h3 { margin: 0 0 8px; font-size: 18px; font-weight: 700; line-height: 1.4; letter-spacing: -0.02em; }
.kh-reader-head p { margin: 0 0 2px; font-size: 13px; }
.kh-reader-note { font-size: 12px; margin-top: 12px; }
.kh-pre { margin: 16px 0 0; padding: 14px 16px; border-radius: 12px; background: var(--ops-sunken); font-size: 14px; line-height: 1.75; white-space: pre-wrap; overflow-wrap: anywhere; overflow: hidden; }

/* 챗 */
.kh-chat { flex: 1; min-height: 0; display: flex; flex-direction: column; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); overflow: hidden; }
.kh-chat-log { flex: 1; min-height: 0; margin: 0; padding: 16px; list-style: none; display: flex; flex-direction: column; gap: 10px; overflow-y: auto; overscroll-behavior: contain; }
.kh-msg { max-width: min(84%, 640px); display: flex; flex-direction: column; gap: 6px; align-self: flex-start; }
.kh-msg--me { align-self: flex-end; align-items: flex-end; }
.kh-bubble { padding: 10px 13px; border-radius: 16px; border-bottom-left-radius: 5px; background: var(--ops-sunken); font-size: 14px; line-height: 1.6; white-space: pre-wrap; overflow-wrap: anywhere; }
.kh-msg--me .kh-bubble { background: var(--ops-beam); color: var(--ops-on-solid); border-bottom-left-radius: 16px; border-bottom-right-radius: 5px; }
.kh-msg.is-wait .kh-bubble { color: var(--ops-muted); }
.kh-msg.is-wait .kh-bubble::after { content: " …"; animation: kh-blink 1.2s infinite; }
@keyframes kh-blink { 50% { opacity: .2; } }
.kh-msg-card { padding: 12px 14px; border-radius: 14px; border: 1px solid var(--ops-line-strong); font-size: 13px; }
.kh-msg-card p { margin: 4px 0 0; color: var(--ops-muted); }
.kh-msg .kh-actions { margin-top: 2px; }
.kh-chat-tips { flex: none; display: flex; gap: 6px; padding: 8px 14px 0; overflow: hidden; flex-wrap: nowrap; mask-image: linear-gradient(90deg, #000 85%, transparent); }
.kh-tip { all: unset; box-sizing: border-box; flex: none; height: 30px; padding: 0 12px; border-radius: 999px; border: 1px solid var(--ops-line); font-size: 12.5px; color: var(--ops-muted); cursor: pointer; white-space: nowrap; }
.kh-tip:hover { border-color: var(--ops-beam); color: var(--ops-beam-ink); }
.kh-chat-form { flex: none; display: flex; gap: 8px; padding: 10px 12px 12px; }
.kh-input { flex: 1; min-width: 0; height: 42px; padding: 0 14px; border-radius: 13px; border: 1px solid var(--ops-line-strong); background: var(--ops-panel); color: var(--ops-ink); font: inherit; font-size: 16px; }
.kh-input:focus { border-color: var(--ops-beam); outline: none; box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.kh-chat-form .kh-btn { height: 42px; }

/* 자세히 보기 시트: 폰은 아래에서, 넓은 화면은 오른쪽에서 */
.kh-sheet { position: fixed; inset: 0; z-index: 50; display: flex; align-items: flex-end; justify-content: center; }
.kh-sheet[hidden] { display: none; }
.kh-sheet-scrim { position: absolute; inset: 0; background: rgba(10, 16, 24, 0.42); animation: kh-fade .2s ease-out; }
.kh-sheet-panel { position: relative; width: 100%; max-height: 88dvh; display: flex; flex-direction: column; background: var(--ops-panel); border-radius: 22px 22px 0 0; box-shadow: 0 -12px 40px rgba(10, 16, 24, 0.22); animation: kh-up .3s var(--kh-ease); padding-bottom: env(safe-area-inset-bottom); }
.kh-sheet-panel::before { content: ""; align-self: center; width: 38px; height: 4px; border-radius: 2px; background: var(--ops-line-strong); margin-top: 8px; }
.kh-sheet-head { position: relative; padding: 12px 56px 12px 20px; border-bottom: 1px solid var(--ops-line); }
.kh-sheet-kicker { font-size: 12px; font-weight: 600; color: var(--ops-muted); }
.kh-sheet-title { margin: 2px 0 0; font-size: 17px; font-weight: 700; line-height: 1.4; letter-spacing: -0.02em; }
.kh-sheet-x { position: absolute; top: 12px; right: 14px; }
.kh-sheet-body { flex: 1; min-height: 0; overflow-y: auto; padding: 16px 20px 22px; font-size: 14px; line-height: 1.6; }
.kh-dl { display: grid; grid-template-columns: 64px minmax(0, 1fr); gap: 9px 14px; margin: 0; font-size: 13.5px; }
.kh-dl dt { color: var(--ops-muted); }
.kh-dl dd { margin: 0; min-width: 0; overflow-wrap: anywhere; }
.kh-sheet-list { list-style: none; margin: 0; padding: 0; }
.kh-sheet-list li { display: flex; gap: 12px; align-items: flex-start; padding: 11px 0; border-bottom: 1px solid var(--ops-line); }
.kh-sheet-list li:last-child { border-bottom: 0; }
.kh-sheet-list li.is-link { cursor: pointer; }
.kh-sheet-list .kh-dot { margin-top: 7px; }
.kh-sheet-list small { display: block; color: var(--ops-muted); font-size: 12.5px; }
@keyframes kh-fade { from { opacity: 0; } }
@keyframes kh-up { from { transform: translateY(100%); } }
@keyframes kh-left { from { transform: translateX(100%); } }

/* 근태: 위 4칸 요약, 가운데 달별 막대, 아래 목록 (한 화면) */
.kh-leave { flex: 1; min-height: 0; display: grid; gap: 10px; grid-template-rows: auto 132px minmax(0, 1fr); }
.kh-stats { display: grid; gap: 10px; grid-template-columns: repeat(2, minmax(0, 1fr)); }
.kh-stat { display: flex; flex-direction: column; gap: 4px; min-width: 0; padding: 12px 14px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); }
.kh-stat--btn { font: inherit; color: inherit; text-align: left; cursor: pointer; }
.kh-stat--btn:hover { border-color: var(--ops-muted); }
.kh-stat--btn:focus-visible { border-color: var(--ops-beam); outline: none; box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.kh-stat-label { font-size: 12px; font-weight: 700; color: var(--ops-muted); }
.kh-stat-num { font-size: 26px; font-weight: 700; letter-spacing: -0.04em; line-height: 1.15; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-stat-num small { font-size: 13px; font-weight: 500; color: var(--ops-muted); letter-spacing: 0; margin-left: 2px; }
.kh-stat-sub { font-size: 11.5px; color: var(--ops-muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-stat--amber .kh-stat-num { color: var(--ops-amber-ink); }
.kh-stat--violet .kh-stat-num { color: var(--kh-violet-ink); }
.kh-months { display: grid; grid-template-columns: repeat(12, minmax(0, 1fr)); gap: 4px; padding: 10px 12px 8px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); }
.kh-month { all: unset; box-sizing: border-box; display: grid; grid-template-rows: minmax(0, 1fr) 8px 14px 14px; justify-items: center; gap: 2px; min-width: 0; min-height: 0; border-radius: 8px; cursor: pointer; padding: 2px 0; }
.kh-month:hover { background: var(--ops-sunken); }
.kh-month.is-on { background: var(--ops-beam-soft); }
.kh-month-bars { position: relative; width: 100%; max-width: 26px; height: 100%; display: flex; align-items: flex-end; }
.kh-month-bar { display: block; width: 100%; height: var(--h); min-height: 0; border-radius: 5px 5px 2px 2px; background: var(--ops-amber); }
.kh-month-trips { display: flex; gap: 2px; align-items: center; }
.kh-month-trips i { width: 6px; height: 6px; border-radius: 50%; background: var(--kh-violet); }
.kh-month-num { font-size: 10.5px; font-weight: 700; color: var(--ops-ink); line-height: 14px; }
.kh-month-label { font-size: 10.5px; color: var(--ops-muted); line-height: 14px; }
@media (min-width: 900px) {
  .kh-leave { grid-template-rows: auto 150px minmax(0, 1fr); gap: 14px; }
  .kh-stats { grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px; }
  .kh-stat { padding: 14px 18px; }
  .kh-stat-num { font-size: 30px; }
}
@media (max-width: 599px) {
  .kh-leave { grid-template-rows: auto 110px minmax(0, 1fr); }
  .kh-stat { padding: 10px 12px; }
  .kh-stat-num { font-size: 22px; }
  .kh-months { padding: 8px 6px 6px; gap: 2px; }
}

/* 개발: 카드마다 단계 줄 (요구사항 → … → 발표 HTML) */
.kh-devs { flex: 1; min-height: 0; display: grid; gap: 10px; grid-template-columns: minmax(0, 1fr); grid-auto-rows: 162px; align-content: start; overflow: hidden; }
.kh-dev { display: flex; flex-direction: column; gap: 10px; min-height: 0; padding: 14px 16px; border-radius: var(--kh-radius); background: var(--ops-panel); border: 1px solid var(--ops-line); cursor: pointer; overflow: hidden; transition: border-color .15s, box-shadow .15s; }
.kh-dev:hover { border-color: var(--ops-line-strong); box-shadow: var(--ops-shadow); }
.kh-dev-head { display: flex; align-items: baseline; gap: 10px; min-width: 0; }
.kh-dev-head h3 { margin: 0; font-size: 16px; font-weight: 700; letter-spacing: -0.02em; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-dev-head span { font-size: 12px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.kh-steps { list-style: none; margin: 0; padding: 0; display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 4px; }
.kh-step { position: relative; display: flex; flex-direction: column; align-items: center; gap: 4px; font-size: 11.5px; color: var(--ops-faint); text-align: center; min-width: 0; }
.kh-step::before { content: ""; position: absolute; top: 12px; left: calc(-50% + 14px); right: calc(50% + 14px); height: 2px; background: var(--ops-line); }
.kh-step:first-child::before { display: none; }
.kh-step i { position: relative; z-index: 1; width: 24px; height: 24px; border-radius: 50%; display: grid; place-items: center; font-style: normal; font-size: 12px; font-weight: 700; background: var(--ops-sunken); border: 1.5px solid var(--ops-line-strong); color: var(--ops-muted); }
.kh-step span { white-space: nowrap; overflow: hidden; text-overflow: ellipsis; max-width: 100%; }
.kh-step--green { color: var(--ops-green-ink); }
.kh-step--green i { background: var(--ops-green); border-color: var(--ops-green); color: var(--ops-on-solid); }
.kh-step--green::before { background: var(--ops-green); }
.kh-step--violet { color: var(--kh-violet-ink); font-weight: 600; }
.kh-step--violet i { background: var(--kh-violet-soft); border-color: var(--kh-violet); color: var(--kh-violet-ink); }
.kh-step--amber { color: var(--ops-amber-ink); }
.kh-step--amber i { background: var(--ops-amber-soft); border-color: var(--ops-amber); color: var(--ops-amber-ink); }
.kh-dev-foot { margin: auto 0 0; font-size: 12px; color: var(--ops-muted); }
.kh-plan { margin: 14px 0 4px; padding: 12px 14px; border-radius: 12px; background: var(--ops-amber-soft); }
.kh-plan-lead { margin: 0 0 8px; font-size: 13px; font-weight: 600; color: var(--ops-amber-ink); }
.kh-plan-table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-bottom: 8px; }
.kh-plan-table th, .kh-plan-table td { text-align: left; padding: 5px 6px; border-bottom: 1px solid var(--ops-line); }
.kh-plan-table th { color: var(--ops-muted); font-weight: 600; }
.kh-viewer { position: fixed; inset: 0; z-index: 70; display: flex; flex-direction: column; background: var(--ops-bg, var(--bg)); }
.kh-viewer[hidden] { display: none; }
.kh-viewer-head { display: flex; align-items: center; gap: 8px; padding: 10px 16px; border-bottom: 1px solid var(--ops-line, var(--line)); }
.kh-viewer-title { flex: 1; margin: 0; font-size: 15px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kh-viewer-frame { flex: 1; width: 100%; border: 0; background: var(--paper); }
.kh-plan-table td:nth-child(2) { white-space: nowrap; }
.kh-plan-table tr.kh-plan-sub td { color: var(--ops-muted); padding-left: 14px; }
.kh-plan-meet { margin: 0; padding-left: 18px; font-size: 12.5px; }
.kh-input--gap { margin-top: 8px; }
.kh-input--grow { flex: 1 1 200px; height: 30px; font-size: 13px; }
.kh-file-btn { position: relative; cursor: pointer; }
.kh-sheet-body select.kh-input { width: 100%; }
.kh-sheet-body .kh-input:not(.kh-input--grow) { width: 100%; box-sizing: border-box; }
@media (min-width: 900px) { .kh-devs { grid-template-columns: repeat(auto-fill, minmax(520px, 1fr)); gap: 14px; } }
@media (max-width: 599px) { .kh-step span { font-size: 10px; } .kh-nav-item { font-size: 10.5px; } .kh-nav-icon { width: 34px; } }

/* 준비함: 파일 탭, 미리보기, 바뀐 줄 색 */
.kh-filetabs { display: flex; gap: 6px; flex-wrap: wrap; margin: 16px 0 8px; }
.kh-filetab { all: unset; box-sizing: border-box; height: 30px; padding: 0 12px; border-radius: 9px; border: 1px solid var(--ops-line); font-size: 12.5px; font-weight: 600; color: var(--ops-muted); cursor: pointer; max-width: 100%; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.kh-filetab[aria-pressed="true"] { border-color: var(--ops-beam); color: var(--ops-beam-ink); background: var(--ops-beam-soft); }
.kh-pre--file { margin-top: 0; max-height: 46vh; overflow: auto; font-size: 13.5px; line-height: 1.7; }
.kh-pre--code { font-family: "D2Coding", "Consolas", "SFMono-Regular", monospace; font-size: 12px; line-height: 1.55; white-space: pre; overflow-wrap: normal; }
.kh-diff { display: inline-block; min-width: 100%; }
.kh-diff--add { background: var(--ops-green-soft); color: var(--ops-green-ink); }
.kh-diff--del { background: var(--ops-red-soft); color: var(--ops-red-ink); }
.kh-diff--hunk { color: var(--kh-violet-ink); font-weight: 600; }
.kh-actions--tight { margin-top: 8px; gap: 6px; }
.kh-sum-opts { display: grid; gap: 8px; margin-top: 12px; }
.kh-sum-opt { display: flex; align-items: center; gap: 12px; width: 100%; padding: 12px 14px; border: 1px solid var(--ops-line); border-radius: 12px; background: var(--ops-panel); color: var(--ops-ink); font: inherit; text-align: left; cursor: pointer; }
.kh-sum-opt:hover:not(:disabled), .kh-sum-opt:focus-visible { border-color: var(--ops-beam); background: var(--ops-beam-soft); }
.kh-sum-opt:disabled { opacity: .45; cursor: default; }
.kh-sum-opt-name { flex: 1; min-width: 0; display: flex; flex-direction: column; font-size: 14px; font-weight: 600; }
.kh-sum-opt-sub { font-size: 12px; font-weight: 400; color: var(--ops-muted); }
.kh-sum-opt-n { flex: none; font-size: 14px; font-weight: 700; }
.kh-sum-lead { margin: 0; font-size: 14.5px; font-weight: 600; }
.kh-sum-sub { margin: 4px 0 0; font-size: 12.5px; }
.kh-sum-h { margin: 18px 0 6px; font-size: 12.5px; font-weight: 700; color: var(--ops-muted); }
.kh-sum-list { margin: 0; padding: 0; list-style: none; border: 1px solid var(--ops-line); border-radius: 12px; overflow: hidden; }
.kh-sum-list li + li { border-top: 1px solid var(--ops-line); }
.kh-sum-item { display: flex; flex-direction: column; gap: 2px; width: 100%; padding: 9px 12px; border: 0; background: var(--ops-panel); color: var(--ops-ink); font: inherit; text-align: left; cursor: pointer; }
.kh-sum-item:hover, .kh-sum-item:focus-visible { background: var(--ops-sunken); }
.kh-sum-item-top { display: flex; gap: 8px; align-items: baseline; font-size: 12px; color: var(--ops-muted); }
.kh-sum-item-top b { color: var(--ops-ink); font-weight: 600; }
.kh-sum-new { color: var(--ops-green-ink); font-weight: 600; }
.kh-sum-item-title { font-size: 13.5px; font-weight: 500; overflow-wrap: anywhere; }
.kh-sum-tags { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 3px; }
.kh-sum-text { margin: 0; padding-left: 18px; font-size: 13.5px; }
.kh-trip-img { display: block; width: 100%; height: auto; margin: 2px 0 12px; border: 1px solid var(--ops-line); border-radius: 10px; background: var(--ops-panel); }
.kh-trip-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 0 12px; }
.kh-check { display: flex; align-items: center; gap: 8px; margin-top: 12px; font-size: 13.5px; cursor: pointer; }
.kh-mact { margin-top: 16px; padding-top: 4px; border-top: 1px solid var(--line-light); }
.kh-mact-ask { margin-top: 12px; padding: 12px 14px; border: 1px solid var(--ops-amber-ink); border-radius: 12px; background: var(--ops-amber-soft); }
.kh-mact-ask p { margin: 0; font-size: 13.5px; line-height: 1.55; }
.kh-mact-head { margin: 0 0 10px; font-size: 13.5px; overflow-wrap: anywhere; }
.kh-audio { display: block; width: 100%; margin: 10px 0 4px; }
.kh-mfiles { margin-top: 12px; }
.kh-mfiles ul { list-style: none; margin: 6px 0 0; padding: 0; }
.kh-mfiles li { display: flex; align-items: center; justify-content: space-between; gap: 10px; padding: 7px 0; border-top: 1px solid var(--line); font-size: 13.5px; overflow-wrap: anywhere; }
.kh-mfiles li:first-child { border-top: 0; }
.kh-mf-acts { display: inline-flex; gap: 6px; flex-wrap: wrap; justify-content: flex-end; }
.kh-mfiles li.kh-mf-ai { display: block; border-top: 0; padding-top: 0; }
.kh-ai { margin: 12px 0 4px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 10px; background: var(--paper-alt); font-size: 14px; line-height: 1.55; }
.kh-ai--sm { margin: 0; padding: 6px 10px; font-size: 13px; }
.kh-ai p { margin: 4px 0; }
.kh-ai details summary { cursor: pointer; color: var(--accent); }
.kh-ai-h { margin: 10px 0 4px; font-size: 13.5px; }
.kh-ai-ul { margin: 2px 0 6px; padding-left: 18px; }
.kh-ai-t { width: 100%; border-collapse: collapse; margin: 4px 0 8px; font-size: 12.5px; }
.kh-ai-t td { border-top: 1px solid var(--line); padding: 4px 6px; vertical-align: top; overflow-wrap: anywhere; }
.kh-check input { width: 17px; height: 17px; accent-color: var(--ops-beam); }
.kh-trip-confirm { margin-top: 16px; padding: 12px 14px; border: 1px solid var(--ops-beam); border-radius: 12px; background: var(--ops-beam-soft); }
.kh-trip-pt { margin: 10px 0 0; padding: 0; border: 0; min-width: 0; }
.kh-trip-pt legend { padding: 0; font-size: 13px; font-weight: 700; }
.kh-check--addr { align-items: flex-start; margin-top: 6px; font-size: 13px; overflow-wrap: anywhere; }
.kh-check--addr input { flex: none; margin-top: 2px; }
.kh-sum-text li { margin: 2px 0; }
.kh-label { display: block; margin: 18px 0 6px; font-size: 12.5px; font-weight: 600; color: var(--ops-muted); }
.kh-textarea { box-sizing: border-box; width: 100%; padding: 10px 12px; border-radius: 11px; border: 1px solid var(--ops-line-strong); background: var(--ops-panel); color: var(--ops-ink); font: inherit; font-size: 14px; resize: vertical; }
.kh-textarea:focus { border-color: var(--ops-beam); outline: none; box-shadow: 0 0 0 3px var(--ops-beam-soft); }
.kh-sheet-body code { font-family: "Consolas", monospace; font-size: 12.5px; padding: 1px 5px; border-radius: 5px; background: var(--ops-sunken); }
.kh-appr[data-prep] { cursor: pointer; }
.kh-appr[data-prep]:hover { background: var(--ops-sunken); }

.kh-rec { position: fixed; left: 50%; top: 12px; transform: translateX(-50%); z-index: 55; display: flex; align-items: center; gap: 10px; max-width: calc(100vw - 24px); padding: 6px 8px 6px 14px; border-radius: 999px; border: 1px solid var(--ops-red); background: var(--ops-panel); color: var(--ops-ink); box-shadow: var(--ops-shadow); font-size: 13px; font-weight: 600; }
.kh-rec[hidden] { display: none; }
.kh-rec-dot { flex: none; width: 10px; height: 10px; border-radius: 50%; background: var(--ops-red); animation: kh-rec-blink 1.2s ease-in-out infinite; }
.kh-rec-text { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
@keyframes kh-rec-blink { 50% { opacity: .25; } }
@media (prefers-reduced-motion: reduce) { .kh-rec-dot { animation: none; } }
.kh-field { display: flex; flex-direction: column; gap: 5px; margin: 0 0 10px; }
.kh-field .kh-input { width: 100%; flex: none; }
.kh-meet-info { margin-top: 14px; padding: 14px; border: 1px solid var(--ops-line); border-radius: 14px; background: var(--ops-sunken); }
.kh-meet-info > .kh-soft { margin: 0 0 10px; }
.kh-rec-more { margin: 4px 0 10px; }
.kh-rec-more > summary { cursor: pointer; padding: 6px 0; color: var(--ops-muted); font-size: 13px; font-weight: 600; }
.kh-rec-more[open] > summary { margin-bottom: 8px; }
.kh-toast { position: fixed; left: 50%; bottom: calc(84px + env(safe-area-inset-bottom)); z-index: 60; padding: 10px 16px; border-radius: 12px; background: var(--ops-ink); color: var(--ops-panel); font-size: 13px; font-weight: 600; opacity: 0; transform: translate(-50%, 12px); transition: opacity .2s, transform .25s var(--kh-ease); pointer-events: none; }
.kh-toast.is-on { opacity: 1; transform: translate(-50%, 0); }

/* 폰: 칸과 글자를 조금 줄인다 */
@media (max-width: 599px) {
  .kh-lamps--home .kh-lamp { padding: 0 8px; gap: 5px; font-size: 11px; }
  .kh-lamps--home { gap: 4px; }
  .kh-lamps--home .kh-lamp b { font-size: 13px; }
  .kh-tile { padding: 10px 12px 8px; }
  .kh-tile-num { font-size: 24px; }
  .kh-tile-num small { font-size: 11px; }
  .kh-tile-row { height: 26px; font-size: 12px; }
  .kh-tile-row .kh-meta { display: none; }
  .kh-vtitle { font-size: 17px; }
  .kh-search { order: 9; max-width: none; flex-basis: 100%; }
  .kh-row { padding: 0 12px; gap: 10px; }
  .kh-cal-dow span { padding: 6px 4px; text-align: center; }
  .kh-cal-cell { align-items: center; padding: 3px 2px; }
  .kh-cal-evs { width: 100%; gap: 2px; }
  .kh-cal-ev { height: 5px; padding: 0; border-radius: 3px; font-size: 0; line-height: 0; }
  .kh-cal-ev--violet { background: var(--kh-violet); }
  .kh-cal-ev--amber { background: var(--ops-amber); }
  .kh-cal-ev--red { background: var(--ops-red); }
  .kh-cal-ev:not(.kh-cal-ev--violet):not(.kh-cal-ev--amber):not(.kh-cal-ev--red) { background: var(--ops-beam); }
  .kh-cal-more { position: static; font-size: 9.5px; }
  .kh { --kh-label: 128px; --kh-grow: 38px; }
  .kh-g-label { padding: 0 8px; font-size: 11.5px; gap: 5px; }
  .kh-g-label em { display: none; }
  .kh-g-row--task .kh-g-label { padding-left: 14px; }
  .kh-g-corner { padding: 0 8px; }
  .kh-appr { flex-direction: column; align-items: stretch; gap: 8px; }
  .kh-appr-actions { flex-direction: row; }
  .kh-appr-actions .kh-btn { flex: 1; }
  .kh-list--tall { --kh-row: 150px; }
}

/* 넓은 화면: 왼쪽 레일, 홈 3x2, 메일 나란히 보기, 시트는 오른쪽 */
@media (min-width: 900px) {
  .kh-app { grid-template-columns: 84px minmax(0, 1fr); grid-template-rows: auto minmax(0, 1fr); grid-template-areas: "nav top" "nav main"; }
  .kh-top { padding: 12px 24px; gap: 18px; }
  .kh-lamps--top { display: flex; flex: 0 1 auto; margin-left: auto; }
  .kh-lamps--top .kh-lamp { flex: none; }
  .kh-top-actions { margin-left: 0; }
  .kh-lamps--home { display: none; }
  .kh-nav { grid-template-columns: 1fr; grid-auto-rows: 64px; align-content: start; gap: 4px; padding: 14px 8px; border-top: 0; border-right: 1px solid var(--ops-line); }
  .kh-view { padding: 18px 24px 22px; gap: 14px; }
  .kh-home { grid-template-columns: 1.25fr 1fr 1fr; grid-template-rows: repeat(2, minmax(0, 1fr)); gap: 14px; }
  .kh-tile { padding: 16px 18px 12px; }
  .kh-tile-num { font-size: 34px; }
  .kh-legend { display: inline-flex; }
  .kh-split { grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); }
  .kh-reader { display: flex; }
  .kh-sheet { justify-content: flex-end; align-items: stretch; }
  .kh-sheet-panel { width: min(480px, 92vw); max-height: none; height: 100%; border-radius: 22px 0 0 22px; animation-name: kh-left; box-shadow: -16px 0 48px rgba(10, 16, 24, 0.2); }
  .kh-sheet-panel::before { display: none; }
  .kh-sheet-head { padding: 22px 60px 14px 26px; }
  .kh-sheet-body { padding: 18px 26px 26px; }
  .kh-toast { bottom: 28px; }
}
@media (min-width: 1400px) { .kh { --kh-label: 300px; } }
@media (prefers-reduced-motion: reduce) { .kh *, .kh *::before, .kh *::after { animation: none !important; transition: none !important; } }
"""


# 개발 산출물(요구사항 분석서·계획서·SW 설계문서·매뉴얼) HTML. scripts/doc_html.py 가 쓴다. 인쇄하면 A4.
DOC_CSS = r"""
.doc-body {
  --doc-ink: #18212c; --doc-muted: #5d6a7a; --doc-line: #dfe4ea; --doc-soft: #f4f6f9; --doc-accent: #2d5bff; --doc-accent-soft: #e8eeff; --doc-paper: #ffffff;
  --doc-font: "IBM Plex Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif;
  margin: 0; background: var(--doc-soft); color: var(--doc-ink); font-family: var(--doc-font); font-size: 15px; line-height: 1.75; word-break: keep-all;
}
.doc { max-width: 860px; margin: 32px auto; padding: 48px 56px; background: var(--doc-paper); border: 1px solid var(--doc-line); border-radius: 14px; }
.doc-head { border-bottom: 2px solid var(--doc-ink); padding-bottom: 14px; margin-bottom: 24px; }
.doc-head h1 { margin: 0; font-size: 28px; letter-spacing: -0.03em; line-height: 1.3; }
.doc-meta { margin: 6px 0 0; color: var(--doc-muted); font-size: 13px; }
.doc-audio { display: block; width: 100%; margin-top: 10px; }
.doc-toc { background: var(--doc-soft); border-radius: 10px; padding: 14px 22px; margin-bottom: 28px; }
.doc-toc h2 { margin: 0 0 6px; font-size: 14px; color: var(--doc-muted); }
.doc-toc ol { margin: 0; padding-left: 18px; columns: 2; column-gap: 28px; font-size: 13.5px; }
.doc-toc .toc-3 { margin-left: 14px; list-style: circle; }
.doc-toc a { color: var(--doc-ink); text-decoration: none; }
.doc-content h2 { font-size: 20px; margin: 34px 0 10px; padding-bottom: 6px; border-bottom: 1px solid var(--doc-line); letter-spacing: -0.02em; }
.doc-content h3 { font-size: 16.5px; margin: 24px 0 8px; }
.doc-content h4 { font-size: 15px; margin: 18px 0 6px; color: var(--doc-muted); }
.doc-content table { width: 100%; border-collapse: collapse; margin: 12px 0 18px; font-size: 13.5px; line-height: 1.55; }
.doc-content th, .doc-content td { border: 1px solid var(--doc-line); padding: 7px 10px; text-align: left; vertical-align: top; }
.doc-content th { background: var(--doc-soft); font-weight: 700; }
.doc-content code { font-family: Consolas, monospace; font-size: 13px; background: var(--doc-soft); padding: 1px 5px; border-radius: 4px; }
.doc-content pre { background: var(--doc-soft); border-radius: 8px; padding: 12px 14px; overflow-x: auto; font-size: 12.5px; line-height: 1.55; }
.doc-content pre code { background: none; padding: 0; }
.doc-content blockquote { margin: 12px 0; padding: 8px 14px; border-left: 3px solid var(--doc-accent); background: var(--doc-accent-soft); border-radius: 0 8px 8px 0; }
.doc-content li.sub { margin-left: 18px; list-style: circle; }
.doc-content a { color: var(--doc-accent); }
.doc-content .doc-fig { margin: 18px 0 22px; text-align: center; }
.doc-content .doc-fig svg, .doc-content .doc-fig img { display: block; max-width: 100%; height: auto; margin: 0 auto; border: 1px solid var(--doc-line); border-radius: 8px; background: var(--doc-paper); }
.doc-content .doc-fig figcaption { margin-top: 6px; font-size: 13px; color: var(--doc-muted); }
.doc-content .doc-fig-missing div { padding: 28px 16px; background: var(--doc-soft); border: 1px dashed var(--doc-line); border-radius: 8px; color: var(--doc-muted); font-size: 13px; }
@media print { .doc-body { background: var(--doc-paper); } .doc { border: 0; margin: 0; padding: 0; max-width: none; } @page { size: A4; margin: 18mm 16mm; } h2, h3 { break-after: avoid; } table, pre, .doc-fig { break-inside: avoid; } }
@media (max-width: 700px) { .doc { margin: 0; padding: 24px 18px; border-radius: 0; } .doc-toc ol { columns: 1; } }
"""

# 발표용 16:9 HTML (PPT 로 옮기기 좋은 구조: 슬라이드마다 section, 제목·요점·표·노트). 인쇄하면 한 장씩.
SLIDE_CSS = r"""
.slides-body {
  --sl-ink: #18212c; --sl-muted: #5d6a7a; --sl-line: #dfe4ea; --sl-soft: #f4f6f9; --sl-accent: #2d5bff; --sl-dark: #12343b; --sl-on-dark: #ffffff; --sl-paper: #ffffff;
  --sl-font: "IBM Plex Sans KR", "Malgun Gothic", "Apple SD Gothic Neo", system-ui, sans-serif;
  margin: 0; background: var(--sl-soft); color: var(--sl-ink); font-family: var(--sl-font); word-break: keep-all;
}
.slides { display: flex; flex-direction: column; align-items: center; gap: 28px; padding: 28px 16px 60px; }
.slide { position: relative; width: min(1100px, 100%); aspect-ratio: 16 / 9; background: var(--sl-paper); border-radius: 12px; border: 1px solid var(--sl-line); overflow: hidden; display: flex; flex-direction: column; container-type: inline-size; }
.slide-inner { flex: 1; padding: 5cqw 6cqw 2cqw; font-size: 2cqw; line-height: 1.55; overflow: hidden; }
.slide-inner h1 { font-size: 4.4cqw; margin: 0 0 1.4cqw; letter-spacing: -0.03em; line-height: 1.2; }
.slide-inner h2 { font-size: 3.2cqw; margin: 0 0 2cqw; letter-spacing: -0.02em; line-height: 1.25; padding-bottom: 1cqw; border-bottom: 0.3cqw solid var(--sl-accent); display: inline-block; }
.slide-inner h3 { font-size: 2.3cqw; margin: 1.6cqw 0 0.6cqw; }
.slide-inner ul, .slide-inner ol { margin: 0; padding-left: 3cqw; }
.slide-inner li { margin: 0.7cqw 0; }
.slide-inner li.sub { margin-left: 3cqw; font-size: 0.9em; color: var(--sl-muted); }
.slide-inner .doc-fig { margin: 1cqw 0 0; text-align: center; }
.slide-inner .doc-fig svg, .slide-inner .doc-fig img { max-width: 100%; max-height: 30cqw; height: auto; }
.slide-inner .doc-fig figcaption { font-size: 1.4cqw; color: var(--sl-muted); }
.slide-inner table { border-collapse: collapse; width: 100%; font-size: 1.6cqw; margin-top: 1cqw; }
.slide-inner th, .slide-inner td { border: 1px solid var(--sl-line); padding: 0.6cqw 1cqw; text-align: left; }
.slide-inner th { background: var(--sl-soft); }
.slide-inner p { margin: 0.6cqw 0; }
.slide-inner code { font-family: Consolas, monospace; font-size: 0.9em; background: var(--sl-soft); padding: 0 0.4cqw; border-radius: 0.3cqw; }
.slide--title { background: var(--sl-dark); color: var(--sl-on-dark); border-color: var(--sl-dark); }
.slide--title .slide-inner { display: flex; flex-direction: column; justify-content: center; padding: 6cqw 8cqw; }
.slide--title .slide-inner h1 { font-size: 5.4cqw; }
.slide--title .slide-inner p { font-size: 2.2cqw; opacity: 0.8; }
.slide-foot { display: flex; justify-content: space-between; padding: 1cqw 6cqw 1.6cqw; font-size: 1.2cqw; color: var(--sl-muted); }
.slide--title .slide-foot { color: var(--sl-on-dark); opacity: 0.6; }
.slide-notes { position: absolute; left: 0; right: 0; bottom: 100%; display: none; }
@media print { .slides-body { background: var(--sl-paper); } .slides { padding: 0; gap: 0; } .slide { width: 100%; border: 0; border-radius: 0; break-after: page; } @page { size: 13.333in 7.5in; margin: 0; } }
"""

def css_tag() -> str:
    """Return the design system CSS wrapped in a <style> tag."""
    return f"<style>\n{DESIGN_CSS}\n</style>"


def full_head(title: str, extra_css: str = "") -> str:
    """Return a complete <head> block with charset, viewport, design system, and optional extra CSS."""
    parts = [
        '<!doctype html>',
        '<html lang="ko">',
        '<head>',
        '  <meta charset="utf-8">',
        '  <meta name="viewport" content="width=device-width, initial-scale=1">',
        f'  <title>{title}</title>',
        f'  <style>\n{DESIGN_CSS}\n{extra_css}\n  </style>',
        '</head>',
    ]
    return "\n".join(parts)


# 킴스 허브·포털 글꼴: 계측 장비 같은 기술적 인상을 주는 IBM Plex Sans KR. 오프라인이면 맑은 고딕으로 떨어진다.
OPS_FONT_LINKS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=IBM+Plex+Sans+KR:wght@400;500;600;700&display=swap">'
)


def ops_head(title: str, extra_css: str = "") -> str:
    """킴스 허브·폰 포털용 <head>: 디자인 시스템 + OPS 글꼴."""
    return full_head(title, extra_css).replace("</head>", f"  {OPS_FONT_LINKS}\n</head>", 1)


def hub_head(title: str, extra_css: str = "") -> str:
    """킴스 허브·리포트 화면용 <head>: 디자인 시스템 + OPS 글꼴 + 밝기 전환 + 아이콘."""
    head = ops_head(title, HUB_CSS + extra_css)
    extra = f'  <script>{THEME_BOOT_JS}</script>\n  <link rel="icon" type="image/svg+xml" href="/hub/icon.svg">\n'
    return head.replace("</head>", extra + "</head>", 1)
