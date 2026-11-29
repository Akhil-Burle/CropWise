import unittest
from collections import Counter
from sampling import ClassCappedSampler
from weights import class_weights

LABELS = ["big"] * 50 + ["mid"] * 10 + ["small"] * 3


class SamplerTests(unittest.TestCase):
    def test_cap_limits_every_class_and_never_drops_small_ones(self):
        s = ClassCappedSampler(LABELS, cap=10, seed=1)
        picked = list(s)
        self.assertEqual(len(picked), len(s))
        self.assertEqual(len(picked), 10 + 10 + 3)
        self.assertEqual(Counter(LABELS[i] for i in picked), Counter(big=10, mid=10, small=3))
        self.assertEqual(len(set(picked)), len(picked), "no image twice in one epoch")

    def test_each_epoch_draws_a_different_subset_and_all_images_get_used(self):
        s = ClassCappedSampler(LABELS, cap=10, seed=1)
        used = set()
        for epoch in range(40):
            s.epoch = epoch
            used |= set(s)
        self.assertEqual(len(used), len(LABELS))

    def test_draw_is_reproducible_for_the_same_seed_and_epoch(self):
        a, b = ClassCappedSampler(LABELS, 10, seed=7), ClassCappedSampler(LABELS, 10, seed=7)
        a.epoch = b.epoch = 5
        self.assertEqual(list(a), list(b))
        b.epoch = 6
        self.assertNotEqual(list(a), list(b))

    def test_zero_cap_is_a_plain_shuffle_of_everything(self):
        s = ClassCappedSampler(LABELS, cap=0, seed=1)
        self.assertEqual(sorted(s), list(range(len(LABELS))))
        self.assertEqual(len(s), len(LABELS))


class CappedWeightTests(unittest.TestCase):
    def test_cap_flattens_the_weights_of_classes_above_it(self):
        uncapped = class_weights(LABELS, ["big", "mid", "small"], "sqrt_inverse")
        capped = class_weights(LABELS, ["big", "mid", "small"], "sqrt_inverse", cap=10)
        self.assertAlmostEqual(capped[0], capped[1])  # both are shown 10 images per epoch
        self.assertNotAlmostEqual(uncapped[0], uncapped[1])
        self.assertAlmostEqual(sum(capped) / 3, 1.0)


class RepeatTests(unittest.TestCase):
    def test_repeated_images_appear_that_many_times_after_the_cap(self):
        repeats = [1] * 50 + [1] * 10 + [4] * 3          # the three "small" images are the real-world ones
        s = ClassCappedSampler(LABELS, cap=10, seed=1, repeats=repeats)
        picked = list(s)
        self.assertEqual(len(picked), len(s))
        self.assertEqual(Counter(LABELS[i] for i in picked), Counter(big=10, mid=10, small=12))
        self.assertEqual(Counter(i for i in picked if LABELS[i] == "small"), Counter({60: 4, 61: 4, 62: 4}))

    def test_repeats_without_a_cap(self):
        s = ClassCappedSampler(["a", "b"], cap=0, repeats=[1, 3])
        self.assertEqual(sorted(s), [0, 1, 1, 1])
        self.assertEqual(len(s), 4)

    def test_bad_repeats_are_rejected(self):
        with self.assertRaises(ValueError):
            ClassCappedSampler(["a", "b"], cap=0, repeats=[1])
        with self.assertRaises(ValueError):
            ClassCappedSampler(["a", "b"], cap=0, repeats=[1, 0])


if __name__ == "__main__":
    unittest.main()
