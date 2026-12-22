import unittest
import isolation_proto as iso


class TestIsolationProto(unittest.TestCase):
    def test_two_sat_and_verified(self):
        W, H, T, pads = iso.make_case("two")
        res = iso.solve_case(W, H, T, pads)
        self.assertEqual(res["result"], "sat")
        labels = res["labels"]
        probs = iso.verify_labels(W, H, T, pads, labels)
        self.assertEqual(probs, [])
        self.assertGreater(len(labels), 0)

    def test_verifier_detects_disconnected_region(self):
        W, H, T, pads = iso.make_case("two")
        labels = [0] * (W * H)
        # net 1 pad cell only, net 0 everywhere else -> connected
        x1, y1 = pads[1][0]
        labels[y1 * W + x1] = 1
        self.assertEqual(iso.verify_labels(W, H, T, pads, labels), [])
        # add isolated net-1 cell at far corner -> disconnected
        labels[0] = 1
        probs = iso.verify_labels(W, H, T, pads, labels)
        self.assertTrue(any("disconnected" in p for p in probs), probs)

    def test_verifier_detects_wrong_pad_label(self):
        W, H, T, pads = iso.make_case("two")
        labels = [0] * (W * H)
        x1, y1 = pads[1][0]
        labels[y1 * W + x1] = 1
        labels[0] = 1
        # steal net-1 pad cell
        labels[y1 * W + x1] = 0
        probs = iso.verify_labels(W, H, T, pads, labels)
        self.assertTrue(any("pad" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
