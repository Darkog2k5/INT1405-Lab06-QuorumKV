"""
Gifford's Quorum Voting Rules Validator.

Kiểm chứng các bất đẳng thức điều kiện cần và đủ cho giao thức bỏ phiếu Quorum:
  1. Điều kiện biên: N >= 1, 1 <= N_R <= N, 1 <= N_W <= N
  2. Read-Write overlap:  N_R + N_W > N
  3. Write-Write overlap: N_W > N / 2  (tương đương 2 * N_W > N)
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from typing import List, Tuple


@dataclass
class QuorumValidationResult:
    """Kết quả kiểm chứng một cấu hình Quorum (N, N_R, N_W)."""

    n: int
    nr: int
    nw: int
    bounds_ok: bool
    rw_overlap_ok: bool
    ww_overlap_ok: bool
    is_valid: bool
    profile: str
    read_fault_tolerance: int
    write_fault_tolerance: int
    issues: List[str] = field(default_factory=list)
    notes: str = ""

    def summary_status(self) -> str:
        return "VALID" if self.is_valid else "INVALID"


def classify_profile(n: int, nr: int, nw: int, is_valid: bool) -> str:
    """Phân loại đặc tính đọc/ghi của cấu hình Quorum."""
    if not is_valid:
        if nr + nw > n and not (2 * nw > n):
            return "Write-heavy (Unsafe WW)"
        return "Invalid"
    if nr == 1 and nw == n:
        return "Read-heavy (ROWA)"
    if nr < nw:
        return "Read-optimized"
    if nr == nw:
        return "Balanced"
    return "Write-optimized"


def validate_quorum(n: int, nr: int, nw: int) -> QuorumValidationResult:
    """
    Kiểm tra tính hợp lệ của bộ tham số (N, N_R, N_W) theo quy tắc Gifford's Quorum.

    Args:
        n: Tổng số replica trong cụm (N >= 1).
        nr: Kích thước tập đọc Read Quorum (1 <= N_R <= N).
        nw: Kích thước tập ghi Write Quorum (1 <= N_W <= N).

    Returns:
        QuorumValidationResult chứa trạng thái từng bất đẳng thức và phân tích rủi ro.
    """
    if not all(isinstance(v, int) and not isinstance(v, bool) for v in (n, nr, nw)):
        raise TypeError("N, N_R, N_W phải là số nguyên (int).")

    issues: List[str] = []

    bounds_ok = (n >= 1) and (1 <= nr <= n) and (1 <= nw <= n)
    if n < 1:
        issues.append(f"Biên không hợp lệ: N={n} (yêu cầu N >= 1).")
    if not (1 <= nr <= n):
        issues.append(f"Biên không hợp lệ: N_R={nr} (yêu cầu 1 <= N_R <= {n}).")
    if not (1 <= nw <= n):
        issues.append(f"Biên không hợp lệ: N_W={nw} (yêu cầu 1 <= N_W <= {n}).")

    rw_overlap_ok = bounds_ok and (nr + nw > n)
    ww_overlap_ok = bounds_ok and (2 * nw > n)

    if bounds_ok and not rw_overlap_ok:
        issues.append(
            f"Vi phạm N_R + N_W > N ({nr} + {nw} = {nr + nw} <= {n}): "
            "Tập đọc và tập ghi có thể rời nhau -> nguy cơ STALE READ (đọc dữ liệu cũ)."
        )
    if bounds_ok and not ww_overlap_ok:
        issues.append(
            f"Vi phạm N_W > N/2 ({nw} <= {n / 2:.1f}): "
            "Hai thao tác ghi đồng thời có thể rơi vào 2 tập rời nhau -> nguy cơ WRITE-WRITE CONFLICT."
        )

    is_valid = bounds_ok and rw_overlap_ok and ww_overlap_ok
    profile = classify_profile(n, nr, nw, is_valid)

    read_ft = (n - nr) if bounds_ok else 0
    write_ft = (n - nw) if bounds_ok else 0

    if is_valid:
        notes = (
            f"Hợp lệ ({profile}). Chịu tối đa {read_ft} node sập khi đọc, "
            f"{write_ft} node sập khi ghi."
        )
    else:
        notes = " | ".join(issues)

    return QuorumValidationResult(
        n=n,
        nr=nr,
        nw=nw,
        bounds_ok=bounds_ok,
        rw_overlap_ok=rw_overlap_ok,
        ww_overlap_ok=ww_overlap_ok,
        is_valid=is_valid,
        profile=profile,
        read_fault_tolerance=read_ft,
        write_fault_tolerance=write_ft,
        issues=issues,
        notes=notes,
    )


def format_validation_table(cases: List[Tuple[str, int, int, int]]) -> str:
    """Định dạng bảng kết quả kiểm tra nhiều cấu hình Quorum."""
    lines: List[str] = []
    header = (
        f"{'Case':<24} | {'(N,NR,NW)':<10} | {'Bounds':<6} | "
        f"{'NR+NW>N':<7} | {'NW>N/2':<6} | {'Status':<7} | {'FaultTol(R/W)':<13} | {'Profile'}"
    )
    sep = "-" * len(header)
    lines.append(header)
    lines.append(sep)

    details: List[str] = []
    for label, n, nr, nw in cases:
        res = validate_quorum(n, nr, nw)
        ft_str = f"R:{res.read_fault_tolerance} / W:{res.write_fault_tolerance}" if res.bounds_ok else "N/A"
        cfg_str = f"({n},{nr},{nw})"
        row = (
            f"{label:<24} | {cfg_str:<10} | "
            f"{'PASS' if res.bounds_ok else 'FAIL':<6} | "
            f"{'PASS' if res.rw_overlap_ok else 'FAIL':<7} | "
            f"{'PASS' if res.ww_overlap_ok else 'FAIL':<6} | "
            f"{res.summary_status():<7} | {ft_str:<13} | {res.profile}"
        )
        lines.append(row)
        if res.issues:
            for issue in res.issues:
                details.append(f"  [!] {label} ({n},{nr},{nw}): {issue}")

    if details:
        lines.append("")
        lines.append("Chi tiết các cấu hình vi phạm:")
        lines.extend(details)

    return "\n".join(lines)


DEFAULT_CASES: List[Tuple[str, int, int, int]] = [
    ("Read-heavy (ROWA)", 5, 1, 5),
    ("Read-optimized", 5, 2, 4),
    ("Balanced (Majority)", 5, 3, 3),
    ("Write-heavy (Unsafe)", 5, 4, 2),
    ("Invalid (Stale Read)", 5, 2, 2),
    ("Small Cluster Valid", 3, 2, 2),
    ("Even Cluster Valid", 4, 2, 3),
    ("Edge: N_R = 0", 5, 0, 5),
    ("Edge: N_W > N", 5, 2, 6),
]


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Kiểm tra quy tắc bỏ phiếu Gifford's Quorum (N, N_R, N_W)."
    )
    parser.add_argument("--n", type=int, help="Tổng số replica N")
    parser.add_argument("--nr", type=int, help="Read Quorum N_R")
    parser.add_argument("--nw", type=int, help="Write Quorum N_W")
    args = parser.parse_args()

    if args.n is not None and args.nr is not None and args.nw is not None:
        res = validate_quorum(args.n, args.nr, args.nw)
        print("=" * 72)
        print(f"GIFFORD'S QUORUM VALIDATOR — Config (N={res.n}, N_R={res.nr}, N_W={res.nw})")
        print("=" * 72)
        print(f"  Bounds (1 <= NR,NW <= N) : {'PASS' if res.bounds_ok else 'FAIL'}")
        print(f"  Read-Write (NR + NW > N) : {'PASS' if res.rw_overlap_ok else 'FAIL'}")
        print(f"  Write-Write (NW > N/2)   : {'PASS' if res.ww_overlap_ok else 'FAIL'}")
        print(f"  Kết luận                 : {res.summary_status()} — {res.profile}")
        print(f"  Ghi chú                  : {res.notes}")
    else:
        print("=" * 108)
        print("GIFFORD'S QUORUM VALIDATOR — BẢNG KIỂM TRA CÁC CẤU HÌNH (N, N_R, N_W)")
        print("=" * 108)
        print(format_validation_table(DEFAULT_CASES))


if __name__ == "__main__":
    main()
