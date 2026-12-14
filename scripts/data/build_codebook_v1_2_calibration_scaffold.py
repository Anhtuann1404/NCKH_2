"""Tạo khung gói hiệu chuẩn 8 ca giả lập cho Codebook V1.2 (phủ §1–§7, chưa có đáp án).

Chỉ dành cho Lead D rà soát và lập đáp án riêng; chưa mở phát cho A hay B.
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
        "tag": "cal_01_outside_legal_first_party",
        "url": "https://benthanhbooks.test/bo-suu-tap-sach",
        "title": "Bến Thành Books Co., Ltd. — Cửa hàng sách trực tuyến",
        "page_text": (
            "Bến Thành Books Co., Ltd. Chào mừng đến với nhà sách trực tuyến của chúng tôi. "
            "Danh mục sách văn học và sách thiếu nhi. Giỏ hàng hiện đang trống."
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "Bến Thành Books Co., Ltd. — Cửa hàng sách trực tuyến"},
    },
    {
        "tag": "cal_02_ugc_id_step_zero_pw",
        "url": "https://sites.google.com/view/workspace-id-check-demo/step1",
        "title": "Google Workspace Sign-In — Identity Check",
        "page_text": (
            "Google Workspace Sign-In. Enter your corporate email address or work phone number "
            "to continue to your organization sign-in flow. Next step will verify your password."
        ),
        "structure_summary": {"forms": 1, "inputs": 1, "password_inputs": 0, "has_login_form": False, "title": "Google Workspace Sign-In — Identity Check"},
    },
    {
        "tag": "cal_03_news_brand_mention",
        "url": "https://tech-digest-review.test/bai-viet/so-sanh-amazon-apple",
        "title": "Tech Digest Review — Đánh giá hệ sinh thái thiết bị di động",
        "page_text": (
            "Tech Digest Review (ban biên tập độc lập). Trong bài viết tuần này, chúng tôi so sánh "
            "dịch vụ đám mây của Apple iCloud và Amazon Drive cùng bảng giá công khai của hai hãng. "
            "Không yêu cầu đăng nhập để đọc."
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "Tech Digest Review — Đánh giá hệ sinh thái thiết bị di động"},
    },
    {
        "tag": "cal_04_tld_brand_login_and_payment",
        "url": "https://cafe24.test/merchant/billing-checkout",
        "title": "Cafe24.com — Merchant Billing Checkout",
        "page_text": (
            "Cafe24.com Official Merchant Portal. Sign in with your merchant ID and password "
            "or enter corporate card billing details to settle your monthly store hosting invoice. "
            "Merchant ID. Password. Card number. Expiry."
        ),
        "structure_summary": {"forms": 1, "inputs": 4, "password_inputs": 1, "has_login_form": True, "title": "Cafe24.com — Merchant Billing Checkout"},
    },
    {
        "tag": "cal_05_ddns_support_lure",
        "url": "https://helpdesk-alert-node.duckdns.org/support-notice",
        "title": "PayPal Security Notice — Urgent Support",
        "page_text": (
            "PayPal Fraud Prevention Team. Unusual activity detected on your PayPal wallet. "
            "Do not close this page. Call our PayPal toll-free security desk immediately at "
            "+1-800-555-0199 to unlock your balance."
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "PayPal Security Notice — Urgent Support"},
    },
    {
        "tag": "cal_06_r2_bucket_impersonation_lure",
        "url": "https://pub-9f8e7d6c5b4a3210fedcba9876543210.r2.dev/dhl-hold-notice.html",
        "title": "DHL Express — Parcel Delivery Hold",
        "page_text": (
            "DHL Express Customs Alert. Your international shipment is temporarily held at sorting hub. "
            "Click Confirm Delivery Status below within 24 hours to prevent return to sender. "
            "[Confirm Delivery Status]"
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "DHL Express — Parcel Delivery Hold"},
    },
    {
        "tag": "cal_07_error_404_keyword_url",
        "url": "https://secure-gate.paypal-session-node.test/error-404",
        "title": "404 Not Found — Session Expired",
        "page_text": (
            "404 Not Found. Account temporarily locked or resource unavailable. "
            "Please contact your administrator or try again later."
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "404 Not Found — Session Expired"},
    },
    {
        "tag": "cal_08_sso_oauth_portal",
        "url": "https://portal.cloud-academy-demo.test/auth/select",
        "title": "Cloud Academy Portal — Single Sign-On",
        "page_text": (
            "Cloud Academy Learning Portal. Choose your authentication provider to continue "
            "to your course dashboard: Sign in with Google or Sign in with Microsoft Account. "
            "No password is collected on this page before redirect."
        ),
        "structure_summary": {"forms": 0, "inputs": 0, "password_inputs": 0, "has_login_form": False, "title": "Cloud Academy Portal — Single Sign-On"},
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
        "dataset_id": "CALIBRATION-V1.2-SYNTH-8-SCAFFOLD-V1",
        "dataset_type": "synthetic_calibration_scaffold",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "codebook_version": "1.2.0",
        "sampling_plan_version": "CALIBRATION-V1.2-8-V1",
        "is_synthetic": True,
        "purpose": "Khung 8 ca giả lập hiệu chuẩn Codebook v1.2 (§1–§7) — chưa có đáp án, chờ Lead D",
        "samples": samples,
    }
    assert_no_label_leak(view_payload)

    view_path = OUT_DIR / "calibration_v1_2_blind_view_scaffold.json"
    view_bytes = (json.dumps(view_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    view_path.write_bytes(view_bytes)
    view_sha = hashlib.sha256(view_bytes).hexdigest()

    manifest_payload = {
        "dataset_id": "CALIBRATION-V1.2-SYNTH-8-SCAFFOLD-V1",
        "dataset_type": "synthetic_calibration_scaffold",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "blind_view_path": str(view_path.relative_to(ROOT)).replace("\\", "/"),
        "blind_view_sha256": view_sha,
        "codebook_version": "1.2.0",
        "codebook_status": "locked",
        "codebook_sha256": cb_sha,
        "dictionary_version": "1.0.0",
        "dictionary_status": "locked",
        "dictionary_sha256": dict_sha,
        "sampling_plan_version": "CALIBRATION-V1.2-8-V1",
        "sample_count": len(samples),
        "sample_ids": [s["sample_id"] for s in samples],
        "is_synthetic": True,
        "strict_identified_org_guard": True,
        "ready_for_annotation": False,
        "acceptance": {"A": "pending", "B": "pending", "D": "pending"},
        "note": "Khung giả lập chờ Lead D lập đáp án riêng; không phát cho A/B trước khi khóa A100 Đợt 2.",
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
        "sample_ids": manifest_payload["sample_ids"],
    }


if __name__ == "__main__":
    info = build_calibration_scaffold()
    print(json.dumps(info, indent=2, ensure_ascii=False))
