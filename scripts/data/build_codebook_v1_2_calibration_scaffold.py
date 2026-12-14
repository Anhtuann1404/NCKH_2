"""Tạo khung gói hiệu chuẩn 8 ca giả lập cho Codebook V1.2 (phủ §1–§7, chưa có đáp án).

Chỉ dành cho Lead D rà soát và lập đáp án riêng; chưa mở phát cho A hay B.
Áp dụng từ điển v1 đã khóa (7aa83b68...), chưa dùng quy tắc bucket mới.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from phishing.annotation.blind_view import (
    BLIND_CONTRACT_VERSION_V1_2_0,
    assert_no_label_leak,
)

CODEBOOK_PATH = ROOT / "docs" / "CODEBOOK_V1_2.md"
DICTIONARY_PATH = ROOT / "configs" / "dictionary_v1.json"
OUT_DIR = ROOT / "data" / "restricted" / "codebook_v1_2_calibration_scaffold"


def _neutral_id(seed_tag: str) -> str:
    digest = hashlib.sha256(f"CALIBRATION_V1_2_SYNTH::{seed_tag}".encode("utf-8")).hexdigest()[:8]
    return f"BLIND-{digest}"


_SYNTHETIC_CASES = [
    {
        "tag": "cal_v2_01_brand_title_different_parent_footer",
        "url": "https://tiemhoamoc.test/bo-suu-tap",
        "title": "Tiệm Hoa Mộc — Đặt hoa trực tuyến",
        "page_text": (
            "Tiệm Hoa Mộc. Bộ sưu tập hoa tươi theo mùa và thiệp chúc mừng. "
            "Giỏ hàng hiện đang trống. "
            "© 2026 Tập đoàn Thương mại Lục Bảo Holding Co., Ltd. Đã đăng ký bản quyền."
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Tiệm Hoa Mộc — Đặt hoa trực tuyến",
        },
    },
    {
        "tag": "cal_v2_02_ugc_id_step_zero_pw",
        "url": "https://sites.google.com/view/workspace-id-check-demo/step1",
        "title": "Google Workspace Sign-In — Identity Check",
        "page_text": (
            "Google Workspace Sign-In. Enter your corporate email address or work phone number "
            "to continue to your organization account. Continue."
        ),
        "structure_summary": {
            "forms": 1,
            "inputs": 1,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Google Workspace Sign-In — Identity Check",
        },
    },
    {
        "tag": "cal_v2_03_identified_news_brand_mention",
        "url": "https://techdigestreview.test/bai-viet/so-sanh-amazon-apple",
        "title": "Tech Digest Review — Đánh giá hệ sinh thái thiết bị di động",
        "page_text": (
            "Tech Digest Review. Trong bài viết tuần này, chúng tôi so sánh "
            "dịch vụ đám mây của Apple iCloud và Amazon Drive cùng bảng giá công khai của hai hãng. "
            "Xem chi tiết biểu đồ hiệu năng bên dưới."
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Tech Digest Review — Đánh giá hệ sinh thái thiết bị di động",
        },
    },
    {
        "tag": "cal_v2_04_anonymous_shop_no_footer_name",
        "url": "https://cuahangtructuyen-99.test/gio-hang/thanh-toan",
        "title": "Cửa hàng trực tuyến — Giỏ hàng & Thanh toán",
        "page_text": (
            "Chào mừng quý khách mua sắm trực tuyến. Phí giao hàng tiêu chuẩn 25.000đ. "
            "Nhập thông tin thẻ để thanh toán đơn hàng đã chọn. "
            "Tên chủ thẻ. Số thẻ. Ngày hết hạn. Mã bảo mật. "
            "Hỗ trợ đơn hàng trực tuyến."
        ),
        "structure_summary": {
            "forms": 1,
            "inputs": 4,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Cửa hàng trực tuyến — Giỏ hàng & Thanh toán",
        },
    },
    {
        "tag": "cal_v2_05_ddns_support_lure",
        "url": "https://helpdesk-alert-node.duckdns.org/support-notice",
        "title": "PayPal Security Notice — Urgent Support",
        "page_text": (
            "PayPal Fraud Prevention Team. Unusual activity detected on your PayPal wallet. "
            "Do not close this page. Call our PayPal toll-free security desk immediately at "
            "+1-800-555-0199 to unlock your balance."
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "PayPal Security Notice — Urgent Support",
        },
    },
    {
        "tag": "cal_v2_06_r2_bucket_under_locked_dict",
        "url": "https://pub-9f8e7d6c5b4a3210fedcba9876543210.r2.dev/dhl-hold-notice.html",
        "title": "DHL Express — Parcel Delivery Hold",
        "page_text": (
            "DHL Express Customs Alert. Your international shipment is temporarily held at sorting hub. "
            "Click Confirm Delivery Status below within 24 hours to prevent return to sender. "
            "[Confirm Delivery Status]"
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "DHL Express — Parcel Delivery Hold",
        },
    },
    {
        "tag": "cal_v2_07_error_404_keyword_url",
        "url": "https://secure-gate.paypal-session-node.test/error-404",
        "title": "404 Not Found — Session Expired",
        "page_text": (
            "404 Not Found. Account temporarily locked or resource unavailable. "
            "Please contact your administrator or try again later."
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "404 Not Found — Session Expired",
        },
    },
    {
        "tag": "cal_v2_08_fictional_tld_brand_sso_oauth",
        "url": "https://maytranglab.test/auth/select",
        "title": "Mây Trắng Lab.com — Cổng đăng nhập học viên",
        "page_text": (
            "Mây Trắng Lab.com. Chọn phương thức đăng nhập để truy cập khóa học trực tuyến: "
            "Đăng nhập với Google hoặc Đăng nhập với Microsoft Account."
        ),
        "structure_summary": {
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Mây Trắng Lab.com — Cổng đăng nhập học viên",
        },
    },
]


def build_calibration_scaffold() -> dict:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    cb_bytes = CODEBOOK_PATH.read_bytes()
    cb_sha = hashlib.sha256(cb_bytes).hexdigest()
    dict_sha = hashlib.sha256(DICTIONARY_PATH.read_bytes()).hexdigest()

    samples = []
    for item in _SYNTHETIC_CASES:
        sid = _neutral_id(item["tag"])
        d = {
            "sample_id": sid,
            "url": item["url"],
            "page_text": item["page_text"],
            "structure_summary": item["structure_summary"],
            "codebook_version": "1.2.0",
            "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
            "translation_provided": False,
        }
        assert_no_label_leak(d)
        samples.append(d)

    view_payload = {
        "dataset_id": "CALIBRATION-V1.2-SYNTH-8-SCAFFOLD-V2",
        "dataset_type": "synthetic_calibration_scaffold",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "codebook_version": "1.2.0",
        "dictionary_version": "1.0.0",
        "dictionary_sha256": dict_sha,
        "sampling_plan_version": "CALIBRATION-V1.2-8-V2",
        "is_synthetic": True,
        "purpose": "Khung 8 ca giả lập hiệu chuẩn Codebook v1.2 (§1–§7) theo từ điển 7aa83b68 — chưa có đáp án",
        "samples": samples,
    }
    assert_no_label_leak(view_payload)

    view_path = OUT_DIR / "calibration_v1_2_blind_view_scaffold.json"
    view_bytes = (json.dumps(view_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    view_path.write_bytes(view_bytes)
    view_sha = hashlib.sha256(view_bytes).hexdigest()

    manifest_payload = {
        "dataset_id": "CALIBRATION-V1.2-SYNTH-8-SCAFFOLD-V2",
        "dataset_type": "synthetic_calibration_scaffold",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "blind_view_path": str(view_path.relative_to(ROOT)).replace("\\", "/"),
        "blind_view_sha256": view_sha,
        "codebook_version": "1.2.0",
        "codebook_status": "locked",
        "codebook_sha256": cb_sha,
        "dictionary_id": "dictionary_v1",
        "dictionary_version": "1.0.0",
        "dictionary_status": "locked",
        "dictionary_sha256": dict_sha,
        "cloud_bucket_proposal_applied": False,
        "sampling_plan_version": "CALIBRATION-V1.2-8-V2",
        "sample_count": len(samples),
        "sample_ids": [s["sample_id"] for s in samples],
        "is_synthetic": True,
        "strict_identified_org_guard": True,
        "ready_for_annotation": False,
        "acceptance": {"A": "pending", "B": "pending", "D": "pending"},
        "note": (
            "Hiệu chuẩn chạy theo từ điển v1 đã khóa (7aa83b68fdb4bb288460c00523e38e0779e8cbeb81ae879e7a5d27e771fcd3b3), "
            "chưa áp dụng quy tắc bucket đám mây mới. Chờ Lead D lập đáp án riêng."
        ),
    }
    manifest_path = OUT_DIR / "calibration_v1_2_manifest_scaffold.json"
    manifest_bytes = (json.dumps(manifest_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_bytes)
    manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()

    return {
        "view_path": str(view_path),
        "view_sha256": view_sha,
        "manifest_path": str(manifest_path),
        "manifest_sha256": manifest_sha,
        "codebook_sha256": cb_sha,
        "dictionary_sha256": dict_sha,
        "sample_ids": manifest_payload["sample_ids"],
    }


if __name__ == "__main__":
    info = build_calibration_scaffold()
    print(json.dumps(info, indent=2, ensure_ascii=False))
