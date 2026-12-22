import unittest
import isolation_45_proto as iso


class TestIsolation45Proto(unittest.TestCase):
    def test_two45_sat_and_verified(self):
        W, H, T, pads = iso.make_case("two45")
        meta, labels, edges, faces = iso.solve_case(W, H, T, pads)
        self.assertEqual(meta["result"], "sat")
        _, fsq, _, _, nbrs = iso.build_faces(W, H)
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels)
        self.assertEqual(probs, [])
        self.assertGreater(meta["n_constraints"], 0)

    def test_two45_clearance_sat_and_verified(self):
        W, H, T, pads = iso.make_case("two45")
        meta, labels, edges, faces = iso.solve_case(W, H, T, pads, clearance=True)
        self.assertEqual(meta["result"], "sat")
        _, fsq, _, _, nbrs = iso.build_faces(W, H)
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels,
                                  clearance=True)
        self.assertEqual(probs, [])

    def test_two45_region_boundaries_are_integer_45deg(self):
        W, H, T, pads = iso.make_case("two45")
        meta, labels, edges, faces = iso.solve_case(W, H, T, pads)
        self.assertEqual(meta["result"], "sat")
        bnd = iso.extract_region_boundaries(faces, edges, labels, T)
        for t in range(T):
            self.assertTrue(bnd[t]["loops"])
            self.assertTrue(bnd[t]["all_45"], bnd[t])
            self.assertTrue(bnd[t]["unique_vertices"], bnd[t])
            self.assertGreater(bnd[t]["area"], 0)
            self.assertEqual(bnd[t]["problems"], [])
        # full partition: net areas sum to the board area
        self.assertAlmostEqual(sum(bnd[t]["area"] for t in range(T)), W * H, places=6)

    def test_two45_clearance_no_pinch_simple_loops(self):
        W, H, T, pads = iso.make_case("two45")
        meta, labels, edges, faces = iso.solve_case(
            W, H, T, pads, clearance=True, no_pinch=True)
        self.assertEqual(meta["result"], "sat")
        _, fsq, _, _, nbrs = iso.build_faces(W, H)
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs,
                                  labels, clearance=True)
        self.assertEqual(probs, [])
        bnd = iso.extract_region_boundaries(faces, edges, labels, T)
        for t in range(T):
            self.assertTrue(bnd[t]["unique_vertices"], bnd[t])
            self.assertEqual(bnd[t]["problems"], [])
            self.assertGreater(bnd[t]["area"], 0)
        self.assertLess(sum(bnd[t]["area"] for t in range(T)), W * H)

    def test_shuffle3_no_pinch_sat_and_simple_loops(self):
        W, H, T, pads = iso.make_case("shuffle3_45")
        meta, labels, edges, faces = iso.solve_case(W, H, T, pads, no_pinch=True)
        self.assertEqual(meta["result"], "sat")
        bnd = iso.extract_region_boundaries(faces, edges, labels, T)
        for t in range(T):
            self.assertTrue(bnd[t]["unique_vertices"], bnd[t])
            self.assertEqual(bnd[t]["problems"], [])
        self.assertAlmostEqual(sum(bnd[t]["area"] for t in range(T)), W * H, places=6)

    def test_shuffle3_clearance_no_pinch_unsat(self):
        W, H, T, pads = iso.make_case("shuffle3_45")
        meta, labels, edges, faces = iso.solve_case(
            W, H, T, pads, clearance=True, no_pinch=True)
        self.assertEqual(meta["result"], "unsat")

    def test_two45_clearance_no_pinch_tactic(self):
        W, H, T, pads = iso.make_case("two45")
        meta, labels, edges, faces = iso.solve_case(
            W, H, T, pads, clearance=True, no_pinch=True, tactic=True)
        self.assertEqual(meta["result"], "sat")
        bnd = iso.extract_region_boundaries(faces, edges, labels, T)
        for t in range(T):
            self.assertTrue(bnd[t]["unique_vertices"], bnd[t])
            self.assertEqual(bnd[t]["problems"], [])

    def test_face_fan_is_contiguous_at_every_vertex(self):
        for W, H in ((6, 4), (3, 7)):
            faces, _, _, _, nbrs = iso.build_faces(W, H)
            for v in {p for tri in faces for p in tri}:
                fis = [i for i, tri in enumerate(faces) if v in tri]
                fan = iso.face_fan(v, fis, faces, W, H)
                for a, b in zip(fan, fan[1:]):
                    self.assertIn(b, nbrs[a], (v, fan))

    def test_bitwuzla_backend_agrees_with_z3(self):
        for case, clearance, expected in (("two45", False, "sat"), ("two45", True, "sat"),
                                          ("shuffle3_45", True, "unsat")):
            with self.subTest(case=case, clearance=clearance):
                W, H, T, pads = iso.make_case(case)
                meta, labels, _, faces = iso.solve_case(
                    W, H, T, pads, clearance=clearance, backend="bitwuzla")
                self.assertEqual(meta["result"], expected)
                if labels:
                    _, fsq, _, edges, nbrs = iso.build_faces(W, H)
                    self.assertEqual(iso.verify_labels(W, H, T, pads, faces, fsq, edges,
                                                       nbrs, labels, clearance), [])

    def test_verifier_detects_disconnected_region(self):
        W, H, T, pads = iso.make_case("two45")
        faces, fsq, _, edges, nbrs = iso.build_faces(W, H)
        labels = [0] * len(faces)
        # fix net 1 pad square only; all other faces net 0 -> connected
        pad_faces = [i for i, q in enumerate(fsq) if q == pads[1][0]]
        for i in pad_faces:
            labels[i] = 1
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels)
        self.assertEqual(probs, [])
        # add an isolated net-1 face far from its pad -> disconnected
        far = next(i for i, q in enumerate(fsq) if q == (0, 0))
        labels[far] = 1
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, labels)
        self.assertTrue(any("disconnected" in p for p in probs), probs)

    def test_verifier_detects_direct_net_contact_with_clearance(self):
        W, H, T, pads = iso.make_case("two45")
        faces, fsq, _, edges, nbrs = iso.build_faces(W, H)
        labels = [0] * len(faces)
        # net 1 pad square label 1, adjacent square label 2 isolation? create
        # direct contact: make an adjacent net-0 face into net 1 directly.
        pad_faces = set(i for i, q in enumerate(fsq) if q == pads[1][0])
        lab1 = [0] * len(faces)
        for i in pad_faces:
            lab1[i] = 1
        # find a neighbour face of the net-1 pad square that is net 0 and give it net 1
        adj = next(nbrs[i] for i in pad_faces if nbrs[i])
        # use clearance=False pad T? For clearance, labels 0/1 are nets and T=2 isolation
        # make one face of another square net 2? Instead test rule directly:
        # label two adjacent faces with different nets 0 and 1 without isolation.
        # The verifier only flags non-isolation different labels:
        # build a board where face of pad0 square is 0 and adjacent face is 1.
        pq = pads[0][0]
        pf = [i for i, q in enumerate(fsq) if q == pq]
        other = next(n for n in nbrs[pf[0]] if n not in pf)
        lab2 = [0] * len(faces)
        for i in pf:
            lab2[i] = 0
        lab2[other] = 1
        probs = iso.verify_labels(W, H, T, pads, faces, fsq, edges, nbrs, lab2,
                                  clearance=True)
        self.assertTrue(any("net-net contact" in p for p in probs), probs)


if __name__ == "__main__":
    unittest.main()
