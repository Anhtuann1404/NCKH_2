# Đề xuất bổ sung Public Cloud Storage Buckets (`*.r2.dev` & chuẩn hóa phạm vi tenant) cho Codebook V1.2

**Trạng thái:** `proposal_pending_d_approval` (chưa sửa `configs/dictionary_v1.json` hay `src/phishing/data/grouping.py`; trước khi Lead D duyệt riêng, bucket công khai mới như `pub-*.r2.dev` tiếp tục ghi `unverified` theo §5 & §12.3 `docs/CODEBOOK_V1_2.md`).

---

## 1. Tóm tắt kiến nghị

1. **Nên bổ sung `*.r2.dev` (Cloudflare R2 Public Development URL)** vào danh mục nền tảng cho người dùng tự đăng nội dung (`user_content_hosting`) khi và chỉ khi URL xác định rõ phạm vi bucket/tenant (`pub-<32_hex>.r2.dev` hoặc `<bucket>.<32_hex_account_id>.r2.dev`).
2. **Giữ nguyên nhóm S3 / Google Cloud Storage / Azure Blob đã có** trong `configs/dictionary_v1.json`, nhưng bổ sung rõ ràng ranh giới âm: nếu chỉ là domain gốc không kèm bucket/account (ví dụ `https://s3.amazonaws.com/`, `https://storage.googleapis.com/`, `https://blob.core.windows.net/`) hoặc dùng custom domain trỏ qua bucket thì bắt buộc ghi `unverified` (thiếu căn cứ phạm vi tenant trên snapshot tĩnh).

---

## 2. Cơ sở từ hiện trạng codebase & tài liệu chính thức

### 2.1. Đối chiếu hiện trạng dự án
- `configs/dictionary_v1.json` hiện **đã xếp** `storage.googleapis.com`, `*.storage.googleapis.com`, `s3.amazonaws.com`, `*.s3.amazonaws.com`, `s3[.-]<region>.amazonaws.com`, `*.s3[.-]<region>.amazonaws.com`, `*.blob.core.windows.net`, `*.web.core.windows.net` vào `user_content_hosting`.
- `src/phishing/data/grouping.py` hiện đã tách tenant theo bucket cho AWS S3 (`tenant:s3:<bucket>`), nhưng **chưa có Cloudflare R2 (`*.r2.dev`)**.

### 2.2. Nguồn tài liệu chính thức nhà cung cấp

1. **Cloudflare R2 — Public Buckets (`r2.dev`):**
   - Tài liệu chính thức: <https://developers.cloudflare.com/r2/buckets/public-buckets/>
   - Cloudflare R2 cung cấp 2 cơ chế công khai bucket:
     - **Public Development URL (`r2.dev` managed subdomain):** định dạng `https://pub-<YOUR-BUCKET-ID>.r2.dev/...` (hoặc `https://<BUCKET_NAME>.<ACCOUNT_ID>.r2.dev/...`), gắn 1-1 với từng bucket do người dùng tạo, giới hạn băng thông/tính năng biên và dành cho phát triển/thử nghiệm. Vì `r2.dev` thuộc hạ tầng Cloudflare cấp cho từng tenant độc lập (tương tự `s3.amazonaws.com` / `storage.googleapis.com` đã có trong từ điển), các URL mang định dạng bucket-scoped này phù hợp xếp `user_content_hosting`.
     - **Custom Domains:** định dạng miền riêng (ví dụ `cdn.example.com`) gắn trong dashboard Cloudflare. Trên snapshot tĩnh, người gán không thể kiểm chứng custom domain có thực sự trỏ về R2 của bên nào hay không -> tiếp tục phân loại theo quy tắc §5 thường (`unverified` nếu không có bằng chứng sở hữu).

2. **Amazon S3 — Virtual-Hosted-Style & Path-Style URLs:**
   - Tài liệu chính thức: <https://docs.aws.amazon.com/AmazonS3/latest/userguide/VirtualHosting.html>
   - Virtual-hosted: `https://<bucket-name>.s3.<region>.amazonaws.com/...` hoặc `https://<bucket-name>.s3.amazonaws.com/...`.
   - Path-style: `https://s3.<region>.amazonaws.com/<bucket-name>/...` hoặc `https://s3.amazonaws.com/<bucket-name>/...` (bucket nằm ở segment đầu tiên của path). Root URL không có `<bucket-name>` không xác định được tenant.

