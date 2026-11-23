import unittest

from weights import class_weights


class WeightTests(unittest.TestCase):
    def test_none_is_plain_loss(self):
        self.assertIsNone(class_weights(["a", "b"], ["a", "b"], "none"))

    def test_rarer_class_weighs_more_and_mean_is_one(self):
        w = class_weights(["a"] * 100 + ["b"] * 25, ["a", "b"], "sqrt_inverse")
        self.assertAlmostEqual(sum(w) / 2, 1.0)
        self.assertAlmostEqual(w[1] / w[0], 2.0)  # 4x fewer images -> 2x the weight

    def test_class_without_images_is_an_error(self):
        with self.assertRaises(ValueError):
            class_weights(["a"], ["a", "b"], "sqrt_inverse")
        with self.assertRaises(ValueError):
            class_weights(["a"], ["a"], "bogus")


if __name__ == "__main__":
    unittest.main()
