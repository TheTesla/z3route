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

    def test_random_two_layers_all_routed(self):
        res = gr.run("random", 20, 2, 60, 60)
        self.assertEqual(res["routed"], 20)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_random_100_four_layers_all_routed(self):
        res = gr.run("random", 100, 4, 100, 100)
        self.assertEqual(res["routed"], 100)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_seed_shuffles_initial_order(self):
        res = gr.run("random", 20, 2, 60, 60, seed=7)
        self.assertEqual(res["routed"], 20)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_long_first_order(self):
        res = gr.run("random", 20, 2, 60, 60, long_first=True)
        self.assertEqual(res["routed"], 20)
        self.assertTrue(res["verify_ok"], res["problems"])

    def test_verify_board_reports_missing_net(self):
        width = height = 6
        nets = {0: ((0, 1, 1), (0, 3, 1)), 1: ((0, 1, 4), (0, 3, 4))}
        paths = {0: [(0, 1, 1), (0, 2, 1), (0, 3, 1)]}
        probs = gr.verify_board(width, height, 1, nets, paths)
        self.assertTrue(any("net 1: not routed" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
