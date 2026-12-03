import contextlib
import importlib.machinery
import importlib.util
import io
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

import desktops
import userconf


def load():
    path = os.path.join(ROOT, "weka-helper")
    loader = importlib.machinery.SourceFileLoader("weka_helper", path)
    spec = importlib.util.spec_from_loader("weka_helper", loader)
    mod = importlib.util.module_from_spec(spec)
    loader.exec_module(mod)
    return mod


helper = load()


class Parse(unittest.TestCase):
    def ok(self, *argv):
        return helper.parse(list(argv))

    def bad(self, *argv):
        with self.assertRaises(ValueError):
            helper.parse(list(argv))

    def test_valid(self):
        keep, default, apps, dry = self.ok("--keep", "plasma", "--keep", "hyprland:crest", "--default", "plasma",
                                           "--remove-apps", "--dry-run")
        self.assertEqual(keep, {"plasma": None, "hyprland": "crest"})
        self.assertEqual(default, "plasma")
        self.assertTrue(apps and dry)

    def test_trailing_colon_means_no_shell(self):
        keep, _, _, _ = self.ok("--keep", "plasma:", "--default", "plasma")
        self.assertEqual(keep, {"plasma": None})

    def test_unknown_flag(self):
        self.bad("--keep", "plasma", "--default", "plasma", "--shell", "sh")
        self.bad("--keep", "plasma", "--default", "plasma", "plasma")
        self.bad("--keep", "plasma", "--default", "plasma", "--exec=/bin/sh")

    def test_missing_values(self):
        self.bad("--keep")
        self.bad("--keep", "plasma", "--default")
        self.bad("--keep", "plasma")
        self.bad("--default", "plasma")
        self.bad()

    def test_path_traversal(self):
        for evil in ("../etc/passwd", "..", "plasma/../gnome", "/etc/shadow", "plasma/x", ".", "a b", "plasma;id",
                     "$(id)", "`id`", "plasma|x", "pla\0sma", "plasma\n", "PLASMA", "plasmá"):
            self.bad("--keep", evil, "--default", "plasma")
            self.bad("--keep", "plasma", "--default", evil)
            self.bad("--keep", f"hyprland:{evil}", "--default", "hyprland")

    def test_newline_not_tolerated(self):
        self.bad("--keep", "plasma\n", "--default", "plasma")
        self.bad("--keep", "plasma", "--default", "plasma\n")

    def test_length_limit(self):
        self.bad("--keep", "a" * 33, "--default", "a" * 33)

    def test_unknown_desktop_and_shell(self):
        self.bad("--keep", "bogus", "--default", "bogus")
        self.bad("--keep", "hyprland:nope", "--default", "hyprland")
        self.bad("--keep", "plasma:crest", "--default", "plasma")
        self.bad("--keep", "niri:crest", "--default", "niri")

    def test_default_must_be_kept(self):
        self.bad("--keep", "plasma", "--default", "gnome")

    def test_duplicates(self):
        self.bad("--keep", "plasma", "--keep", "plasma", "--default", "plasma")
        self.bad("--keep", "plasma", "--default", "plasma", "--default", "plasma")

    def test_too_many_args(self):
        argv = ["--remove-apps"] * 100
        self.bad(*argv)

    def test_every_catalogue_entry_accepted(self):
        for d in desktops.DESKTOPS:
            shells = d.get("shells", [None])
            for s in shells:
                arg = d["id"] + (f":{s}" if s else "")
                self.ok("--keep", arg, "--default", d["id"])


