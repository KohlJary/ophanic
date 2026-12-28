"""Render a page in headless Chromium and measure it.

Two ways in, tried in order:
  1. Playwright for Python, if it's importable (`pip install 'ophanic[see]'`), with its
     own Chromium or, failing that, the system's.
  2. The system's Chromium or Chrome, driven over the DevTools protocol by the tiny
     standard-library client in cdp.py. No pip install at all; this is what makes
     `see` work from the plugin's vendored copy.
If neither is there, BrowserMissing carries one line saying what to install.
"""
from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

NEED_BROWSER = ("ophanic see needs a headless browser: install Chromium or Chrome (or set OPHANIC_CHROMIUM), "
                "or `pip install 'ophanic[see]' && playwright install chromium`.")


class BrowserMissing(RuntimeError):
    pass


# One function, run in the page. Picks the components, measures them, and gathers the
# raw material for the notices. Returns plain JSON.
GATHER = r"""(opts) => {
  const vw = window.innerWidth, vh = window.innerHeight;
  const de = document.documentElement, body = document.body || de;
  const sw = Math.max(de.scrollWidth, body.scrollWidth);
  const sh = Math.max(de.scrollHeight, body.scrollHeight, vh);
  const sx = window.scrollX, sy = window.scrollY;
  const LAND = 'header,nav,main,aside,footer,section,article,form,dialog,[role],[id],table';
  const SKIP_ROLES = new Set(['presentation', 'none', 'img', 'button', 'link', 'menuitem', 'option', 'tab', 'checkbox', 'radio', 'switch']);
  const SKIP_TAGS = new Set(['SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT', 'SVG', 'svg', 'HEAD', 'META', 'LINK']);

  function visible(el, r) {
    const cv = el.checkVisibility ? el.checkVisibility({checkOpacity: true, checkVisibilityCSS: true}) : true;
    return cv && r.width > 0 && r.height > 0 && r.right + sx > 0 && r.bottom + sy > 0;
  }
  function nameOf(el) {
    if (el.hasAttribute('data-c')) return el.getAttribute('data-c');
    if (el.id) return el.id;
    const role = el.getAttribute('role');
    let n = el.tagName.toLowerCase();
    const cls = (el.getAttribute('class') || '').trim().split(/\s+/).filter(Boolean)[0];
    if (cls) n += '.' + cls;
    else if (role) n += '[' + role + ']';
    return n;
  }
  function textOf(el, n) {
    const t = (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
    return t.length > n ? t.slice(0, n - 1) + '…' : t;
  }

  let mode, chosen = [];
  if (opts.select && opts.select.length) {
    mode = 'select';
    const seen = new Set();
    for (const el of document.querySelectorAll(opts.select)) if (!seen.has(el)) { seen.add(el); chosen.push(el); }
  } else if (document.querySelector('[data-c]')) {
    mode = 'data-c';
    chosen = Array.from(document.querySelectorAll('[data-c]'));
  } else {
    mode = 'heuristic';
    const big = 0.04 * vw * vh, some = 0.003 * vw * vh;
    function isCandidate(el, r) {
      if (SKIP_TAGS.has(el.tagName)) return false;
      const role = el.getAttribute('role');
      const area = r.width * r.height;
      if (el.matches(LAND)) {
        if (role && SKIP_ROLES.has(role) && !el.matches('header,nav,main,aside,footer,section,article,form,dialog,table')) return false;
        if (el.matches('[id],[role]') && !el.matches('header,nav,main,aside,footer,section,article,form,dialog,table'))
          return area >= some || (area === 0 && getComputedStyle(el).display === 'none');
        return true;
      }
      const d = getComputedStyle(el).display;
      return area >= big && !d.startsWith('inline') && d !== 'contents';
    }
    function walk(el, parentBox, depth) {
      for (const ch of el.children) {
        if (SKIP_TAGS.has(ch.tagName)) continue;
        const r = ch.getBoundingClientRect();
        const same = parentBox && Math.abs(r.left - parentBox.left) <= 2 && Math.abs(r.right - parentBox.right) <= 2
          && Math.abs(r.top - parentBox.top) <= 2 && Math.abs(r.bottom - parentBox.bottom) <= 2;
        if (!same && isCandidate(ch, r) && chosen.length < opts.limit) {
          chosen.push(ch);
          if (depth + 1 < opts.depth) walk(ch, r, depth + 1);
        } else {
          walk(ch, same ? parentBox : parentBox, depth);
        }
      }
    }
    walk(document.body || de, null, 0);
  }
  const index = new Map(chosen.map((el, i) => [el, i]));
  function parentIdx(el) {
    for (let p = el.parentElement; p; p = p.parentElement) if (index.has(p)) return index.get(p);
    return -1;
  }
  const els = chosen.map((el) => {
    const r = el.getBoundingClientRect();
    const pos = getComputedStyle(el).position;
    const leaf = !chosen.some((o) => o !== el && el.contains(o));
    const contents = getComputedStyle(el).display === 'contents';
    return {name: nameOf(el), l: r.left + sx, t: r.top + sy, r: r.right + sx, b: r.bottom + sy,
            vis: !contents && visible(el, r), parent: parentIdx(el),
            pos: (pos === 'fixed' || pos === 'sticky') ? pos : '', contents: contents,
            leaf: leaf, text: leaf ? textOf(el, 32) : ''};
  });
  function ownerIdx(node) {
    for (let p = node; p; p = p.parentElement) if (index.has(p)) return index.get(p);
    return -1;
  }

  // text that overflows its box
  const overflow = [];
  const walker = document.createTreeWalker(body, NodeFilter.SHOW_TEXT);
  const textParents = new Set();
  for (let n = walker.nextNode(); n; n = walker.nextNode()) {
    if (n.textContent.trim() && n.parentElement) textParents.add(n.parentElement);
  }
  for (const el of textParents) {
    if (overflow.length >= 8) break;
    const cs = getComputedStyle(el);
    if (cs.display.startsWith('inline') || cs.overflowX === 'auto' || cs.overflowX === 'scroll') continue;
    if (SKIP_TAGS.has(el.tagName)) continue;
    const r = el.getBoundingClientRect();
    if (!visible(el, r)) continue;
    const by = el.scrollWidth - el.clientWidth;
    if (el.clientWidth > 0 && by > 1) overflow.push({el: ownerIdx(el), text: textOf(el, 40), by: Math.round(by)});
  }

  // visible text that no component covers (only when components were named for us)
  const untagged = [];
  if (mode !== 'heuristic') {
    const blocks = new Set();
    for (const el of textParents) {
      if (ownerIdx(el) !== -1 || SKIP_TAGS.has(el.tagName) || el.closest('head')) continue;
      let b = el;
      while (b.parentElement && b.parentElement !== body && getComputedStyle(b).display.startsWith('inline')) b = b.parentElement;
      blocks.add(b);
    }
    for (const b of blocks) {
      if (untagged.length >= 6) break;
      if ([...blocks].some((o) => o !== b && o.contains(b))) continue;
      const r = b.getBoundingClientRect();
      if (!visible(b, r)) continue;
      const t = textOf(b, 40);
      if (t) untagged.push({text: t, l: r.left + sx, t: r.top + sy, r: r.right + sx, b: r.bottom + sy});
    }
  }

  // an empty state ("No conversations") showing beside real items
  const empty = [];
  const EMPTY = /^(no\s+\w+|nothing\b|empty\b|0\s+(results|items)|you have no\b|there are no\b)/i;
  for (const el of textParents) {
    if (empty.length >= 4) break;
    const t = textOf(el, 60);
    if (!t || t.length > 60 || !EMPTY.test(t)) continue;
    const r = el.getBoundingClientRect();
    if (!visible(el, r)) continue;
    const shown = (c) => visible(c, c.getBoundingClientRect()) && (c.innerText || '').trim();
    let items = 0;
    // real items beside it: repeated siblings (same tag and class), or a list close by
    for (let me = el, k = 0; me.parentElement && k < 2 && !items; me = me.parentElement, k++) {
      const sib = Array.from(me.parentElement.children).filter((c) => c !== me && !c.contains(el));
      const sig = (c) => c.tagName + '.' + (c.getAttribute('class') || '').split(/\s+/)[0];
      const counts = {};
      for (const c of sib) if (shown(c)) counts[sig(c)] = (counts[sig(c)] || 0) + 1;
      items = Math.max(0, ...Object.values(counts).filter((n) => n >= 2));
      for (const list of me.parentElement.querySelectorAll('ul,ol,[role=list],tbody')) {
        if (list.contains(el)) continue;
        items = Math.max(items, Array.from(list.children).filter(shown).length);
      }
    }
    if (items > 0) empty.push({el: ownerIdx(el), text: t, items: items});
  }
  return {vw, vh, sw, sh, mode, els, overflow, untagged, empty};
}"""

