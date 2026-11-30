#!/usr/bin/env python3
"""Build a client gate page (one self-contained HTML file) from a SPEC json.

    python3 gatepage.py SPEC.json --out page.html [--max-px 1400]

The page is meant to be published as a claude.ai artifact. The last line printed on
stdout is the capabilities JSON the publisher must declare:

    {"db": {}, "user": {}, "comments": {}}

Everything else (warnings, sizes) goes to stderr.

SPEC (json). Paths are relative to the SPEC file.
  gateId      str, required   db document id -> gates/<gateId>  (letters digits _ - . ~ : @ +)
  title       str, required   page <title> and heading (2-4 words reads best)
  project     str             eyebrow text
  stage       str             eyebrow text
  round       int|str         eyebrow "Round N" (wording from strings)
  lang        str             picks strings/<lang>.json (default "en"; unknown -> en, with a warning)
  strings     {key: text}     overrides single UI strings; an empty or missing string hides its element
  intro       str             short paragraph under the heading
  revisions   [{rev, date, text}]   revision log; cards show "Rev N" via card.rev
  compare     [{label, image}]  pinned strip: approved version, client's last pick
  sections    optional when questions exist (a questions-only form page)
              [{title, hint, pick: "one"|"many"|"each" (default each),
                boxes: [{k, label, tone}]   (each only; default keep/maybe/drop from strings;
                                             tone = good|warn|bad|accent)
                cards: [{id, label, images:[path], caption, proposed: bool, proposedWhy, rev}]}]
  questions   [{id, type: "single"|"multi"|"text", label, hint, options: [{k, label}],
                proposed: option key (single) | [keys] (multi) | suggested text (text),
                proposedWhy: str}]   proposal is badged, with a "Take" button; never pre-selected
  decision    {boxes: [{k, label, tone}]}   default keys approve / changes (labels from strings)

A proposed card is flagged (badge + why) and never pre-selected.

db doc gates/<gateId> (written on every click and, debounced, every keystroke):
  {choices: {<cardId>: <box key> | true,  "s<sectionIndex>": <cardId> (pick "one")},
   notes: {<cardId>: text}, answers: {<qid>: key | [keys] | text},
   decision: <box key>, decisionNote: text, done: bool, at: ISO time}

Send to Claude marks done:true, saves, then (if the comments capability can) sends a one-line
summary to Claude; otherwise the page tells the client to say "gate answered" in chat.
"""
import argparse, base64, html, io, json, mimetypes, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATE = os.path.join(HERE, "templates", "gate-page.html")
STRINGS_DIR = os.path.join(HERE, "strings")
CAPABILITIES = {"db": {}, "user": {}, "comments": {}}
SIZE_WARN = 12 * 1024 * 1024
ID_RE = re.compile(r"^[A-Za-z0-9_\-.~:@+]{1,200}$")


class SpecError(Exception):
    pass


def warn(msg):
    print("warning: " + msg, file=sys.stderr)


def json_for_script(obj):
    """JSON safe inside <script type="application/json">: every < becomes \\u003c."""
    return json.dumps(obj, ensure_ascii=False).replace("<", "\\u003c")


def load_strings(lang, overrides):
    with open(os.path.join(STRINGS_DIR, "en.json"), encoding="utf-8") as f:
        merged = json.load(f)
    if lang and lang != "en":
        path = os.path.join(STRINGS_DIR, os.path.basename(lang) + ".json")
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                merged.update(json.load(f))
        else:
            warn("no strings file for lang %r, using en" % lang)
    for k, v in (overrides or {}).items():
        merged[k] = v
    return merged


