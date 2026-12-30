"""
Simulated Quorum-Based Key-Value Store.

Mô phỏng cụm N replica lưu trữ Key-Value có đánh số phiên bản (version) và dấu thời gian,
hỗ trợ:
  - Thực thi thao tác Read / Write theo quy tắc Quorum (N_R, N_W).
  - Bật/tắt chế độ kiểm tra nghiêm ngặt (strict_quorum) để mô phỏng cả cấu hình hợp lệ
    lẫn cấu hình vi phạm (stale read, write-write conflict).
  - Giả lập sự cố sập node (crash) và phục hồi (recover) để kiểm chứng khả năng chịu lỗi.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from quorum_validator import QuorumValidationResult, validate_quorum


@dataclass
class VersionedValue:
    """Một bản ghi giá trị kèm số phiên bản (version) và siêu dữ liệu."""

    value: str
    version: int
    timestamp: float
    writer_id: str = "client"

    def short_str(self) -> str:
        return f"'{self.value}' (v{self.version})"


@dataclass
class OperationResult:
    """Kết quả trả về của một thao tác Read hoặc Write trên cụm Quorum."""

    operation: str
    key: str
    success: bool
    value: Optional[str] = None
    version: Optional[int] = None
    contacted_nodes: List[str] = field(default_factory=list)
    responses: Dict[str, str] = field(default_factory=dict)
    message: str = ""
    is_stale: bool = False


class ReplicaNode:
    """Đại diện cho một nút lưu trữ (Replica) trong cụm phân tán."""

    def __init__(self, node_id: str) -> None:
        self.node_id = node_id
        self.alive: bool = True
        self._store: Dict[str, VersionedValue] = {}

    def crash(self) -> None:
        self.alive = False

    def recover(self) -> None:
        self.alive = True

    def read(self, key: str) -> Optional[VersionedValue]:
        if not self.alive:
            raise ConnectionError(f"Replica {self.node_id} đang bị sập (CRASHED).")
        return self._store.get(key)

    def write(self, key: str, record: VersionedValue) -> None:
        if not self.alive:
            raise ConnectionError(f"Replica {self.node_id} đang bị sập (CRASHED).")
        current = self._store.get(key)
        # Chỉ ghi đè nếu phiên bản mới lớn hơn hoặc bằng (last-writer-wins theo version)
        if current is None or record.version >= current.version:
            self._store[key] = record

    def peek(self, key: str) -> Optional[VersionedValue]:
        """Đọc nội bộ phục vụ hiển thị/debug trạng thái cụm (không ảnh hưởng mô phỏng)."""
        return self._store.get(key)


class QuorumKVCluster:
    """Cụm Key-Value nhân bản N nút vận hành theo cấu hình (N, N_R, N_W)."""

    def __init__(
        self,
        n: int,
        nr: int,
        nw: int,
        strict_quorum: bool = True,
    ) -> None:
        self.validation: QuorumValidationResult = validate_quorum(n, nr, nw)
        if not self.validation.bounds_ok:
            raise ValueError(f"Tham số biên không hợp lệ: {self.validation.notes}")
        if strict_quorum and not self.validation.is_valid:
            raise ValueError(f"Cấu hình Quorum không hợp lệ: {self.validation.notes}")

        self.n = n
        self.nr = nr
        self.nw = nw
        self.strict_quorum = strict_quorum
        self.nodes: List[ReplicaNode] = [ReplicaNode(f"R{i + 1}") for i in range(n)]
        # Theo dõi phiên bản mới nhất thực tế đã được ghi thành công để phát hiện stale read trong mô phỏng
        self._ground_truth_version: Dict[str, int] = {}

    def get_node(self, node_id: str) -> ReplicaNode:
        for node in self.nodes:
            if node.node_id == node_id:
                return node
        raise KeyError(f"Không tìm thấy replica '{node_id}'.")

    def alive_nodes(self) -> List[ReplicaNode]:
        return [node for node in self.nodes if node.alive]

    def crash_node(self, node_id: str) -> None:
        self.get_node(node_id).crash()

    def recover_node(self, node_id: str) -> None:
        self.get_node(node_id).recover()

    def _select_nodes(
        self,
        required: int,
        target_node_ids: Optional[Sequence[str]] = None,
    ) -> List[ReplicaNode]:
        """Chọn đúng `required` replica đang sống (ưu tiên danh sách chỉ định nếu có)."""
        if target_node_ids is not None:
            selected = [self.get_node(nid) for nid in target_node_ids if self.get_node(nid).alive]
            return selected[:required]
        alive = self.alive_nodes()
        return alive[:required]

    def write(
        self,
        key: str,
        value: str,
        target_node_ids: Optional[Sequence[str]] = None,
        writer_id: str = "client",
    ) -> OperationResult:
        """
        Ghi (key, value) vào Write Quorum gồm N_W replica đang sống.
        Bước 1: Đọc version hiện tại trên tập N_W để xác định max_version.
        Bước 2: Tăng version = max_version + 1 và ghi đồng loạt vào N_W replica.
        """
        selected = self._select_nodes(self.nw, target_node_ids)
        if len(selected) < self.nw:
            alive_count = len(self.alive_nodes())
            return OperationResult(
                operation="WRITE",
                key=key,
                success=False,
                contacted_nodes=[n.node_id for n in selected],
                message=(
                    f"REJECTED: Không đủ Write Quorum (cần N_W={self.nw}, "
                    f"chỉ có {len(selected)}/{alive_count} node sống khả dụng)."
                ),
            )

        # Bước 1: Thu thập version hiện có trong tập Write Quorum
        max_ver = 0
        for node in selected:
            rec = node.read(key)
            if rec is not None and rec.version > max_ver:
                max_ver = rec.version

        new_ver = max_ver + 1
        record = VersionedValue(
            value=value,
            version=new_ver,
            timestamp=time.time(),
            writer_id=writer_id,
        )

        # Bước 2: Ghi bản ghi mới vào tập N_W replica
        responses: Dict[str, str] = {}
        for node in selected:
            node.write(key, record)
            responses[node.node_id] = record.short_str()

        prev_truth = self._ground_truth_version.get(key, 0)
        if new_ver > prev_truth:
            self._ground_truth_version[key] = new_ver

        return OperationResult(
            operation="WRITE",
            key=key,
            success=True,
            value=value,
            version=new_ver,
            contacted_nodes=[n.node_id for n in selected],
            responses=responses,
            message=f"OK: Đã ghi {key}={record.short_str()} lên {len(selected)}/{self.n} replica.",
        )

    def read(
        self,
        key: str,
        target_node_ids: Optional[Sequence[str]] = None,
    ) -> OperationResult:
        """
        Đọc giá trị của `key` từ Read Quorum gồm N_R replica đang sống.
        Chọn bản ghi có `version` cao nhất trong các phản hồi nhận được.
        """
        selected = self._select_nodes(self.nr, target_node_ids)
        if len(selected) < self.nr:
            alive_count = len(self.alive_nodes())
            return OperationResult(
                operation="READ",
                key=key,
                success=False,
                contacted_nodes=[n.node_id for n in selected],
                message=(
                    f"REJECTED: Không đủ Read Quorum (cần N_R={self.nr}, "
                    f"chỉ có {len(selected)}/{alive_count} node sống khả dụng)."
                ),
            )

        best_record: Optional[VersionedValue] = None
        responses: Dict[str, str] = {}

        for node in selected:
            rec = node.read(key)
            if rec is None:
                responses[node.node_id] = "None"
            else:
                responses[node.node_id] = rec.short_str()
                if best_record is None or rec.version > best_record.version:
                    best_record = rec

        truth_ver = self._ground_truth_version.get(key, 0)
        returned_ver = best_record.version if best_record else 0
        is_stale = truth_ver > 0 and returned_ver < truth_ver

        if best_record is None:
            msg = f"OK: Key '{key}' chưa tồn tại trong tập đọc."
            if is_stale:
                msg += f" [STALE READ! Bản mới nhất thực tế là v{truth_ver}]"
            return OperationResult(
                operation="READ",
                key=key,
                success=True,
                value=None,
                version=None,
                contacted_nodes=[n.node_id for n in selected],
                responses=responses,
                message=msg,
                is_stale=is_stale,
            )

        msg = f"OK: Trả về {key}={best_record.short_str()} từ tập đọc {len(selected)}/{self.n} replica."
        if is_stale:
            msg += f" [STALE READ! Bản mới nhất thực tế là v{truth_ver}]"

        return OperationResult(
            operation="READ",
            key=key,
            success=True,
            value=best_record.value,
            version=best_record.version,
            contacted_nodes=[n.node_id for n in selected],
            responses=responses,
            message=msg,
            is_stale=is_stale,
        )

    def format_cluster_state(self, key: str) -> str:
        """Trả về chuỗi tóm tắt trạng thái từng replica đối với `key`."""
        parts: List[str] = []
        for node in self.nodes:
            status = "UP" if node.alive else "DOWN"
            rec = node.peek(key)
            val_str = rec.short_str() if rec else "None"
            parts.append(f"{node.node_id}[{status}]:{val_str}")
        return " | ".join(parts)
