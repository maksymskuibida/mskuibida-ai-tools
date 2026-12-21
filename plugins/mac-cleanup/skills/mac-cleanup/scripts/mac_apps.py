#!/usr/bin/env python3
"""Apps & Library mode of the "Mac cleanup" page: every installed app with the data it keeps in ~/Library, the
Library's big folders with the app each one belongs to, and data left behind by apps that are gone.

  mac_apps.py collect --out DIR [--home ~] [--app-dir DIR ...] [--today YYYY-MM-DD] [--reindex-day YYYY-MM-DD]
      Measures every app in /Applications, /Applications/Utilities and ~/Applications (bundle size, bundle id,
      version, App Store receipt, owner uid, running now, last active) and every folder of 50 MB or more in the
      Library areas apps write to, maps each folder to the app that owns it, and finds data whose app is gone.
      Writes DIR/apps.json. Prints one JSON line. Takes a minute or two (one du over ~/Library).

  mac_apps.py build --apps DIR/apps.json --out OUT [--notes notes.json] [--summary-file summary.md] [--host NAME]
      The page's rows: OUT/writes.json, the ArtifactData batch that creates appscans/<id> and its rows.
      --notes maps a Library path relative to ~/Library to {"note", "owner", "kind"}: words the agent adds after
      looking (what is inside a folder, who wrote a folder no bundle id names). Prints one JSON line.

  mac_apps.py remove --apps DIR/apps.json --picks picks.json [--live-paths FILE] [--quiet-minutes 30]
                     [--keep-user-data | --remove-user-data] [--trash | --delete] [--execute]
      Resolves every pick to exact paths (an app: its bundle, its small companions and the Library folders the
      page showed with it; a folder: that folder), dedupes them case-insensitively, and re-checks each one against
      the disk as it is now. Lists user-created data inside the picks (game worlds, mods, screenshots, a design
      app's projects) and refuses --execute until the owner has said whether to keep it, and until they have said
      Trash or delete. System-owned bundles are left to the owner. Dry run by default.
      Exit codes: 0 done, 1 a removal failed, 2 refused to start.

Python 3 stdlib only. Nothing here writes outside --out except `remove --execute`.
"""

import argparse
import collections
import datetime as dt
import errno
import glob
import hashlib
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from mac_scan import (GB, ROW_LIMIT, MAX_BATCH_BYTES, MAX_BATCH_WRITES, du_bytes, in_use,  # noqa: E402
                      open_files_under, read_live, under, write_json)

APP_DIRS = ("/Applications", "~/Applications")   # each also one level into plain folders (Utilities, vendors)
AREAS = ("Application Support", "Containers", "Group Containers", "Caches",
         "Android", "Developer", "pnpm", "Logs", "Metadata", "Mail")
FOLDER_MIN = 50 * 1000 ** 2
IDLE_DAYS = 90
STAMP_SHARE, STAMP_MIN = 0.2, 5     # a Spotlight "last used" day this many apps share is a re-index, not use

# A Library folder named for one product, not a bundle id: the bundle ids that own it, first installed wins.
VENDORS = {
    "wineskin": ["com.paulthetall.portingkit"],
    "codex": ["com.openai.codex"],
    "telegram desktop": ["com.tdesktop.Telegram"],
    "mozilla": ["org.mozilla.firefox"], "firefox": ["org.mozilla.firefox"],
    "bravesoftware": ["com.brave.Browser"], "microsoft edge": ["com.microsoft.edgemac"],
    "code": ["com.microsoft.VSCode"], "xcode": ["com.apple.dt.Xcode"],
    "zoom.us": ["us.zoom.xos"], "discord": ["com.hnc.Discord"], "spotify": ["com.spotify.client"],
}
# A vendor's folder several of its apps write to (Chrome, Drive and Android Studio all use Application Support/Google):
# shown with the vendor's installed apps, never removed with one of them. Values are bundle-id prefixes.
SHARED_VENDORS = {
    "google": ("com.google.",),
    "jetbrains": ("com.jetbrains.", "com.google.android.studio"),
}
# Inside a shared vendor folder, each product's own subfolder (version digits dropped: PyCharm2025.2 is "pycharm"):
# a row of its own that goes with that product's app.
SHARED_PRODUCTS = {
    "google": {"chrome": "com.google.Chrome", "chrome beta": "com.google.Chrome.beta",
               "chrome canary": "com.google.Chrome.canary", "drivefs": "com.google.drivefs",
               "androidstudio": "com.google.android.studio"},
    "jetbrains": {"pycharm": "com.jetbrains.pycharm", "pycharmce": "com.jetbrains.pycharm.ce",
                  "intellijidea": "com.jetbrains.intellij", "ideaic": "com.jetbrains.intellij.ce",
                  "webstorm": "com.jetbrains.WebStorm", "goland": "com.jetbrains.goland",
                  "rider": "com.jetbrains.rider", "clion": "com.jetbrains.CLion", "datagrip": "com.jetbrains.datagrip",
                  "toolbox": "com.jetbrains.toolbox", "androidstudio": "com.google.android.studio"},
}
DEV_TOOLS = {
    "pypoetry", "cocoapods", "bun", "homebrew", "ms-playwright", "puccinialin", "dotslash", "org.swift.swiftpm",
    "pnpm", "node-gyp", "reactnative", "pip", "virtualenv", "firestore", "uv", "go-build", "yarn", "npm",
    "typescript", "deno", "gradle", "electron", "electron-builder", "cypress", "jna", "pre-commit", "black", "ruff",
    "mypy", "node", "rustup", "sccache", "ccache", "bazel", "prisma", "turbo", "esbuild", "puppeteer", "huggingface",
    "torch", "pipenv", "pypa", "composer", "carthage", "fastlane", "expo", "metro", "watchman", "sentry-cli",
    "com.github.xcodereleases",
}
MACOS_NAMES = {"geoservices", "addressbook", "cloudkit", "callhistorydb", "knowledge", "familycircle", "mobilesync",
               "callhistorytransactions", "dock", "spotlight", "icdd", "networkserviceproxy", "corespotlight",
               "fileprovider", "accounts", "metadata", "v10", "v9", "v8"}
PROTECTED_REASONS = {
    "android": "The Android SDK and NDK: native builds and every emulator use them. Never removed here.",
    "docker": "Docker's disk image: shared test containers live in it. Never removed here.",
    "simulators": "Simulators: remove them one runtime at a time from the whole-disk scan (xcrun simctl).",
    "macos": "macOS keeps this. Remove only what the whole-disk scan offers for it.",
    "shared": "Several apps from this maker keep data here. Each app's part is its own row and goes with that app.",
}
DOCKER_BIDS = ("com.docker.docker", "group.com.docker")