3. **Google Cloud Storage — Request Endpoints:**
   - Tài liệu chính thức: <https://cloud.google.com/storage/docs/request-endpoints>
   - XML API / direct object access: `https://<bucket>.storage.googleapis.com/<object>` và `https://storage.googleapis.com/<bucket>/<object>` (hoặc `storage.cloud.google.com/<bucket>`). Đường dẫn API tổng quát như `/storage/v1/...` hay root `/` không chỉ định bucket thì không đủ xác định tenant hosting trên snapshot.

4. **Microsoft Azure Blob Storage & Static Website Hosting:**
   - Tài liệu chính thức: <https://learn.microsoft.com/en-us/azure/storage/blobs/storage-blobs-introduction>
   - Blob endpoint: `https://<storage-account>.blob.core.windows.net/<container>/<blob>`.
   - Static website endpoint: `https://<storage-account>.<zone>.web.core.windows.net/...` (ví dụ `z6.web.core.windows.net`). Tên `<storage-account>` phân tách tenant trực tiếp ở subdomain cấp 1.

---

## 3. Ranh giới áp dụng (Test Dương & Âm trong `tests/test_codebook_v1_2_checks.py`)

Cài đặt thử nghiệm tách riêng tại `src/phishing/data/cloud_bucket_proposal.py` (`classify_public_cloud_bucket_url`), chưa đụng vào pipeline Đợt 2:

| Loại ca | Ví dụ URL (giả lập / định dạng chuẩn) | Phân loại đề xuất | Lý do |
|---|---|---|---|
| **Dương 1 (R2 pub)** | `https://pub-0123456789abcdef0123456789abcdef.r2.dev/login.html` | `user_content_hosting` | Subdomain `pub-<32hex>.r2.dev` do Cloudflare cấp riêng cho từng bucket |
| **Dương 2 (R2 account+bucket)** | `https://my-bucket.0123456789abcdef0123456789abcdef.r2.dev/doc` | `user_content_hosting` | Khóa theo `<bucket>.<32hex_account>.r2.dev` |
| **Dương 3 (S3 vhost & path)** | `https://portal-assets.s3.us-east-1.amazonaws.com/a`, `https://s3.amazonaws.com/portal-assets/a` | `user_content_hosting` | Xác định được `<bucket>` theo AWS S3 docs |
| **Dương 4 (GCS & Azure)** | `https://storage.googleapis.com/demo-bucket/p`, `https://acctdemo.z6.web.core.windows.net/` | `user_content_hosting` | Xác định được `<bucket>` / `<storage-account>` |
| **Âm 1 (R2 không rõ tenant)** | `https://r2.dev/`, `https://login.r2.dev/verify` | `unverified` | Không khớp mẫu bucket `pub-<32hex>` hay `<bucket>.<32hex>`, thiếu căn cứ tenant |
| **Âm 2 (Lookalike / spoofed suffix)** | `https://pub-0123456789abcdef0123456789abcdef.r2.dev.evil.test/` | `unverified` | Suffix giả mạo ngoài miền `r2.dev` |
| **Âm 3 (Root S3/GCS/Azure không tenant)** | `https://s3.amazonaws.com/`, `https://storage.googleapis.com/`, `https://storage.googleapis.com/storage/v1/b` | `unverified` | Không chỉ rõ bucket/account tenant |

Nếu Lead D duyệt đề xuất này:
1. Thêm `*.r2.dev` (với chú thích chỉ áp dụng cho `pub-<id>.r2.dev` / `<bucket>.<account_id>.r2.dev`) vào bảng `user_content_hosting` cho phiên bản từ điển/Codebook kế tiếp.
2. Nối extractor R2 vào `src/phishing/data/grouping.py` khi Lead D mở khóa nâng cấp `grouping.py` cho tập dữ liệu sau Đợt 2.
