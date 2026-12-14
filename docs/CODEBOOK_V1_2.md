# CODEBOOK GÁN NHÃN TẬP DỮ LIỆU PHISHING (NCKH_2)

**Phiên bản:** 1.2.0
**Trạng thái:** locked (Khóa kỹ thuật từ `docs/CODEBOOK_V1_2_DRAFT.md` SHA-256 `81ad294b57fda221edf3505c9f6a9e7c084c01e8444d4d2d4c627fd8aa69839f`; chưa áp dụng cho Đợt 2; chỉ hiệu lực cho đợt tiếp theo theo §10)
**Nguồn bản duyệt:** `docs/CODEBOOK_V1_2_DRAFT.md` (SHA-256 `81ad294b57fda221edf3505c9f6a9e7c084c01e8444d4d2d4c627fd8aa69839f`; Lead D duyệt ngày 14/12/2026)

---

- **Kế thừa:** Codebook v1.1.0 (SHA-256 `e30871b87911992110e77ad0dcca8bbf64b916086f496555599e43730af0adbd`), từ điển `7aa83b68…`, văn bản làm rõ Đợt 2 V1.1 (`adf9d466…`). Không sửa các tệp đó. Phần nào ở đây trùng với văn bản làm rõ Đợt 2 thì được nhắc lại để gom về một chỗ.
- **Phạm vi:** chỉ làm rõ cách điền các trường đã có. Không thêm lớp, không đổi ba nhãn lớp, không đổi danh mục 14 tổ chức.
- **Không áp dụng cho Đợt 2.** B30 Đợt 2 đã nộp theo v1.1.0 và văn bản làm rõ V1.1. A100 Đợt 2 phải dùng cùng bộ quy tắc đó, để phần trùng A/B còn so sánh được.
- **Nguồn gốc:** soạn ngày 14/12/2026 sau khi rà 30 ca chung của Đợt 1, lúc đó đã thấy nhãn của cả A và B. Đây là thay đổi quy tắc *sau khi đã quan sát dữ liệu*, phải ghi rõ khi báo cáo. Không dùng để sửa Pass 1, Pass 2 hay κ của Đợt 1.

## 0. Những điểm mù mà bản này xử lý (số liệu gộp, không ghi theo từng mẫu)

| Kiểu lệch trên 30 ca chung Đợt 1 | Nguyên nhân trong quy tắc |
|---|---|
| Trang hợp pháp tự xưng tên mình nhưng bị ghi `no_clear_target` | §2 v1.1 có nêu "đơn vị vận hành", nhưng không có phép thử cụ thể nên dễ đọc nhầm `no_clear_target` là "không có mục tiêu bị mạo danh" |
| Đã chọn `identified` nhưng mã để `unknown` | Chưa có quy ước đặt mã cho tổ chức ngoài danh mục. Văn bản Đợt 2 đã cấm giá trị giữ chỗ |
| Khi trang có thương hiệu ở tiêu đề và pháp nhân mẹ ở footer, mỗi người chọn một tên | Chưa có thứ tự ưu tiên giữa thương hiệu và pháp nhân |
| `authorized_service`, `first_party_identity` hoặc `user_content_hosting` bị gán cho trang lừa đảo trên tên miền lạ | Chưa có ràng buộc giữa nhãn lớp và vai trò miền. DNS động chưa được phân loại |
| Trang lỗi mang tên thương hiệu nhưng vẫn được gán phishing kèm `credential_collection` | Điều kiện tối thiểu cho từng kiểu lừa đảo chưa được nêu |
| `hard_benign_type` lúc để trống, lúc điền lung tung | §4 chưa nói khi nào phải điền |

## 1. Phép thử "ai đang nói"

Trước khi chọn `primary_org_status`, trả lời câu hỏi: **trang tự giới thiệu mình là của ai, hoặc đang nói với tư cách ai?**

1. Nếu snapshot quá thiếu để trả lời, chọn `unknown`. Ví dụ: trang trắng, CAPTCHA trơ, thông báo của nhà cung cấp hosting, hoặc tên thương hiệu **chỉ** xuất hiện ở tiêu đề hay URL.
   - Trang lỗi mà **thân trang** vẫn tự gắn một tên riêng (ví dụ nội dung 404 ghi "Về trang chủ X") được ghi `identified`.
   - Nhận diện được tên không làm ca đó thành phishing. Nhãn lớp vẫn theo §6.
