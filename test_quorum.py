"""
Unit Tests cho INT1405 Lab 06 — Quorum-Based Key-Value Store.
Chạy bằng: python -m unittest test_quorum.py -v
"""

import unittest

from quorum_kv import QuorumKVCluster
from quorum_validator import validate_quorum


class TestQuorumValidator(unittest.TestCase):
    """Kiểm thử quy tắc bất đẳng thức Gifford's Quorum và các trường hợp biên."""

    def test_valid_configurations(self) -> None:
        for n, nr, nw in [(5, 1, 5), (5, 2, 4), (5, 3, 3), (3, 2, 2), (4, 2, 3), (1, 1, 1)]:
            res = validate_quorum(n, nr, nw)
            self.assertTrue(res.is_valid, f"Kỳ vọng hợp lệ cho ({n},{nr},{nw})")
            self.assertTrue(res.bounds_ok)
            self.assertTrue(res.rw_overlap_ok)
            self.assertTrue(res.ww_overlap_ok)

    def test_write_heavy_violates_ww_overlap(self) -> None:
        res = validate_quorum(5, 4, 2)
        self.assertTrue(res.bounds_ok)
        self.assertTrue(res.rw_overlap_ok)
        self.assertFalse(res.ww_overlap_ok)
        self.assertFalse(res.is_valid)

    def test_invalid_violates_both(self) -> None:
        res = validate_quorum(5, 2, 2)
        self.assertTrue(res.bounds_ok)
        self.assertFalse(res.rw_overlap_ok)
        self.assertFalse(res.ww_overlap_ok)
        self.assertFalse(res.is_valid)

    def test_boundary_violations(self) -> None:
        for n, nr, nw in [(0, 1, 1), (5, 0, 5), (5, 6, 3), (5, 3, 0), (5, 3, 6)]:
            res = validate_quorum(n, nr, nw)
            self.assertFalse(res.bounds_ok)
            self.assertFalse(res.is_valid)

    def test_type_error_on_non_int(self) -> None:
        with self.assertRaises(TypeError):
            validate_quorum(5, 3.0, 3)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            validate_quorum(5, True, 3)  # type: ignore[arg-type]


class TestQuorumKVCluster(unittest.TestCase):
    """Kiểm thử mô phỏng kho Key-Value, stale read, conflict và crash tolerance."""

    def test_strict_mode_rejects_invalid_quorum(self) -> None:
        with self.assertRaises(ValueError):
            QuorumKVCluster(n=5, nr=2, nw=2, strict_quorum=True)
        with self.assertRaises(ValueError):
            QuorumKVCluster(n=5, nr=4, nw=2, strict_quorum=True)

    def test_balanced_read_write_consistency(self) -> None:
        cluster = QuorumKVCluster(n=5, nr=3, nw=3, strict_quorum=True)
        w1 = cluster.write("k1", "v1_val", target_node_ids=["R1", "R2", "R3"])
        self.assertTrue(w1.success)
        self.assertEqual(w1.version, 1)

        w2 = cluster.write("k1", "v2_val", target_node_ids=["R3", "R4", "R5"])
        self.assertTrue(w2.success)
        self.assertEqual(w2.version, 2)

        r = cluster.read("k1", target_node_ids=["R1", "R2", "R4"])
        self.assertTrue(r.success)
        self.assertEqual(r.value, "v2_val")
        self.assertEqual(r.version, 2)
        self.assertFalse(r.is_stale)

    def test_read_heavy_crash_blocks_write_allows_read(self) -> None:
        cluster = QuorumKVCluster(n=5, nr=1, nw=5, strict_quorum=True)
        self.assertTrue(cluster.write("x", "10").success)
        cluster.crash_node("R5")
        # Read vẫn thành công vì N_R=1
        r = cluster.read("x", target_node_ids=["R1"])
        self.assertTrue(r.success)
        self.assertEqual(r.value, "10")
        # Write bị từ chối vì N_W=5 nhưng chỉ còn 4 node sống
        w = cluster.write("x", "20")
        self.assertFalse(w.success)

    def test_invalid_quorum_causes_stale_read(self) -> None:
        cluster = QuorumKVCluster(n=5, nr=2, nw=2, strict_quorum=False)
        cluster.write("price", "100", target_node_ids=["R1", "R2"])
        r = cluster.read("price", target_node_ids=["R4", "R5"])
        self.assertTrue(r.success)
        self.assertIsNone(r.value)
        self.assertTrue(r.is_stale)

    def test_write_heavy_disjoint_writes_conflict(self) -> None:
        cluster = QuorumKVCluster(n=5, nr=4, nw=2, strict_quorum=False)
        w1 = cluster.write("cfg", "A", target_node_ids=["R1", "R2"])
        w2 = cluster.write("cfg", "B", target_node_ids=["R3", "R4"])
        # Cả hai tập ghi rời nhau nên đều tưởng mình là version 1 -> conflict!
        self.assertEqual(w1.version, 1)
        self.assertEqual(w2.version, 1)

    def test_balanced_crash_tolerance_and_recovery(self) -> None:
        cluster = QuorumKVCluster(n=5, nr=3, nw=3, strict_quorum=True)
        cluster.write("order", "PAID", target_node_ids=["R1", "R2", "R3"])

        # Sập 2 node -> vẫn còn 3 node sống -> Read/Write thành công
        cluster.crash_node("R1")
        cluster.crash_node("R2")
        r1 = cluster.read("order")
        self.assertTrue(r1.success)
        self.assertEqual(r1.value, "PAID")
        w2 = cluster.write("order", "SHIPPED")
        self.assertTrue(w2.success)
        self.assertEqual(w2.version, 2)

        # Sập node thứ 3 -> chỉ còn 2 node sống -> cả Read và Write đều bị từ chối
        cluster.crash_node("R3")
        self.assertFalse(cluster.read("order").success)
        self.assertFalse(cluster.write("order", "DELIVERED").success)

        # Khôi phục R3 -> đủ 3 node sống -> Read thành công và thấy bản mới nhất
        cluster.recover_node("R3")
        r2 = cluster.read("order")
        self.assertTrue(r2.success)
        self.assertEqual(r2.value, "SHIPPED")
        self.assertEqual(r2.version, 2)


if __name__ == "__main__":
    unittest.main()