class User(unittest.TestCase):
    def test_pkexec_uid_ignored_without_root(self):
        import pwd
        me = os.getuid()
        if me < helper.MIN_UID:
            self.skipTest("needs a regular user")
        pw = helper.resolve_user({"PKEXEC_UID": "0"}, me, me)
        self.assertEqual(pw.pw_uid, me)

    def test_root_is_refused(self):
        with self.assertRaises(ValueError):
            helper.resolve_user({}, 0, 0)
        with self.assertRaises(ValueError):
            helper.resolve_user({"PKEXEC_UID": "0"}, 0, 0)

    def test_bad_pkexec_uid(self):
        for raw in ("", "-1", "1e3", "1000 ", "1000\n", "99999999999", "１０００"):
            with self.assertRaises(ValueError):
                helper.resolve_user({"PKEXEC_UID": raw}, 0, 0)

    def test_system_uid_refused(self):
        with self.assertRaises(ValueError):
            helper.resolve_user({"PKEXEC_UID": "1"}, 0, 0)

    def test_login_manager_rejects_unsafe_names(self):
        with tempfile.TemporaryDirectory() as root:
            old = helper.ROOT
            helper.ROOT = root
            try:
                for name in ("a\nb", "root\n[Autologin]", "A", "-x", "a b", "", "x" * 40):
                    with self.assertRaises(RuntimeError):
                        helper.login_manager(desktops.find("plasma"), name, True)
            finally:
                helper.ROOT = old


