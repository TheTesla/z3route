import unittest
import grid_router as gr


class TestGridRouter(unittest.TestCase):
    def test_crossing_one_layer(self):
        res = gr.run("crossing", 2, 1, 80, 80)
        self.assertEqual(res["routed"], 2)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_crossing_two_layers(self):
        res = gr.run("crossing", 2, 2, 80, 80)
        self.assertEqual(res["routed"], 2)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_bus_1000_nets(self):
        res = gr.run("bus", 1000, 1, 80, 4004)
        self.assertEqual(res["routed"], 1000)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_random_two_layers_verifies(self):
        res = gr.run("random", 20, 2, 60, 60)
        self.assertGreaterEqual(res["routed"], 18)
        self.assertTrue(res["verify_ok"], res["problems"])


if __name__ == "__main__":
    unittest.main()
