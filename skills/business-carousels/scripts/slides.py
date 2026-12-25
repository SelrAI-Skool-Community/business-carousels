#!/usr/bin/env python3
"""The fixed steps of a business carousel, done the same way every time.

  slides.py sizes                                  platform sizes and slide limits
  slides.py render <plan.json> --out <folder>      type-led or photo-led slides, text fitted
  slides.py check <folder> --platform <name>       every image the right size, count and order
  slides.py finalise <image>... --project <folder> --name <slug> --platform <name>
                                                   approved files into final/, in posting order
  slides.py selftest                               render one test slide in a temporary folder

Python 3.9 or newer, standard library only, on Mac, Windows (py) and Linux. `render`
uses a Chrome, Edge, Chromium or Brave already on the computer, headless; it
installs nothing. Add --dry-run to render or finalise to see what would happen.

A plan for `render` (paths are relative to the plan file; only "headline" is required):

  {
    "platform": "instagram-portrait",
    "name": "drain tips",
    "brand": {"background": "#0B1F33", "accent": "#F5C518", "text": "#FFFFFF",
              "font_file": "fonts/Brand-Bold.ttf", "body_font_file": "fonts/Brand-Regular.ttf",
              "handle": "@harbourplumbing"},
    "slides": [
      {"headline": "Your drain keeps blocking. Here's why.", "highlight": "Here's why.", "image": "scene.jpg", "place": "bottom"},
      {"label": "Cause 1", "headline": "Tree roots in old clay pipes", "place": "center"},
      {"headline": "Want the checklist?", "support": "Comment DRAINS", "keyword": "DRAINS"}
    ]
  }

"place" is top, center or bottom. "highlight" is words in the headline to print in the
brand accent colour, usually the payoff. "keyword" is a comment word to box in the accent. Without a font file, "font" names an installed font.
The footer "handle" stays on one line inside the margins; one too long to fit fails the slide like other text.
Text is sized as large as fits and never below about 20 points (headline) or 12
points (other text) on a phone; a slide that cannot fit saves nothing and says so.
Files come out as 01-<name>.png, 02-<name>.png ... at the platform's exact size.
Running render or finalise again with the same inputs reports "unchanged" and writes nothing.
"""
import argparse
import base64
import filecmp
import html
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import time
import zlib
from pathlib import Path

PLATFORMS = {
    "instagram-portrait": (1080, 1350, 20, "Instagram feed carousel, 4:5"),
    "instagram-square": (1080, 1080, 20, "Instagram square, 1:1"),
    "instagram-tall": (1080, 1440, 20, "Instagram feed, 3:4"),
    "linkedin-portrait": (1080, 1350, 20, "LinkedIn image post, 4:5"),
    "linkedin-square": (1080, 1080, 20, "LinkedIn image post, 1:1"),
    "facebook-portrait": (1080, 1350, 10, "Facebook carousel, 4:5"),
    "facebook-square": (1080, 1080, 10, "Facebook carousel, 1:1"),
    "story": (1080, 1920, 20, "Story or reel, 9:16"),
}
# At 1080 pixels wide a feed slide shows about 390 points wide on a phone, so
# these floors keep text at about 20, 12 and 10 points there.
FLOOR = {"headline": 56, "support": 32, "label": 28}
BASE = {"headline": 112, "support": 42, "label": 34}
# The footer handle: 30 pixels, never below the label floor.
HANDLE_BASE, HANDLE_FLOOR = 30, FLOOR["label"]
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp"}
OTHER_TYPES = {".heic", ".heif", ".avif", ".gif", ".tif", ".tiff", ".bmp", ".svg", ".pdf"}


class Stop(Exception):
    """A plain message for the person; nothing more was changed."""


# ── Images ──────────────────────────────────────────────────────────────
def image_size(path):
    """(width, height) from a PNG, JPEG or WebP header, or None."""
    with open(path, "rb") as f:
        head = f.read(32)
        if head[:8] == b"\x89PNG\r\n\x1a\n":
            return struct.unpack(">II", head[16:24])
        if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
            kind = head[12:16]
            if kind == b"VP8X":
                w = int.from_bytes(head[24:27], "little") + 1
                h = int.from_bytes(head[27:30], "little") + 1
                return w, h
            if kind == b"VP8 ":
                f.seek(26)
                w, h = struct.unpack("<HH", f.read(4))
                return w & 0x3FFF, h & 0x3FFF
            if kind == b"VP8L":
                b = head[21:25]
                w = 1 + (((b[1] & 0x3F) << 8) | b[0])
                h = 1 + (((b[3] & 0x0F) << 10) | (b[2] << 2) | ((b[1] & 0xC0) >> 6))
                return w, h
            return None
        if head[:2] == b"\xff\xd8":
            f.seek(2)
            while True:
                marker = f.read(2)
                if len(marker) < 2 or marker[0] != 0xFF:
                    return None
                if marker[1] in (0xD8, 0x01) or 0xD0 <= marker[1] <= 0xD7:
                    continue
                length = struct.unpack(">H", f.read(2))[0]
                if marker[1] in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    h, w = struct.unpack(">xHH", f.read(5))
                    return w, h
                f.seek(length - 2, 1)
    return None


