# INT1405 — Bài tập Chương 06: Quorum-Based Key-Value Store (Voting Rules)

## Thông tin chung (Nhóm A)
- **Trường:** Khoa Công nghệ Thông tin 2, Học viện Công nghệ Bưu chính Viễn thông - Phân viện Thành phố Hồ Chí Minh
- **Môn học phần:** INT1405 — Hệ thống Phân tán (Distributed Systems)
- **Họ và tên sinh viên:** Phạm Tuấn Kiệt
- **Mã sinh viên:** N23DCCN034
- **Email trường cung cấp:** n23dccn034@student.ptithcm.edu.vn
- **Lưu ý tài khoản Git:** Repo được tạo bằng email cá nhân; mọi liên lạc học vụ sử dụng email trường nêu trên theo đúng quy định.

---

## Mô tả bài tập (Nhóm B)
- **Chương học:** Lecture 06 — Consistency and Replication (Quorum-Based Protocols).
- **Đề bài chính thức:** *Quorum-Based Key-Value Store (Voting Rules)* — Xây dựng bộ kiểm tra quy tắc bỏ phiếu **Gifford's Quorum** và mô phỏng kho Key-Value nhân bản chịu lỗi.
- **Yêu cầu kỹ thuật theo rubric:**
  1. **Correct inequality checks (40%):** Kiểm chứng chặt chẽ các điều kiện của Gifford's Quorum:
     - Điều kiện biên: $N \ge 1$, $1 \le N_R \le N$, $1 \le N_W \le N$.
     - **Read–Write overlap:** $N_R + N_W > N$ (đảm bảo tập đọc luôn giao với tập ghi gần nhất tại ít nhất 1 replica để đọc được phiên bản mới nhất).
     - **Write–Write overlap:** $N_W > N / 2$ (đảm bảo 2 thao tác ghi đồng thời luôn giao nhau tại ít nhất 1 replica, tránh ghi đè xung đột trên 2 tập rời nhau).
  2. **Edge case handling & crash tolerance (40%):** Mô phỏng cụm $N=5$ replica với đánh số phiên bản (`version`) và `timestamp` trên từng key, thực thi đầy đủ các kịch bản:
     - **Read-heavy / ROWA** ($N_R=1, N_W=5$): đọc nhanh, chịu tối đa 4 node sập khi đọc nhưng chỉ cần 1 node sập là không thể ghi.
     - **Balanced / Majority** ($N_R=3, N_W=3$): cân bằng đọc/ghi, chịu tối đa 2 node sập cho cả đọc và ghi.
     - **Write-heavy không an toàn** ($N_R=4, N_W=2$): thỏa mãn $N_R + N_W > N$ nhưng vi phạm $N_W > N / 2$, minh họa rủi ro ghi đồng thời rơi vào 2 tập rời nhau (`{R1, R2}` và `{R3, R4}`) cùng sinh `v1`.
     - **Invalid Quorum** ($N_R=2, N_W=2$): vi phạm cả 2 bất đẳng thức, chứng minh hiện tượng **Stale Read** (đọc phải dữ liệu cũ / `None` dù key đã được ghi lên phiên bản `v2`).
     - **Crash tolerance:** Giả lập 1–3 node sập và khôi phục node, kiểm chứng khi nào Read/Write thành công và khi nào bị từ chối do không đủ quorum.
  3. **Code clarity (20%):** Kiến trúc mô-đun sạch sẽ, dùng 100% thư viện chuẩn Python 3 (zero external dependencies), có bộ unit test `unittest` và console trace rõ ràng.

---

## Cấu trúc thư mục & Kiến trúc hệ thống

```text
INT1405-Lab06-QuorumKV/
├── quorum_validator.py     # Bộ kiểm tra bất đẳng thức Gifford's Quorum + CLI
├── quorum_kv.py            # Mô phỏng ReplicaNode và QuorumKVCluster (Read/Write/Crash/Recover)
├── run_demo.py             # Kịch bản demo đầy đủ 2 phần (Validator + 5 kịch bản Simulation)
├── test_quorum.py          # Bộ kiểm thử đơn vị (11 unit tests bằng unittest)
├── screenshots/
│   ├── 01_quorum_validator.png
│   └── 02_kv_simulation_crash.png
└── README.md
```

### Sơ đồ luồng xử lý Read / Write theo Quorum