# Subfolders that hold what a person made rather than what an app downloaded. Asked about separately at removal.
USER_DATA = {"saves", "worlds", "mods", "resourcepacks", "shaderpacks", "screenshots", "schematics", "local store",
             "projects", "documents", "saved games", "savegames", "backups", "recordings", "exports", "my games",
             "photo books", "designs"}
USER_DATA_DEPTH = 3

BID_RE = re.compile(r"^(?P<team>[A-Z0-9]{10}\.)?(?P<group>group\.)?(?P<core>[A-Za-z][\w-]*(?:\.[\w-]+)+)$")
SAFE_BID = re.compile(r"^[A-Za-z0-9][\w-]*(?:\.[\w-]+)+$")
SHIM_RE = re.compile(r"\.(?:app|webapp)\.", re.I)


def today():
    return dt.date.today()


def pick_id(prefix, path):
    return prefix + "-" + hashlib.sha1(path.encode()).hexdigest()[:12]


def run(cmd, timeout=600):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except Exception:
        return ""


# ---------------------------------------------------------------------------- apps

def find_bundles(app_dirs):
    """*.app in each folder, and one level into plain folders (Utilities, a vendor's folder)."""
    out, seen = [], set()
    for d in app_dirs:
        d = os.path.expanduser(d)
        for p in sorted(glob.glob(os.path.join(d, "*.app"))) + sorted(glob.glob(os.path.join(d, "*", "*.app"))):
            parent = os.path.dirname(p)
            if parent != d and parent.endswith(".app"):
                continue
            key = p.lower()
            if key not in seen:
                seen.add(key)
                out.append(p)
    return out


def bundle_info(path):
    info = {}
    try:
        with open(os.path.join(path, "Contents", "Info.plist"), "rb") as fh:
            info = plistlib.load(fh)
    except Exception:
        pass
    try:
        uid = os.lstat(path).st_uid
    except OSError:
        uid = None
    return {
        "bundleId": info.get("CFBundleIdentifier") or None,
        "version": str(info.get("CFBundleShortVersionString") or info.get("CFBundleVersion") or "") or None,
        "appStore": os.path.exists(os.path.join(path, "Contents", "_MASReceipt")),
        "uid": uid,
        "symlink": os.path.islink(path),
    }


def owner_uid(path):
    try:
        return os.lstat(path).st_uid
    except OSError:
        return None


def running_executables():
    """Every running process's executable path (ps -axo comm=)."""
    return [l.strip() for l in run(["ps", "-axo", "comm="]).splitlines() if l.strip()]


def is_running(bundle, exes):
    pre = bundle.rstrip("/").lower() + "/contents/"
    return any(e.lower().startswith(pre) for e in exes)


