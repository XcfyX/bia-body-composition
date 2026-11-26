#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""纯 unittest，不依赖 pytest：python -m unittest discover -s tests"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import bia  # noqa: E402


class TestProperties(unittest.TestCase):
    """不依赖具体数值的结构性约束——这些无论公式怎么调都必须成立。"""

    def test_fat_and_ffm_sum_to_weight(self):
        r = bia.estimate_body_composition(72.85, 174, 22, "male", [543, 486])
        self.assertAlmostEqual(r["fat_mass_kg"] + r["fat_free_mass_kg"], 72.85, delta=0.2)

    def test_higher_impedance_means_more_fat(self):
        """同样体重身高，阻抗越大（越"瘦"的电流通路越差）体脂应该越高。"""
        low = bia.estimate_body_composition(70, 174, 30, "male", [400])
        high = bia.estimate_body_composition(70, 174, 30, "male", [800])
        self.assertGreater(high["body_fat_percent"], low["body_fat_percent"])

    def test_male_lower_fat_than_female_same_body(self):
        m = bia.estimate_body_composition(65, 170, 30, "male", [500])
        f = bia.estimate_body_composition(65, 170, 30, "female", [500])
        self.assertLess(m["body_fat_percent"], f["body_fat_percent"])

    def test_no_impedance_falls_back_to_bmi(self):
        r = bia.estimate_body_composition(70, 175, 30, "male", [])
        self.assertEqual(r["model"], "deurenberg_bmi_fallback")
        self.assertIsNone(r["resistance_ohm"])

    def test_invalid_impedance_is_ignored(self):
        """电极没接触好时秤会报 0，必须当成"没有阻抗"而不是真的 0 欧姆。"""
        r = bia.estimate_body_composition(70, 175, 30, "male", [0, 0])
        self.assertEqual(r["model"], "deurenberg_bmi_fallback")

    def test_out_of_range_impedance_falls_back(self):
        r = bia.estimate_body_composition(70, 175, 30, "male", [5000])
        self.assertEqual(r["model"], "deurenberg_bmi_fallback")

    def test_second_channel_used_if_first_invalid(self):
        r = bia.estimate_body_composition(70, 175, 30, "male", [0, 520])
        self.assertEqual(r["resistance_ohm"], 520.0)

    def test_returns_none_on_bad_input(self):
        for args in [(0, 175, 30, "male"), (70, 0, 30, "male"), (70, 175, 0, "male")]:
            self.assertIsNone(bia.estimate_body_composition(*args))
        self.assertIsNone(bia.estimate_body_composition("x", 175, 30, "male"))

    def test_sex_aliases(self):
        a = bia.estimate_body_composition(70, 175, 30, "male", [500])
        b = bia.estimate_body_composition(70, 175, 30, "男", [500])
        c = bia.estimate_body_composition(70, 175, 30, "1", [500])
        self.assertEqual(a["body_fat_percent"], b["body_fat_percent"])
        self.assertEqual(a["body_fat_percent"], c["body_fat_percent"])

    def test_percentages_are_clamped(self):
        """极端输入不能让百分比跑到负数或超过 100。"""
        for w, h, imp in [(300, 150, 300), (30, 200, 1200)]:
            r = bia.estimate_body_composition(w, h, 40, "male", [imp])
            self.assertGreaterEqual(r["body_fat_percent"], 3.0)
            self.assertLessEqual(r["body_fat_percent"], 60.0)
            self.assertGreater(r["muscle_percent"], 0)
            self.assertLess(r["muscle_percent"], 100)


class TestRegression(unittest.TestCase):
    """回归基准：由当前实现生成，用于防止后续改动引入数值漂移。"""

    CASES = [
        # weight, height, age, sex, impedances, 期望
        (72.85, 174, 22, "male", [543, 486],
         dict(body_fat_percent=16.3, model="segal_3a_male_lt20",
              fat_free_mass_kg=61.0, muscle_percent=79.2, water_percent=58.6, bone_mass_kg=3.3)),
        (90.0, 180, 35, "male", [450, 430],
         dict(body_fat_percent=18.3, model="segal_3a_male_lt20",
              fat_free_mass_kg=73.5, muscle_percent=77.2, water_percent=57.2, bone_mass_kg=4.0)),
        (55.0, 162, 28, "female", [650, 620],
         dict(body_fat_percent=24.6, model="segal_3c_female_lt30",
              fat_free_mass_kg=41.5, muscle_percent=71.4, water_percent=52.8, bone_mass_kg=2.2)),
        (48.0, 158, 19, "female", [],
         dict(body_fat_percent=22.0, model="deurenberg_bmi_fallback",
              fat_free_mass_kg=37.4, muscle_percent=74.0, water_percent=54.6, bone_mass_kg=1.9)),
        (110.0, 178, 55, "male", [380, 370],
         dict(body_fat_percent=32.5, model="segal_3b_male_ge20",
              fat_free_mass_kg=74.3, muscle_percent=63.0, water_percent=47.3, bone_mass_kg=5.0)),
    ]

    def test_snapshots(self):
        for w, h, a, sex, imp, expected in self.CASES:
            with self.subTest(case=(w, h, a, sex, imp)):
                r = bia.estimate_body_composition(w, h, a, sex, imp)
                for key, want in expected.items():
                    self.assertEqual(r[key], want, f"{key} 期望 {want}，实际 {r[key]}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