def whole_image(path):
    """True if the file holds its whole picture. An export or download that was cut
    off still has a header with the right size, so the size alone does not show it."""
    data = Path(path).read_bytes()
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        pos, pixels = 8, zlib.decompressobj()
        while pos + 12 <= len(data):
            length, kind = struct.unpack(">I4s", data[pos:pos + 8])
            if pos + 12 + length > len(data):
                return False
            if kind == b"IEND":
                return pixels.eof  # the pixel data unpacked right to its end
            if kind == b"IDAT":
                try:
                    pixels.decompress(data[pos + 8:pos + 8 + length], 1 << 26)
                except zlib.error:
                    return False
                if pixels.unconsumed_tail:  # far more pixels than a slide has
                    return False
            pos += 12 + length
        return False
    if data[:4] == b"RIFF":  # a WebP file starts with its own length
        return len(data) >= 8 + int.from_bytes(data[4:8], "little")
    pos = 2  # JPEG: step over the blocks before the picture data, which must reach its end mark
    while pos + 4 <= len(data) and data[pos] == 0xFF:
        mark = data[pos + 1]
        if mark == 0xDA:
            return data.find(b"\xff\xd9", pos) > 0
        if mark == 0xFF:
            pos += 1
        elif mark in (0xD8, 0x01) or 0xD0 <= mark <= 0xD7:
            pos += 2
        else:
            pos += 2 + struct.unpack(">H", data[pos + 2:pos + 4])[0]
    return False


def platform(name):
    if name not in PLATFORMS:
        raise Stop(f'Unknown platform "{name}". Use one of: {", ".join(PLATFORMS)}.')
    return PLATFORMS[name]


def check_images(paths, platform_name):
    """Problems with a set of slide images, as plain sentences. Empty means fine."""
    w, h, most, label = platform(platform_name)
    problems = []
    if not paths:
        return ["No slide images were given."]
    if len(paths) > most:
        problems.append(f"{label} takes at most {most} slides; there are {len(paths)}.")
    for p in paths:
        p = Path(p)
        if not p.is_file():
            problems.append(f"{p} is not there.")
            continue
        if p.suffix.lower() not in IMAGE_TYPES:
            problems.append(f"{p.name} is not a PNG, JPEG or WebP image.")
            continue
        try:
            size = image_size(p)
        except (struct.error, IndexError):  # the file stops part way through its header
            size = None
        if not size:
            problems.append(f"{p.name} cannot be read as an image.")
        elif size != (w, h):
            if size[0] * h == size[1] * w:
                problems.append(f"{p.name} is {size[0]}x{size[1]}: the right shape, but {label} wants {w}x{h}. Export it at that size.")
            else:
                problems.append(f"{p.name} is {size[0]}x{size[1]}, a different shape from {label} ({w}x{h}); the app would crop it. Remake or re-crop it.")
        elif not whole_image(p):
            problems.append(f"{p.name} is cut off: the file stops before the picture ends. Export or save it again.")
    return problems


def numbered(folder):
    """Images in a folder whose names start with a slide number, in posting order."""
    found = []
    for p in Path(folder).iterdir():
        m = re.match(r"^(\d{1,3})[-_ ]", p.name)
        if m and p.suffix.lower() in IMAGE_TYPES and p.is_file():
            found.append((int(m.group(1)), p.name, p))
    found.sort()
    return [p for _, _, p in found]


