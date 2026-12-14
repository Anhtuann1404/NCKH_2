# Đề xuất bổ sung Public Cloud Storage Buckets (`pub-*.r2.dev` & chuẩn hóa ranh giới root không bucket) cho Codebook V1.2

**Trạng thái:** `partially_approved_by_d_for_next_dictionary_version` (Lead D duyệt một phần ngày 14/12/2026; **chưa sửa** `configs/dictionary_v1.json` SHA-256 `7aa83b68...` và **chưa sửa** `src/phishing/data/grouping.py` cho tới khi D mở phiên bản từ điển mới có lineage). Trước khi mở phiên bản từ điển mới, bucket `*.r2.dev` trên Đợt 2 và trước đó vẫn giữ nguyên quy ước cũ.

---

## 1. Kết luận cập nhật sau rà soát của Lead D

1. **Đã duyệt cho phiên bản từ điển kế tiếp (có lineage):**
   - Thêm dạng **`pub-<32 hex>.r2.dev`** (Cloudflare R2 Public Development URL) vào `user_content_hosting`.
   - Chuẩn hóa **ranh giới âm** cho S3 / Google Cloud Storage / Azure Blob: URL gốc (`root`) **không có tên bucket/storage-account** thì ghi `unverified` (áp dụng **từ phiên bản từ điển kế tiếp có lineage**, không sửa hồi tố từ điển `7aa83b68`).
2. **Loại bỏ / chưa duyệt:**
   - **Không đưa dạng `<bucket>.<account_id>.r2.dev`** vào đề xuất: đối chiếu lại tài liệu chính thức của Cloudflare R2 cho thấy endpoint chứa `<ACCOUNT_ID>` là S3 API endpoint `https://<ACCOUNT_ID>.r2.cloudflarestorage.com`, còn trang R2 Public Buckets chỉ xác nhận định dạng công khai `pub-<hash>.r2.dev`. Do đó `<bucket>.<account_id>.r2.dev` giữ ở `unverified` (có test âm trong `tests/test_codebook_v1_2_checks.py`).

---

## 2. Đối chiếu hiện trạng codebase & Ngày công bố nguồn theo §1 Codebook v1.1

- **Dải ngày corpus đã kiểm kê (`date_audit_report.json`, §1 `CODEBOOK_V1_1.md`):** `02/07/2024` đến `08/09/2025` (cutoff tối đa: `08/09/2025`).
- **Quy chuẩn §1 Codebook v1.1:** Chỉ đưa quy tắc vào mốc lịch sử trước cutoff khi có nguồn công bố không muộn hơn `08/09/2025`; nếu tài liệu hiện hành là trang sống cập nhật sau cutoff hoặc chưa xác minh được ngày công bố cố định trước cutoff thì phải báo như **phân tích hồi cứu (retrospective)** riêng.