def spotlight_last_used(path):
    """kMDItemLastUsedDate, or None."""
    raw = run(["mdls", "-raw", "-name", "kMDItemLastUsedDate", path], timeout=30).strip()
    try:
        return dt.datetime.strptime(raw, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None


def stamp_window(d):
    """The 10-minute window a Spotlight date falls in. A re-index stamps many apps within seconds of each other;
    a busy day of real use spreads over hours, so a whole day is too coarse a unit."""
    d = d.astimezone(dt.timezone.utc) if d.tzinfo else d
    return d.replace(minute=d.minute - d.minute % 10, second=0, microsecond=0, tzinfo=None)


def stamp_days(dates, share=STAMP_SHARE, minimum=STAMP_MIN):
    """The windows in which Spotlight stamped many apps at once: a re-index, which says nothing about use."""
    windows = collections.Counter(stamp_window(d) for d in dates if d)
    total = sum(windows.values())
    ten = dt.timedelta(minutes=10)
    out = set()
    for w in list(windows):
        for pair in ((w,), (w - ten, w)):      # a burst that straddles a window boundary still counts as one
            if sum(windows.get(x, 0) for x in pair) >= max(minimum, share * total):
                out.update(x for x in pair if windows.get(x))
    return out


def is_stamp(d, stamps):
    """Whether a Spotlight date is a re-index stamp: in a stamped window, or on a day given as a re-index day."""
    day = d.astimezone().date() if d.tzinfo else d.date()
    return stamp_window(d) in stamps or day in stamps


def own_files(home, bid, name, others=()):
    """The files an app rewrites when it runs: the candidates whose mtime says when it last did."""
    lib = os.path.join(home, "Library")
    c = []
    if safe_bid(bid):
        c += [os.path.join(lib, "Preferences", bid + ".plist"), os.path.join(lib, "Containers", bid),
              os.path.join(lib, "Caches", bid), os.path.join(lib, "Application Support", bid),
              os.path.join(lib, "Saved Application State", bid + ".savedState"),
              os.path.join(lib, "HTTPStorages", bid), os.path.join(lib, "WebKit", bid)]
        c += group_containers(lib, bid, others)
    if safe_name(name):
        c.append(os.path.join(lib, "Application Support", name))
    return [p for p in c if os.path.lexists(p)]


def safe_bid(bid):
    """A bundle id that can be joined onto a Library folder: dotted plain words, no "..", no "/"."""
    return bool(bid and SAFE_BID.match(bid))


def safe_name(name):
    return bool(name) and "/" not in name and name not in (".", "..")


def is_shim(bid):
    """A browser's web app (Chrome's "com.google.Chrome.app.<id>", Safari's "com.apple.Safari.WebApp.<uuid>"): it
    shares a name with a real app but none of its data."""
    return bool(bid and SHIM_RE.search(bid))


def group_containers(lib, bid, others=()):
    gc = os.path.join(lib, "Group Containers")
    try:
        names = os.listdir(gc)
    except OSError:
        return []
    return [os.path.join(gc, n) for n in names if owns(bid, n, others)]


def bid_core(name):
    """(core bundle id, prefixed) of a Library entry named for a bundle id, or (None, False). A team id or "group."
    prefix may come before it, or both; an unprefixed name needs three parts, so "zoom.us" is not an id."""
    m = BID_RE.match(name)
    if not m:
        return None, False
    prefixed = bool(m.group("team") or m.group("group"))
    core = m.group("core")
    if core.count(".") < 2 and not prefixed:
        return None, False
    return core, prefixed


def owns(bid, name, others=()):
    """A Library entry named for this bundle id: the id itself, team- or group-prefixed, or a sub-id of it, unless a
    more specific installed id (in others) claims it: Chrome does not own Chrome Canary's folders. A prefixed parent
    id ("group.com.docker") belongs to the one installed app under it."""
    if not bid:
        return False
    b = bid.lower()
    core, prefixed = bid_core(name)
    if core is None:
        return name.lower() == b
    c = core.lower()
    rest = [o.lower() for o in others if o and o.lower() != b]
    if c == b or c.startswith(b + "."):
        return not any(len(o) > len(b) and (c == o or c.startswith(o + ".")) for o in rest)
    if prefixed and b.startswith(c + "."):
        return not any(o.startswith(c + ".") for o in rest)
    return False


def newest_mtime(paths):
    """The newest mtime of each path and, for a folder, of its immediate children (a folder's own mtime moves only
    when entries are added or removed, so a child that is rewritten is what shows use)."""
    newest = None
    for p in paths:
        stamps = []
        try:
            stamps.append(os.lstat(p).st_mtime)
            if os.path.isdir(p) and not os.path.islink(p):
                with os.scandir(p) as it:
                    for e in it:
                        try:
                            stamps.append(e.stat(follow_symlinks=False).st_mtime)
                        except OSError:
                            pass
        except OSError:
            pass
        for s in stamps:
            if newest is None or s > newest:
                newest = s
    return dt.datetime.fromtimestamp(newest) if newest else None


def last_active(running, files_time, spotlight, stamps, now=None):
    """(date, source). Running is now. Otherwise the newest of the app's own files and Spotlight's date, where a date
    Spotlight stamped on many apps at once (a re-index) is ignored. None when nothing records use."""
    now = now or today()
    if running:
        return now.isoformat(), "running"
    best, source = None, None
    if files_time:
        best, source = files_time.date(), "files"
    if spotlight:
        day = spotlight.astimezone().date() if spotlight.tzinfo else spotlight.date()
        if not is_stamp(spotlight, stamps) and (best is None or day > best):
            best, source = day, "spotlight"
    return (best.isoformat() if best else None), source


def is_idle(app, now=None, days=IDLE_DAYS):
    now = now or today()
    if app.get("running"):
        return False
    last = app.get("lastActive")
    return not last or dt.date.fromisoformat(last) < now - dt.timedelta(days=days)


def companions(home, bid, name, others=()):
    """What an app leaves in ~/Library besides its big folders: removed with the app. Existing paths only, each one
    directly inside its Library folder, whatever the bundle id says."""
    if not safe_bid(bid):
        return []
    lib = os.path.join(home, "Library")
    c = [os.path.join(lib, "Preferences", bid + ".plist"), os.path.join(lib, "Containers", bid),
         os.path.join(lib, "Caches", bid), os.path.join(lib, "Application Scripts", bid),
         os.path.join(lib, "Saved Application State", bid + ".savedState"),
         os.path.join(lib, "HTTPStorages", bid), os.path.join(lib, "HTTPStorages", bid + ".binarycookies"),
         os.path.join(lib, "WebKit", bid), os.path.join(lib, "Logs", bid),
         os.path.join(lib, "Application Support", bid)]
    c += group_containers(lib, bid, others)
    if safe_name(name):
        c.append(os.path.join(lib, "Application Support", name))
    c = [p for p in c if os.path.dirname(os.path.dirname(os.path.normpath(p))) == lib]
    return [p for p in c if os.path.lexists(p)]


def own_companions(home, app, folders, others=()):
    """An app's companions, less any Library folder the page shows under another owner: a Chrome web app named
    "Claude" must not take the Claude app's Application Support/Claude with it."""
    mine = [f["path"].lower() for f in folders if f.get("ownerApp") == app["id"]]
    taken = [f["path"].lower() for f in folders if f.get("ownerApp") != app["id"]]
    shim = is_shim(app.get("bundleId"))
    return [p for p in companions(home, app.get("bundleId"), None if shim else app["name"], others)
            if p.lower() in mine or not any(under(p.lower(), o) for o in taken)]


# ---------------------------------------------------------------------------- Library folders

def read_du(text):
    sizes = {}
    for line in text.splitlines():
        kb, _, p = line.partition("\t")
        if kb.strip().isdigit():
            sizes[p] = int(kb) * 1024
    return sizes


def classify(area, name, apps, is_installed=None):
    """Who a Library folder belongs to and what kind of thing it is.
    Returns {owner, ownerApp (app id), ownerKind: app|shared|gone|dev|macos|android|unknown, kind, bundleId?,
    protected?}. ownerApp is set only when removing that app may take the folder: never for a vendor's folder that
    several apps share, never for a protected folder of an app that is not protected itself."""
    low = name.lower()
    real = [a for a in apps if not is_shim(a.get("bundleId"))]
    by_bid = [(a["bundleId"], a) for a in real if a.get("bundleId")]
    bids = [b for b, _ in by_bid]
    kind = {"Caches": "cache", "Logs": "cache", "pnpm": "cache", "Android": "tool", "Developer": "tool",
            "Metadata": "system", "Mail": "data"}.get(area, "data")
    out = {"kind": kind}

    def app_owner(a):
        out.update(owner=a["name"], ownerApp=a["id"], ownerKind="app")
        if out.get("protected") and not a.get("protected"):
            del out["ownerApp"]         # shown as the app's, but never removed with it
        return out

    if area == "Android":
        out.update(owner="Android SDK", ownerKind="android", protected="android")
        return out
    if low.startswith(DOCKER_BIDS) or any(owns(b, name) for b in DOCKER_BIDS):
        out["protected"] = "docker"
    core, _ = bid_core(name)
    for bid, a in by_bid:
        if owns(bid, name, bids):
            return app_owner(a)
    if core and core.lower().startswith("com.apple."):
        out.update(owner="macOS", ownerKind="macos", kind="system" if kind != "cache" else kind, protected="macos")
        return out
    for a in real:
        n = a["name"].lower()
        if low == n or (len(n) >= 4 and re.match(re.escape(n) + r"[-_. ]", low)):
            return app_owner(a)
    if area == "Developer" and low == "coresimulator":
        xcode = next((a for b, a in by_bid if b == "com.apple.dt.Xcode"), None)
        out.update(owner=xcode["name"] if xcode else "Developer tools", ownerKind="dev", protected="simulators")
        return out
    for bid_choice in VENDORS.get(low, []):
        a = next((a for b, a in by_bid if b.lower() == bid_choice.lower()), None)
        if a:
            return app_owner(a)
    if low in SHARED_VENDORS:
        users = [a["name"] for b, a in by_bid if any(b.lower().startswith(p) for p in SHARED_VENDORS[low])]
        out.update(owner=", ".join(users[:3]) or name, ownerKind="shared")   # the page says why no app owns it
        return out
    if area in ("Metadata", "Mail") or low in MACOS_NAMES:
        out.update(owner="macOS", ownerKind="macos", kind="data" if area == "Mail" else "system", protected="macos")
        return out
    if area in ("pnpm", "Developer") or low in DEV_TOOLS:
        out.update(owner="Developer tools", ownerKind="dev", kind="cache" if area != "Developer" else "tool")
        return out
    if core:
        parent = next((a for b, a in by_bid if b.lower().startswith(core.lower() + ".")), None)
        if parent:                      # named for the parent id of an installed app: not gone, not its own
            out.update(owner=parent["name"], ownerKind="unknown")
            return out
    if core and is_installed is not None:
        found = is_installed(core)
        if not found:
            out.update(owner=core.split(".")[-1], ownerKind="gone", bundleId=core)
            return out
        if isinstance(found, str):      # installed somewhere other than the app folders (a plug-in, a helper)
            out.update(owner=os.path.splitext(os.path.basename(found))[0], ownerKind="unknown")
            return out
    out.update(owner="", ownerKind="unknown")
    return out


def product_of(vendor, name):
    """The bundle id a shared vendor folder's subfolder belongs to (Google/Chrome, JetBrains/PyCharm2025.2), or None."""
    key = re.sub(r"[\d.]+$", "", name.lower()).strip()
    return SHARED_PRODUCTS.get(vendor.lower(), {}).get(key)


def classify_product(area, vendor, name, apps, is_installed=None):
    """A product's subfolder in a shared vendor folder: its app's, or left behind when that app is gone."""
    bid = product_of(vendor, name)
    if not bid:
        return None
    kind = {"Caches": "cache", "Logs": "cache"}.get(area, "data")
    a = next((a for a in apps if (a.get("bundleId") or "").lower() == bid.lower()), None)
    if a:
        return {"kind": kind, "owner": a["name"], "ownerApp": a["id"], "ownerKind": "app"}
    if is_installed is not None and not is_installed(bid):
        return {"kind": kind, "owner": name, "ownerKind": "gone", "bundleId": bid}
    return None


def bundle_installed(bid):
    """Where Spotlight finds a bundle with this id, one it is a sub-id of (a helper's id) or one under it; None when
    nowhere."""
    if not safe_bid(bid):
        return "?"                      # not a plain id: never call it gone
    parts = bid.split(".")
    queries = [".".join(parts[:n]) for n in range(len(parts), 2, -1)] + [bid + ".*"]
    for q in queries:
        hit = run(["mdfind", f"kMDItemCFBundleIdentifier == '{q}'"], timeout=30).strip()
        if hit:
            return hit.splitlines()[0]
    return None


def left_behind(folders):
    """Folders whose app is gone, one entry per bundle id, largest first."""
    groups = {}
    for f in folders:
        if f.get("ownerKind") != "gone" or f.get("protected"):
            continue
        g = groups.setdefault(f["bundleId"].lower(), {"key": f["bundleId"], "name": f["owner"], "bytes": 0,
                                                      "modified": "", "folders": []})
        g["bytes"] += f["bytes"]
        g["modified"] = max(g["modified"], f.get("modified") or "")
        g["folders"].append(f["id"])
    return sorted(groups.values(), key=lambda g: -g["bytes"])


def dedupe_paths(paths):
    """One entry per folder: APFS is case-insensitive, so Application Support/Minecraft and /minecraft are one
    folder, and a path inside another listed path is part of it. Keeps the first spelling seen, parents first."""
    out, keys = [], []
    for p in sorted(paths, key=lambda p: (len(p.rstrip("/")), p)):
        k = os.path.normpath(p).lower()
        if any(k == q or k.startswith(q.rstrip("/") + "/") for q in keys):
            continue
        keys.append(k)
        out.append(os.path.normpath(p))
    return out


# ---------------------------------------------------------------------------- collect

def split_shared(area, path, parent, apps, installed):
    """Rows for the products inside a shared vendor folder, each of FOLDER_MIN or more."""
    r = subprocess.run(["du", "-k", "-d", "1", path], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    rows = []
    for p, b in sorted(read_du(r.stdout).items(), key=lambda kv: -kv[1]):
        if os.path.dirname(p) != path or b < FOLDER_MIN:
            continue
        name = os.path.basename(p)
        who = classify_product(area, os.path.basename(path), name, apps, installed)
        if who:
            rows.append(dict({"id": pick_id("lib", p), "path": p, "rel": parent["rel"] + "/" + name, "area": area,
                              "bytes": b, "modified": modified_day(p), "note": ""}, **who))
    return rows


def cmd_collect(args):
    home = os.path.abspath(os.path.expanduser(args.home or "~"))
    now = dt.date.fromisoformat(args.today) if args.today else today()
    lib = os.path.join(home, "Library")
    app_dirs = [os.path.abspath(os.path.expanduser(d)) for d in (args.app_dir or APP_DIRS)]
    bundles = find_bundles(app_dirs)
    exes = running_executables()
    sizes = read_du(run(["du", "-sk"] + bundles)) if bundles else {}

    apps = []
    for p in bundles:
        info = bundle_info(p)
        name = os.path.basename(p)[:-4]
        apps.append({"id": pick_id("app", p), "name": name, "path": p, "bundleId": info["bundleId"],
                     "version": info["version"], "appStore": info["appStore"],
                     "systemOwned": info["uid"] == 0, "running": is_running(p, exes),
                     "bytes": 0 if info["symlink"] else sizes.get(p, 0), "spotlight": spotlight_last_used(p)})
    bids = [a["bundleId"] for a in apps if a["bundleId"] and not is_shim(a["bundleId"])]
    stamps = stamp_days([a["spotlight"] for a in apps])
    if args.reindex_day:
        stamps |= {dt.date.fromisoformat(d) for d in args.reindex_day}   # a whole day, by the owner's word
    for a in apps:
        shim = is_shim(a["bundleId"])     # a browser's web app: the browser's files are not its own
        files = newest_mtime(own_files(home, a["bundleId"], None if shim else a["name"], bids))
        a["lastActive"], a["lastSource"] = last_active(a["running"], files, a["spotlight"], stamps, now)
        a["spotlight"] = a["spotlight"].isoformat() if a["spotlight"] else None
        a["idle"] = is_idle(a, now)
        if a["bundleId"] in DOCKER_BIDS:
            a["protected"] = "docker"
        elif (a["bundleId"] or "").lower().startswith("com.apple.") and not a["appStore"]:
            a["protected"] = "macos"      # Safari and the like: part of macOS, not an app to remove

    # One du over the Library to depth 2: the Library, each area, and each folder in an area.
    lib_err = os.path.join(args.out, "library.err")
    os.makedirs(args.out, exist_ok=True)
    with open(lib_err, "w") as fe:
        r = subprocess.run(["du", "-k", "-d", "2", lib], stdout=subprocess.PIPE, stderr=fe, text=True)
    lsizes = read_du(r.stdout)
    folders, areas = [], []
    cache = {}

    def installed(bid):
        if bid not in cache:
            cache[bid] = bundle_installed(bid)
        return cache[bid]

    for area in AREAS:
        ap = os.path.join(lib, area)
        if ap not in lsizes:
            continue
        listed = 0
        for p, b in sorted(lsizes.items(), key=lambda kv: -kv[1]):
            if os.path.dirname(p) != ap or b < FOLDER_MIN:
                continue
            name = os.path.basename(p)
            f = {"id": pick_id("lib", p), "path": p, "rel": area + "/" + name, "area": area, "bytes": b,
                 "modified": modified_day(p), "note": ""}
            f.update(classify(area, name, apps, installed))
            if f["ownerKind"] == "shared":
                parts = split_shared(area, p, f, apps, installed)
                if parts:
                    f.update(bytes=max(0, b - sum(c["bytes"] for c in parts)), protected="shared")
                    folders += parts
            folders.append(f)
            listed += b
        areas.append({"key": area, "path": ap, "bytes": lsizes[ap], "rest": max(0, lsizes[ap] - listed)})

    by_app = collections.defaultdict(list)
    for f in folders:
        if f.get("ownerApp"):
            by_app[f["ownerApp"]].append(f)
    for a in apps:
        mine = by_app.get(a["id"], [])
        # an app's own big folders (Google/Chrome holds Chrome's profile) show use too
        if mine and not a["running"]:
            seen = newest_mtime([f["path"] for f in mine])
            if seen and (not a["lastActive"] or seen.date().isoformat() > a["lastActive"]):
                a["lastActive"], a["lastSource"] = seen.date().isoformat(), "files"
                a["idle"] = is_idle(a, now)
        a["folders"] = [f["id"] for f in mine]
        mapped = [f["path"] for f in mine]
        small = [p for p in own_companions(home, a, folders, bids)
                 if not any(under(p.lower(), m.lower()) for m in mapped)]
        small_bytes = sum(read_du(run(["du", "-sk"] + small)).values()) if small else 0
        a["companionBytes"] = small_bytes
        a["dataBytes"] = sum(f["bytes"] for f in mine) + small_bytes

    denied = sorted({re.sub(r"^du: (.*): .*$", r"\1", l.strip()) for l in open(lib_err)
                     if "Operation not permitted" in l or "Permission denied" in l})
    doc = {"host": args.host or socket.gethostname().split(".")[0], "collectedAt": dt.datetime.now().astimezone()
           .isoformat(timespec="seconds"), "today": now.isoformat(), "home": home, "appDirs": app_dirs,
           "idleDays": IDLE_DAYS, "stampDays": sorted({local_day(d).isoformat() for d in stamps}),
           "libTotal": lsizes.get(lib, 0), "appsTotal": sum(a["bytes"] for a in apps),
           "apps": sorted(apps, key=lambda a: -(a["bytes"] + a["dataBytes"])),
           "folders": folders, "areas": sorted(areas, key=lambda a: -a["bytes"]),
           "leftBehind": left_behind(folders), "denied": denied[:40]}
    write_json(os.path.join(args.out, "apps.json"), doc)
    print(json.dumps({"apps": len(apps), "folders": len(folders), "appsBytes": doc["appsTotal"],
                      "libraryBytes": doc["libTotal"], "leftBehindBytes": sum(g["bytes"] for g in doc["leftBehind"]),
                      "idleApps": sum(1 for a in apps if a["idle"]), "stampDays": doc["stampDays"],
                      "file": os.path.join(args.out, "apps.json")}))
    return 0


def local_day(d):
    """A stamp's day where the owner lives: a window is naive UTC, a --reindex-day is already a local day."""
    if isinstance(d, dt.datetime):
        return d.replace(tzinfo=dt.timezone.utc).astimezone().date()
    return d


def modified_day(path):
    t = newest_mtime([path])
    return t.date().isoformat() if t else None


# ---------------------------------------------------------------------------- build

def cmd_build(args):
    doc = json.load(open(args.apps))
    notes = json.load(open(args.notes)) if args.notes and os.path.exists(args.notes) else {}
    for f in doc["folders"]:
        n = notes.get(f["rel"]) or {}
        if n.get("note"):
            f["note"] = str(n["note"])[:300]
        if n.get("owner") and f.get("ownerKind") in ("unknown", "gone", "dev"):
            f["owner"] = str(n["owner"])[:80]
        if n.get("kind") in ("cache", "data", "tool", "system"):
            f["kind"] = n["kind"]
        if f.get("protected"):
            f["why"] = PROTECTED_REASONS[f["protected"]]
    for a in doc["apps"]:
        if a.get("protected"):
            a["why"] = PROTECTED_REASONS[a["protected"]]
    apps, folders = doc["apps"], doc["folders"]
    idle = [a for a in apps if a.get("idle") and not a.get("protected")]
    left = left_behind(folders)     # after the notes, so a card carries the owner name the agent gave

    host = args.host or doc.get("host") or "mac"
    stamp = dt.datetime.now().strftime("%Y%m%dT%H%M")
    scan_id = re.sub(r"[^A-Za-z0-9-]", "-", f"apps-{host}-{stamp}").lower()
    head = {
        "id": scan_id, "kind": "apps", "title": "Apps and Library", "host": host,
        "createdAt": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "today": doc["today"], "idleDays": doc.get("idleDays", IDLE_DAYS), "stampDays": doc.get("stampDays", []),
        "totals": {"apps": len(apps), "appsBytes": doc["appsTotal"], "libraryBytes": doc["libTotal"],
                   "idleApps": len(idle), "idleBytes": sum(a["bytes"] + a["dataBytes"] for a in idle),
                   "leftBytes": sum(g["bytes"] for g in left), "running": sum(1 for a in apps if a.get("running"))},
        "areas": doc["areas"], "leftBehind": left,
        "worth": {"left": [g["key"] for g in left[:3]],
                  "idle": [a["id"] for a in sorted(idle, key=lambda a: -(a["bytes"] + a["dataBytes"]))[:4]]},
        "denied": doc.get("denied", [])[:20],
        "summary": open(args.summary_file).read() if args.summary_file and os.path.exists(args.summary_file) else "",
        "status": "open",
    }
    os.makedirs(args.out, exist_ok=True)
    writes, sizes = [], []

    def add(collection, doc_id, body):
        path = os.path.join(args.out, f"row-{collection.replace('/', '_')}-{doc_id}.json")
        write_json(path, body)
        writes.append({"op": "set", "collection": collection, "doc_id": doc_id, "file_path": path})
        sizes.append(os.path.getsize(path))

    add("appscans", scan_id, head)
    keep_app = ("id", "name", "path", "bundleId", "version", "appStore", "systemOwned", "running", "bytes",
                "dataBytes", "companionBytes", "lastActive", "lastSource", "idle", "folders", "protected", "why")
    keep_folder = ("id", "path", "rel", "area", "bytes", "modified", "owner", "ownerApp", "ownerKind", "kind",
                   "bundleId", "note", "protected", "why")
    for order, (key, rows, keep) in enumerate((("apps", apps, keep_app), ("folders", folders, keep_folder))):
        parts, cur, cur_size = [], [], 0
        for r in rows:
            r = {k: r[k] for k in keep if r.get(k) not in (None, "", [])}
            s = len(json.dumps(r, ensure_ascii=False)) + 2
            if cur and cur_size + s > ROW_LIMIT:
                parts.append(cur)
                cur, cur_size = [], 0
            cur.append(r)
            cur_size += s
        parts.append(cur)
        for n, chunk in enumerate(parts, 1):
            add(f"appscans/{scan_id}/rows", key if n == 1 else f"{key}-p{n}",
                {"key": key, "order": order, "part": n, "parts": len(parts), "items": chunk})
    write_json(os.path.join(args.out, "writes.json"), writes)
    batches, cur, cur_bytes = [], [], 0
    for w, s in zip(writes, sizes):
        if cur and (len(cur) >= MAX_BATCH_WRITES or cur_bytes + s > MAX_BATCH_BYTES):
            batches.append(cur)
            cur, cur_bytes = [], 0
        cur.append(w)
        cur_bytes += s
    batches.append(cur)
    batch_paths = []
    if len(batches) > 1:
        for n, b in enumerate(batches, 1):
            batch_paths.append(os.path.join(args.out, f"writes-{n}.json"))
            write_json(batch_paths[-1], b)
    print(json.dumps({"id": scan_id, "writes": os.path.join(args.out, "writes.json"), "batches": batch_paths,
                      "apps": len(apps), "folders": len(folders), "idleApps": len(idle),
                      "leftBehindBytes": head["totals"]["leftBytes"]}))
    return 0


# ---------------------------------------------------------------------------- remove

def user_data_in(path, depth=USER_DATA_DEPTH):
    """Subfolders of path that hold what a person made (USER_DATA names), not descending into a match."""
    found = []
    base = path.rstrip("/").count("/")
    for dirpath, dirs, _ in os.walk(path):
        if dirpath.rstrip("/").count("/") - base >= depth:
            dirs[:] = []
        keep = []
        for d in dirs:
            full = os.path.join(dirpath, d)
            if os.path.islink(full):
                continue
            if d.lower() in USER_DATA:
                found.append(full)
            else:
                keep.append(d)
        dirs[:] = keep
    return found


def trash_dest(home, name):
    trash = os.path.join(home, ".Trash")
    os.makedirs(trash, exist_ok=True)
    dest = os.path.join(trash, name)
    if os.path.lexists(dest):
        stem, ext = os.path.splitext(name) if name.endswith(".app") else (name, "")
        dest = os.path.join(trash, f"{stem} {time.strftime('%H.%M.%S')}{ext}")
        n = 2
        while os.path.lexists(dest):
            dest = os.path.join(trash, f"{stem} {time.strftime('%H.%M.%S')} {n}{ext}")
            n += 1
    return dest


def take_away(path, home, to_trash, label=None):
    """Move path to the Trash; for a permanent delete, move it first and delete it there, so a removal that
    macOS refuses halfway never leaves half an app behind. Returns (None, where) or (error, where): where is the
    Trash path when something is left there (a Trash move, or a delete that failed after the move)."""
    name = label or os.path.basename(path)
    dest = trash_dest(home, name if to_trash else name + " (removing)")
    try:
        os.rename(path, dest)
    except OSError as exc:
        if exc.errno in (errno.EPERM, errno.EACCES):
            return ("macOS refused to move it (App Management or ownership): drag it to the Trash in Finder", None)
        return (str(exc), None)
    if to_trash:
        return (None, dest)
    try:
        if os.path.isdir(dest) and not os.path.islink(dest):
            shutil.rmtree(dest)
        else:
            os.remove(dest)
    except OSError as exc:
        return (f"moved to the Trash but not deleted there ({exc}); empty the Trash to finish", dest)
    return (None, None)


def remove_except(path, kept, home, to_trash, root=None):
    """Take away everything in path except the kept subfolders (and the folders on the way to them). Never follows
    a symlink: a linked folder is only ever moved as the link."""
    root = root or path
    errors, moved = [], []
    if os.path.islink(path) or not os.path.isdir(path):
        return [f"{path}: not a plain folder; left as it is"], moved
    kept_l = [k.lower() for k in kept]
    for e in sorted(os.listdir(path)):
        c = os.path.join(path, e)
        cl = c.lower()
        if cl in kept_l:
            continue
        if any(k.startswith(cl + "/") for k in kept_l) and not os.path.islink(c):
            sub_err, sub_moved = remove_except(c, [k for k in kept if k.lower().startswith(cl + "/")], home,
                                               to_trash, root)
            errors += sub_err
            moved += sub_moved
            continue
        label = " - ".join([os.path.basename(root)] + os.path.relpath(c, root).split(os.sep))
        err, where = take_away(c, home, to_trash, label)
        if err:
            errors.append(f"{c}: {err}")
        if where:
            moved.append(where)
    return errors, moved


def allowed(p, home, app_dirs, role=None):
    """Only an app bundle (role "bundle") in an app folder or one level below it, or a folder or file inside one of
    ~/Library's folders, reached without a symlink on the way (the item itself may be one: only the link moves)."""
    parent = os.path.dirname(p)
    try:
        real_parent = os.path.realpath(parent)
    except OSError:
        return False
    if role == "bundle":
        if not p.endswith(".app"):
            return False
        for d in app_dirs:
            if parent == d:
                want = os.path.realpath(d)
            elif os.path.dirname(parent) == d:
                want = os.path.join(os.path.realpath(d), os.path.basename(parent))
            else:
                continue
            return real_parent.lower() == want.lower()
        return False
    lib = os.path.join(home, "Library")
    rel = os.path.relpath(p, lib)
    if rel.startswith("..") or rel.count(os.sep) < 1 or p.endswith(".app"):
        return False
    return real_parent.lower() == os.path.join(os.path.realpath(lib), os.path.dirname(rel)).lower()


def real_case(path):
    """The spelling a path has on disk (APFS ignores case, lsof and the session list do not)."""
    parts = os.path.normpath(path).split(os.sep)
    out = os.sep if path.startswith(os.sep) else ""
    for i, part in enumerate(p for p in parts if p):
        try:
            names = os.listdir(out or ".")
        except OSError:
            return os.path.join(out, *[p for p in parts if p][i:])
        match = part if part in names else next((n for n in names if n.lower() == part.lower()), part)
        out = os.path.join(out, match)
    return out


def resolve(doc, picks):
    """Every pick as exact paths, spelled as on disk: [{path, via, role, pick, protected?}] plus unknown pick ids."""
    apps = {a["id"]: a for a in doc["apps"]}
    folders = {f["id"]: f for f in doc["folders"]}
    bids = [a["bundleId"] for a in doc["apps"] if a.get("bundleId") and not is_shim(a["bundleId"])]
    home = doc["home"]
    targets, unknown = [], []
    for pid, p in picks.items():
        if not isinstance(p, dict) or p.get("pick") != "remove":
            continue
        if pid in apps:
            a = apps[pid]
            prot = a.get("protected")      # a protected app takes nothing of its own with it
            targets.append({"path": a["path"], "via": a["name"], "role": "bundle", "pick": pid, "protected": prot})
            for fid in a.get("folders") or []:
                f = folders.get(fid)
                if f:
                    targets.append({"path": f["path"], "via": a["name"], "role": "folder", "pick": pid,
                                    "protected": f.get("protected") or prot})
            for c in own_companions(home, a, doc["folders"], bids):
                targets.append({"path": c, "via": a["name"], "role": "companion", "pick": pid, "protected": prot})
        elif pid in folders:
            f = folders[pid]
            targets.append({"path": f["path"], "via": f["rel"], "role": "folder", "pick": pid,
                            "protected": f.get("protected")})
        else:
            unknown.append(pid)
    for t in targets:
        t["path"] = real_case(t["path"])
    keep = dedupe_paths([t["path"] for t in targets])
    first = {}
    for t in targets:
        k = os.path.normpath(t["path"]).lower()
        if k not in first or (t.get("protected") and not first[k].get("protected")):
            first[k] = t
    out = [dict(first[os.path.normpath(p).lower()], path=p) for p in keep]
    # a protected folder inside a picked path (Docker's container) keeps the whole path
    prot = [os.path.normpath(f["path"]).lower() for f in doc["folders"] if f.get("protected")]
    prot += [os.path.normpath(t["path"]).lower() for t in targets if t.get("protected")]
    for t in out:
        k = os.path.normpath(t["path"]).lower()
        if not t.get("protected") and any(k == q or q.startswith(k + "/") for q in prot):
            t["protected"] = "contains"
    return out, unknown


def held_back(plan, staying):
    """Move every other target of a pick whose app stays installed from remove to held."""
    if not staying:
        return
    rest = []
    for it in plan["remove"]:
        if it["role"] != "bundle" and it["pick"] in staying:
            plan["held"].append(dict(it, because=f"goes with {it['via']}, which stays installed ("
                                     f"{staying[it['pick']]['because']}); remove the app first, then run again"))
        else:
            rest.append(it)
    plan["remove"] = rest
    paths = {i["path"] for i in rest}
    plan["userData"] = [u for u in plan["userData"] if any(under(u["path"], p) for p in paths)]


def cmd_remove(args):
    doc = json.load(open(args.apps))
    picks = json.load(open(args.picks))
    picks = picks.get("picks", picks)
    home, app_dirs = doc["home"], doc.get("appDirs") or [os.path.expanduser(d) for d in APP_DIRS]
    live = [real_case(l) for l in read_live(args.live_paths)]    # spelled as on disk, like the targets
    targets, unknown = resolve(doc, picks)
    if not targets:
        print("mac_apps: nothing is picked for removal." +
              (f" {len(unknown)} pick(s) name items not in this scan." if unknown else ""))
        return 2

    exes = running_executables()
    present = [t["path"] for t in targets if os.path.lexists(t["path"])]
    held_files = open_files_under(present) if present else {}
    plan = {"remove": [], "held": [], "refused": [], "owner": [], "userData": [], "unknownPicks": unknown}
    for t in targets:
        p = t["path"]
        why = None
        if t.get("protected"):
            plan["refused"].append(dict(t, because=PROTECTED_REASONS.get(t["protected"]) or
                                        "It holds a folder this tool never removes (Docker's or the Android SDK's)."))
            continue
        if not os.path.lexists(p):
            why = "already gone"
        elif not allowed(p, home, app_dirs, t["role"]):
            why = "outside the app folders and ~/Library; refusing"
        elif t["role"] == "bundle" and owner_uid(p) == 0:
            plan["owner"].append(dict(t, bytesNow=du_bytes(p), because="system-owned: drag it to the Trash in "
                                      "Finder, which asks for your password"))
            continue
        elif t["role"] == "bundle" and is_running(p, exes):
            why = "running now: quit it first"
        else:
            why = in_use(p, live, held_files, args.quiet_minutes)
        if why:
            plan["held"].append(dict(t, because=why))
            continue
        item = dict(t, bytesNow=du_bytes(p))
        if t["role"] != "bundle" and os.path.isdir(p) and not os.path.islink(p):
            found = user_data_in(p)
            if found:
                item["userData"] = [{"path": u, "bytes": du_bytes(u)} for u in found]
                plan["userData"] += item["userData"]
        plan["remove"].append(item)

    # An app whose bundle stays (running, system-owned, held, refused) keeps its data too: removing a running app's
    # settings under it, or a kept app's data, is never what the owner picked.
    staying = {t["pick"]: t for t in plan["held"] + plan["owner"] + plan["refused"]
               if t["role"] == "bundle" and t.get("because") != "already gone"}
    held_back(plan, staying)

    # The user-data answer covers the list the owner was shown: a dry run must have named every folder found now.
    shown_path = os.path.splitext(args.picks)[0] + "-result.json"
    if args.execute and args.remove_user_data and plan["userData"]:
        try:
            shown = {u["path"].lower() for u in json.load(open(shown_path)).get("userData", [])}
        except (OSError, ValueError):
            shown = set()
        unseen = [u["path"] for u in plan["userData"] if u["path"].lower() not in shown]
    else:
        unseen = []

    refuse = []
    if args.execute and plan["remove"]:
        if not (args.trash or args.delete):
            refuse.append("say --trash or --delete: ask the owner whether to move these to the Trash or delete them "
                          "permanently")
        if plan["userData"] and not (args.keep_user_data or args.remove_user_data):
            refuse.append("user-created data is inside the picks: ask the owner, then pass --keep-user-data (keep only "
                          "those folders) or --remove-user-data")
        if unseen:
            refuse.append("user-created data the owner was not shown (run the dry run again and ask about it): "
                          + ", ".join(unseen[:5]))

    def gb(b):
        return f"{b / GB:6.2f} GB"
    freed = moved = 0
    failed = []
    if args.execute and plan["remove"] and not refuse:
        order = sorted(plan["remove"], key=lambda i: i["role"] != "bundle")
        stopped = {}
        for it in order:
            p = it["path"]
            if it["pick"] in stopped:
                it["result"] = f"not removed: {stopped[it['pick']]} stays installed"
                failed.append(it)
                continue
            kept = [u["path"] for u in it.get("userData", [])] if args.keep_user_data else []
            if kept:
                errors, where = remove_except(p, kept, home, args.trash)
                error = "; ".join(errors) or None
                it["trashed"] = where
            else:
                error, where = take_away(p, home, args.trash)
                it["trashed"] = [where] if where else []
            after = du_bytes(p) if os.path.lexists(p) else 0
            gone = max(0, it["bytesNow"] - after)
            if args.trash:
                it["movedToTrash"] = gone
                moved += gone
            elif error:
                it["freed"] = 0         # what failed may sit in the Trash: not freed until it is emptied
            else:
                it["freed"] = gone
                freed += gone
            if error and it["role"] == "bundle" and os.path.lexists(p):
                stopped[it["pick"]] = it["via"]
            it["result"] = f"failed: {error}" if error else ("kept the user data, removed the rest" if kept else
                                                             "moved to the Trash" if args.trash else "deleted")
            if error:
                failed.append(it)
                if "Finder" in error and it["role"] == "bundle":
                    plan["owner"].append(dict(it, because=error))

    if refuse:
        print("Refused to start:\n" + "\n".join("  - " + r for r in refuse) + "\n")
    if args.execute and not refuse:
        verb = "Moved to the Trash" if args.trash else "Deleted"
        done = [i for i in plan["remove"] if i not in failed]
        print(f"{verb}: {len(done)} of {len(plan['remove'])} path(s)" + (f"; {len(failed)} failed" if failed else ""))
    else:
        print(f"Would remove: {len(plan['remove'])} path(s), "
              f"{gb(sum(i['bytesNow'] for i in plan['remove'])).strip()} measured now")
    for it in plan["remove"]:
        mark = "✗" if it.get("result", "").startswith("failed") else "✓"
        print(f"  {mark} {gb(it['bytesNow'])}  {it['path']}  ({it['role']} of {it['via']})"
              + (f"  [{it['result']}]" if it.get("result") else ""))
    if plan["userData"]:
        print(f"\nUser-created data inside the picks ({len(plan['userData'])}): ask the owner separately whether to "
              "keep only these folders (--keep-user-data) or remove them too (--remove-user-data):")
        for u in plan["userData"]:
            print(f"  {gb(u['bytes'])}  {u['path']}")
    if plan["held"]:
        print(f"\nHeld back on re-check ({len(plan['held'])}):")
        for it in plan["held"]:
            print(f"  ⊘ {it['path']}\n      {it['because']}")
    if plan["refused"]:
        print(f"\nNever removed here ({len(plan['refused'])}):")
        for it in plan["refused"]:
            print(f"  ⊘ {it['path']}\n      {it['because']}")
    if plan["owner"]:
        print(f"\nFor the owner to remove in Finder ({len(plan['owner'])}):")
        for it in plan["owner"]:
            print(f"  {it['path']}\n      {it['because']}")
    if unknown:
        print(f"\n{len(unknown)} pick(s) name items not in this scan; ignored.")
    if not args.execute:
        print("\n(dry run — nothing was moved or deleted; re-run with --execute and --trash or --delete)")
    elif not refuse:
        if args.trash:
            print(f"\nMoved to the Trash by this run: {gb(moved).strip()} (measured before and after each move). "
                  "The disk gets it back when the Trash is emptied.")
        else:
            print(f"\nFreed by this run: {gb(freed).strip()} (measured before and after each removal).")
    write_json(os.path.splitext(args.picks)[0] + "-result.json", plan)
    if refuse:
        return 2
    return 1 if failed else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("collect")
    c.add_argument("--out", required=True)
    c.add_argument("--home")
    c.add_argument("--host")
    c.add_argument("--app-dir", action="append", help="an app folder (default: /Applications and ~/Applications)")
    c.add_argument("--today")
    c.add_argument("--reindex-day", action="append", help="a day Spotlight re-indexed, if the stamp rule misses it")
    b = sub.add_parser("build")
    b.add_argument("--apps", required=True)
    b.add_argument("--out", required=True)
    b.add_argument("--notes")
    b.add_argument("--summary-file")
    b.add_argument("--host")
    r = sub.add_parser("remove")
    r.add_argument("--apps", required=True)
    r.add_argument("--picks", required=True, help="the appscans row's picks, as saved from ArtifactData")
    r.add_argument("--live-paths")
    r.add_argument("--quiet-minutes", type=int, default=30)
    u = r.add_mutually_exclusive_group()
    u.add_argument("--keep-user-data", action="store_true")
    u.add_argument("--remove-user-data", action="store_true")
    m = r.add_mutually_exclusive_group()
    m.add_argument("--trash", action="store_true")
    m.add_argument("--delete", action="store_true")
    r.add_argument("--execute", action="store_true")
    args = ap.parse_args()
    return {"collect": cmd_collect, "build": cmd_build, "remove": cmd_remove}[args.cmd](args)


if __name__ == "__main__":
    sys.exit(main())