SETTLE = "() => new Promise((r) => requestAnimationFrame(() => setTimeout(r, 250)))"


def viewport_height(width: int) -> int:
    if width >= 900:
        return 800
    if width >= 600:
        return 1024
    return 844


def to_url(target: str) -> str:
    if "://" in target or target.startswith(("about:", "data:")):
        return target
    p = Path(target)
    if not p.exists():
        raise FileNotFoundError(target)
    return p.resolve().as_uri()


def find_chromium() -> str | None:
    env = os.environ.get("OPHANIC_CHROMIUM")
    if env:
        return env if (os.path.isfile(env) or shutil.which(env)) else None
    for name in ("chromium", "chromium-browser", "google-chrome", "google-chrome-stable", "chrome",
                 "microsoft-edge", "brave-browser"):
        p = shutil.which(name)
        if p:
            return p
    mac = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    return mac if os.path.isfile(mac) else None


def playwright_available() -> bool:
    try:
        import playwright.sync_api  # noqa: F401
    except Exception:
        return False
    return True


def available(backend: str = "auto") -> str | None:
    """Which backend would run, or None."""
    if backend in ("auto", "playwright") and playwright_available():
        return "playwright"
    if backend in ("auto", "cdp") and find_chromium():
        return "cdp"
    return None


def _opts(select: str | None, depth: int) -> dict:
    return {"select": select or "", "depth": depth, "limit": 120}