| Nền tảng / phạm vi | Nguồn tài liệu chính thức | Ngày công bố / mốc xác minh ghi nhận được | Đánh giá so với cutoff (`08/09/2025`) |
|---|---|---|---|
| **Cloudflare R2 (`pub-<32 hex>.r2.dev`)** | [R2 Public Buckets](https://developers.cloudflare.com/r2/buckets/public-buckets/) và [R2 GA Announcement](https://blog.cloudflare.com/) | Tính năng R2 & `r2.dev` public bucket ra mắt GA ngày **21/09/2022** (`blog.cloudflare.com`, cập nhật CLI `dev-url` tháng **11/2024** và đổi nhãn giao diện Public Development URL tháng **05/2025**). Trang docs sống rà soát ngày **14/12/2026**. | Mốc tính năng tồn tại trước cutoff (`21/09/2022` < `08/09/2025`); nhưng bản thân trang docs sống hiện tại không đóng băng phiên bản ngày `<= 08/09/2025` -> chỉ đưa vào **phiên bản từ điển kế tiếp (tiến tới)**; nếu dùng đánh giá ngược mẫu cũ thì báo **phân tích hồi cứu**. |
| **Amazon S3 (`s3.amazonaws.com`, `*.s3.<region>.amazonaws.com`)** | [AWS S3 Virtual Hosting](https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html) và thông báo [AWS S3 Path Deprecation Plan](https://aws.amazon.com/blogs/aws/amazon-s3-path-deprecation-plan-the-rest-of-the-story/) | Đã có trong `dictionary_v1.json` (`7aa83b68`); thông báo kế hoạch Path Deprecation của AWS công bố **05/2019** và cập nhật hoãn hạn **09/2020**. Trang docs sống rà soát **14/12/2026**. | Mô hình vhost & path-style có từ **2019–2020** (trước cutoff). Quy tắc bổ sung riêng cho **root không kèm `<bucket>` -> `unverified`** áp dụng cho **phiên bản từ điển kế tiếp có lineage** (không sửa `7aa83b68`). |
| **Google Cloud Storage (`storage.googleapis.com`)** | [GCS Request Endpoints](https://cloud.google.com/storage/docs/request-endpoints) | Đã có trong `dictionary_v1.json` (`7aa83b68`). Trang docs sống Google Cloud rà soát **14/12/2026** (chưa kiểm chứng được mốc ngày công bố cố định của từng đoạn trong trang sống trước `08/09/2025`). | **Phân tích hồi cứu** đối với tài liệu sống hiện hành; quy tắc chuẩn hóa `unverified` cho root `/storage/v1/...` hoặc `/` không kèm `<bucket>` chỉ áp dụng **từ phiên bản từ điển kế tiếp có lineage**. |
| **Azure Blob & Static Website (`*.blob.core.windows.net`, `*.web.core.windows.net`)** | [Azure Blob Intro](https://learn.microsoft.com/azure/storage/blobs/storage-blobs-introduction), [Static Website Hosting](https://learn.microsoft.com/azure/storage/blobs/storage-blob-static-website) | Đã có trong `dictionary_v1.json` (`7aa83b68`). Trang Microsoft Learn sống rà soát **14/12/2026** (chưa xác minh được ngày `ms.date` cố định trước `08/09/2025` trong phiên rà soát). | **Phân tích hồi cứu** đối với tài liệu sống hiện hành; quy tắc `unverified` cho root không có `<storage-account>` chỉ áp dụng **từ phiên bản từ điển kế tiếp có lineage**. |

---

## 3. Bộ test dương & âm sau cập nhật (`src/phishing/data/cloud_bucket_proposal.py` & `tests/test_codebook_v1_2_checks.py`)

Hàm thử nghiệm tách riêng `classify_public_cloud_bucket_url` chưa nối vào `grouping.py` và chưa sửa `dictionary_v1.json`:

| Loại ca | Ví dụ URL | Kết quả kiểm thử | Lý do |
|---|---|---|---|
| **Dương 1 (R2 `pub-`)** | `https://pub-0123456789abcdef0123456789abcdef.r2.dev/login.html` | `user_content_hosting` (`tenant:r2:pub-...`) | Đúng định dạng `pub-<32 hex>.r2.dev` được duyệt |
| **Dương 2 (S3 vhost & path có bucket)** | `https://portal-assets.s3.us-east-1.amazonaws.com/form.html`, `https://s3.amazonaws.com/portal-assets/form.html` | `user_content_hosting` (`tenant:s3:portal-assets`) | Có `<bucket>` phân tách tenant |
| **Dương 3 (GCS & Azure có bucket/account)** | `https://storage.googleapis.com/demo-bucket/page.html`, `https://acctdemo.z6.web.core.windows.net/index.html` | `user_content_hosting` | Có `<bucket>` / `<storage-account>` |
| **Âm 1 (R2 `<bucket>.<account>.r2.dev` chưa duyệt)** | `https://my-bucket.0123456789abcdef0123456789abcdef.r2.dev/doc.html` | `unverified` | Không có trong tài liệu R2 Public Buckets chính thức của Cloudflare |
| **Âm 2 (R2 không rõ `pub-<32 hex>`)** | `https://r2.dev/`, `https://login.r2.dev/verify`, `https://pub-...r2.dev.evil.test/` | `unverified` | Thiếu tenant `pub-<32 hex>` hoặc giả mạo suffix |
| **Âm 3 (Root S3/GCS/Azure không bucket/account)** | `https://s3.amazonaws.com/`, `https://storage.googleapis.com/`, `https://storage.googleapis.com/storage/v1/b`, `https://blob.core.windows.net/` | `unverified` | Không chỉ rõ bucket/account tenant |
| **Âm 4 (Custom domain)** | `https://cdn.example-custom-domain.test/assets/index.html` | `unverified` | Không xác minh được trên snapshot tĩnh |
