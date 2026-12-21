"""Volume behavior regression for on-air media playback."""
import unittest
from library import perceptual_volume


class PerceptualVolumeTests(unittest.TestCase):
    def test_audible_levels_are_not_nearly_equal(self):
        self.assertEqual(perceptual_volume(0), 0)
        self.assertEqual(perceptual_volume(100), 1)
        self.assertAlmostEqual(perceptual_volume(20), 0.008)
        self.assertAlmostEqual(perceptual_volume(50), 0.125)
        self.assertLess(perceptual_volume(20), perceptual_volume(50))
        self.assertLess(perceptual_volume(50), perceptual_volume(100))

    def test_clamp_and_monotonic_steps(self):
        self.assertEqual(perceptual_volume(-5), 0)
        self.assertEqual(perceptual_volume(105), 1)
        levels = [perceptual_volume(i) for i in range(101)]
        self.assertTrue(all(a < b for a, b in zip(levels, levels[1:])))


if __name__ == '__main__':
    unittest.main()
