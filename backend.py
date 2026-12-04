import os
import pwd
import threading

from PySide6.QtCore import Property, QObject, QProcess, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QFontDatabase, QGuiApplication

import desktops
import plan
import system
import userconf

HERE = os.path.dirname(os.path.abspath(__file__))
HELPER = "/usr/lib/weka/weka-helper"
POLKIT_AGENT = "/usr/lib/fiordland/polkit-agent"
STEPS = ["snapshot", "install", "login", "remove", "verify", "config"]
DEMO_CURRENT = {"plasma": None, "hyprland": "crest"}


class Backend(QObject):
    planReady = Signal("QVariantMap")
    planFailed = Signal(str)
    stepChanged = Signal()
    logAdded = Signal(str)
    finished = Signal(bool, str)
    recoveryChanged = Signal()
    _planDone = Signal("QVariantMap", str)
    darkChanged = Signal()

    def __init__(self, dry_run=False, demo=False, theme=""):
        super().__init__()
        self._dry = dry_run or demo
        self._demo = demo
        self._home = pwd.getpwuid(os.getuid()).pw_dir
        self._sys = plan.Sys()
        self._current = dict(DEMO_CURRENT) if demo else plan.detect(self._sys, self._home)
        self._session = "plasma" if demo else self._running()
        self._step = ""
        self._keep = {}
        self._default = ""
        self._proc = None
        self._snapshot = ""
        self._nosnapshot = ""
        self._leftover = []
        self._warnings = []
        self._gen = 0
        self._theme = theme
        self._low = system.low_end() if not demo else system.flag(os.environ, "WEKA_LOW_END") is True
        self._reduced = system.reduced_motion(low=self._low) if not demo else system.flag(os.environ, "WEKA_REDUCE_MOTION") is True
        self._symbols = "Material Symbols Rounded" in QFontDatabase.families()
        self._planDone.connect(self._onPlan)
        QGuiApplication.styleHints().colorSchemeChanged.connect(lambda *_: self.darkChanged.emit())

    @Property(bool, notify=darkChanged)
    def dark(self):
        if self._theme in ("light", "dark"):
            return self._theme == "dark"
        return QGuiApplication.styleHints().colorScheme() != Qt.ColorScheme.Light

    @Property(bool, constant=True)
    def lowEnd(self):
        return self._low

    @Property(bool, constant=True)
    def reducedMotion(self):
        return self._reduced

    @Property(bool, constant=True)
    def hasSymbols(self):
        return self._symbols


    def _running(self):
        names = os.environ.get("XDG_CURRENT_DESKTOP", "").lower().split(":")
        names += [os.environ.get("DESKTOP_SESSION", "").lower().rsplit("/", 1)[-1]]
        for d in desktops.DESKTOPS:
            if d["id"] in names or d["session"] in names or d["name"].lower() in names:
                return d["id"]
        if "kde" in names:
            return "plasma"
        return ""

    @Property(bool, constant=True)
    def dryRun(self):
        return self._dry

    @Property("QVariantList", constant=True)
    def catalogue(self):
        return desktops.catalogue()

    @Property("QVariantMap", constant=True)
    def current(self):
        return {k: v or "" for k, v in self._current.items()}

    @Property(str, constant=True)
    def running(self):
        return self._session

    @Property(str, constant=True)
    def currentDefault(self):
        if self._demo:
            return "plasma"
        dm =self._sys.current_dm()
        for did in self._current:
            if desktops.find(did)["dm"] == dm:
                return did
        return next(iter(self._current), "")

    @Property(str, notify=stepChanged)
    def step(self):
        return self._step

    @Property("QVariantList", constant=True)
    def steps(self):
        return STEPS

    @Property(str, notify=recoveryChanged)
    def recovery(self):
        if self._snapshot:
            return (f"Snapshot {self._snapshot} was taken before anything changed. To go back, run "
                    f"sudo fiordland-rollback {self._snapshot} and restart, or pick it under Fiordland snapshots "
                    "in the boot menu.")
        if self._nosnapshot:
            return f"No recovery snapshot was taken ({self._nosnapshot}), so there is no snapshot to go back to."
        return ""

    def _setStep(self, s):
        self._step = s
        self.stepChanged.emit()

    @Slot("QVariantMap", str, bool)
    def preview(self, keep, default, apps):
        keep = {k: (v or None) for k, v in keep.items()}
        try:
            plan.validate(keep, default)
        except ValueError as e:
            self.planFailed.emit(str(e))
            return
        self._gen += 1
        gen = self._gen

        def work():
            try:
                if self._demo:
                    p = self._demoPlan(keep, default)
                    p["gen"] = gen
                    self._planDone.emit(p, "")
                    return
                p = plan.build(self._sys, self._current, keep, default, apps, self._home)
                p["keep"] = {k: v or "" for k, v in p["keep"].items()}
                p["kept_apps"] = [{"pkg": k, "apps": v} for k, v in p["kept_apps"].items()]
                p["gen"] = gen
                self._planDone.emit(p, "")
            except Exception as e:
                self._planDone.emit({"gen": gen}, str(e))

        threading.Thread(target=work, daemon=True).start()

    def _demoPlan(self, keep, default):
        want, dropped = set(), set()
        for did, sid in keep.items():
            want |= set(desktops.packages(did, sid))
        for did, sid in self._current.items():
            if did not in keep or keep[did] != sid:
                dropped |= set(desktops.packages(did, sid))
        dm = desktops.find(default)["dm"]
        old = "sddm"
        return {
            "keep": {k: v or "" for k, v in keep.items()}, "default": default,
            "install": sorted(want - {p for d, s in self._current.items() for p in desktops.packages(d, s)}),
            "remove": sorted(dropped - want),
            "warnings": ["Your saved passwords are in KWallet, which only unlocks by itself inside KDE Plasma. "
                         "It stays installed with your passwords in it."] if "plasma" not in keep else [],
            "kept_apps": [{"pkg": "dolphin", "apps": ["org.kde.dolphin"]}],
            "dm": dm, "old_dm": old, "switch_dm": dm != old,
        }

    def _onPlan(self, p, err):
        if p.get("gen") != self._gen:
            return
        if err:
            self.planFailed.emit(err)
        else:
            self.planReady.emit(p)

    def _args(self, keep, default, apps):
        args = []
        for k, v in keep.items():
            args += ["--keep", f"{k}:{v}" if v else k]
        args += ["--default", default]
        if apps:
            args.append("--remove-apps")
        return args

    @Slot("QVariantMap", str, bool)
    def apply(self, keep, default, apps):
        keep = {k: (v or None) for k, v in keep.items()}
        self._keep, self._default = keep, default
        if self._dry:
            self._fake()
            return
        self._proc = QProcess(self)
        self._proc.setProcessChannelMode(QProcess.MergedChannels)
        self._proc.readyReadStandardOutput.connect(self._read)
        self._proc.finished.connect(self._done)
        self._buf = ""
        self._reset()
        args = ["pkexec", HELPER, "apply", *self._args(keep, default, apps)]
        if os.path.exists(POLKIT_AGENT):
            self._proc.start(POLKIT_AGENT, args)
        else:
            self._proc.start(args[0], args[1:])

    def _reset(self):
        self._error = ""
        self._ok = False
        self._snapshot = ""
        self._nosnapshot = ""
        self._leftover = []
        self._warnings = []
        self.recoveryChanged.emit()

    def _summary(self):
        parts = [w[:1].upper() + w[1:].rstrip(".") + "." for w in self._warnings]
        if self._leftover:
            parts.append("These packages could not be removed: " + ", ".join(self._leftover)
                         + ". The log says why, and you can remove them later.")
        return " ".join(parts)

    def _line(self, line):
        kind, _, text = line.partition("\t")
        if kind == "step":
            self._setStep(text)
        elif kind == "cmd":
            self.logAdded.emit("$ " + text)
        elif kind == "log":
            self.logAdded.emit(text)
        elif kind == "error":
            self._error = text
            self.logAdded.emit("error: " + text)
        elif kind == "done":
            self._ok = True
        elif kind == "snapshot" and text.isascii() and text.isdigit():
            self._snapshot = text
            self.recoveryChanged.emit()
            self.logAdded.emit(f"snapshot {text} taken")
        elif kind == "nosnapshot":
            self._nosnapshot = text
            self.recoveryChanged.emit()
            self.logAdded.emit(f"no snapshot: {text}")
        elif kind == "leftover":
            self._leftover = text.split()
            self.logAdded.emit("still installed: " + text)
        elif kind == "warn":
            self._warnings.append(text)
            self.logAdded.emit("warning: " + text)
        elif line.strip():
            self.logAdded.emit(line)

    def _read(self):
        self._buf += bytes(self._proc.readAllStandardOutput()).decode(errors="replace")
        *lines, self._buf = self._buf.split("\n")
        for line in lines:
            self._line(line)

    def _done(self, code, status=QProcess.ExitStatus.NormalExit):
        if self._buf:
            self._line(self._buf)
            self._buf = ""
        if code in (126, 127) and not self._ok:
            self.finished.emit(False, "Authentication was cancelled. Nothing changed.")
            return
        if not self._ok or code or status != QProcess.ExitStatus.NormalExit:
            self.finished.emit(False, self._error or f"Something went wrong (code {code}).")
            return
        self._config()

    def _config(self):
        self._setStep("config")
        summary = self._summary()
        try:
            userconf.apply_all(self._home, self._keep, self.logAdded.emit, current=self._current)
        except Exception as e:
            self.logAdded.emit(f"error: {e}")
            self.finished.emit(True, " ".join(filter(None, [
                "Desktops changed, but your config could not be updated fully. Check the log.", summary])))
            return
        self.finished.emit(True, summary)

    def _fake(self):
        seq = []
        for s in STEPS[:-1]:
            seq += [("step", s), ("cmd", f"pretend {s}"), ("log", "ok")]
        seq.append(("done", self._default))
        self._reset()

        def tick():
            if not seq:
                self._setStep("config")
                self.logAdded.emit("dry run: skipping config writes")
                self.finished.emit(True, "")
                return
            k, t = seq.pop(0)
            self._line(f"{k}\t{t}")
            QTimer.singleShot(250, tick)

        QTimer.singleShot(250, tick)

    @Slot()
    def reboot(self):
        if self._dry:
            self.logAdded.emit("dry run: would reboot")
            return
        QProcess.startDetached("systemctl", ["reboot"])

    @Slot()
    def logout(self):
        if self._dry:
            self.logAdded.emit("dry run: would log out")
            return
        sid = os.environ.get("XDG_SESSION_ID")
        if sid:
            QProcess.startDetached("loginctl", ["terminate-session", sid])
