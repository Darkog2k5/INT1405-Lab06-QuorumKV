"""
Demo Script — INT1405 Lab 06: Quorum-Based Key-Value Store (Gifford's Voting Rules).

Chạy đầy đủ 2 phần:
  1. Validator: Kiểm tra bảng cấu hình (N, N_R, N_W) hợp lệ, biên và vi phạm.
  2. Simulation: Mô phỏng cụm N=5 replica với 5 kịch bản:
     - Read-heavy (N_R=1, N_W=5)
     - Balanced (N_R=3, N_W=3)
     - Write-heavy không an toàn (N_R=4, N_W=2) -> minh họa rủi ro ghi đồng thời
     - Invalid (N_R=2, N_W=2) -> chứng minh Stale Read
     - Crash Tolerance -> giả lập sập 1, 2, 3 node và khôi phục
"""

from __future__ import annotations

import argparse

from quorum_kv import OperationResult, QuorumKVCluster
from quorum_validator import DEFAULT_CASES, format_validation_table


def print_op(step: str, res: OperationResult, cluster: QuorumKVCluster) -> None:
    nodes_str = ", ".join(res.contacted_nodes) if res.contacted_nodes else "None"
    print(f"  [{step}] {res.operation}('{res.key}') -> Nodes=[{nodes_str}]")
    if res.responses:
        resp_str = ", ".join(f"{k}={v}" for k, v in res.responses.items())
        print(f"           Phản hồi : {resp_str}")
    print(f"           Kết quả  : {res.message}")
    print(f"           Cụm      : {cluster.format_cluster_state(res.key)}")


def run_validator_demo() -> None:
    print("=" * 108)
    print("PHẦN 1: GIFFORD'S QUORUM VALIDATOR — KIỂM TRA BẤT ĐẲNG THỨC (N_R + N_W > N VÀ N_W > N/2)")
    print("=" * 108)
    print(format_validation_table(DEFAULT_CASES))
    print()


def run_simulation_demo() -> None:
    print("=" * 108)
    print("PHẦN 2: MÔ PHỎNG KHO KEY-VALUE NHÂN BẢN (N = 5 REPLICAS) & CHỊU LỖI SẬP NODE")
    print("=" * 108)

    # 1. Read-heavy (N=5, N_R=1, N_W=5)
    print("\n--- Kịch bản 1: Read-heavy / ROWA (N=5, N_R=1, N_W=5) ---")
    c1 = QuorumKVCluster(n=5, nr=1, nw=5, strict_quorum=True)
    print_op("1.1", c1.write("balance", "1000"), c1)
    print_op("1.2", c1.read("balance", target_node_ids=["R5"]), c1)
    c1.crash_node("R5")
    print("  [EVENT] Giả lập R5 bị sập (CRASH)!")
    print_op("1.3", c1.read("balance", target_node_ids=["R1"]), c1)
    print_op("1.4", c1.write("balance", "1500"), c1)

    # 2. Balanced (N=5, N_R=3, N_W=3)
    print("\n--- Kịch bản 2: Balanced / Majority (N=5, N_R=3, N_W=3) ---")
    c2 = QuorumKVCluster(n=5, nr=3, nw=3, strict_quorum=True)
    print_op("2.1", c2.write("status", "INIT", target_node_ids=["R1", "R2", "R3"]), c2)
    print_op("2.2", c2.write("status", "ACTIVE", target_node_ids=["R3", "R4", "R5"]), c2)
    print_op("2.3", c2.read("status", target_node_ids=["R1", "R2", "R4"]), c2)

    # 3. Write-heavy không an toàn (N=5, N_R=4, N_W=2)
    print("\n--- Kịch bản 3: Write-heavy vi phạm N_W > N/2 (N=5, N_R=4, N_W=2, strict=False) ---")
    c3 = QuorumKVCluster(n=5, nr=4, nw=2, strict_quorum=False)
    print(f"  [WARN] {c3.validation.notes}")
    print_op("3.1", c3.write("config", "mode_A", target_node_ids=["R1", "R2"], writer_id="ClientA"), c3)
    print_op("3.2", c3.write("config", "mode_B", target_node_ids=["R3", "R4"], writer_id="ClientB"), c3)
    print("  [PHÂN TÍCH] Hai lệnh ghi đồng thời rơi vào 2 tập rời nhau {R1,R2} và {R3,R4}, cùng tạo version v1!")
    print_op("3.3", c3.read("config", target_node_ids=["R1", "R2", "R3", "R4"]), c3)

    # 4. Invalid (N=5, N_R=2, N_W=2) -> Stale Read
    print("\n--- Kịch bản 4: Invalid Quorum vi phạm cả hai (N=5, N_R=2, N_W=2, strict=False) ---")
    c4 = QuorumKVCluster(n=5, nr=2, nw=2, strict_quorum=False)
    print_op("4.1", c4.write("price", "100", target_node_ids=["R1", "R2"]), c4)
    print_op("4.2", c4.write("price", "250", target_node_ids=["R1", "R2"]), c4)
    print_op("4.3", c4.read("price", target_node_ids=["R4", "R5"]), c4)

    # 5. Crash Tolerance trên Balanced (N=5, N_R=3, N_W=3)
    print("\n--- Kịch bản 5: Crash Tolerance trên cụm Balanced (N=5, N_R=3, N_W=3) ---")
    c5 = QuorumKVCluster(n=5, nr=3, nw=3, strict_quorum=True)
    print_op("5.1", c5.write("order", "PAID", target_node_ids=["R1", "R2", "R3"]), c5)
    c5.crash_node("R1")
    c5.crash_node("R2")
    print("  [EVENT] Giả lập 2 node sập: R1, R2 (còn 3/5 node sống: R3, R4, R5)")
    print_op("5.2", c5.read("order"), c5)
    print_op("5.3", c5.write("order", "SHIPPED"), c5)
    c5.crash_node("R3")
    print("  [EVENT] Giả lập thêm R3 sập (tổng 3 node sập, chỉ còn 2/5 node sống: R4, R5)")
    print_op("5.4", c5.read("order"), c5)
    print_op("5.5", c5.write("order", "DELIVERED"), c5)
    c5.recover_node("R3")
    print("  [EVENT] Khôi phục R3 (còn 3/5 node sống: R3, R4, R5)")
    print_op("5.6", c5.read("order"), c5)
    print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Chạy demo Lab 06 — Quorum-Based Key-Value Store.")
    parser.add_argument(
        "--part",
        choices=["all", "validator", "simulation"],
        default="all",
        help="Chọn phần muốn chạy: all (mặc định), validator, hoặc simulation.",
    )
    args = parser.parse_args()

    if args.part in ("all", "validator"):
        run_validator_demo()
    if args.part in ("all", "simulation"):
        run_simulation_demo()


if __name__ == "__main__":
    main()
