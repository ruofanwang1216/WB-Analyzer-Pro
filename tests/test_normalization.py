"""From band volumes to chart numbers: ratios, baseline, and the three kinds of error bar."""
from __future__ import annotations

import math
import unittest

from core import normalization
from core.normalization import ERROR_CI95, ERROR_SD, ERROR_SEM


class RatioTests(unittest.TestCase):
    def test_a_target_is_divided_by_its_reference_in_the_same_lane(self) -> None:
        self.assertEqual(normalization.ratio(10, 4), 2.5)
        self.assertIsNone(normalization.ratio(None, 4))
        self.assertIsNone(normalization.ratio(10, None))
        self.assertIsNone(normalization.ratio(10, 0))

    def test_a_target_that_is_not_divided_is_itself(self) -> None:
        self.assertEqual(normalization.ratio(10, None, divided=False), 10.0)
        self.assertEqual(normalization.ratio(10, 4, divided=False), 10.0)
        self.assertIsNone(normalization.ratio(None, 4, divided=False))

    def test_ratios_are_collected_per_group_over_the_replicates(self) -> None:
        target = [[10, 20, None], [12, 30, 8], None]
        reference = [[5, 5, 5], [6, 0, 4], [1, 1, 1]]

        ratios = normalization.group_ratios(target, reference)

        # Lane 2 of the second replicate has a zero reference: it is left out.
        self.assertEqual(ratios, [[2.0, 2.0], [4.0], [2.0]])
        self.assertEqual(
            normalization.group_ratios(target, [None, None, None], divided=False),
            [[10.0, 12.0], [20.0, 30.0], [8.0]],
        )

    def test_values_are_expressed_relative_to_the_baseline(self) -> None:
        self.assertEqual(normalization.normalize([[2.0, 4.0], [6.0]], 2.0), [[1.0, 2.0], [3.0]])


class ErrorBarTests(unittest.TestCase):
    VALUES = [1.0, 2.0, 3.0, 4.0]   # mean 2.5, sample SD 1.2910

    def test_sd_is_the_sample_standard_deviation(self) -> None:
        self.assertAlmostEqual(normalization.error_bar(self.VALUES, ERROR_SD), 1.2909944, places=6)

    def test_sem_is_sd_over_the_root_of_n(self) -> None:
        sd = normalization.error_bar(self.VALUES, ERROR_SD)
        self.assertAlmostEqual(normalization.error_bar(self.VALUES, ERROR_SEM), sd / 2.0, places=9)

    def test_the_95_percent_interval_uses_students_t(self) -> None:
        sem = normalization.error_bar(self.VALUES, ERROR_SEM)
        # t(0.975, 3 degrees of freedom) = 3.182
        self.assertAlmostEqual(normalization.error_bar(self.VALUES, ERROR_CI95), sem * 3.182, places=9)
        self.assertAlmostEqual(normalization.t_critical_95(2), 4.303)
        self.assertAlmostEqual(normalization.t_critical_95(30), 2.042)
        self.assertAlmostEqual(normalization.t_critical_95(120), 1.980, places=2)
        self.assertTrue(math.isnan(normalization.t_critical_95(0)))

    def test_one_value_has_no_error_bar(self) -> None:
        for kind in (ERROR_SD, ERROR_SEM, ERROR_CI95):
            self.assertIsNone(normalization.error_bar([3.0], kind))
            self.assertIsNone(normalization.error_bar([], kind))

    def test_summary_lists_every_kind(self) -> None:
        stats = normalization.summary(self.VALUES)

        self.assertEqual((stats["n"], stats["mean"]), (4, 2.5))
        self.assertAlmostEqual(stats["sd"], 1.2909944, places=6)
        self.assertAlmostEqual(stats["sem"], 0.6454972, places=6)
        self.assertAlmostEqual(stats["ci95"], 2.0539722, places=5)
        self.assertEqual(
            normalization.summary([7.0]), {"n": 1, "mean": 7.0, "sd": None, "sem": None, "ci95": None}
        )

    def test_labels(self) -> None:
        self.assertEqual(
            [normalization.error_label(kind) for kind in (ERROR_SD, ERROR_SEM, ERROR_CI95, "?")],
            ["SD", "SEM", "95% CI", "SD"],
        )


if __name__ == "__main__":
    unittest.main()