2. Nếu trang trả lời bằng một tên riêng, chọn `identified`. **Áp dụng cho cả trang benign.** Ví dụ: một tờ báo, cửa hàng hay diễn đàn ghi tên mình ở tiêu đề, header, logo có chữ hoặc dòng bản quyền.
3. Nếu có nhiều luồng nhạy cảm độc lập tự nhận các tổ chức khác nhau, chọn `multi_target` theo §2.4 v1.1.
4. Chỉ chọn `no_clear_target` khi **đọc được nội dung nhưng trang không xưng tên riêng nào**. Ví dụ: shop vô danh chỉ có "Copyright © 2024 All rights reserved", hoặc trang chỉ liệt kê tên các thương hiệu khác như hàng hóa.

**Lưu ý:** `no_clear_target` **không** có nghĩa là "không có ai bị mạo danh". Một trang benign có tên riêng vẫn là `identified`.

Ví dụ giả lập:
- Trang `sachcu-hanoi.vn` có header "Sách Cũ Hà Nội" và footer "© 2025 Sách Cũ Hà Nội". Ghi `identified`, mã `sach_cu_ha_noi`.
- Shop trên `xk29q.top` chỉ có danh sách giày mang tên nhiều hãng và footer không có tên. Ghi `no_clear_target`.

## 2. Chọn tên nào khi trang có nhiều tên

Xét theo thứ tự, dừng ở bước đầu tiên khớp:

1. **Trang tự nhận một dịch vụ của tổ chức trong danh mục** (theo `service_names` trong từ điển): ghi mã danh mục. Ví dụ: "Outlook" ghi `microsoft`, "Instagram" ghi `meta`.
2. **Ngoài danh mục:** ghi **thương hiệu chính mà trang dùng để tự giới thiệu**, xét theo heading hoặc tiêu đề trước, rồi đến logo có chữ, cuối cùng là footer.
3. Pháp nhân mẹ hoặc công ty vận hành ở footer (ví dụ "© … Media Group", "thuộc Công ty X") **chỉ ghi vào `evidence_note`**. Chỉ dùng tên này làm mã khi trang không có thương hiệu riêng nào khác.
4. Tên thương hiệu là **đối tượng được nói tới** (sản phẩm đang bán, hãng được bài báo đề cập, hãng mà danh bạ liệt kê số liên hệ) không phải danh tính của trang. Không ghi các tên này vào `primary_org`.
5. Annotator **không tự gộp** thương hiệu với công ty mẹ. Sau khi khóa Pass 1, C chuẩn hóa bằng bảng alias, theo §5 v1.1.

## 3. Quy ước mã cho tổ chức ngoài danh mục

- Đã chọn `identified` thì **bắt buộc** điền mã thật. Cấm điền `unknown`, `none`, `no_clear_target`, `n/a` hay chuỗi rỗng. CLI nên từ chối các giá trị này.
- Cách đặt mã:
  - Viết thường, chữ ASCII không dấu, các từ nối bằng `_`.
  - Bỏ hậu tố pháp lý (`inc`, `ltd`, `llc`, `pty`, `co`, `jsc`, `tnhh`…).
  - Bỏ đuôi tên miền, kể cả khi đuôi đó là một phần của thương hiệu.
- Ví dụ giả lập:
  - "Bến Thành Books Co., Ltd." thành `ben_thanh_books`
  - "Mây24.com" thành `may24` (tên bịa)
  - "Tiệm Hoa Mộc" thành `tiem_hoa_moc`
- Gõ sai chính tả làm hỏng phép so khớp. Gõ xong thì đọc lại mã một lần.

## 4. Vai trò danh tính (`identity_role`) phải khớp với trạng thái tổ chức

| `primary_org_status` | `identity_role` hợp lệ |
|---|---|
| `identified` | `identity_claim` |
| `multi_target` | `identity_claim` |
| `no_clear_target` | `mention_only` nếu trang có nhắc tên thương hiệu như đối tượng được nói tới, không thì `unclear` |
| `unknown` | `unclear` |

Các tổ hợp khác chỉ được dùng khi có ghi lý do và bật `difficult_case`.

## 5. Vai trò miền (`domain_role`) — thứ tự quyết định

Xét theo thứ tự, dừng ở bước đầu tiên khớp:

