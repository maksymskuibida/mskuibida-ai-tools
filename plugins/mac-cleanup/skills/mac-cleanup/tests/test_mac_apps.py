"""Tests for mac_apps.py: last active ignores Spotlight's re-index stamp, a folder spelled two ways is one folder,
data whose app is gone is found, and removal resolves picks to exact paths, re-checks them and asks first.

Run: python3 -m unittest discover -s plugins/mac-cleanup/skills/mac-cleanup/tests -p 'test_*.py'
"""

import argparse
import contextlib
import datetime as dt
import io
import json
import os
import plistlib
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))
sys.dont_write_bytecode = True
import mac_apps  # noqa: E402

UTC = dt.timezone.utc
TODAY = dt.date(2026, 12, 21)


class LastActiveTest(unittest.TestCase):
    def setUp(self):
        # Spotlight re-indexed on 22 Oct: most apps carry that stamp, whatever their use.
        self.stamp = dt.datetime(2026, 10, 22, 13, 37, tzinfo=UTC)
        dates = [self.stamp + dt.timedelta(seconds=n) for n in range(12)]
        dates += [dt.datetime(2026, 12, 1, 9, tzinfo=UTC), dt.datetime(2025, 3, 1, 9, tzinfo=UTC), None]
        self.stamps = mac_apps.stamp_days(dates)

    def test_the_reindex_burst_is_found(self):
        self.assertEqual(self.stamps, {dt.datetime(2026, 10, 22, 13, 30)})

    def test_a_burst_across_a_window_boundary_is_one_burst(self):
        edge = dt.datetime(2026, 10, 22, 13, 39, 57, tzinfo=UTC)
        dates = [edge + dt.timedelta(seconds=n) for n in range(6)] + [None] * 10
        self.assertEqual(mac_apps.stamp_days(dates), {dt.datetime(2026, 10, 22, 13, 30), dt.datetime(2026, 10, 22, 13, 40)})

    def test_a_busy_day_of_real_use_is_not_a_stamp(self):
        # seven apps used today, hours apart: a day count alone would call this a re-index
        day = [dt.datetime(2026, 12, 21, 8 + n, 15, tzinfo=UTC) for n in range(7)]
        self.assertEqual(mac_apps.stamp_days(day + [None] * 20), set())

    def test_a_reindex_day_named_by_the_owner_is_ignored_all_day(self):
        late = dt.datetime(2026, 10, 22, 20, 0)
        self.assertEqual(mac_apps.last_active(False, None, late, {dt.date(2026, 10, 22)}, TODAY), (None, None))

    def test_a_reindex_stamp_is_ignored_in_favour_of_the_apps_own_files(self):
        files = dt.datetime(2026, 7, 26, 10, 0)
        self.assertEqual(mac_apps.last_active(False, files, self.stamp, self.stamps, TODAY), ("2026-07-26", "files"))

    def test_a_reindex_stamp_alone_is_no_record(self):
        self.assertEqual(mac_apps.last_active(False, None, self.stamp, self.stamps, TODAY), (None, None))

    def test_a_real_spotlight_date_newer_than_the_files_counts(self):
        files = dt.datetime(2026, 7, 26, 10, 0)
        real = dt.datetime(2026, 12, 1, 9, tzinfo=UTC)
        self.assertEqual(mac_apps.last_active(False, files, real, self.stamps, TODAY),
                         (real.astimezone().date().isoformat(), "spotlight"))

    def test_running_is_now_even_when_spotlight_says_october(self):
        self.assertEqual(mac_apps.last_active(True, None, self.stamp, self.stamps, TODAY), ("2026-12-21", "running"))

    def test_idle_after_three_months_and_never_while_running(self):
        self.assertTrue(mac_apps.is_idle({"lastActive": "2026-09-01"}, TODAY))
        self.assertTrue(mac_apps.is_idle({"lastActive": None}, TODAY))
        self.assertFalse(mac_apps.is_idle({"lastActive": "2026-10-01"}, TODAY))
        self.assertFalse(mac_apps.is_idle({"lastActive": None, "running": True}, TODAY))


