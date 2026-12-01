# PHỤ LỤC HƯỚNG DẪN BỔ SUNG GÁN NHÃN TỔ CHỨC ĐỢT 2 — CODEBOOK V1.1 APPENDIX (VÍ DỤ GIẢ LẬP 100%)

- **Mã phụ lục**: `CODEBOOK_V1_1_APPENDIX_BATCH2_V1_1`
- **Phiên bản**: `1.1.0`
- **Trạng thái**: `draft_pending_release_signoff` (phục vụ chuẩn bị kỹ thuật Đợt 2; giữ nguyên hoàn toàn `docs/CODEBOOK_V1_1.md` SHA-256 `e30871b87911992110e77ad0dcca8bbf64b916086f496555599e43730af0adbd` và `configs/dictionary_v1.json` SHA-256 `7aa83b68fdb4bb288460c00523e38e0779e8cbeb81ae879e7a5d27e771fcd3b3`)
- **Phạm vi**: Áp dụng riêng cho hướng dẫn Annotator A và B ở Main Annotation Đợt 2 dùng **100% ví dụ giả lập** (`.test` / `.example`), không chứa bất kỳ `sample_id` hay URL thật nào từ Batch 1 hoặc corpus.
- **Bảo lưu Batch 1**: Giữ nguyên không chỉnh sửa Pass 1, Pass 2 và $\kappa = 0,9225$ trước phân xử trên B30 của Batch 1.

---

## 1. Quy tắc Thống nhất Không Suy diễn Đơn Tín hiệu

1. **Không kết luận `class_label = "phishing"` chỉ từ một tín hiệu đơn lẻ** (ví dụ chỉ thấy form nhập liệu, chỉ thấy tên thương hiệu nhắc trong trang, hoặc chỉ thấy token thương hiệu trong URL). Cần phối hợp bằng chứng nội dung mạo danh/dẫn dụ cùng kiểm tra tính nhất quán miền/giao diện.
2. **Không kết luận `domain_role = "first_party_identity"` chỉ từ tên nhà xuất bản hoặc thương hiệu hiển thị trên trang**. Chỉ chọn `first_party_identity` khi đối chiếu cho thấy tên miền hiện tại khớp nhất quán với thực thể sở hữu/vận hành hợp lệ của dịch vụ đó (hoặc thuộc quy tắc đã khóa trong `configs/dictionary_v1.json`); khi thiếu căn cứ xác minh quyền kiểm soát miền, chọn `unverified` (hoặc `user_content_hosting` đối với nền tảng UGC).
3. **Phân tách `no_clear_target` với `unknown` và áp dụng tiêu chí `insufficient_evidence` riêng theo Codebook**:
   - **`no_clear_target`**: Chỉ dùng khi snapshot **đủ nội dung để đánh giá**, nhưng trang **không tự thể hiện danh tính của một tổ chức cụ thể**.
   - **`unknown`**: Dùng khi trang là **trang lỗi, placeholder, CAPTCHA trơ trọi, redirect cụt hoặc thiếu nội dung** khiến không đủ căn cứ định danh tổ chức. Tiêu chí `class_label = "insufficient_evidence"` áp dụng riêng theo Codebook v1.1.0 khi không quan sát được hành vi (không tự ép mọi `unknown` thành `insufficient_evidence` nếu phần nội dung còn lại vẫn thể hiện rõ hành vi, và ngược lại).

---

## 2. Quy tắc Chi tiết & Ví dụ Giả lập Đa tín hiệu (`.test` / `.example`)

1. **`no_clear_target` (đủ nội dung, không tự nhận tổ chức)**:
   - *Ví dụ giả lập*: `https://reward-wheel.promo-entry.example/claim` — trang đủ nội dung với đồng hồ đếm ngược giả, thông báo *"Trúng thưởng \$500 — nhập email công việc, mật khẩu email và mã PIN thẻ ngân hàng để nhận quà"*, form thu thập gửi về `promo-entry.example`, footer `"© 2025 Daily Promo Portal"`, không logo/tên công ty thật.
   - *Gán chuẩn*: `class_label="phishing"`, `primary_phishing_type="credential_collection"`, `primary_org_status="no_clear_target"`, `observed_service="None"`, `primary_org="no_clear_target"`, `identity_role="unclear"`, `domain_role="unverified"`.
2. **`unknown` + `insufficient_evidence` (CAPTCHA trơ trọi / placeholder / thiếu nội dung)**:
   - *Ví dụ giả lập*: `https://contoso-security-check.host-node.test/challenge` — chỉ hiển thị `"Security Check: Please verify you are human"` kèm widget CAPTCHA trơ trọi, 0 form, 0 văn bản tự nhận tổ chức. Token `contoso` chỉ nằm ở subdomain nên không suy diễn tên tổ chức.
   - *Gán chuẩn*: `class_label="insufficient_evidence"`, `primary_org_status="unknown"`, `observed_service="None"`, `primary_org="unknown"`, `identity_role="unclear"`, `domain_role="unverified"`.
