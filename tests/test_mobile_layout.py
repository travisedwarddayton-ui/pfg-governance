"""Verify the UI is usable on a phone, by measuring it rather than eyeballing it.

A layout is "mobile friendly" when four measurable things are true at every
width a real phone reports. This suite asserts them, per viewport, per tab, so a
regression shows up as a named failing check rather than as a customer holding
up their handset in a meeting.

  1. NO HORIZONTAL OVERFLOW. `documentElement.scrollWidth` must not exceed the
     viewport. Sideways scroll is the single most reported symptom, and it has
     one cause: some element is wider than the screen. The suite names the
     element, because "the page scrolls sideways" is not actionable and
     "<table> in #documents is 980px in a 360px viewport" is.

  2. TAP TARGETS >= 40px. Below roughly 44px CSS pixels a finger cannot reliably
     hit a control (Apple HIG 44pt, Material 48dp). We allow 40 because our
     buttons sit inside generously padded rows and 44 everywhere would force a
     visual redesign of the desktop view for no gain. Anything a thumb must hit
     to complete a task is measured.

  3. FORM CONTROLS >= 16px FONT. iOS Safari zooms the whole page when a control
     with a smaller font takes focus, and it does not zoom back out. The page is
     then wider than the screen, which reintroduces failure 1 by a different
     route.

  4. INTENTIONAL SCROLLERS ONLY. A wide table is legitimate; it must live in a
     container that scrolls itself. So an element wider than the viewport is a
     failure ONLY if no ancestor between it and <body> has overflow-x auto or
     scroll. That is what makes rule 1 enforceable without banning tables.

Runs against the live container over HTTP, like the other host side suites.
Exits non zero on any failure.

    /home/deathstar/.venvs/browser/bin/python tests/test_mobile_layout.py
    ... --base http://localhost:8123 --shots /tmp/pfg-mobile
"""
from __future__ import annotations

import argparse
import pathlib
import sys

from playwright.sync_api import sync_playwright

# Real reported widths, smallest first. 320 is the floor a phone can present
# (iPhone SE 1st gen, and any modern phone with display zoom on); 360 is the
# most common Android; 390 and 430 are current iPhones; 768 is tablet portrait,
# which is where the desktop layout is allowed to return.
VIEWPORTS = [
    ("320x568  iPhone SE / display zoom", 320, 568),
    ("360x740  common Android", 360, 740),
    ("390x844  iPhone 14/15", 390, 844),
    ("430x932  iPhone Pro Max", 430, 932),
    ("768x1024 tablet portrait", 768, 1024),
]

TABS = ["upload", "documents", "policies", "integrations", "audit"]

MIN_TAP = 40      # CSS px; see docstring
MIN_FONT = 16.0   # CSS px; iOS focus-zoom threshold

FAILS: list[str] = []


def check(label: str, ok: bool, note: str = "") -> None:
    print(f"  {'PASS' if ok else 'FAIL'}  {label}{(' — ' + note) if note else ''}")
    if not ok:
        FAILS.append(label)


# --------------------------------------------------------------------- probes
# Each probe runs in the page and returns plain data. Keeping the logic in JS
# means we measure what the browser actually laid out, not what the CSS implies.

OVERFLOW_JS = """
() => {
  // NOT window.innerWidth. Under mobile emulation Chrome reports the width the
  // page can be scrolled across, so on a broken page innerWidth IS the overflow
  // and every comparison against it silently passes. documentElement.clientWidth
  // is the layout viewport: the width the phone actually shows.
  const vw = document.documentElement.clientWidth;
  // An element is "contained" if something between it and the body scrolls
  // horizontally on purpose. That is the escape hatch for wide tables and
  // preformatted logs, and the reason this check can be strict.
  const contained = el => {
    for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) {
      const ox = getComputedStyle(p).overflowX;
      if (ox === 'auto' || ox === 'scroll') return true;
    }
    return false;
  };
  const offenders = [];
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    if (cs.position === 'fixed') continue;         // toasts/overlays measured separately
    const r = el.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    if (r.right <= vw + 1 && r.left >= -1) continue;
    if (contained(el)) continue;
    offenders.push({
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      cls: (el.className && el.className.toString().slice(0, 40)) || '',
      w: Math.round(r.width), left: Math.round(r.left), right: Math.round(r.right),
    });
  }
  return {
    vw,
    scrollWidth: document.documentElement.scrollWidth,
    bodyScrollWidth: document.body.scrollWidth,
    offenders: offenders.slice(0, 8),
  };
}
"""

TAP_JS = """
(minTap) => {
  const sel = 'button, a[href], input:not([type=hidden]), select, textarea, [onclick]';
  const bad = [];
  for (const el of document.querySelectorAll(sel)) {
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (r.width === 0 || r.height === 0) continue;
    // Rows and cells carry onclick for convenience; they are large by
    // definition and are not what a thumb aims at.
    if (['tr', 'td', 'div', 'section'].includes(el.tagName.toLowerCase())
        && r.height >= minTap) continue;
    if (r.height >= minTap && r.width >= minTap) continue;
    bad.push({
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      cls: (el.className && el.className.toString().slice(0, 30)) || '',
      label: (el.textContent || '').trim().slice(0, 24),
      w: Math.round(r.width), h: Math.round(r.height),
    });
  }
  return bad.slice(0, 10);
}
"""