def capture_all(target: str, widths: list[int], states: list[tuple[str, str]], select: str | None = None,
                depth: int = 3, backend: str = "auto", timeout: float = 30.0) -> tuple[str, list[tuple[str, int, dict]]]:
    """Render target at each width in each state. Returns (backend, [(state, width, raw)]).
    The first state is always 'initial' (the page as it loads)."""
    url = to_url(target)
    which = available(backend)
    if which is None:
        raise BrowserMissing(NEED_BROWSER)
    plan = [("initial", "")] + list(states)
    if which == "playwright":
        try:
            return "playwright", _run_playwright(url, widths, plan, _opts(select, depth), timeout)
        except BrowserMissing:
            if backend == "playwright" or not find_chromium():
                raise
    return "cdp", _run_cdp(url, widths, plan, _opts(select, depth), timeout)


def _state_js(js: str) -> str:
    return "async () => {\n" + js + "\n}"


def _run_playwright(url, widths, plan, opts, timeout):
    from playwright.sync_api import sync_playwright, Error as PWError
    out = []
    with sync_playwright() as p:
        try:
            br = p.chromium.launch()
        except PWError:
            exe = find_chromium()
            if not exe:
                raise BrowserMissing(NEED_BROWSER)
            try:
                br = p.chromium.launch(executable_path=exe)
            except PWError as e:
                raise BrowserMissing(NEED_BROWSER) from e
        try:
            for state, js in plan:
                for w in widths:
                    page = br.new_page(viewport={"width": w, "height": viewport_height(w)})
                    page.set_default_timeout(timeout * 1000)
                    page.goto(url, wait_until="load")
                    page.evaluate("() => document.fonts && document.fonts.ready")
                    if js:
                        page.evaluate(_state_js(js))
                    page.evaluate(SETTLE)
                    out.append((state, w, page.evaluate(GATHER, opts)))
                    page.close()
        finally:
            br.close()
    return out


def _run_cdp(url, widths, plan, opts, timeout):
    from .cdp import BrowserWontStart, Chromium, CDPError, PageError
    exe = find_chromium()
    if not exe:
        raise BrowserMissing(NEED_BROWSER)
    out = []
    try:
        with Chromium(exe, timeout=timeout) as cr:
            page = cr.new_page()
            for state, js in plan:
                for w in widths:
                    page.set_viewport(w, viewport_height(w))
                    page.goto(url)
                    page.evaluate("document.fonts ? document.fonts.ready.then(() => true) : true")
                    if js:
                        page.evaluate(f"({_state_js(js)})()")
                    page.evaluate(f"({SETTLE})()")
                    out.append((state, w, page.evaluate(f"({GATHER})({json.dumps(opts)})")))
    except PageError as e:
        raise RuntimeError(f"in the page: {e}") from e
    except BrowserWontStart as e:
        raise BrowserMissing(f"ophanic see: {e}") from e
    except CDPError as e:
        raise BrowserMissing(f"{NEED_BROWSER} ({e})") from e
    return out


def parse_state(spec: str) -> tuple[str, str]:
    if "=" not in spec:
        raise ValueError(f"--state takes NAME=JS, got {spec!r}")
    name, js = spec.split("=", 1)
    name = name.strip()
    if not name or not js.strip():
        raise ValueError(f"--state takes NAME=JS, got {spec!r}")
    return name, js