3. **`identified` + `outside_catalog` (áp dụng cho cả `phishing` và `benign`)**:
   - **Cấm tuyệt đối nhập `"unknown"`** (hoặc `"unkown"`, `"none"`, `"no_clear_target"`) khi đã chọn `primary_org_status="identified"`. Nhập slug `snake_case` chuẩn hóa (`[a-z][a-z0-9_]*`), bỏ hậu tố pháp lý và hậu tố tên miền thông thường.
   - *Ví dụ giả lập phishing ngoài danh mục*: `https://northstore-billing-review.verify-session.test/login` — tự nhận `"NorthStore Merchant Portal"`, thông báo tạm giữ thanh toán KYC, yêu cầu `Merchant ID`, `Password`, `2FA Recovery Code` trên miền lạ `verify-session.test`. Gán: `class_label="phishing"`, `primary_org_status="identified"`, `observed_service="NorthStore"`, `primary_org="northstore"`, `catalog_status="outside_catalog"`, `identity_role="identity_claim"`, `domain_role="unverified"`.
   - *Ví dụ giả lập benign chính chủ ngoài danh mục*: `https://www.dailygazette.example/articles/2025/science-report` — bài báo đầy đủ masthead `"The Daily Gazette — Science Desk"`, liên kết điều hướng `dailygazette.example/about`, footer xác nhận `"Published by The Daily Gazette Newsroom (dailygazette.example) — newsroom@dailygazette.example"`, chỉ có ô tìm kiếm bài viết lành mạnh. Gán: `class_label="benign"`, `primary_org_status="identified"`, `observed_service="The Daily Gazette"`, `primary_org="daily_gazette"`, `catalog_status="outside_catalog"`, `identity_role="identity_claim"`, `domain_role="first_party_identity"`. *(Nếu nội dung báo chí tương tự nằm trên miền gương lạ chưa kiểm chứng `mirror-news-99.test`, đặt `domain_role="unverified"`).*
4. **`mention_only` (chỉ nhắc thương hiệu)**:
   - *Ví dụ giả lập*: `https://techreview-digest.example/posts/cloud-pricing-comparison` — blog đánh giá phần mềm tự nhận `TechReview Digest (techreview-digest.example)` có bài so sánh giá `"Microsoft"` và `"Google"` không kèm form thu thập thông tin hay lời mạo danh. Không gán `microsoft`/`google` làm mục tiêu mạo danh; nếu trang có danh tính nhà xuất bản rõ, gán danh tính trang `techreview_digest` (`identified`); nếu là bài viết vô danh chỉ nhắc hãng khác, chọn `primary_org_status="no_clear_target"`, `identity_role="mention_only"`, `hard_benign_type="brand_mention_news"`.
5. **`multi_target` (đa mục tiêu ngang hàng)**:
   - *Ví dụ giả lập*: `https://multi-cloud-access.portal-node.test/auth` — trang lừa đảo trên miền lạ `portal-node.test` đặt song song ngang hàng hai form thu thập mật khẩu trực tiếp cho *"AcmeCloud Mail Sign-in"* và *"ZetaMail Webmail"*. Gán: `primary_org_status="multi_target"`, `org_targets=["acmecloud", "zetamail"]`, `primary_org="unknown"`, `catalog_status="outside_catalog"`, kèm 2 phần tử `org_evidence` tương ứng từng `org_id`.

---

## 3. Bảng Đối chiếu Đầy đủ Alias & `service_names` của 14 Mã Khóa (`configs/dictionary_v1.json`)

| `org_id` chuẩn | `display_name` | `aliases` | `service_names` |
| :--- | :--- | :--- | :--- |
| `microsoft` | `Microsoft` | `MSFT`, `Microsoft Corporation` | `Outlook`, `Office 365`, `Microsoft 365`, `OneDrive`, `SharePoint`, `Azure`, `Teams`, `Microsoft Forms` |
| `google` | `Google` | `Alphabet`, `Google LLC` | `Gmail`, `Google Drive`, `Google Docs`, `Google Sheets`, `Google Forms`, `Google Sites`, `YouTube`, `Google Workspace`, `Google Cloud Storage` |
| `meta` | `Meta` | `Facebook`, `Meta Platforms Inc.` | `Facebook`, `Instagram`, `WhatsApp`, `Messenger`, `Threads` |
| `apple` | `Apple` | `Apple Inc.` | `iCloud`, `Apple ID`, `App Store`, `Apple Pay` |
| `amazon` | `Amazon` | `Amazon.com Inc.` | `Amazon Store`, `AWS`, `Amazon Web Services`, `Prime Video`, `Amazon S3` |
| `linkedin` | `LinkedIn` | `LinkedIn Corporation` | `LinkedIn`, `LinkedIn Learning` |
| `x_twitter` | `X (Twitter)` | `Twitter`, `X Corp.` | `X`, `Twitter` |
| `paypal` | `PayPal` | `PayPal Holdings Inc.` | `PayPal` |
| `adobe` | `Adobe` | `Adobe Systems`, `Adobe Inc.` | `Adobe Creative Cloud`, `Acrobat`, `Photoshop`, `Adobe Document Cloud` |
| `booking` | `Booking.com` | `Booking Holdings` | `Booking.com`, `Agoda`, `Priceline`, `Kayak` |
| `dhl` | `DHL` | `Deutsche Post DHL Group` | `DHL Express`, `DHL Tracking`, `DHL Global Forwarding` |
| `spotify` | `Spotify` | `Spotify Technology S.A.` | `Spotify Music`, `Spotify Premium` |
| `alibaba` | `Alibaba` | `Alibaba Group` | `Alibaba.com`, `AliExpress`, `Taobao`, `Alipay` |
| `mastercard` | `Mastercard` | `Mastercard Incorporated` | `Mastercard`, `Mastercard Identity Check` |