FONT_JS = """
() => {
  const bad = [];
  for (const el of document.querySelectorAll('input:not([type=hidden]), select, textarea')) {
    // A control inside a hidden <section> still computes its own font-size, so
    // display:none on the element is not enough. getClientRects() is empty only
    // when the element is genuinely not rendered.
    if (!el.getClientRects().length) continue;
    const px = parseFloat(getComputedStyle(el).fontSize);
    if (px < 15.99) bad.push({tag: el.tagName.toLowerCase(), id: el.id || '', px});
  }
  return bad;
}
"""


def audit_page(page, label: str, vw: int, strict_tap: bool) -> None:
    """Measure one rendered state and record a check per rule."""
    o = page.evaluate(OVERFLOW_JS)
    vw = o["vw"]                      # what the browser laid out to, not what we asked for
    doc_ok = o["scrollWidth"] <= vw + 1
    names = ", ".join(
        f"{e['tag']}{('#' + e['id']) if e['id'] else ''}"
        f"{('.' + e['cls'].split()[0]) if e['cls'] else ''}={e['w']}px"
        for e in o["offenders"]
    )
    check(
        f"{label}: no horizontal overflow",
        doc_ok and not o["offenders"],
        f"scrollWidth={o['scrollWidth']} vw={vw}" + (f" | {names}" if names else ""),
    )

    if strict_tap:
        bad = page.evaluate(TAP_JS, MIN_TAP)
        detail = ", ".join(
            f"{b['tag']}{('#' + b['id']) if b['id'] else ''}"
            f"{('[' + b['label'] + ']') if b['label'] else ''} {b['w']}x{b['h']}"
            for b in bad
        )
        check(f"{label}: tap targets >= {MIN_TAP}px", not bad, detail)

    fonts = page.evaluate(FONT_JS)
    detail = ", ".join(f"{f['tag']}#{f['id']} {f['px']}px" for f in fonts)
    check(f"{label}: form fonts >= {MIN_FONT:.0f}px (no iOS focus zoom)", not fonts, detail)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://localhost:8123")
    ap.add_argument("--shots", default="", help="directory for screenshots")
    args = ap.parse_args()

    shots = pathlib.Path(args.shots) if args.shots else None
    if shots:
        shots.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, w, h in VIEWPORTS:
            print(f"\n{name}")
            ctx = browser.new_context(
                viewport={"width": w, "height": h},
                device_scale_factor=2,
                is_mobile=w < 768,
                has_touch=w < 768,
            )
            # Mark the tour as seen BEFORE the first script on the page runs.
            # Setting it after a load is too late: the boot IIFE has already
            # decided to open the tour, and every later measurement is then
            # taken through an overlay.
            ctx.add_init_script(
                "try{localStorage.setItem('pfg_intro_seen_v1','1')}catch(e){}"
            )
            page = ctx.new_page()

            # The tour, forced. It is the first thing a visitor sees, so it is
            # the first thing that has to fit.
            for step in (1, 2, 3):
                page.goto(f"{args.base}/#tour-{step}", wait_until="networkidle")
                page.wait_for_timeout(250)
                audit_page(page, f"tour step {step}", w, strict_tap=True)
                if shots:
                    page.screenshot(path=str(shots / f"{w}-tour{step}.png"), full_page=True)

            # Then every tab, tour dismissed the way a returning visitor has it.
            page.evaluate("() => closeIntro && closeIntro()")
            for tab in TABS:
                page.goto(f"{args.base}/#{tab}", wait_until="networkidle")
                page.wait_for_timeout(500)
                audit_page(page, f"#{tab}", w, strict_tap=True)
                if shots:
                    page.screenshot(path=str(shots / f"{w}-{tab}.png"), full_page=True)

            # The document detail panel only exists after a row is tapped, and
            # it is where the two column technical/entities split lives.
            page.goto(f"{args.base}/#documents", wait_until="networkidle")
            page.wait_for_timeout(600)
            page.evaluate("() => closeIntro && closeIntro()")
            row = page.locator("#docs tr").first
            if row.count() and row.get_attribute("onclick"):
                # dispatch_event, not click: on the broken layout the row sits
                # off screen and a real click cannot reach it, which would make
                # the suite fail to run precisely on the page it must measure.
                row.dispatch_event("click")
                page.wait_for_timeout(700)
                audit_page(page, "#documents detail open", w, strict_tap=False)
                if shots:
                    page.screenshot(path=str(shots / f"{w}-detail.png"), full_page=True)

            ctx.close()
        browser.close()

    print(f"\n{'ALL CHECKS PASSED' if not FAILS else str(len(FAILS)) + ' FAILED'}")
    for f in FAILS:
        print(f"  - {f}")
    return 1 if FAILS else 0


if __name__ == "__main__":
    sys.exit(main())