```mermaid
flowchart LR
    Client["Client"] -->|"WRITE(key, val)"| Cluster["QuorumKVCluster (N, N_R, N_W)"]
    Client -->|"READ(key)"| Cluster
    Cluster -->|"1. Kiểm tra đủ N_W node sống\n2. Đọc max_ver -> ghi v = max_ver + 1"| WQ["Write Quorum (N_W Replicas)"]
    Cluster -->|"1. Kiểm tra đủ N_R node sống\n2. Đọc từ N_R -> chọn bản ghi version cao nhất"| RQ["Read Quorum (N_R Replicas)"]
    WQ -.->|"Giao nhau >= 1 replica\n(khi N_R + N_W > N)"| RQ
```

---

## Hướng dẫn cài đặt & Kịch bản demo thủ công từng bước

### 1. Yêu cầu môi trường
- **Python 3.9+** (chỉ sử dụng thư viện chuẩn, không cần cài đặt gói ngoài bằng `pip`).

### 2. Chạy kiểm thử đơn vị (Unit Tests)
Mở PowerShell hoặc Terminal tại thư mục gốc của repo và chạy:

```powershell
python -m unittest test_quorum.py -v
```
- **Kết quả kỳ vọng:** Toàn bộ `11 tests` đều đạt `OK` (kiểm tra các cấu hình hợp lệ, biên, vi phạm `N_W > N/2`, stale read, ghi xung đột và chịu lỗi khi sập node).

### 3. Kịch bản demo thủ công từng bước

**Bước 1 — Chạy bộ kiểm tra quy tắc Gifford's Quorum (mặc định bảng 9 cấu hình):**
```powershell
python quorum_validator.py
```
Hoặc kiểm tra một cấu hình `(N, N_R, N_W)` bất kỳ:
```powershell
python quorum_validator.py --n 5 --nr 3 --nw 3
python quorum_validator.py --n 5 --nr 4 --nw 2
```

**Bước 2 — Chạy mô phỏng đầy đủ 5 kịch bản trên cụm $N=5$ replica:**
```powershell
python run_demo.py --part simulation
```
Hoặc chạy gộp cả Phần 1 (Validator) và Phần 2 (Simulation):
```powershell
python run_demo.py
```

**Quan sát kết quả ở từng kịch bản:**
1. **Kịch bản 1 (Read-heavy `5, 1, 5`):** Ghi `balance='1000' (v1)` lên cả 5 replica. Khi `R5` sập, lệnh `READ` trên `R1` vẫn thành công nhưng lệnh `WRITE` bị từ chối (`REJECTED`) vì không đủ $N_W = 5$ node sống.
2. **Kịch bản 2 (Balanced `5, 3, 3`):** Ghi `v1` lên `{R1, R2, R3}`, ghi `v2` lên `{R3, R4, R5}`. Khi đọc từ `{R1, R2, R4}`, node `R4` giữ `v2` nên hệ thống luôn trả về bản mới nhất `ACTIVE (v2)`.
3. **Kịch bản 3 (Write-heavy `5, 4, 2` — vi phạm $N_W > N/2$):** Hai lệnh ghi đồng thời rơi vào `{R1, R2}` và `{R3, R4}` đều không thấy nhau và cùng tạo `v1` (`mode_A` và `mode_B`), gây xung đột phiên bản.
4. **Kịch bản 4 (Invalid `5, 2, 2`):** Ghi `price='250' (v2)` lên `{R1, R2}`, nhưng khi đọc từ `{R4, R5}` hệ thống trả về `None` và đánh dấu `[STALE READ! Bản mới nhất thực tế là v2]`.
5. **Kịch bản 5 (Crash Tolerance `5, 3, 3`):** Sập 2 node (`R1, R2`) → vẫn đủ 3 node sống nên `READ` và `WRITE` đều thành công; sập thêm `R3` (còn 2 node sống) → cả `READ` và `WRITE` đều bị `REJECTED`; khôi phục `R3` → hệ thống đọc lại thành công phiên bản `SHIPPED (v2)`.

---

## Ảnh chụp màn hình minh chứng

### 1. Kiểm tra quy tắc Gifford's Quorum & Kết quả Unit Tests
![Gifford's Quorum Validator và Unit Tests](screenshots/01_quorum_validator.png)

### 2. Mô phỏng kho Key-Value nhân bản & Kịch bản chịu lỗi khi node sập
![Mô phỏng Quorum KV Store và Crash Tolerance](screenshots/02_kv_simulation_crash.png)
