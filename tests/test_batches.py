import unittest

import launcher_core as core


class BatchTests(unittest.TestCase):
    def test_last_batch_is_shorter(self):
        split = core.batches(45, 10)
        self.assertEqual([len(b) for b in split], [10, 10, 10, 10, 5])
        self.assertEqual(sum(split, []), list(range(1, 46)))