def validate(spec):
    for key in ("gateId", "title"):
        if not isinstance(spec.get(key), str) or not spec[key].strip():
            raise SpecError("spec.%s is required" % key)
    if not ID_RE.match(spec["gateId"]):
        raise SpecError("gateId may only use letters, digits and _ - . ~ : @ +")
    secs = spec.get("sections")
    if secs is None:
        secs = spec["sections"] = []
    if not isinstance(secs, list):
        raise SpecError("spec.sections must be a list")
    if not secs and not (isinstance(spec.get("questions"), list) and spec["questions"]):
        raise SpecError("spec needs at least one section or one question")
    seen = set()
    for i, sec in enumerate(secs):
        sec.setdefault("pick", "each")
        if sec["pick"] not in ("one", "many", "each"):
            raise SpecError("sections[%d].pick must be one, many or each" % i)
        for c in sec.get("cards", []):
            cid = c.get("id")
            if not isinstance(cid, str) or not cid:
                raise SpecError("every card needs an id (section %d)" % i)
            if cid in seen:
                raise SpecError("duplicate card id %r" % cid)
            seen.add(cid)
    for q in spec.get("questions", []):
        if q.get("type") not in ("single", "multi", "text"):
            raise SpecError("question %r: type must be single, multi or text" % q.get("id"))
        if not q.get("id") or q["id"] in seen:
            raise SpecError("question ids must be unique and not clash with card ids")
        seen.add(q["id"])
    return spec


def image_paths(spec):
    paths = []
    for c in spec.get("compare", []) or []:
        paths.append(c.get("image"))
    for sec in spec.get("sections") or []:
        for c in sec.get("cards", []):
            paths.extend(c.get("images", []) or [])
    out = []
    for p in paths:
        if not isinstance(p, str) or not p:
            raise SpecError("an image path is missing")
        if p not in out:
            out.append(p)
    return out


def to_data_uri(path, max_px):
    mime = mimetypes.guess_type(path)[0] or ""
    with open(path, "rb") as f:
        raw = f.read()
    if mime == "image/svg+xml" or not mime.startswith("image/"):
        if mime != "image/svg+xml":
            raise SpecError("unsupported image type: " + path)
        return "data:image/svg+xml;base64," + base64.b64encode(raw).decode("ascii")
    try:
        from PIL import Image
    except ImportError:
        warn("Pillow not installed, embedding %s without downscaling" % path)
        return "data:%s;base64,%s" % (mime, base64.b64encode(raw).decode("ascii"))
    im = Image.open(io.BytesIO(raw))
    im.load()
    if max(im.size) > max_px:
        scale = max_px / float(max(im.size))
        im = im.resize((max(1, round(im.width * scale)), max(1, round(im.height * scale))), Image.LANCZOS)
    has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    buf = io.BytesIO()
    if has_alpha or mime == "image/png":
        im.save(buf, "PNG", optimize=True)
        out_mime = "image/png"
        if not has_alpha and buf.tell() > 400 * 1024:
            buf = io.BytesIO()
            im.convert("RGB").save(buf, "JPEG", quality=88, optimize=True)
            out_mime = "image/jpeg"
    else:
        im.convert("RGB").save(buf, "JPEG", quality=88, optimize=True)
        out_mime = "image/jpeg"
    return "data:%s;base64,%s" % (out_mime, base64.b64encode(buf.getvalue()).decode("ascii"))


def build(spec_path, out_path, max_px=1400):
    with open(spec_path, encoding="utf-8") as f:
        spec = validate(json.load(f))
    base = os.path.dirname(os.path.abspath(spec_path))
    images = {}
    for p in image_paths(spec):
        full = p if os.path.isabs(p) else os.path.join(base, p)
        if not os.path.isfile(full):
            raise SpecError("image not found: " + p)
        images[p] = to_data_uri(full, max_px)
    spec = dict(spec)
    spec["strings"] = load_strings(spec.get("lang", "en"), spec.get("strings"))
    with open(TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    page = (tpl.replace("__TITLE__", html.escape(spec["title"]))
               .replace("__SPEC_JSON__", json_for_script(spec))
               .replace("__IMAGES_JSON__", json_for_script(images)))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(page)
    size = os.path.getsize(out_path)
    if size > SIZE_WARN:
        warn("page is %.1f MB, over the 12 MB budget (limit is 16 MB); use fewer or smaller images" % (size / 1048576.0))
    print("wrote %s (%.2f MB, %d images)" % (out_path, size / 1048576.0, len(images)), file=sys.stderr)
    return out_path


def main(argv=None):
    ap = argparse.ArgumentParser(description="Build a logo-studio gate page")
    ap.add_argument("spec")
    ap.add_argument("--out", required=True)
    ap.add_argument("--max-px", type=int, default=1400)
    a = ap.parse_args(argv)
    try:
        build(a.spec, a.out, a.max_px)
    except (SpecError, OSError, ValueError) as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    print(json.dumps(CAPABILITIES))
    return 0


if __name__ == "__main__":
    sys.exit(main())