class Write(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = helper.ROOT
        helper.ROOT = self.tmp.name
        self.quiet = helper.out
        helper.out = lambda *a, **k: None

    def tearDown(self):
        helper.ROOT = self.old
        helper.out = self.quiet
        self.tmp.cleanup()

    def path(self, p):
        return self.tmp.name + p

    def test_write_creates_and_is_not_world_writable(self):
        helper.write("/etc/sddm.conf.d/10-fiordland.conf", "x\n")
        mode = stat.S_IMODE(os.stat(self.path("/etc/sddm.conf.d/10-fiordland.conf")).st_mode)
        self.assertEqual(mode, 0o644)
        self.assertEqual(open(self.path("/etc/sddm.conf.d/10-fiordland.conf")).read(), "x\n")

    def test_backup_made_once(self):
        os.makedirs(self.path("/etc/gdm"))
        with open(self.path("/etc/gdm/custom.conf"), "w") as f:
            f.write("old\n")
        helper.write("/etc/gdm/custom.conf", "one\n")
        helper.write("/etc/gdm/custom.conf", "two\n")
        self.assertEqual(open(self.path("/etc/gdm/custom.conf.weka-bak")).read(), "old\n")
        self.assertEqual(open(self.path("/etc/gdm/custom.conf")).read(), "two\n")

    def test_no_leftover_temp_files(self):
        helper.write("/etc/gdm/custom.conf", "a\n")
        self.assertEqual(sorted(os.listdir(self.path("/etc/gdm"))), ["custom.conf"])

    def test_symlinked_destination_is_replaced_not_followed(self):
        victim = self.path("/victim")
        with open(victim, "w") as f:
            f.write("keep\n")
        os.makedirs(self.path("/etc/gdm"))
        os.symlink(victim, self.path("/etc/gdm/custom.conf"))
        helper.write("/etc/gdm/custom.conf", "new\n")
        self.assertEqual(open(victim).read(), "keep\n")
        self.assertFalse(os.path.islink(self.path("/etc/gdm/custom.conf")))
        self.assertFalse(os.path.exists(self.path("/etc/gdm/custom.conf.weka-bak")))

    def test_predictable_tmp_symlink_not_followed(self):
        victim = self.path("/victim")
        with open(victim, "w") as f:
            f.write("keep\n")
        os.makedirs(self.path("/etc/gdm"))
        os.symlink(victim, self.path("/etc/gdm/custom.conf.weka-tmp"))
        helper.write("/etc/gdm/custom.conf", "new\n")
        self.assertEqual(open(victim).read(), "keep\n")

    def test_bak_symlink_not_followed(self):
        victim = self.path("/victim")
        with open(victim, "w") as f:
            f.write("keep\n")
        os.makedirs(self.path("/etc/gdm"))
        with open(self.path("/etc/gdm/custom.conf"), "w") as f:
            f.write("old\n")
        os.symlink(victim, self.path("/etc/gdm/custom.conf.weka-bak"))
        helper.write("/etc/gdm/custom.conf", "new\n")
        self.assertEqual(open(victim).read(), "keep\n")

    def test_login_manager_output(self):
        helper.login_manager(desktops.find("plasma"), "alice", True)
        text = open(self.path("/etc/sddm.conf.d/10-fiordland.conf")).read()
        self.assertIn("User=alice\n", text)
        self.assertIn("Session=plasma.desktop", text)
        helper.login_manager(desktops.find("hyprland"), "alice", True)
        text = open(self.path("/etc/greetd/config.toml")).read()
        self.assertIn('user = "alice"', text)
        self.assertIn("start-hyprland", text)

    def test_autologin_detected_with_regex_metachars_escaped(self):
        os.makedirs(self.path("/etc/sddm.conf.d"))
        with open(self.path("/etc/sddm.conf.d/10-fiordland.conf"), "w") as f:
            f.write("[Autologin]\nUser=alice\n")
        self.assertTrue(helper.autologin("alice"))
        self.assertFalse(helper.autologin("al.ce"))
        self.assertFalse(helper.autologin("bob"))


class Main(unittest.TestCase):
    def run_main(self, *argv):
        old = helper.sys.stderr
        helper.sys.stderr = open(os.devnull, "w")
        try:
            return helper.main(["weka-helper", *argv])
        finally:
            helper.sys.stderr.close()
            helper.sys.stderr = old

    def test_usage(self):
        self.assertEqual(self.run_main(), 2)
        self.assertEqual(self.run_main("shell"), 2)
        self.assertEqual(self.run_main("--keep", "plasma"), 2)

    def test_rejects_bad_argv_before_anything_else(self):
        self.assertEqual(self.run_main("apply", "--keep", "../x", "--default", "../x"), 2)
        self.assertEqual(self.run_main("plan", "--keep", "plasma", "--default", "gnome"), 2)


class Userconf(unittest.TestCase):
    def test_write_keeps_symlinked_dotfiles(self):
        with tempfile.TemporaryDirectory() as d:
            real = os.path.join(d, "repo", "config")
            os.makedirs(os.path.dirname(real))
            with open(real, "w") as f:
                f.write("one\n")
            os.makedirs(os.path.join(d, "home"))
            link = os.path.join(d, "home", "config")
            os.symlink(real, link)
            userconf.write(link, "two\n", lambda *_: None)
            self.assertTrue(os.path.islink(link))
            self.assertEqual(open(real).read(), "two\n")

    def test_write_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as d:
            userconf.write(os.path.join(d, "a", "b"), "x\n", lambda *_: None)
            self.assertEqual(os.listdir(os.path.join(d, "a")), ["b"])


class Policy(unittest.TestCase):
    def setUp(self):
        tree = ET.parse(os.path.join(ROOT, "dist", "org.fiordlandlinux.weka.policy"))
        self.actions = tree.getroot().findall("action")

    def test_single_action(self):
        self.assertEqual([a.get("id") for a in self.actions], ["org.fiordlandlinux.weka.apply"])

    def test_requires_admin_never_free(self):
        for a in self.actions:
            for tag in ("allow_any", "allow_inactive", "allow_active"):
                self.assertIn(a.find(f"defaults/{tag}").text, ("auth_admin", "auth_admin_keep"))

    def test_exec_path_and_argv1_pinned(self):
        a = self.actions[0]
        ann = {x.get("key"): x.text for x in a.findall("annotate")}
        self.assertEqual(ann["org.freedesktop.policykit.exec.path"], "/usr/lib/weka/weka-helper")
        self.assertEqual(ann["org.freedesktop.policykit.exec.argv1"], "apply")
        self.assertNotIn("org.freedesktop.policykit.imply", ann)


SHIM = r"""#!{python}
import json
import os
import sys
import time

STATE = {state!r}
ROOT = {root!r}
ALIAS = ROOT + "/etc/systemd/system/display-manager.service"
name = os.path.basename(sys.argv[0])
args = sys.argv[1:]
with open(STATE) as f:
    st = json.load(f)
st["calls"].append([name, *args])


def done(code=0):
    with open(STATE, "w") as f:
        json.dump(st, f)
    sys.exit(code)


if name == "snapper":
    if st.get("hold"):
        with open(st["hold"], "w") as f:
            f.write(str(os.getppid()))
        while os.path.exists(st["hold"]):
            time.sleep(0.01)
    mode = st.get("snapper", "ok")
    if mode == "fail":
        print("creating snapshot failed", file=sys.stderr)
        done(1)
    num = {{"ok": "7", "zero": "0", "junk": "7 ok", "nodir": "8"}}[mode]
    if mode in ("ok", "zero", "junk"):
        os.makedirs(f"{{ROOT}}/.snapshots/{{num}}/snapshot", exist_ok=True)
    print(num)
    done()
if name == "systemctl":
    if args == ["daemon-reload"]:
        done()
    mode = st.get("systemctl", "ok")
    if mode == "drop" and os.path.lexists(ALIAS):
        os.unlink(ALIAS)
    if mode in ("fail", "drop"):
        done(1)
    if mode == "ok":
        if os.path.lexists(ALIAS):
            os.unlink(ALIAS)
        os.symlink("/usr/lib/systemd/system/" + args[-1], ALIAS)
    done()
have = set(st["installed"])
targets = args[args.index("--") + 1:] if "--" in args else []
if args[0] == "-Qq":
    st["qq"] = st.get("qq", 0) + 1
    if st["qq"] in st.get("qq_fail", []):
        done(1)
    print("\n".join(sorted(have)))
    done()
if args[0] in ("-Syu", "-Syuu"):
    if st.get("install_fail"):
        done(1)
    st["installed"] = sorted(have | set(targets))
    done()
if args[0] == "-D":
    st["explicit"] = st.get("explicit", []) + targets
    done(st.get("mark_rc", 0))


def needed(t):
    user = st.get("deps", {{}}).get(t)
    return t in st.get("needed", []) or (user in have and user not in targets)


if args[0] == "-Ru" and "--print" in args:
    if st.get("print_fail"):
        done(1)
    print("\n".join(t for t in targets if not needed(t)))
    done()
if args[0] == "-Ru":
    if set(targets) & set(st.get("stuck", [])):
        print("error: failed to commit transaction")
        done(1)
    gone = {{t for t in targets if not needed(t)}}
    st["installed"] = sorted(have - gone)
    for path in st.get("unlink_on_remove", []):
        if os.path.exists(ROOT + path):
            os.unlink(ROOT + path)
    done()
done(64)
"""


class FakeSys:
    def __init__(self, root):
        self.root = root

    def exists(self, path):
        return os.path.exists(self.root + path)


def touch(path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    open(path, "w").close()


class Sandbox(unittest.TestCase):
    PLAN = {"install": ["sddm", "plasma-desktop"], "switch_dm": True, "kept_apps": {}, "remove": ["gnome-shell", "mutter"]}
    INSTALLED = ["gdm", "gnome-shell", "mutter", "nautilus", "pacman"]

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.root = os.path.join(self.tmp, "root")
        self.bin = os.path.join(self.tmp, "bin")
        os.makedirs(self.bin)
        os.makedirs(self.root + "/etc/systemd/system")
        for unit in ("sddm", "gdm"):
            touch(f"{self.root}/usr/lib/systemd/system/{unit}.service")
        touch(self.root + "/usr/share/wayland-sessions/plasma.desktop")
        touch(self.root + helper.SNAPPER_CONFIG)
        os.symlink("/usr/lib/systemd/system/gdm.service", self.root + helper.ALIAS)
        self.state = os.path.join(self.tmp, "state.json")
        self.set(calls=[], installed=self.INSTALLED)
        shim = os.path.join(self.tmp, "shim")
        with open(shim, "w") as f:
            f.write(SHIM.format(python=sys.executable, state=self.state, root=self.root))
        os.chmod(shim, 0o755)
        for name in ("pacman", "snapper", "systemctl"):
            os.symlink(shim, os.path.join(self.bin, name))
        for target, attr, value in ((helper, "ROOT", self.root), (helper, "SAFE_PATH", self.bin)):
            patcher = mock.patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.dict(os.environ, {"PATH": self.bin})
        patcher.start()
        self.addCleanup(patcher.stop)

    def set(self, **kw):
        st = {}
        if os.path.exists(self.state):
            with open(self.state) as f:
                st = json.load(f)
        st.update(kw)
        with open(self.state, "w") as f:
            json.dump(st, f)

    def get(self, key, default=None):
        with open(self.state) as f:
            return json.load(f).get(key, default)

    def calls(self, name=None):
        return [c for c in self.get("calls") if name is None or c[0] == name]

    def apply(self, **kw):
        p = {**self.PLAN, **kw}
        buf = io.StringIO()
        self.error = None
        with contextlib.redirect_stdout(buf):
            try:
                helper.apply_plan(FakeSys(self.root), p, {"plasma": None}, "plasma", "tester")
            except RuntimeError as e:
                self.error = str(e)
        self.lines = [line.split("\t", 1) for line in buf.getvalue().splitlines()]
        self.assertTrue(all(len(x) == 2 for x in self.lines))
        return self.error

    def kind(self, kind):
        return [t for k, t in self.lines if k == kind]

    def alias(self):
        return os.readlink(self.root + helper.ALIAS) if os.path.lexists(self.root + helper.ALIAS) else None

    def removed(self):
        return any(c[:2] == ["pacman", "-Ru"] and "--print" not in c for c in self.calls())


class Shims(Sandbox):
    def test_only_shims_are_reachable(self):
        for name in ("pacman", "snapper", "systemctl"):
            self.assertEqual(os.path.dirname(shutil.which(name, path=helper.env()["PATH"])), self.bin)

    def test_happy_path(self):
        self.assertIsNone(self.apply())
        self.assertEqual(self.kind("done"), ["plasma"])
        self.assertEqual(self.kind("snapshot"), ["7"])
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/sddm.service")
        self.assertEqual(self.kind("leftover"), [])
        self.assertEqual(self.kind("warn"), [])
        self.assertNotIn("gnome-shell", self.get("installed"))


class Snapshot(Sandbox):
    def test_verified_number_reported_before_any_change(self):
        self.apply()
        self.assertEqual(self.kind("snapshot"), ["7"])
        names = [c[0] for c in self.calls()]
        self.assertEqual(names[0], "snapper")
        self.assertIn("--print-number", self.calls("snapper")[0])
        self.assertLess(self.lines.index(["snapshot", "7"]), self.lines.index(["step", "install"]))

    def aborted(self):
        self.assertIn("could not take a recovery snapshot, nothing was changed", self.error)
        self.assertEqual(self.calls("pacman"), [])
        self.assertEqual(self.calls("systemctl"), [])
        self.assertEqual(self.kind("snapshot"), [])
        self.assertEqual(self.kind("done"), [])
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/gdm.service")

    def test_snapper_failure_aborts(self):
        self.set(snapper="fail")
        self.apply()
        self.aborted()
        self.assertIn("creating snapshot failed", self.kind("log"))

    def test_zero_number_aborts(self):
        self.set(snapper="zero")
        self.apply()
        self.aborted()

    def test_unparseable_number_aborts(self):
        self.set(snapper="junk")
        self.apply()
        self.aborted()

    def test_number_without_snapshot_dir_aborts(self):
        self.set(snapper="nodir")
        self.apply()
        self.aborted()

    def test_missing_snapper_reported_and_continues(self):
        os.unlink(os.path.join(self.bin, "snapper"))
        self.assertIsNone(self.apply())
        self.assertEqual(self.kind("snapshot"), [])
        self.assertEqual(self.kind("nosnapshot"), ["snapper is not set up on this system"])
        self.assertEqual(self.kind("done"), ["plasma"])

    def test_missing_root_config_reported_and_continues(self):
        os.unlink(self.root + helper.SNAPPER_CONFIG)
        self.assertIsNone(self.apply())
        self.assertEqual(self.calls("snapper"), [])
        self.assertEqual(len(self.kind("nosnapshot")), 1)
        self.assertEqual(self.kind("done"), ["plasma"])


class LoginSwitch(Sandbox):
    def stopped(self):
        self.assertIsNotNone(self.error)
        self.assertIn("nothing was removed", self.error)
        self.assertFalse(self.removed())
        self.assertEqual(self.get("explicit", []), [])
        self.assertEqual(self.kind("done"), [])

    def test_enable_failure_puts_old_alias_back(self):
        self.set(systemctl="drop")
        self.apply()
        self.stopped()
        self.assertIn("the previous one was put back", self.error)
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/gdm.service")

    def test_enable_failure_keeps_relative_or_unknown_link_exactly(self):
        os.unlink(self.root + helper.ALIAS)
        os.symlink("../../../usr/lib/systemd/system/xdm.service", self.root + helper.ALIAS)
        self.set(systemctl="drop")
        self.apply()
        self.stopped()
        self.assertEqual(self.alias(), "../../../usr/lib/systemd/system/xdm.service")

    def test_enable_failure_without_previous_alias_leaves_none(self):
        os.unlink(self.root + helper.ALIAS)
        self.set(systemctl="fail")
        self.apply()
        self.stopped()
        self.assertIsNone(self.alias())

    def test_enable_success_without_alias_switch_is_rolled_back(self):
        self.set(systemctl="noop")
        self.apply()
        self.stopped()
        self.assertIn("does not point to sddm.service", self.error)
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/gdm.service")

    def test_alias_only_counts_when_its_unit_exists(self):
        self.assertEqual(helper.link_unit("/usr/lib/systemd/system/sddm.service"), "sddm.service")
        self.assertEqual(helper.link_unit("../../../usr/lib/systemd/system/sddm.service"), "sddm.service")
        self.assertIsNone(helper.link_unit("/usr/lib/systemd/system/xdm.service"))
        self.assertIsNone(helper.link_unit(None))
        os.unlink(self.root + helper.ALIAS)
        os.symlink("/usr/lib/systemd/system/xdm.service", self.root + helper.ALIAS)
        self.assertIsNone(helper.alias_unit())

    def test_regular_file_alias_is_refused(self):
        os.unlink(self.root + helper.ALIAS)
        touch(self.root + helper.ALIAS)
        self.apply()
        self.stopped()
        self.assertIn("is not a link", self.error)
        self.assertEqual(self.calls("systemctl"), [])
        self.assertTrue(os.path.isfile(self.root + helper.ALIAS))

    def test_unchanged_manager_with_correct_alias_is_left_alone(self):
        os.unlink(self.root + helper.ALIAS)
        os.symlink("/usr/lib/systemd/system/sddm.service", self.root + helper.ALIAS)
        self.assertIsNone(self.apply(switch_dm=False))
        self.assertEqual(self.calls("systemctl"), [])
        self.assertEqual(self.kind("done"), ["plasma"])

    def test_unchanged_manager_with_wrong_alias_is_switched(self):
        self.assertIsNone(self.apply(switch_dm=False))
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/sddm.service")
        self.assertIn(["systemctl", "enable", "--force", "sddm.service"], self.calls("systemctl"))

    def test_no_disable_before_enable(self):
        self.apply()
        verbs = [c[1] for c in self.calls("systemctl")]
        self.assertNotIn("disable", verbs)

    def test_final_check_restores_previous_manager(self):
        self.set(unlink_on_remove=["/usr/lib/systemd/system/sddm.service"])
        self.apply()
        self.assertIn("login check failed", self.error)
        self.assertIn("display-manager.service does not point to sddm.service", self.error)
        self.assertIn("the previous login screen was put back", self.error)
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/gdm.service")
        self.assertEqual(self.kind("done"), [])

    def test_install_failure_changes_nothing_else(self):
        self.set(install_fail=True)
        self.apply()
        self.assertIn("pacman failed with code 1", self.error)
        self.assertEqual(self.calls("systemctl"), [])
        self.assertFalse(self.removed())
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/gdm.service")


class Removal(Sandbox):
    def test_bulk_failure_falls_back_and_names_leftovers(self):
        self.set(stuck=["mutter"])
        self.assertIsNone(self.apply())
        removals = [c for c in self.calls("pacman") if c[1] == "-Ru" and "--print" not in c]
        self.assertEqual(removals, [["pacman", "-Ru", "--noconfirm", "--", "gnome-shell", "mutter"],
                                    ["pacman", "-Ru", "--noconfirm", "--", "gnome-shell"],
                                    ["pacman", "-Ru", "--noconfirm", "--", "mutter"]])
        self.assertIn("could not remove mutter, pacman failed with code 1", self.kind("log"))
        self.assertEqual(self.kind("leftover"), ["mutter"])
        self.assertEqual(self.kind("done"), ["plasma"])
        self.assertLess(self.lines.index(["leftover", "mutter"]), self.lines.index(["done", "plasma"]))

    def test_dependency_skipped_by_fallback_order_is_retried(self):
        self.set(installed=self.INSTALLED + ["a-lib", "z-broken"], deps={"a-lib": "mutter"}, stuck=["z-broken"])
        self.assertIsNone(self.apply(remove=["a-lib", "mutter", "z-broken"]))
        self.assertIn(["pacman", "-Ru", "--noconfirm", "--", "a-lib"], self.calls("pacman"))
        self.assertNotIn("a-lib", self.get("installed"))
        self.assertNotIn("mutter", self.get("installed"))
        self.assertEqual(self.kind("leftover"), ["z-broken"])

    def test_fallback_lists_installed_packages_once_per_pass(self):
        extra = [f"pkg{i}" for i in range(8)]
        self.set(installed=self.INSTALLED + extra, stuck=["mutter"])
        self.assertIsNone(self.apply(remove=["mutter", *extra]))
        self.assertEqual(self.kind("leftover"), ["mutter"])
        self.assertEqual(self.calls("pacman").count(["pacman", "-Qq"]), 3)

    def test_dependency_of_a_failed_package_is_a_leftover(self):
        self.set(installed=self.INSTALLED + ["a-lib"], deps={"a-lib": "mutter"}, stuck=["mutter"])
        self.assertIsNone(self.apply(remove=["a-lib", "mutter"]))
        self.assertEqual(self.kind("leftover"), ["a-lib mutter"])

    def test_silent_skip_is_checked_even_when_pacman_succeeds(self):
        self.set(needed=["mutter"])
        self.assertIsNone(self.apply())
        self.assertIn(["pacman", "-Ru", "--print", "--print-format", "%n", "--", "mutter"], self.calls("pacman"))
        self.assertEqual(self.kind("leftover"), [])
        self.assertIn("kept because installed packages still need them: mutter", self.kind("log"))
        self.assertEqual(self.kind("done"), ["plasma"])

    def test_needed_and_failed_are_told_apart(self):
        self.set(needed=["mutter"], stuck=["gnome-shell"])
        self.assertIsNone(self.apply())
        self.assertEqual(self.kind("leftover"), ["gnome-shell"])

    def test_unclassifiable_leftovers_are_reported(self):
        self.set(stuck=["mutter"], print_fail=True)
        self.assertIsNone(self.apply())
        self.assertEqual(self.kind("leftover"), ["mutter"])

    def test_failed_check_after_removal_is_a_warning_not_a_false_list(self):
        self.set(qq_fail=[2])
        self.assertIsNone(self.apply())
        self.assertEqual(self.kind("leftover"), [])
        self.assertEqual(self.kind("warn"), ["could not check which old packages were removed"])
        self.assertEqual(self.kind("done"), ["plasma"])

    def test_failed_listing_before_removal_removes_nothing(self):
        self.set(qq_fail=[1])
        self.assertIsNone(self.apply())
        self.assertFalse(self.removed())
        self.assertEqual(self.kind("warn"), ["could not list installed packages, so the old packages were not removed"])
        self.assertEqual(self.kind("leftover"), [])

    def test_only_installed_targets_are_removed(self):
        self.assertIsNone(self.apply(remove=["gnome-shell", "not-installed"]))
        self.assertIn(["pacman", "-Ru", "--noconfirm", "--", "gnome-shell"], self.calls("pacman"))
        self.assertEqual(self.kind("leftover"), [])

    def test_kept_apps_marked_before_removal(self):
        self.assertIsNone(self.apply(kept_apps={"nautilus": "files"}))
        calls = self.calls("pacman")
        mark = calls.index(["pacman", "-D", "--asexplicit", "--", "nautilus"])
        first = next(i for i, c in enumerate(calls) if c[1] == "-Ru")
        self.assertLess(mark, first)
        self.assertEqual(self.kind("warn"), [])

    def test_kept_app_marking_failure_warns(self):
        self.set(mark_rc=1)
        self.assertIsNone(self.apply(kept_apps={"nautilus": "files"}))
        self.assertEqual(len(self.kind("warn")), 1)
        self.assertEqual(self.kind("done"), ["plasma"])

    def test_missing_kept_app_warns(self):
        self.assertIsNone(self.apply(kept_apps={"nautilus": "files", "gone": "x"}))
        self.assertIn(["pacman", "-D", "--asexplicit", "--", "nautilus"], self.calls("pacman"))
        self.assertEqual(len(self.kind("warn")), 1)


DRIVER = """
import importlib.machinery
import importlib.util
import os
import sys

sys.path.insert(0, {repo!r})
loader = importlib.machinery.SourceFileLoader("weka_helper", {helper!r})
spec = importlib.util.spec_from_loader("weka_helper", loader)
h = importlib.util.module_from_spec(spec)
loader.exec_module(h)
h.ROOT = {root!r}
h.SAFE_PATH = {bin!r}


class S:
    def exists(self, path):
        return os.path.exists(h.ROOT + path)


sys.stdin.read()
h.apply_plan(S(), {plan!r}, {{"plasma": None}}, "plasma", "tester")
open({marker!r}, "w").close()
"""


class Output(Sandbox):
    def test_lines_cannot_be_forged(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            helper.out("log", "x\ndone\tplasma\rerror\tfake")
        self.assertEqual(buf.getvalue().count("\n"), 1)
        self.assertTrue(buf.getvalue().startswith("log\t"))

    def driver(self):
        driver = os.path.join(self.tmp, "driver.py")
        self.marker = os.path.join(self.tmp, "finished")
        with open(driver, "w") as f:
            f.write(DRIVER.format(repo=ROOT, helper=os.path.join(ROOT, "weka-helper"), root=self.root, bin=self.bin,
                                  plan=self.PLAN, marker=self.marker))
        return subprocess.Popen([sys.executable, "-I", driver], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, env={"PATH": self.bin}, cwd=self.tmp, start_new_session=True)

    def finished(self, p, err):
        self.assertEqual(p.returncode, 0, err)
        self.assertTrue(os.path.exists(self.marker))
        self.assertTrue(self.removed())
        self.assertEqual(self.alias(), "/usr/lib/systemd/system/sddm.service")

    def test_closed_ui_does_not_abort_the_change(self):
        p = self.driver()
        p.stdout.close()
        _, err = p.communicate(b"", timeout=120)
        self.finished(p, err)

    def test_terminal_hangup_and_interrupt_do_not_abort_the_change(self):
        hold = os.path.join(self.tmp, "hold")
        self.set(hold=hold)
        p = self.driver()
        p.stdin.close()
        deadline = time.monotonic() + 60
        while not (os.path.exists(hold) and open(hold).read()):
            self.assertIsNone(p.poll())
            self.assertLess(time.monotonic(), deadline)
            time.sleep(0.01)
        os.killpg(p.pid, signal.SIGINT)
        os.killpg(p.pid, signal.SIGHUP)
        os.unlink(hold)
        _, err = p.communicate(timeout=120)
        self.finished(p, err)


if __name__ == "__main__":
    unittest.main()