# ── Colour ──────────────────────────────────────────────────────────────
def _lum(hexcolour):
    rgb = [int(hexcolour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def is_hex(v):
    return isinstance(v, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", v) is not None


def readable_text(preferred, background):
    """The preferred text colour if it reads on the background, else black or white."""
    if is_hex(preferred) and contrast(preferred, background) >= 4.5:
        return preferred
    return "#FFFFFF" if contrast("#FFFFFF", background) >= contrast("#111111", background) else "#111111"


# ── Plans ───────────────────────────────────────────────────────────────
SLIDE_KEYS = {"headline", "support", "label", "image", "place", "keyword", "highlight", "note"}
# A letter or number of a language that puts spaces between words, to find a keyword as a whole word.
LETTER = "[0-9A-Za-z_\u00C0-\u024F]"
BRAND_KEYS = {"background", "text", "accent", "font", "font_file", "body_font", "body_font_file", "handle"}


def slug(text):
    s = re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")
    return s[:50] or "carousel"


def load_plan(path):
    try:
        raw = Path(path).read_text(encoding="utf-8-sig")
    except OSError as e:
        raise Stop(f"Cannot read the plan {path}: {e.strerror}.")
    try:
        plan = json.loads(raw)
    except json.JSONDecodeError as e:
        raise Stop(f"The plan {path} is not valid JSON (line {e.lineno}): {e.msg}.")
    return check_plan(plan, Path(path).parent)


def check_plan(plan, base=Path(".")):
    if not isinstance(plan, dict) or not isinstance(plan.get("slides"), list) or not plan["slides"]:
        raise Stop('The plan needs a "slides" list with at least one slide.')
    w, h, most, label = platform(plan.get("platform", "instagram-portrait"))
    errors, notes = [], []
    if len(plan["slides"]) > most:
        errors.append(f"{label} takes at most {most} slides; the plan has {len(plan['slides'])}.")
    brand = plan.get("brand") or {}
    for key in brand:
        if key not in BRAND_KEYS:
            notes.append(f'brand key "{key}" is not one the renderer reads.')
    for key in ("background", "text", "accent"):
        if key in brand and not is_hex(brand[key]):
            errors.append(f'brand "{key}" must be a colour like #1D4E89, not {brand[key]!r}.')
    for key in ("font", "body_font"):
        if brand.get(key) and not (isinstance(brand[key], str) and not _has_control(brand[key])):
            errors.append(f'brand "{key}" must be the plain name of an installed font, not {brand[key]!r}.')
    for key in ("font_file", "body_font_file"):
        if brand.get(key) and not (base / Path(os.path.expanduser(brand[key]))).is_file():
            errors.append(f"The font file {brand[key]} is not there.")
    for n, s in enumerate(plan["slides"], 1):
        if isinstance(s, dict):
            for key in [k for k in s if s[k] is None]:
                del s[key]  # null means the slide does not have that line
        if not isinstance(s, dict) or not str(s.get("headline", "")).strip():
            errors.append(f'Slide {n} needs a "headline".')
            continue
        for key in s:
            if key not in SLIDE_KEYS:
                notes.append(f'slide {n}: key "{key}" is not one the renderer reads.')
        wrong = [key for key in ("headline", "support", "label", "highlight", "keyword") if key in s and not isinstance(s[key], str)]
        if wrong:
            errors.append(f"Slide {n}: {', '.join(wrong)} must be words in quotes. Leave out a line the slide does not need.")
            continue
        if s.get("place", "bottom") not in ("top", "center", "bottom"):
            errors.append(f'Slide {n}: "place" is top, center or bottom.')
        if s.get("image") and not (base / Path(os.path.expanduser(s["image"]))).is_file():
            errors.append(f"Slide {n}: the image {s['image']} is not there.")
        if s.get("highlight") and s["highlight"].lower() not in s["headline"].lower():
            errors.append(f'Slide {n}: the highlight "{s["highlight"]}" is not in its headline.')
        if s.get("keyword") and not re.search(rf"(?<!{LETTER}){re.escape(s['keyword'])}(?!{LETTER})", s["headline"] + " " + s.get("support", ""), re.IGNORECASE):
            errors.append(f'Slide {n}: the keyword "{s["keyword"]}" is not in its headline or support line.')
        for key in ("headline", "support", "label"):
            if re.search("[–—]", str(s.get(key, ""))):
                notes.append(f"slide {n}: {key} has a long dash; a comma or full stop reads better.")
    if errors:
        raise Stop("The plan cannot render yet:\n" + "\n".join(f"  - {e}" for e in errors))
    plan["_notes"] = notes
    plan["_base"] = str(base)
    return plan


def _has_control(text):
    return any(ord(c) < 32 or 127 <= ord(c) < 160 for c in text)


def css_string(name):
    """A font name as a quoted CSS string that is also safe inside HTML.
    Anything but letters, digits, space, hyphen and underscore becomes a CSS hex escape,
    so quotes, backslashes and "</style>" cannot end the string, the rule or the page."""
    if not isinstance(name, str) or _has_control(name):
        raise Stop(f"The font name {name!r} has characters a font name cannot have.")
    return '"' + "".join(c if c.isascii() and (c.isalnum() or c in " -_") else f"\\{ord(c):x} " for c in name) + '"'


def _data_url(path):
    ext = path.suffix.lower().lstrip(".")
    mime = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png", "webp": "image/webp",
            "ttf": "font/ttf", "otf": "font/otf", "woff": "font/woff", "woff2": "font/woff2"}.get(ext, "application/octet-stream")
    return f"data:{mime};base64,{base64.b64encode(path.read_bytes()).decode()}"


FIT_JS = r"""
document.fonts.ready.then(() => {
  const el = document.getElementById('block');
  const safe = document.getElementById('safe').getBoundingClientRect();
  const wide = () => [...el.querySelectorAll('div')].some(d => d.scrollWidth > d.clientWidth + 1);
  const over = () => {
    const r = el.getBoundingClientRect();
    if (r.top < safe.top - 1 || r.bottom > safe.bottom + 1) return true;
    return wide();
  };
  const set = v => el.style.setProperty('--s', v);
  const min = parseFloat(el.dataset.min);
  let lo = min, hi = 1.15, result = 'ok';
  // One long word can need a smaller headline than the other text. It shrinks to its own floor, never past it.
  const wmin = parseFloat(el.dataset.wmin);
  set(lo);
  for (let w = 1; wide() && w > wmin;) { w = Math.max(wmin, w - 0.02); el.style.setProperty('--w', w); }
  set(hi);
  if (over()) {
    set(lo);
    if (over()) result = 'nofit';
    else { for (let i = 0; i < 14; i++) { const m = (lo + hi) / 2; set(m); if (over()) hi = m; else lo = m; } set(lo); }
  }
  // The footer handle stays on one line inside the side margins. It shrinks to its
  // floor if it must; past that the slide does not fit.
  const hd = document.getElementById('handle');
  if (hd && result === 'ok') {
    const hover = () => {
      const r = hd.getBoundingClientRect();
      return hd.scrollWidth > hd.clientWidth + 1 || r.left < safe.left - 1 || r.right > safe.right + 1;
    };
    const hset = v => hd.style.setProperty('--h', v);
    let hlo = parseFloat(hd.dataset.min), hhi = 1;
    hset(hhi);
    if (hover()) {
      hset(hlo);
      if (hover()) result = 'nohandle';
      else { for (let i = 0; i < 10; i++) { const m = (hlo + hhi) / 2; hset(m); if (hover()) hhi = m; else hlo = m; } hset(hlo); }
    }
  }
  // The dark layer over a photo reaches as far as the words do.
  const scrim = document.getElementById('scrim');
  if (scrim) {
    const box = el.getBoundingClientRect(), tall = document.body.clientHeight;
    const reach = scrim.dataset.place === 'top' ? box.bottom : tall - box.top;
    scrim.style.setProperty('--t', Math.max(tall * 0.45, reach + 20) + 'px');
  }
  const s = parseFloat(getComputedStyle(el).getPropertyValue('--s'));
  document.title = 'FIT ' + result + ' ' + s.toFixed(3);
  document.body.dataset.fit = result;
});
"""


def slide_html(plan, index):
    """One slide as a self-contained page at the platform's exact pixel size."""
    w, h, _, _ = platform(plan.get("platform", "instagram-portrait"))
    base = Path(plan["_base"])
    b = plan.get("brand") or {}
    s = plan["slides"][index]
    u = w / 1080
    bg = b.get("background", "#111111")
    accent = b.get("accent", "#F5C518")
    faces = []
    head_font, body_font = "system-ui, sans-serif", "system-ui, sans-serif"
    if b.get("font_file"):
        faces.append(f"@font-face {{ font-family: 'BrandHead'; src: url({_data_url(base / os.path.expanduser(b['font_file']))}); }}")
        head_font = "'BrandHead', sans-serif"
    elif b.get("font"):
        head_font = f"{css_string(b['font'])}, system-ui, sans-serif"
    if b.get("body_font_file"):
        faces.append(f"@font-face {{ font-family: 'BrandBody'; src: url({_data_url(base / os.path.expanduser(b['body_font_file']))}); }}")
        body_font = "'BrandBody', sans-serif"
    elif b.get("body_font"):
        body_font = f"{css_string(b['body_font'])}, system-ui, sans-serif"
    # The font stacks only go into style="..." attributes, so escape them for that too.
    head_font, body_font = html.escape(head_font, quote=True), html.escape(body_font, quote=True)
    place = s.get("place", "bottom")
    pad = round(72 * u)
    if s.get("image"):
        backdrop = f"background:#000 url({_data_url(base / os.path.expanduser(s['image']))}) center/cover;"
        # A scrim behind the text, so it reads on any photo.
        direction = {"top": "to bottom", "bottom": "to top", "center": "to top"}[place]
        strength = "0.82" if place != "center" else "0.6"
        foot = f", linear-gradient(to top, rgba(0,0,0,0.6) {round(110 * u)}px, rgba(0,0,0,0) {round(240 * u)}px)" if place == "top" and b.get("handle") else ""
        scrim = f'<div style="position:absolute;inset:0;background:linear-gradient({direction}, rgba(0,0,0,{strength}) 0%, rgba(0,0,0,0.6) var(--t,45%), rgba(0,0,0,0) calc(var(--t,45%) + 30%)){foot}" id="scrim" data-place="{place}"></div>' if place != "center" else '<div style="position:absolute;inset:0;background:rgba(0,0,0,0.6)"></div>'
        text = readable_text(b.get("text", "#FFFFFF"), "#1A1A1A")
        accent_text = accent if contrast(accent, "#1A1A1A") >= 3 else text
    else:
        backdrop = f"background:{bg};"
        scrim = ""
        text = readable_text(b.get("text"), bg)
        accent_text = accent if contrast(accent, bg) >= 3 else text

    def sized(kind, extra=""):
        size = f"{'var(--w, 1) * ' if kind == 'headline' else ''}{BASE[kind] * u:.1f}px"
        return f"font-size:calc(var(--s) * {size});{extra}"

    headline = html.escape(s["headline"])
    support = html.escape(s.get("support", ""))
    if s.get("highlight"):
        hl = re.compile(re.escape(html.escape(s["highlight"])), re.IGNORECASE)
        headline = hl.sub(lambda m: f'<span style="color:{accent_text}">{m.group(0)}</span>', headline, count=1)
    if s.get("keyword"):
        kw = html.escape(s["keyword"])
        box = (f'<span style="background:{accent};color:{readable_text("#111111", accent)};padding:0 0.18em;'
               f'border-radius:0.12em;box-decoration-break:clone;-webkit-box-decoration-break:clone">{{}}</span>')
        # Box the whole word as the person wrote it, never part of a word or a tag. The same capitals win.
        for flags in (0, re.IGNORECASE):
            pattern = re.compile(rf"(?<!{LETTER})(?<!&)(?<!&#){re.escape(kw)}(?!{LETTER})(?![^<>]*>)", flags)
            if pattern.search(headline) or pattern.search(support):
                headline, support = (pattern.sub(lambda m: box.format(m.group(0)), x, count=1) for x in (headline, support))
                break
    footer_h = round(110 * u) if b.get("handle") else pad
    justify = {"top": "flex-start", "center": "center", "bottom": "flex-end"}[place]
    least = max(FLOOR[k] / BASE[k] for k in ("headline", "support", "label"))
    smallest = min(FLOOR[k] / BASE[k] for k in ("headline", "support", "label"))
    # A short rule in the brand colour over every headline ties the set together.
    parts = [f'<div style="width:calc(var(--s) * {84*u:.1f}px);height:calc(var(--s) * {10*u:.1f}px);background:{accent};margin-bottom:calc(var(--s) * {34*u:.1f}px)"></div>']
    if s.get("label"):
        parts.append(f'<div style="{sized("label", f"font-family:{body_font};font-weight:700;letter-spacing:0.06em;text-transform:uppercase;color:{accent_text};margin-bottom:calc(var(--s) * {18*u:.1f}px)")}">{html.escape(s["label"])}</div>')
    parts.append(f'<div style="{sized("headline", f"font-family:{head_font};font-weight:800;line-height:1.02;letter-spacing:-0.01em;color:{text};overflow-wrap:normal;word-break:normal")}">{headline}</div>')
    if support:
        parts.append(f'<div style="{sized("support", f"font-family:{body_font};font-weight:500;line-height:1.35;color:{text};opacity:0.92;margin-top:calc(var(--s) * {26*u:.1f}px)")}">{support}</div>')
    handle = (f'<div id="handle" data-min="{HANDLE_FLOOR / HANDLE_BASE:.3f}" style="--h:1;position:absolute;left:{pad}px;right:{pad}px;bottom:{round(48*u)}px;'
              f'font-family:{body_font};font-weight:700;white-space:nowrap;overflow:hidden;'
              f'font-size:calc(var(--h) * {HANDLE_BASE * u:.1f}px);color:{text};opacity:0.9">{html.escape(b["handle"])}</div>') if b.get("handle") else ""
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>slide</title><style>
{"".join(faces)}
* {{ margin:0; padding:0; box-sizing:border-box; font-synthesis:none; }}
html, body {{ width:{w}px; height:{h}px; overflow:hidden; }}
body {{ position:relative; {backdrop} -webkit-font-smoothing:antialiased; }}
#safe {{ position:absolute; left:{pad}px; right:{pad}px; top:{pad}px; bottom:{footer_h}px; display:flex; flex-direction:column; justify-content:{justify}; }}
#block {{ --s:1; }}
</style></head><body>{scrim}
<div id="safe"><div id="block" data-min="{least:.3f}" data-wmin="{FLOOR["headline"] / BASE["headline"] / least:.3f}">{"".join(parts)}</div></div>
{handle}
<script>{FIT_JS}</script></body></html>""", smallest


# ── Browser ─────────────────────────────────────────────────────────────
def find_browser(env=os.environ, exists=os.path.isfile, which=shutil.which, system=sys.platform):
    if env.get("CAROUSEL_BROWSER"):
        return env["CAROUSEL_BROWSER"] if exists(env["CAROUSEL_BROWSER"]) else None
    if system == "darwin":
        apps = ["Google Chrome", "Microsoft Edge", "Chromium", "Brave Browser"]
        roots = ["/Applications", os.path.expanduser("~/Applications")]
        for root in roots:
            for app in apps:
                p = f"{root}/{app}.app/Contents/MacOS/{app}"
                if exists(p):
                    return p
    if system.startswith("win"):
        for root in (env.get("ProgramFiles"), env.get("ProgramFiles(x86)"), env.get("LOCALAPPDATA")):
            if not root:
                continue
            for rel in (r"Google\Chrome\Application\chrome.exe", r"Microsoft\Edge\Application\msedge.exe",
                        r"BraveSoftware\Brave-Browser\Application\brave.exe"):
                p = os.path.join(root, rel)
                if exists(p):
                    return p
    for name in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge", "brave-browser"):
        p = which(name)
        if p:
            return p
    return None


def browser_command(browser, profile, args):
    # The mock keychain and basic password store stop macOS asking for a keychain for the throwaway profile.
    # A slide is a local page, so the browser's own background calls (its updater and the like) are switched off.
    return [browser, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run", "--no-default-browser-check",
            "--use-mock-keychain", "--password-store=basic",
            "--disable-background-networking", "--disable-component-update", "--disable-sync",
            "--force-device-scale-factor=1", f"--user-data-dir={profile}", "--virtual-time-budget=4000", *args]


def _browser(browser, args, timeout=60):
    profile = tempfile.mkdtemp(prefix="slides-profile-")
    try:
        return subprocess.run(browser_command(browser, profile, args), capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def render(plan, out, browser=None, dry_run=False, log=print):
    w, h, _, label = platform(plan.get("platform", "instagram-portrait"))
    name = slug(plan.get("name", "carousel"))
    b_handle = (plan.get("brand") or {}).get("handle")
    out = Path(out)
    names = [f"{i + 1:02d}-{name}.png" for i in range(len(plan["slides"]))]
    for note in plan.get("_notes", []):
        log(f"  note: {note}")
    if dry_run:
        log(f"Would render {len(names)} slide(s) at {w}x{h} ({label}) into {out}:")
        for n in names:
            log(f"  {n}")
        return names
    browser = browser or find_browser()
    if not browser:
        raise Stop("No Chrome, Edge, Chromium or Brave found on this computer, so nothing was rendered. "
                   "Install one of them, or set CAROUSEL_BROWSER to its program file.")
    work = Path(tempfile.mkdtemp(prefix=f"slides-{name}-"))
    problems = []
    try:
        for i in range(len(names)):
            page, _ = slide_html(plan, i)
            src = work / f"{i + 1:02d}.html"
            src.write_text(page, encoding="utf-8")
            url = src.resolve().as_uri()
            dom = _browser(browser, ["--dump-dom", url])
            m = re.search(r"<title>FIT (\w+)", dom.stdout or "")
            if not m:
                raise Stop(f"The browser did not finish drawing slide {i + 1}: {(dom.stderr or '').strip()[:300]}")
            if m.group(1) == "nohandle":
                problems.append(f"Slide {i + 1}: the handle {b_handle!r} is too long to fit across the slide, even at the smallest size that reads on a phone. Use a shorter handle.")
                continue
            if m.group(1) != "ok":
                problems.append(f"Slide {i + 1}: the words do not fit even at the smallest size that reads on a phone. Cut words or split the slide.")
                continue
            shot = work / names[i]
            r = _browser(browser, [f"--window-size={w},{h}", f"--screenshot={shot}", url])
            if not shot.is_file():
                raise Stop(f"The browser did not save slide {i + 1}: {(r.stderr or '').strip()[:300]}")
            size = image_size(shot)
            if size != (w, h):
                raise Stop(f"Slide {i + 1} came out at {size}, not {w}x{h}. Nothing was saved.")
        if problems:
            raise Stop("Nothing was saved, because:\n" + "\n".join(f"  - {p}" for p in problems))
        out.mkdir(parents=True, exist_ok=True)
        current = earlier_files(out, name)
        if sorted(p.name for p in current) == sorted(names) and all(same_bytes(work / n, out / n) for n in names):
            log(f"Unchanged: the {len(names)} slide(s) in {out} are already exactly these. Nothing was written or moved.")
            return names
        blocked = [n for n in names if os.path.lexists(out / n) and not (out / n).is_file()]
        if blocked:
            raise Stop(f"Nothing was saved: {', '.join(blocked)} in {out} is not a slide image this script made, "
                       "so it was left alone. Move it, or render into another folder.")
        moved = set_aside(out, name)
        if moved:
            log(f"The earlier render of these slides is now in {moved}")
        for n in names:
            write_new(work / n, out / n)
        log(f"Saved {len(names)} slide(s), {w}x{h} each, in posting order, in {out}")
        return names
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def same_bytes(a, b):
    return filecmp.cmp(a, b, shallow=False)


def write_new(src, dest):
    """Copy src to dest, which must not exist yet: a complete copy in a temporary file of
    this run's own beside dest, then put in place by a step that never replaces anything."""
    dest = Path(dest)
    fd, tmp = tempfile.mkstemp(dir=dest.parent, prefix=f".{dest.name}.", suffix=".tmp")  # created new, unique
    try:
        with os.fdopen(fd, "wb") as f, open(src, "rb") as s:
            shutil.copyfileobj(s, f)
            f.flush()
            os.fsync(f.fileno())
        shutil.copystat(src, tmp)
        try:
            os.link(tmp, dest)  # fails if anything is at dest; never replaces it
        except FileExistsError:
            raise Stop(f"{dest} appeared while saving, so it was left alone and this slide was not saved.")
        except OSError:
            # A drive without hard links. Rename never replaces on Windows; elsewhere check first.
            if os.path.lexists(dest):
                raise Stop(f"{dest} appeared while saving, so it was left alone and this slide was not saved.")
            os.rename(tmp, dest)
    finally:
        try:
            os.unlink(tmp)  # only the temporary file this run created
        except FileNotFoundError:
            pass


def earlier_files(folder, name):
    """This carousel's numbered files in a folder, and nothing else."""
    pattern = re.compile(rf"^\d{{2}}-{re.escape(name)}\.png$")
    return sorted(p for p in Path(folder).iterdir() if p.is_file() and pattern.match(p.name))


def set_aside(folder, name):
    """Move this carousel's earlier numbered files into earlier/<time>/. Nothing else moves."""
    old = earlier_files(folder, name)
    if not old:
        return None
    dest = Path(folder) / "earlier" / _stamp()
    k = 2
    while dest.exists():
        dest = Path(folder) / "earlier" / f"{_stamp()}-{k}"
        k += 1
    dest.mkdir(parents=True)
    for p in old:
        p.rename(dest / p.name)
    return dest


def finalise(files, project, name, platform_name, dry_run=False, log=print):
    """Copy approved files, in the order given, to <project>/final/NN-<name>.<ext>.
    Earlier finals move to alternates/replaced-<time>/ first; nothing is overwritten.
    If final/ already holds exactly these files, nothing is written or moved."""
    problems = check_images(files, platform_name)
    if problems:
        raise Stop("Not finalised, because:\n" + "\n".join(f"  - {p}" for p in problems))
    final = Path(project) / "final"
    name = slug(name)
    targets = [final / f"{i + 1:02d}-{name}{Path(f).suffix.lower().replace('.jpeg', '.jpg')}" for i, f in enumerate(files)]
    sources = [Path(f).resolve() for f in files]
    if len(set(sources)) != len(sources):
        raise Stop("The same file is listed twice. Give each slide once, in posting order.")
    if any(s.parent == final.resolve() for s in sources):
        raise Stop(f"These files are already in {final}. Give the approved files from where they were made.")
    existing = sorted(p for p in final.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_TYPES) if final.is_dir() else []
    if sorted(existing) == sorted(targets) and all(same_bytes(s, t) for s, t in zip(sources, targets)):
        log(f"Unchanged: {final} already holds exactly these {len(targets)} slide(s). Nothing was written or moved.")
        return targets
    blocked = [t.name for t in targets if os.path.lexists(t) and not t.is_file()]
    if blocked:
        raise Stop(f"Not finalised: {', '.join(blocked)} in {final} is not a slide image, so it was left alone. "
                   "Move it, then finalise again.")
    aside = Path(project) / "alternates" / f"replaced-{_stamp()}"
    if dry_run:
        if existing:
            log(f"Would move {len(existing)} earlier final file(s) to {aside}")
        for s, t in zip(sources, targets):
            log(f"Would copy {s} to {t}")
        return targets
    if existing:
        k = 2
        while aside.exists():
            aside = Path(project) / "alternates" / f"replaced-{_stamp()}-{k}"
            k += 1
        aside.mkdir(parents=True)
        for p in existing:
            p.rename(aside / p.name)
        log(f"Moved the earlier final files ({', '.join(p.name for p in existing)}) to {aside}")
    final.mkdir(parents=True, exist_ok=True)
    for s, t in zip(sources, targets):
        write_new(s, t)
    log(f"{len(targets)} slide(s) in {final}, numbered in posting order:")
    for t in targets:
        log(f"  {t.name}")
    return targets


def main(argv=None):
    ap = argparse.ArgumentParser(prog="slides.py", description="The fixed steps of a business carousel.", allow_abbrev=False)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("sizes", allow_abbrev=False, help="platform sizes and slide limits")
    sub.add_parser("selftest", allow_abbrev=False, help="render one test slide in a temporary folder")
    r = sub.add_parser("render", allow_abbrev=False, help="render a plan's slides with text fitted")
    r.add_argument("plan")
    r.add_argument("--out", required=True)
    r.add_argument("--dry-run", action="store_true")
    c = sub.add_parser("check", allow_abbrev=False, help="check a folder of slide images")
    c.add_argument("folder")
    c.add_argument("--platform", required=True)
    f = sub.add_parser("finalise", allow_abbrev=False, help="copy approved slides into final/ in posting order")
    f.add_argument("images", nargs="+")
    f.add_argument("--project", required=True)
    f.add_argument("--name", required=True)
    f.add_argument("--platform", required=True)
    f.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    try:
        if args.cmd == "sizes":
            for key, (w, h, most, label) in PLATFORMS.items():
                print(f"{key:20} {w}x{h}  {label}, up to {most} slides")
            print("A cover or single image: use the same size, one slide.")
        elif args.cmd == "selftest":
            browser = find_browser()
            if not browser:
                raise Stop("No Chrome, Edge, Chromium or Brave found, so render cannot draw slides here. "
                           "Everything else works; slides from an image tool can still be checked and finalised.")
            with tempfile.TemporaryDirectory() as tmp:
                plan = check_plan({"name": "test", "slides": [{"headline": "Test slide", "support": "If you can read this, rendering works."}]}, Path(tmp))
                names = render(plan, Path(tmp) / "out", browser=browser, log=lambda *_: None)
                size = image_size(Path(tmp) / "out" / names[0])
            print(f"ok: rendered a {size[0]}x{size[1]} test slide with {browser}")
        elif args.cmd == "render":
            plan = load_plan(args.plan)
            render(plan, args.out, dry_run=args.dry_run)
        elif args.cmd == "check":
            folder = Path(args.folder)
            if not folder.is_dir():
                raise Stop(f"{folder} is not a folder.")
            files = numbered(folder)
            problems = check_images(files, args.platform)
            loose = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_TYPES and p not in files and not p.name.startswith("."))
            if loose:
                problems.append(f"Not checked, because the name does not start with a slide number like 03-: {', '.join(loose)}. Rename or move them, then check again.")
            numbers = [int(re.match(r"\d+", p.name).group()) for p in files]
            if len(set(numbers)) != len(numbers):
                problems.append("Two slides share a number, so the posting order is not clear. Give each slide its own number.")
            # A numbered file of another kind is a slide nobody checked, unless that number has a checked slide.
            other = [(p.name, re.match(r"(\d{1,3})[-_ .]", p.name)) for p in sorted(folder.iterdir()) if p.is_file() and p.suffix.lower() in OTHER_TYPES]
            other = [name for name, m in other if m and int(m.group(1)) not in numbers]
            if other:
                problems.append(f"Not checked, because it is not a PNG, JPEG or WebP image: {', '.join(other)}. Export it as one of those, then check again.")
            if problems:
                print("Not ready to post:")
                for p in problems:
                    print(f"  - {p}")
                return 1
            w, h, _, label = PLATFORMS[args.platform]
            print(f"{len(files)} slide(s), all {w}x{h} ({label}), in this order:")
            for p in files:
                print(f"  {p.name}")
        elif args.cmd == "finalise":
            finalise(args.images, args.project, args.name, args.platform, dry_run=args.dry_run)
    except Stop as e:
        print(str(e), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):  # Windows can't print every letter or emoji unless told to
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
