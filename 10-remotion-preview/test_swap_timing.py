import unittest

from swap_timing import plan_swap


class SwapTimingTests(unittest.TestCase):
    def setUp(self):
        self.clips = [
            {'src': 'a', 'from': 0, 'duration': 30, 'trim': 10, 'attrs': {}},
            {'src': 'b', 'from': 30, 'duration': 36, 'trim': 10, 'attrs': {}},
            {'src': 'c', 'from': 66, 'duration': 30, 'trim': 10, 'attrs': {}},
        ]
        self.paths = {name: name for name in 'abc'}

    def test_swap_keeps_cut_points_when_sources_fit(self):
        result = plan_swap(self.clips, 0, 30, self.paths, {}, lambda path, occupied: [(10 / 30, 4)])
        self.assertEqual([r[1:3] for r in result], [(0, 30), (30, 36), (66, 30)])
        self.assertEqual([r[0]['src'] for r in result], ['b', 'a', 'c'])

    def test_short_source_borrows_time_from_neighbors(self):
        windows = {'a': [(10 / 30, 40 / 30)], 'b': [(10 / 30, 4)], 'c': [(10 / 30, 4)]}
        result = plan_swap(self.clips, 0, 30, self.paths, {}, lambda path, occupied: windows[path])
        self.assertEqual(result[1][2], 30)
        self.assertEqual(result[0][1], 0)
        self.assertEqual(result[-1][1] + result[-1][2], 96)
        for a, b in zip(result, result[1:]):
            self.assertEqual(a[1] + a[2], b[1])
        self.assertTrue(all(abs(r[1] - c['from']) <= 9 for r, c in zip(result, self.clips)))

    def test_cannot_extend_neighbor_into_occupied_source(self):
        windows = {'a': [(10 / 30, 40 / 30)], 'b': [(10 / 30, 40 / 30)], 'c': [(10 / 30, 40 / 30)]}
        with self.assertRaises(ValueError):
            plan_swap(self.clips, 0, 30, self.paths, {}, lambda path, occupied: windows[path])


if __name__ == '__main__':
    unittest.main()
