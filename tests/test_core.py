import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import launcher_core as core  # noqa: E402
from launcher_core import ShortcutInfo, Target  # noqa: E402


class ParseSelectionTests(unittest.TestCase):
    def test_simple_range(self):
        self.assertEqual(core.parse_selection("1-8", 45), [1, 2, 3, 4, 5, 6, 7, 8])

    def test_list_and_ranges(self):
        self.assertEqual(core.parse_selection("1-3, 7, 10-12", 45), [1, 2, 3, 7, 10, 11, 12])

    def test_spaces_and_to_keyword(self):
        self.assertEqual(core.parse_selection("1 - 3", 45), [1, 2, 3])
        self.assertEqual(core.parse_selection("4 to 6", 45), [4, 5, 6])

    def test_duplicates_are_merged(self):
        self.assertEqual(core.parse_selection("1-3,2-4", 45), [1, 2, 3, 4])

    def test_all(self):
        self.assertEqual(core.parse_selection("ALL", 5), [1, 2, 3, 4, 5])

    def test_invalid_input(self):
        for bad in ["", "   ", "0", "46", "5-2", "abc", "1-", "1-46", ",,"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    core.parse_selection(bad, 45)


class ParseRangeTests(unittest.TestCase):
    def test_from_to(self):
        self.assertEqual(core.parse_range("1", "8", 45), list(range(1, 9)))
        self.assertEqual(core.parse_range(" 5 ", "30", 45), list(range(5, 31)))

    def test_single_box(self):
        self.assertEqual(core.parse_range("7", "", 45), [7])
        self.assertEqual(core.parse_range("", "7", 45), [7])

    def test_reversed_and_minus_sign(self):
        self.assertEqual(core.parse_range("8", "3", 45), [3, 4, 5, 6, 7, 8])
        self.assertEqual(core.parse_range("-2", "-4", 30), [2, 3, 4])

    def test_invalid(self):
        for a, b in [("", ""), ("0", "5"), ("1", "46"), ("a", "5"), ("1.5", "3")]:
            with self.subTest(a=a, b=b):
                with self.assertRaises(ValueError):
                    core.parse_range(a, b, 45)


class NormalizeUrlTests(unittest.TestCase):
    def test_empty_is_none(self):
        self.assertIsNone(core.normalize_url(""))
        self.assertIsNone(core.normalize_url("   "))
        self.assertIsNone(core.normalize_url(None))

    def test_adds_https(self):
        self.assertEqual(core.normalize_url("example.com"), "https://example.com")
        self.assertEqual(core.normalize_url("www.site.com/a/b"), "https://www.site.com/a/b")

    def test_keeps_full_urls(self):
        url = "https://a.com/x?y=1&z=2#top"
        self.assertEqual(core.normalize_url(f"  {url}  "), url)
        self.assertEqual(core.normalize_url("http://a.com"), "http://a.com")

    def test_local_addresses_use_http(self):
        self.assertEqual(core.normalize_url("localhost:3000"), "http://localhost:3000")
        self.assertEqual(core.normalize_url("192.168.1.5:8080/x"), "http://192.168.1.5:8080/x")

    def test_rejects_bad_values(self):
        for bad in ["foo", "two words.com", "ftp://x.com", "javascript://x"]:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    core.normalize_url(bad)

    def test_double_quote_is_escaped(self):
        self.assertEqual(core.normalize_url('https://a.com/"x'), "https://a.com/%22x")


class TargetTests(unittest.TestCase):
    def test_file_names(self):
        self.assertEqual(Target("main", 1).filename, "1.lnk")
        self.assertEqual(Target("main", 45).filename, "45.lnk")
        self.assertEqual(Target("minus", 1).filename, "-1.lnk")
        self.assertEqual(Target("minus", 30).filename, "-30.lnk")

    def test_labels(self):
        self.assertEqual(Target("main", 7).label, "7")
        self.assertEqual(Target("minus", 7).label, "-7")

    def test_all_targets(self):
        targets = core.all_targets(45, 30)
        self.assertEqual(len(targets), 75)
        self.assertEqual(targets[0], Target("main", 1))
        self.assertEqual(targets[-1], Target("minus", 30))

    def test_check_shortcuts(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "1.lnk").write_text("x")
            (Path(tmp) / "-2.lnk").write_text("x")
            found, missing = core.check_shortcuts(
                tmp, [Target("main", 1), Target("main", 2), Target("minus", 2)]
            )
        self.assertEqual(found, [Target("main", 1), Target("minus", 2)])
        self.assertEqual(missing, [Target("main", 2)])


class BuildCommandTests(unittest.TestCase):
    INFO = ShortcutInfo(
        path="1.lnk",
        target=r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        arguments='--profile-directory="Profile 1"',
    )

    def test_with_url(self):
        self.assertEqual(
            core.build_command(self.INFO, "https://a.com/?x=1&y=2"),
            '"C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe" '
            '--profile-directory="Profile 1" "https://a.com/?x=1&y=2"',
        )

    def test_new_window_goes_before_url(self):
        cmd = core.build_command(self.INFO, "https://a.com", new_window=True)
        self.assertTrue(cmd.endswith('--new-window "https://a.com"'))

    def test_without_arguments_or_url(self):
        info = ShortcutInfo(path="x.lnk", target=r"C:\chrome.exe")
        self.assertEqual(core.build_command(info), '"C:\\chrome.exe"')


class LaunchTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self._tmp.name)
        for name in ("1.lnk", "2.lnk", "-1.lnk"):
            (self.folder / name).write_text("x")
        self.opened = []
        self.started = []
        self.sleeps = []

    def tearDown(self):
        self._tmp.cleanup()

    def fake_resolver(self, paths):
        return {
            p: ShortcutInfo(path=p, target=r"C:\chrome.exe", arguments=f"--profile-directory={Path(p).stem}")
            for p in paths
        }

    def run_launch(self, targets, **kwargs):
        defaults = dict(
            resolver=self.fake_resolver,
            opener=lambda cmd, cwd: self.opened.append(cmd),
            starter=self.started.append,
            sleep=self.sleeps.append,
        )
        defaults.update(kwargs)
        return core.launch_targets(targets, self.folder, **defaults)

    def test_launch_with_url(self):
        targets = [Target("main", 1), Target("main", 2), Target("main", 3), Target("minus", 1)]
        results = self.run_launch(targets, url="https://a.com", delay_ms=600)

        self.assertEqual([r.ok for r in results], [True, True, False, True])
        self.assertEqual(results[2].message, "shortcut file not found")
        self.assertEqual(len(self.opened), 3)
        for cmd in self.opened:
            self.assertTrue(cmd.endswith('"https://a.com"'))
        self.assertEqual(self.started, [])
        self.assertEqual(self.sleeps, [0.6, 0.6, 0.6])

    def test_launch_without_url_does_not_read_shortcuts(self):
        def must_not_run(paths):
            raise AssertionError("resolver should not be used without a link")

        results = self.run_launch(
            [Target("main", 1), Target("minus", 1)], resolver=must_not_run, delay_ms=0
        )
        self.assertTrue(all(r.ok for r in results))
        self.assertEqual(self.started, [str(self.folder / "1.lnk"), str(self.folder / "-1.lnk")])
        self.assertEqual(self.opened, [])
        self.assertEqual(self.sleeps, [])

    def test_new_window_without_url_reads_shortcuts(self):
        results = self.run_launch([Target("main", 1)], new_window=True)
        self.assertTrue(results[0].ok)
        self.assertTrue(self.opened[0].endswith("--new-window"))

    def test_stop_between_launches(self):
        results = self.run_launch(
            [Target("main", 1), Target("main", 2)],
            url="https://a.com",
            should_stop=lambda: len(self.opened) >= 1,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(len(self.opened), 1)

    def test_resolver_failure_is_reported_per_shortcut(self):
        def broken(paths):
            raise OSError("PowerShell is blocked")

        results = self.run_launch([Target("main", 1), Target("main", 2)], url="https://a.com", resolver=broken)
        self.assertEqual([r.ok for r in results], [False, False])
        self.assertIn("PowerShell is blocked", results[0].message)
        self.assertEqual(self.opened, [])

    def test_shortcut_with_error_or_no_target(self):
        def odd(paths):
            return {
                str(self.folder / "1.lnk"): ShortcutInfo(path=str(self.folder / "1.lnk"), error="boom"),
                str(self.folder / "2.lnk"): ShortcutInfo(path=str(self.folder / "2.lnk"), target=""),
            }

        results = self.run_launch([Target("main", 1), Target("main", 2)], url="https://a.com", resolver=odd)
        self.assertEqual([r.ok for r in results], [False, False])
        self.assertIn("boom", results[0].message)
        self.assertIn("no target", results[1].message)

    def test_progress_callback(self):
        seen = []
        self.run_launch(
            [Target("main", 1), Target("main", 2)],
            url="https://a.com",
            on_progress=lambda done, total, res: seen.append((done, total, res.ok)),
        )
        self.assertEqual(seen, [(1, 2, True), (2, 2, True)])


class ConfigTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sub" / "config.json"
            cfg = core.load_config(path)
            cfg.update(url="example.com", delay_ms=1500, use_url=False, folder=r"D:\Shortcuts")
            core.save_config(cfg, path)
            again = core.load_config(path)
        self.assertEqual(again["url"], "example.com")
        self.assertEqual(again["delay_ms"], 1500)
        self.assertFalse(again["use_url"])
        self.assertEqual(again["folder"], r"D:\Shortcuts")

    def test_missing_and_broken_files_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            missing = core.load_config(Path(tmp) / "nope.json")
            broken_path = Path(tmp) / "broken.json"
            broken_path.write_text("{not json")
            broken = core.load_config(broken_path)
        for cfg in (missing, broken):
            self.assertEqual(cfg["main_count"], 45)
            self.assertEqual(cfg["minus_count"], 30)
            self.assertTrue(cfg["folder"])

    def test_values_are_clamped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"delay_ms": -5, "main_count": 99999, "minus_count": "x"}))
            cfg = core.load_config(path)
        self.assertEqual(cfg["delay_ms"], 0)
        self.assertEqual(cfg["main_count"], 200)
        self.assertEqual(cfg["minus_count"], 30)


if __name__ == "__main__":
    unittest.main()