class DedupeTest(unittest.TestCase):
    def test_two_spellings_of_one_folder_count_once(self):
        lib = "/Users/t/Library/Application Support"
        out = mac_apps.dedupe_paths([lib + "/minecraft", lib + "/Minecraft", lib + "/minecraft/saves",
                                     lib + "/minecraft-26.2"])
        self.assertEqual(len(out), 2)
        self.assertEqual([p.lower() for p in out], [lib.lower() + "/minecraft", lib.lower() + "/minecraft-26.2"])

    def test_a_sibling_with_a_longer_name_is_not_inside(self):
        out = mac_apps.dedupe_paths(["/a/Steam", "/a/SteamApps"])
        self.assertEqual(len(out), 2)


def app(name, bid):
    return {"id": mac_apps.pick_id("app", "/Applications/" + name + ".app"), "name": name, "bundleId": bid}


class OwnerTest(unittest.TestCase):
    def setUp(self):
        self.apps = [app("Google Chrome", "com.google.Chrome"), app("PyCharm", "com.jetbrains.pycharm"),
                     app("Minecraft", "com.mojang.minecraftlauncher"), app("Telegram", "com.tdesktop.Telegram"),
                     app("Slack", "com.tinyspeck.slackmacgap"), app("WhatsApp", "net.whatsapp.WhatsApp"),
                     app("Docker", "com.docker.docker")]
        self.gone = {"ru.keepcoder.Telegram"}

    def owner(self, area, name):
        return mac_apps.classify(area, name, self.apps, lambda bid: bid not in self.gone)

    def test_vendor_product_and_bundle_id_folders_map_to_their_app(self):
        self.assertEqual(self.owner("Application Support", "Code")["ownerKind"], "unknown")   # VS Code not installed
        self.assertEqual(self.owner("Application Support", "minecraft-26.2")["owner"], "Minecraft")
        self.assertEqual(self.owner("Application Support", "Telegram Desktop")["owner"], "Telegram")
        self.assertEqual(self.owner("Caches", "com.tinyspeck.slackmacgap.ShipIt")["owner"], "Slack")
        self.assertEqual(self.owner("Group Containers", "group.net.whatsapp.WhatsApp.shared")["owner"], "WhatsApp")
        self.assertEqual(self.owner("Caches", "pypoetry")["ownerKind"], "dev")
        self.assertEqual(self.owner("Containers", "com.apple.geod")["ownerKind"], "macos")

    def test_a_vendor_folder_several_apps_write_to_goes_with_none_of_them(self):
        # Chrome, Drive and Android Studio all write to Application Support/Google
        for name in ("Google", "JetBrains"):
            f = self.owner("Application Support", name)
            self.assertEqual(f["ownerKind"], "shared")
            self.assertNotIn("ownerApp", f)

    def test_a_more_specific_installed_id_owns_its_own_folders(self):
        apps = [app("Google Chrome", "com.google.Chrome"), app("Chrome Canary", "com.google.Chrome.canary")]
        for area, name in (("Caches", "com.google.Chrome.canary"),
                           ("Group Containers", "EQHXZ8M8AV.com.google.Chrome.canary")):
            self.assertEqual(mac_apps.classify(area, name, apps, lambda b: True)["owner"], "Chrome Canary")
        self.assertEqual(mac_apps.classify("Caches", "com.google.Chrome", apps, lambda b: True)["owner"],
                         "Google Chrome")
        self.assertFalse(mac_apps.owns("com.google.Chrome", "EQHXZ8M8AV.com.google.Chrome.canary",
                                       ["com.google.Chrome", "com.google.Chrome.canary"]))

    def test_team_and_group_prefixed_group_containers_belong_to_the_installed_app(self):
        apps = self.apps + [app("Google Drive", "com.google.drivefs")]
        f = mac_apps.classify("Group Containers", "EQHXZ8M8AV.group.com.google.drivefs", apps, lambda b: None)
        self.assertEqual(f["owner"], "Google Drive")
        d = mac_apps.classify("Group Containers", "group.com.docker", apps, lambda b: None)
        self.assertEqual((d["owner"], d["protected"]), ("Docker", "docker"))

    def test_simulators_are_xcodes_but_never_go_with_it(self):
        apps = self.apps + [app("Xcode", "com.apple.dt.Xcode")]
        f = mac_apps.classify("Developer", "CoreSimulator", apps, lambda b: True)
        self.assertEqual((f["owner"], f["protected"]), ("Xcode", "simulators"))
        self.assertNotIn("ownerApp", f)

    def test_a_protected_folder_of_a_gone_app_is_no_left_behind_card(self):
        f = dict(mac_apps.classify("Containers", "com.docker.docker", [], lambda b: None), id="d", bytes=9)
        self.assertEqual(f["ownerKind"], "gone")
        self.assertEqual(mac_apps.left_behind([f]), [])

    def test_a_products_folder_in_a_vendor_folder_is_its_apps(self):
        apps = self.apps + [app("PyCharm CE", "com.jetbrains.pycharm.ce")]
        f = mac_apps.classify_product("Application Support", "JetBrains", "PyCharmCE2025.2", apps, lambda b: True)
        self.assertEqual(f["owner"], "PyCharm CE")
        f = mac_apps.classify_product("Application Support", "Google", "Chrome", apps, lambda b: True)
        self.assertEqual(f["owner"], "Google Chrome")
        self.assertIsNone(mac_apps.classify_product("Application Support", "Google", "Crashpad", apps, lambda b: True))

    def test_web_apps_and_odd_bundle_ids_own_nothing(self):
        self.assertTrue(mac_apps.is_shim("com.apple.Safari.WebApp.4C1D2E3F"))
        self.assertTrue(mac_apps.is_shim("com.google.Chrome.app.abcdef"))
        for bid in ("../../../Applications/Victim.app", ".", "..", "a/b.c.d", ""):
            self.assertEqual(mac_apps.companions("/Users/x", bid, None), [], bid)

    def test_android_and_docker_are_never_offered(self):
        self.assertEqual(self.owner("Android", "sdk")["protected"], "android")
        d = self.owner("Containers", "com.docker.docker")
        self.assertEqual((d["owner"], d["protected"]), ("Docker", "docker"))

    def test_data_of_a_removed_app_is_left_behind_not_the_installed_namesake(self):
        rows = []
        for area, name, b in (("Containers", "ru.keepcoder.Telegram", 352), ("Caches", "ru.keepcoder.Telegram", 702),
                              ("Group Containers", "6N38VWS5BX.ru.keepcoder.Telegram", 7692),
                              ("Application Support", "Telegram Desktop", 885)):
            f = {"id": area + name, "bytes": b * 10 ** 6, "modified": "2024-05-28"}
            f.update(self.owner(area, name))
            rows.append(f)
        self.assertEqual(rows[3]["owner"], "Telegram")
        left = mac_apps.left_behind(rows)
        self.assertEqual(len(left), 1)
        self.assertEqual(left[0]["key"].lower(), "ru.keepcoder.telegram")
        self.assertEqual(left[0]["bytes"], (352 + 702 + 7692) * 10 ** 6)
        self.assertEqual(len(left[0]["folders"]), 3)

    def test_a_bundle_id_spotlight_still_finds_is_not_left_behind(self):
        f = mac_apps.classify("Containers", "com.example.elsewhere", self.apps, lambda bid: True)
        self.assertNotEqual(f["ownerKind"], "gone")


