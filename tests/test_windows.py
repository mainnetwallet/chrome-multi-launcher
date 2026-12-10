import unittest

from chrome_windows import Tracker, list_chrome_windows


class TrackerTests(unittest.TestCase):
    def test_only_new_windows_are_closed(self):
        windows, closed = {1, 2}, []
        tracker = Tracker(lambda: set(windows), closed.append)
        tracker.begin()
        windows.update({3, 4})
        self.assertEqual(tracker.scan(adopt=True), 2)
        windows.add(5)  # opened later by the user
        windows.discard(4)
        self.assertEqual(tracker.scan(adopt=False), 1)
        tracker.close_all()
        self.assertEqual(closed, [3])

    def test_listing_runs(self):
        self.assertIsInstance(list_chrome_windows(), set)