1. **Nội dung nằm trên tenant của nền tảng cho người dùng tự đăng**, gồm danh sách ở §1 v1.1 và trang tác giả hoặc bài đăng trên nền tảng blog dùng chung: chọn `user_content_hosting`. Thiếu căn cứ về phạm vi tenant thì chọn `unverified` theo §1 v1.1.
2. **Tên miền khớp với tổ chức đã nhận diện:** chọn `first_party_identity`. "Khớp" nghĩa là phần tên miền đăng ký trùng với thương hiệu hoặc pháp nhân mà chính trang tự xưng. Ví dụ: trang xưng "Sách Cũ Hà Nội" trên `sachcuhanoi.vn`.
   - `first_party_content` chỉ dùng khi có căn cứ rằng miền nội dung hoặc CDN thuộc tổ chức đó, theo §1 v1.1.
3. **`authorized_service`** chỉ dùng khi **chính snapshot** có lời xác nhận ủy quyền kiểm tra được, ví dụ trang chính chủ ghi rõ đối tác X vận hành cổng này. Lời tự nhận của trang đang xét không đủ.
4. **Các trường hợp còn lại chọn `unverified`.** Bao gồm:
   - tên miền lạ hoặc giống tên thương hiệu
   - subdomain nhồi từ khóa
   - tên miền có dấu hiệu bị chiếm quyền
   - DNS động (`*.duckdns.org`, `*.no-ip.*`, `*.ddns.net`…): đây là dịch vụ trỏ tên, không phải nền tảng đăng nội dung
   - URL rút gọn
   - trang `no_clear_target` hoặc `unknown` không có tổ chức để đối chiếu

Bước 2 đã được D chốt theo hướng (a) ngày 14/12/2026. Hướng này thay quy ước thận trọng của một ca benign trong bản hậu kiểm P0 06/12, nhưng chỉ áp dụng từ khi V1.2 có hiệu lực. Không sửa hồi tố hồ sơ P0.

**Ràng buộc với nhãn lớp:** nếu `class_label=phishing` và `identity_claim`, thì `domain_role` chỉ được là `user_content_hosting` hoặc `unverified`. Trang lừa đảo không thể vừa mạo danh X vừa là miền chính chủ hay dịch vụ được X ủy quyền. Ca nào nghi miền chính chủ bị xâm nhập thì bật `difficult_case` và chuyển QC.

Bucket công khai của dịch vụ lưu trữ đám mây (ví dụ `pub-….r2.dev`) chưa có trong bảng §1 v1.1. **Đề xuất C bổ sung** sau khi có nguồn tài liệu và test dương, âm. Trước lúc đó, ghi `unverified` kèm lý do.

## 6. Điều kiện tối thiểu của từng kiểu lừa đảo

Bổ sung cho §3 v1.1. Mỗi kiểu cần quan sát được tín hiệu tương ứng **trong snapshot**. Tên URL không tính.

| Kiểu | Tín hiệu tối thiểu phải thấy |
|---|---|
| `credential_collection` | Có ô mật khẩu, **hoặc** một bước đăng nhập yêu cầu ID, email hay số điện thoại của tài khoản đang bị mạo danh |
| `payment_deception` | Theo §3 v1.1: luồng trả tiền hoặc nhập thẻ gắn với hành vi gian dối quan sát được |
| `support_contact_lure` | Lời giục gọi hoặc nhắn một số hay kênh hỗ trợ dưới danh nghĩa tổ chức bị mạo danh |
| `impersonation_lure` | Có mạo danh kèm lời dẫn dụ (cảnh báo khóa tài khoản, trúng thưởng, giả màn hình xác minh) nhưng chưa thấy ô nhập thông tin nhạy cảm |
| `other_observed` | Theo văn bản làm rõ Đợt 2: đã đủ căn cứ gán phishing nhưng không phân định được kiểu chính. Bật `difficult_case` |

**Trang lỗi, trắng, 404 hoặc "tài khoản bị khóa" có mang tên thương hiệu**, cùng với URL nhồi từ khóa, **chưa phải bằng chứng hành vi**. Gán `insufficient_evidence` theo §3 v1.1, không gán phishing rồi đoán kiểu. Trang mồi hoặc cloaking đọc được nhưng không có lời dẫn dụ cũng vậy: ghi lý do và chuyển QC.

## 7. Khi nào điền `hard_benign_type`

- Chỉ điền khi `class_label=benign` **và** trang có ít nhất một tín hiệu dễ gây cảnh báo nhầm. Không có tín hiệu nào thì để trống.
- Nếu có nhiều tín hiệu, chọn theo thứ tự ưu tiên:
  1. `official_login`: có form đăng nhập hoặc ô mật khẩu trên miền chính chủ
  2. `payment_flow`: có checkout, nhập thẻ hoặc thông báo thanh toán
  3. `sso_oauth`
  4. `brand_mention_news`: trang **nhắc tới tổ chức khác** (tin tức, review, danh bạ). Không dùng cho trang chỉ nói về chính mình
  5. `legitimate_ugc`: nội dung hợp lệ trên nền tảng người dùng tự đăng
  6. `reseller_or_partner`
  7. `other`