def old(path):
    t = time.time() - 3 * 3600
    for dirpath, dirs, files in os.walk(path):
        for f in files:
            os.utime(os.path.join(dirpath, f), (t, t))
        os.utime(dirpath, (t, t))
    os.utime(path, (t, t))


def write(path, data=b"x" * 8192):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as fh:
        fh.write(data)


class EndToEndTest(unittest.TestCase):
    """collect → build → remove over a fake home and app folder."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.tmp.name)
        self.home = os.path.join(self.root, "home")
        self.apps_dir = os.path.join(self.root, "Applications")
        lib = os.path.join(self.home, "Library")
        self.lib = lib
        for name, bid in (("Minecraft", "com.mojang.minecraftlauncher"), ("Notes Pro", "com.example.notes"),
                          ("Docker", "com.docker.docker")):
            contents = os.path.join(self.apps_dir, name + ".app", "Contents")
            os.makedirs(contents)
            with open(os.path.join(contents, "Info.plist"), "wb") as fh:
                plistlib.dump({"CFBundleIdentifier": bid, "CFBundleShortVersionString": "1.0"}, fh)
            write(os.path.join(contents, "MacOS", "bin"))
        # a Chrome web app that happens to share a name with a real app
        pwa = os.path.join(self.apps_dir, "Chrome Apps", "Minecraft.app", "Contents")
        os.makedirs(pwa)
        with open(os.path.join(pwa, "Info.plist"), "wb") as fh:
            plistlib.dump({"CFBundleIdentifier": "com.google.Chrome.app.abcdef"}, fh)
        write(os.path.join(lib, "Application Support", "minecraft", "bin", "game.jar"))
        write(os.path.join(lib, "Application Support", "minecraft", "saves", "World 1", "level.dat"))
        write(os.path.join(lib, "Application Support", "minecraft", "config", "a.cfg"))
        write(os.path.join(lib, "Preferences", "com.mojang.minecraftlauncher.plist"))
        write(os.path.join(lib, "Caches", "com.mojang.minecraftlauncher", "c.bin"))
        write(os.path.join(lib, "Containers", "ru.keepcoder.Telegram", "Data", "media.bin"))
        write(os.path.join(lib, "Group Containers", "6N38VWS5BX.ru.keepcoder.Telegram", "db.sqlite"))
        write(os.path.join(lib, "Containers", "com.docker.docker", "Data", "Docker.raw"))
        write(os.path.join(lib, "Android", "sdk", "ndk", "lib.so"))
        # a vendor folder: Notes Pro's maker shares it with an app that is gone
        write(os.path.join(lib, "Application Support", "Google", "DriveFS", "cache.db"))
        write(os.path.join(lib, "Application Support", "Google", "Chrome", "Default", "History"))
        old(self.root)
        self.saved = (mac_apps.FOLDER_MIN, mac_apps.bundle_installed, mac_apps.spotlight_last_used,
                      mac_apps.running_executables, mac_apps.owner_uid)
        mac_apps.FOLDER_MIN = 1
        mac_apps.bundle_installed = lambda bid: not bid.lower().startswith(("ru.keepcoder", "com.google.drivefs"))
        mac_apps.spotlight_last_used = lambda p: None
        mac_apps.running_executables = lambda: []
        self.out = os.path.join(self.root, "out")
        args = argparse.Namespace(out=self.out, home=self.home, host="testmac", app_dir=[self.apps_dir],
                                  today="2026-12-21", reindex_day=None)
        with contextlib.redirect_stdout(io.StringIO()):
            mac_apps.cmd_collect(args)
        self.doc = json.load(open(os.path.join(self.out, "apps.json")))

    def tearDown(self):
        (mac_apps.FOLDER_MIN, mac_apps.bundle_installed, mac_apps.spotlight_last_used,
         mac_apps.running_executables, mac_apps.owner_uid) = self.saved
        self.tmp.cleanup()

    def app(self, name):
        return next(a for a in self.doc["apps"] if a["name"] == name and os.path.dirname(a["path"]) == self.apps_dir)

    def folder(self, rel):
        return next(f for f in self.doc["folders"] if f["rel"] == rel)

    def pick(self, *ids):
        path = os.path.join(self.root, "picks.json")
        json.dump({"picks": {i: {"pick": "remove"} for i in ids}}, open(path, "w"))
        return path

    def remove(self, picks, **kw):
        args = argparse.Namespace(apps=os.path.join(self.out, "apps.json"), picks=picks, live_paths=None,
                                  quiet_minutes=30, keep_user_data=False, remove_user_data=False, trash=False,
                                  delete=False, execute=False)
        for k, v in kw.items():
            setattr(args, k, v)
        with contextlib.redirect_stdout(io.StringIO()) as so:
            code = mac_apps.cmd_remove(args)
        return code, so.getvalue(), json.load(open(os.path.splitext(picks)[0] + "-result.json"))

    def test_collect_maps_folders_and_finds_what_is_left_behind(self):
        mc = self.app("Minecraft")
        self.assertIn(self.folder("Application Support/minecraft")["id"], mc["folders"])
        self.assertGreater(mc["dataBytes"], 0)
        self.assertEqual(mc["lastSource"], "files")
        self.assertEqual(self.app("Notes Pro")["lastActive"], None)
        self.assertTrue(self.app("Notes Pro")["idle"])
        left = self.doc["leftBehind"]
        tg = next(g for g in left if g["key"] == "ru.keepcoder.Telegram")
        self.assertEqual(len(tg["folders"]), 2)
        self.assertEqual(self.folder("Android/sdk")["protected"], "android")
        self.assertEqual(self.app("Docker")["protected"], "docker")

    def test_a_shared_vendor_folder_splits_into_its_products(self):
        parent = self.folder("Application Support/Google")
        self.assertEqual(parent["protected"], "shared")
        drive = self.folder("Application Support/Google/DriveFS")
        self.assertEqual((drive["ownerKind"], drive["bundleId"]), ("gone", "com.google.drivefs"))
        self.assertIn("com.google.drivefs", [g["key"] for g in self.doc["leftBehind"]])
        # Chrome is installed somewhere this scan does not list: its folder stays in the locked parent row
        self.assertNotIn("Application Support/Google/Chrome", [f["rel"] for f in self.doc["folders"]])
        code, _, plan = self.remove(self.pick(drive["id"]), execute=True, trash=True)
        self.assertEqual(code, 0)
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Application Support", "Google", "Chrome")))
        self.assertFalse(os.path.exists(os.path.join(self.lib, "Application Support", "Google", "DriveFS")))

    def test_build_writes_the_scan_and_its_rows(self):
        out = os.path.join(self.root, "page")
        args = argparse.Namespace(apps=os.path.join(self.out, "apps.json"), out=out, notes=None, summary_file=None,
                                  host=None)
        with contextlib.redirect_stdout(io.StringIO()) as so:
            mac_apps.cmd_build(args)
        printed = json.loads(so.getvalue())
        writes = json.load(open(printed["writes"]))
        self.assertEqual(writes[0]["collection"], "appscans")
        self.assertEqual({w["doc_id"] for w in writes[1:]}, {"apps", "folders"})
        head = json.load(open(writes[0]["file_path"]))
        self.assertIn("ru.keepcoder.Telegram", head["worth"]["left"])
        rows = json.load(open(writes[2]["file_path"]))["items"]
        self.assertIn("never removed", next(r for r in rows if r["rel"] == "Android/sdk")["why"].lower())

    def test_an_app_pick_takes_its_bundle_companions_and_folders_once(self):
        _, out, plan = self.remove(self.pick(self.app("Minecraft")["id"]))
        paths = [i["path"] for i in plan["remove"]]
        self.assertIn(os.path.join(self.apps_dir, "Minecraft.app"), paths)
        self.assertIn(os.path.join(self.lib, "Preferences", "com.mojang.minecraftlauncher.plist"), paths)
        self.assertIn(os.path.join(self.lib, "Caches", "com.mojang.minecraftlauncher"), paths)
        # the folder is a mapped folder and a companion by app name (Minecraft vs minecraft): listed once
        self.assertEqual(sum(1 for p in paths if p.lower().endswith("application support/minecraft")), 1)
        self.assertIn("dry run", out)
        self.assertTrue(os.path.exists(os.path.join(self.apps_dir, "Minecraft.app")))

    def test_a_namesake_app_does_not_take_another_apps_folder(self):
        pwa = next(a for a in self.doc["apps"] if a["bundleId"] == "com.google.Chrome.app.abcdef")
        self.assertEqual(pwa["dataBytes"], 0)
        _, _, plan = self.remove(self.pick(pwa["id"]))
        self.assertEqual([i["role"] for i in plan["remove"]], ["bundle"])

    def test_execute_waits_for_trash_or_delete_and_for_the_user_data_answer(self):
        picks = self.pick(self.app("Minecraft")["id"])
        code, out, plan = self.remove(picks, execute=True)
        self.assertEqual(code, 2)
        self.assertIn("--trash or --delete", out)
        self.assertIn("--keep-user-data", out)
        self.assertTrue(any(u["path"].endswith("/saves") for u in plan["userData"]))
        self.assertTrue(os.path.exists(os.path.join(self.apps_dir, "Minecraft.app")))

    def test_keep_user_data_keeps_only_those_folders(self):
        picks = self.pick(self.app("Minecraft")["id"])
        code, out, plan = self.remove(picks, execute=True, delete=True, keep_user_data=True)
        self.assertEqual(code, 0, out)
        mc = os.path.join(self.lib, "Application Support", "minecraft")
        self.assertTrue(os.path.exists(os.path.join(mc, "saves", "World 1", "level.dat")))
        self.assertFalse(os.path.exists(os.path.join(mc, "bin")))
        self.assertFalse(os.path.exists(os.path.join(mc, "config")))
        self.assertFalse(os.path.exists(os.path.join(self.apps_dir, "Minecraft.app")))
        self.assertGreater(sum(i.get("freed", 0) for i in plan["remove"]), 0)

    def test_trash_moves_and_does_not_call_it_freed(self):
        g = next(g for g in self.doc["leftBehind"] if g["key"] == "ru.keepcoder.Telegram")
        code, out, plan = self.remove(self.pick(*g["folders"]), execute=True, trash=True)
        self.assertEqual(code, 0, out)
        trash = os.listdir(os.path.join(self.home, ".Trash"))
        self.assertIn("ru.keepcoder.Telegram", trash)
        self.assertIn("6N38VWS5BX.ru.keepcoder.Telegram", trash)
        self.assertIn("when the Trash is emptied", out)
        self.assertTrue(all("freed" not in i for i in plan["remove"]))

    def test_protected_folders_and_apps_are_refused_even_when_picked(self):
        code, _, plan = self.remove(self.pick(self.folder("Android/sdk")["id"], self.app("Docker")["id"]),
                                    execute=True, delete=True)
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Android", "sdk", "ndk")))
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Containers", "com.docker.docker")))
        self.assertTrue(os.path.exists(os.path.join(self.apps_dir, "Docker.app")))
        self.assertEqual(len(plan["refused"]), 3)

    def test_system_owned_bundles_go_to_the_owner(self):
        bundle = os.path.join(self.apps_dir, "Notes Pro.app")
        mac_apps.owner_uid = lambda p: 0 if p == bundle else 501
        code, _, plan = self.remove(self.pick(self.app("Notes Pro")["id"]), execute=True, delete=True)
        self.assertTrue(os.path.exists(bundle))
        self.assertEqual([i["path"] for i in plan["owner"]], [bundle])

    def test_a_running_app_is_held_with_all_of_its_data(self):
        bundle = os.path.join(self.apps_dir, "Minecraft.app")
        mac_apps.running_executables = lambda: [bundle + "/Contents/MacOS/bin"]
        picks = self.pick(self.app("Minecraft")["id"])
        self.remove(picks)
        _, _, plan = self.remove(picks, execute=True, delete=True, remove_user_data=True)
        self.assertTrue(os.path.exists(bundle))
        self.assertIn("running now", next(i for i in plan["held"] if i["path"] == bundle)["because"])
        self.assertEqual(plan["remove"], [])
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Preferences", "com.mojang.minecraftlauncher.plist")))
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Application Support", "minecraft", "saves")))

    def test_a_system_owned_app_keeps_its_data_until_the_owner_removes_it(self):
        bundle = os.path.join(self.apps_dir, "Minecraft.app")
        mac_apps.owner_uid = lambda p: 0 if p == bundle else 501
        _, _, plan = self.remove(self.pick(self.app("Minecraft")["id"]), execute=True, delete=True,
                                 keep_user_data=True)
        self.assertEqual(plan["remove"], [])
        self.assertTrue(os.path.exists(os.path.join(self.lib, "Caches", "com.mojang.minecraftlauncher")))

    def test_remove_user_data_covers_only_what_the_dry_run_showed(self):
        picks = self.pick(self.app("Minecraft")["id"])
        code, out, _ = self.remove(picks, execute=True, delete=True, remove_user_data=True)
        self.assertEqual(code, 2)                       # no dry run yet: the owner was shown nothing
        self.assertIn("not shown", out)
        self.remove(picks)                              # the dry run lists saves/
        code, out, _ = self.remove(picks, execute=True, delete=True, remove_user_data=True)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.exists(os.path.join(self.lib, "Application Support", "minecraft")))

    def test_a_live_path_in_other_letter_case_still_holds_the_folder(self):
        live = os.path.join(self.root, "live.txt")
        open(live, "w").write(os.path.join(self.lib, "Application Support", "Minecraft", "config") + "\n")
        _, _, plan = self.remove(self.pick(self.app("Minecraft")["id"]), live_paths=live)
        held = [i["path"] for i in plan["held"]]
        self.assertIn(os.path.join(self.lib, "Application Support", "minecraft"), held)

    def test_a_symlinked_folder_moves_as_the_link_and_its_target_stays(self):
        mc = os.path.join(self.lib, "Application Support", "minecraft")
        games = os.path.join(self.home, "Games", "minecraft")
        os.makedirs(os.path.dirname(games))
        os.rename(mc, games)
        os.symlink(games, mc)
        old(self.root)
        t = time.time() - 3 * 3600
        os.utime(mc, (t, t), follow_symlinks=False)
        picks = self.pick(self.app("Minecraft")["id"])
        code, out, plan = self.remove(picks, execute=True, delete=True, keep_user_data=True)
        self.assertEqual(code, 0, out)
        self.assertFalse(os.path.lexists(mc))
        self.assertEqual(sorted(os.listdir(games)), ["bin", "config", "saves"])

    def test_a_delete_that_fails_in_the_trash_is_not_counted_as_freed(self):
        locked = os.path.join(self.lib, "Containers", "ru.keepcoder.Telegram", "Data")
        os.chmod(locked, 0o555)
        try:
            folder = next(f for f in self.doc["folders"] if f["rel"] == "Containers/ru.keepcoder.Telegram")
            code, out, plan = self.remove(self.pick(folder["id"]), execute=True, delete=True)
            self.assertEqual(code, 1, out)
            self.assertEqual(plan["remove"][0]["freed"], 0)
        finally:
            for dirpath, dirs, _ in os.walk(os.path.join(self.home, ".Trash")):
                os.chmod(dirpath, 0o755)


if __name__ == "__main__":
    unittest.main()
