import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtCore import QProcess
    from PySide6.QtGui import QGuiApplication
except ImportError:
    QProcess = None

if QProcess:
    import backend


@unittest.skipUnless(QProcess, "PySide6 is not installed")
class Lines(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.b = backend.Backend(demo=True)
        self.b._buf = ""
        self.b._reset()
        self.results = []
        self.b.finished.connect(lambda ok, msg: self.results.append((ok, msg)))
        patcher = mock.patch.object(backend.userconf, "apply_all")
        self.config = patcher.start()
        self.addCleanup(patcher.stop)

    def feed(self, *lines):
        for line in lines:
            self.b._line(line)

    def test_recovery_names_the_verified_snapshot(self):
        self.feed("snapshot\t42")
        self.assertIn("sudo fiordland-rollback 42", self.b.recovery)
        self.assertIn("Snapshot 42", self.b.recovery)

    def test_recovery_ignores_bad_snapshot_ids(self):
        self.feed("snapshot\t42; rm -rf /", "snapshot\t")
        self.assertEqual(self.b.recovery, "")

    def test_recovery_admits_there_is_no_snapshot(self):
        self.feed("nosnapshot\tsnapper is not set up on this system")
        self.assertIn("No recovery snapshot was taken", self.b.recovery)
        self.assertNotIn("rollback", self.b.recovery)

    def test_no_recovery_claim_without_snapshot_line(self):
        self.feed("step\tsnapshot", "log\tCreating snapshot 9", "done\tplasma")
        self.assertEqual(self.b.recovery, "")

    def test_reset_clears_previous_run(self):
        self.feed("snapshot\t3", "leftover\tkwin", "warn\tx")
        self.b._reset()
        self.assertEqual(self.b.recovery, "")
        self.assertEqual(self.b._summary(), "")

    def test_clean_success(self):
        self.feed("snapshot\t5", "done\tplasma")
        self.b._done(0)
        self.assertEqual(self.results, [(True, "")])
        self.config.assert_called_once()

    def test_partial_success_names_leftovers_and_warnings(self):
        self.feed("warn\tcould not check which old packages were removed", "leftover\tkwin plasma-workspace",
                  "done\tplasma")
        self.b._done(0)
        ok, msg = self.results[-1]
        self.assertTrue(ok)
        self.assertIn("Could not check which old packages were removed.", msg)
        self.assertIn("These packages could not be removed: kwin, plasma-workspace.", msg)

    def test_error_line_fails(self):
        self.feed("error\tlogin screen sddm did not install, nothing was removed")
        self.b._done(1)
        self.assertEqual(self.results, [(False, "login screen sddm did not install, nothing was removed")])
        self.config.assert_not_called()

    def test_done_with_nonzero_exit_fails(self):
        self.feed("done\tplasma")
        self.b._done(1)
        self.assertFalse(self.results[-1][0])
        self.config.assert_not_called()

    def test_done_with_crash_fails(self):
        self.feed("done\tplasma")
        self.b._done(0, QProcess.ExitStatus.CrashExit)
        self.assertFalse(self.results[-1][0])
        self.config.assert_not_called()

    def test_exit_without_done_fails(self):
        self.feed("step\tremove")
        self.b._done(0)
        self.assertFalse(self.results[-1][0])

    def test_cancelled_auth(self):
        self.b._done(126)
        self.assertEqual(self.results, [(False, "Authentication was cancelled. Nothing changed.")])

    def test_partial_last_line_is_read(self):
        self.b._buf = "done\tplasma"
        self.b._done(0)
        self.assertTrue(self.results[-1][0])


if __name__ == "__main__":
    unittest.main()