- Các tín hiệu còn lại ghi vào `evidence_note`, theo §4 v1.1.

## 8. Ghi chú bằng chứng (`evidence_note`)

- Viết **1–3 câu bằng lời của chính mình**. Nêu căn cứ cho lớp, cho tổ chức và cho vai trò miền.
- Trích ngắn trong ngoặc kép khi cần. Không dán đoạn văn soạn sẵn, không chèn liên kết hoặc định dạng Markdown.
- Không dùng chat AI hay công cụ sinh văn bản để viết ghi chú hoặc gợi ý nhãn (R-A09).
- Ghi chú ngắn nhưng nêu đúng căn cứ tốt hơn ghi chú dài.

## 9. Kiểm tra tự động đề xuất cho C (CLI hoặc preflight)

Không áp dụng hồi tố cho Pass 1 đã khóa.

| Kiểm tra | Mức |
|---|---|
| `identified` hoặc `multi_target` mà mã là giá trị giữ chỗ hoặc rỗng | chặn |
| Mã không theo quy ước §3 (có chữ hoa, dấu, khoảng trắng) | chặn, gợi ý dạng đúng |
| `identity_role` không khớp bảng §4 mà không bật `difficult_case` | cảnh báo |
| `phishing` + `identity_claim` + `domain_role` ∈ {`first_party_identity`, `first_party_content`, `authorized_service`} | chặn, trừ khi bật `difficult_case` |
| `credential_collection` khi DOM có 0 ô mật khẩu | cảnh báo: hỏi lại có bước nhập ID tài khoản không |
| `evidence_note` có `](http` | cảnh báo |

## 10. Điều kiện để dự thảo có hiệu lực

1. D duyệt nội dung.
2. C khóa thành tệp có hash, nâng phiên bản view, cập nhật CLI, schema và test cho §9. B kiểm kỹ thuật độc lập.
3. **Hiệu chuẩn:** A và B gán **độc lập** 6–8 ca giả lập phủ các mục §1–§7, không xem đáp án của nhau. D chấm theo đáp án lập trước. Cả hai đạt thì mới mở đợt tiếp theo.
4. Chỉ áp dụng từ đợt **sau** khi A100 Đợt 2 đã được C khóa.
5. Muốn dùng quy tắc mới cho nhãn Đợt 1 hoặc Đợt 2 đã khóa thì chỉ làm trên **bản dẫn xuất có lineage**. Báo như phân tích nhạy cảm riêng, giữ nguyên Pass 1, Pass 2 và κ trước phân xử.

## 11. Giới hạn

- Rút ra từ 30 ca chung. Có thể chưa phủ những kiểu trang hiếm gặp.
- Người soạn đã thấy nhãn của cả hai annotator, nên có nguy cơ quy tắc bị "khớp" theo các ca đã xem. Hiệu chuẩn bằng ca mới ở §10.3 là để kiểm điều này.
- Bản này không giải quyết câu hỏi về cách tạo ghi chú ở Pass 1 Đợt 1. Việc đó xử lý riêng.

## 12. Các mục D đã duyệt (14/12/2026)

1. §5 bước 2: chọn hướng (a). Benign có tên miền trùng tên mà trang tự xưng thì ghi `first_party_identity`.
2. §2: tổ chức ngoài danh mục ghi theo thương hiệu ở tiêu đề. Công ty mẹ chỉ ghi vào ghi chú. C gộp alias sau khi khóa Pass 1.
3. §5: bucket lưu trữ đám mây công khai tạm ghi `unverified` cho đến khi C bổ sung nguồn và test, và D duyệt riêng.
4. §9: giao C làm các kiểm tra tự động, có test.
5. §10: không áp dụng cho Đợt 2. Chỉ có hiệu lực sau khi A100 Đợt 2 đã được C khóa, C khóa hash V1.2 và A, B đạt hiệu chuẩn 6–8 ca giả lập độc lập.
6. 14/12/2026 15:31: D đồng ý thay ví dụ "Cafe24.com" ở §3 (tên công ty có thật) bằng tên bịa "Mây24.com". Ngoài ví dụ này, phần thân giữ nguyên so với bản a4ae2ffa….
