# Bản cập nhật Giao thức Dữ liệu v0.2 — Đề xuất Đồng bộ cho Main Annotation Đợt 2

- **Trạng thái**: `DRAFT_UPDATE_FOR_LEAD_D_APPROVAL` (bảo lưu `docs/DATA_PROTOCOL.md` v0.1 làm mốc lịch sử; chỉ hợp nhất sau khi Lead D ký duyệt).
- **Cờ quản trị**: `training_blocked = true`, `official_test_used = false`, giữ nguyên toàn bộ kết quả Batch 1 (`Pass 1`, `Pass 2`, $\kappa_{\text{pre-adjudication}} = 0,9225$).

## 1. Cập nhật Mục "Gán nhãn mù" — Mẫu số 30% Toàn bộ Lô & Tách Cam kết
Thay thế cách diễn đạt cũ ở dòng 49–50 của `docs/DATA_PROTOCOL.md` (`"30% phishing ngẫu nhiên phân tầng"`) bằng quy chuẩn thống nhất với `docs/CODEBOOK_V1_1.md` (dòng 73) và thực tế triển khai Main Annotation:

1. **Rút lô mới (SRS trên quần thể đủ điều kiện)**: Từ quần thể ứng viên đã qua Gates 0–3 và qua lọc chéo nhiều lớp với các lô trước, rút ngẫu nhiên đơn giản không hoàn lại (SRS, không phân tầng theo nhãn nguồn) đúng hạn ngạch lô (`100` mẫu cho Đợt 2 cơ sở) bằng `lot_selection_seed_commitment` khóa trước khi rút mẫu.
2. **Rút tập gán kép 30% trên toàn bộ lô (SRS whole-lot)**: Từ `100` mẫu của lô mới vừa chọn (bao gồm cả `phishing`, `benign` và các ca thực tế trong lô), rút ngẫu nhiên đơn giản không hoàn lại đúng `30%` toàn lô (`30` mẫu) cho Annotator B bằng một cam kết tách biệt hoàn toàn là `b_overlap_seed_commitment`, thực hiện trước khi mở Pass 1 và ẩn toàn bộ cờ tập con khỏi Blind View.
3. **Tách biệt cam kết hiển thị & Blended Delivery**:
   - Thứ tự xáo trộn phát hành cho A và B dùng `release_shuffle_seed_commitment` riêng biệt (kèm salt trung tính để sinh `BLIND-xxxxxxxx`).
   - Trường hợp Lead D duyệt trộn mù thêm các ca khó từ lô trước (ví dụ 2 ca khó của `main_lot_batch_001`) vào gói Blind View của B, bước trộn dùng `blended_delivery_seed_commitment` riêng, **giữ nguyên bản ghi các ca bổ sung thuộc lô gốc trong `LotManagementLedger`**, loại tuyệt đối khỏi `target_sample_ids` khi tính Cohen's Kappa $3 \times 3$ của lô mới, và báo cáo kết quả bổ sung thành mục tách biệt.
4. **Thay đổi phân tầng hoặc hạn ngạch 50/50**: Mọi đề xuất chuyển từ SRS sang phân tầng 50/50 theo nhãn nguồn phải được trình thành đề xuất thay đổi phương pháp luận riêng, không gộp ngầm vào đợt gán SRS cơ sở.

## 2. Lọc chéo Liên đợt Đa tầng Trước Cổng 4
Trước khi rút bất kỳ lô mới nào sau Đợt 1, bộ lọc chéo bắt buộc loại ứng viên trùng với mọi lô đã cấp trong `LotManagementLedger` và `mapping_restricted` (kể cả khi `candidate_uid` khác nhau) qua đủ các lớp:
1. `ExclusionRegistry` (pilot/calibration và các lô loại trừ vĩnh viễn);
2. `candidate_uid` đã phân bổ trong `LotManagementLedger`;
3. `url_sha256` thô và `normalize_url(url)` SHA-256;
4. Raw HTML SHA-256 và `clean_html(...)` SHA-256;
5. Nhóm miền `eTLD+1` (`extract_group_id`);
6. Tương đồng template giao diện qua `TemplateSimilarityEngine` với điều kiện loại: `Hamming <= 10` hoặc (`DOM Jaccard >= 0,85` và `Hamming <= 12`).

Sau mỗi lớp phải xuất báo cáo số đếm ứng viên đầu vào, số bị loại và số còn lại trước Gate 4; nếu thiếu chỉ tiêu sẽ dừng fail-closed và báo Lead D trước khi đổi hạn ngạch hoặc mở thêm shard.

## 3. Rào chắn Nhãn Tổ chức Đợt 2 Dựa trên Manifest Đã Xác thực
Giữ nguyên `blind_contract_version = "1.2.0"` cùng `CODEBOOK_V1_1.md` và `dictionary_v1.json` đã khóa; CLI, validator và intake nhận diện ngữ cảnh Đợt 2 trực tiếp từ manifest đã kiểm băm SHA-256 (`batch_id = "main_batch_2"` hoặc `dataset_id` bắt đầu bằng `MAIN-BATCH2` kèm `strict_identified_org_guard = true`), áp dụng Phụ lục hướng dẫn giả lập có phiên bản riêng (`CODEBOOK_V1_1_APPENDIX_BATCH2_V1_1`), chặn placeholder cho `identified` trước khi ghi JSONL và vẫn đọc/xác thực nguyên trạng các bản ghi Đợt 1.
