"""Kiểm thử toàn diện cho Codebook V1.2: bản khóa, 6 kiểm tra §9 (dương/âm), đề xuất cloud bucket và khung hiệu chuẩn."""

from __future__ import annotations

import hashlib
import io
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "src"
SCRIPTS_DIR = ROOT / "scripts"
for path_item in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if path_item not in sys.path:
        sys.path.insert(0, path_item)

import annotate_cli
from phishing.annotation.blind_view import (
    BLIND_CONTRACT_VERSION_V1_2_0,
    assert_no_label_leak,
    compute_sample_content_hash,
    evaluate_v12_section9_checks,
    is_valid_v12_org_id,
    suggest_v12_org_id,
    validate_annotation_record,
)
from phishing.data.cloud_bucket_proposal import classify_public_cloud_bucket_url


def _base_v12_record(**overrides) -> dict:
    record = {
        "annotator_id": "A",
        "sample_id": "BLIND-1234abcd",
        "pass_id": 1,
        "class_label": "phishing",
        "primary_org_status": "identified",
        "catalog_status": "in_catalog",
        "observed_service": "Microsoft 365",
        "org_targets": ["microsoft"],
        "primary_org": "microsoft",
        "identity_role": "identity_claim",
        "domain_role": "unverified",
        "evidence_note": "Trang gia mao dang nhap Microsoft tren mien la va thu thap mat khau.",
        "seconds_spent": 42.5,
        "pause_count": 0,
        "paused_seconds": 0.0,
        "difficult_case": False,
        "codebook_version": "1.2.0",
        "is_dry_run": False,
        "is_synthetic": True,
        "dataset_id": "TEST-V1.2-CALIBRATION",
        "dataset_hash": "a" * 64,
        "codebook_hash": "b" * 64,
        "sampling_plan_version": "CALIBRATION-V1.2-TEST",
        "sample_content_hash": "c" * 64,
        "timestamp_utc": "2026-12-14T08:00:00+00:00",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "org_evidence": [{"org_id": "microsoft", "evidence_basis": "heading", "evidence_quote": "Microsoft 365"}],
        "primary_phishing_type": "credential_collection",
        "hard_benign_type": None,
        "confidence": "high",
    }
    record.update(overrides)
    return record


def test_codebook_v1_2_locked_preserves_approved_draft_body() -> None:
    draft_sha = "81ad294b57fda221edf3505c9f6a9e7c084c01e8444d4d2d4c627fd8aa69839f"
    draft_text = (ROOT / "docs" / "CODEBOOK_V1_2_DRAFT.md").read_text(encoding="utf-8")
    locked_bytes = (ROOT / "docs" / "CODEBOOK_V1_2.md").read_bytes()
    locked_text = locked_bytes.decode("utf-8")

    assert hashlib.sha256((ROOT / "docs" / "CODEBOOK_V1_2_DRAFT.md").read_bytes()).hexdigest() == draft_sha
    assert "**Phiên bản:** 1.2.0" in locked_text
    status_line = next(line for line in locked_text.splitlines() if line.startswith("**Trạng thái:**"))
    source_line = next(line for line in locked_text.splitlines() if line.startswith("**Nguồn bản duyệt:**"))
    assert "locked" in status_line and draft_sha in status_line
    assert draft_sha in source_line
    assert locked_text[locked_text.index("- **Kế thừa:**") :] == draft_text[draft_text.index("- **Kế thừa:**") :]


# --- Kiểm tra 1 (§9.1): identified / multi_target cấm placeholder hoặc rỗng ---

@pytest.mark.parametrize("bad_code", ["", "unknown", "none", "no_clear_target", "n/a"])
def test_v12_check1_negative_placeholder_blocked(bad_code: str) -> None:
    rec = _base_v12_record(
        primary_org_status="identified",
        primary_org=bad_code,
        org_targets=[bad_code] if bad_code else [],
        catalog_status="outside_catalog",
        org_evidence=[{"org_id": bad_code or "unknown", "evidence_basis": "heading", "evidence_quote": "Test"}],
    )
    with pytest.raises(ValueError, match="§9.1"):
        validate_annotation_record(rec)


def test_v12_check1_negative_multi_target_placeholder_blocked() -> None:
    rec = _base_v12_record(
        primary_org_status="multi_target",
        primary_org="unknown",
        org_targets=["microsoft", "unknown"],
        catalog_status=None,
        org_evidence=[
            {"org_id": "microsoft", "evidence_basis": "heading", "evidence_quote": "Microsoft"},
            {"org_id": "unknown", "evidence_basis": "body", "evidence_quote": "Support"},
        ],
    )
    with pytest.raises(ValueError, match="§9.1"):
        validate_annotation_record(rec)


def test_v12_check1_positive_concrete_slug_accepted() -> None:
    rec = _base_v12_record(
        primary_org_status="identified",
        primary_org="ben_thanh_books",
        org_targets=["ben_thanh_books"],
        catalog_status="outside_catalog",
        org_evidence=[{"org_id": "ben_thanh_books", "evidence_basis": "heading", "evidence_quote": "Ben Thanh"}],
    )
    parsed = validate_annotation_record(rec)
    assert parsed.primary_org == "ben_thanh_books"


# --- Kiểm tra 2 (§9.2): Quy ước slug §3 (chặn + gợi ý dạng đúng) ---

@pytest.mark.parametrize(
    ("raw_code", "expected_slug"),
    [
        ("Bến Thành Books Co., Ltd.", "ben_thanh_books"),
        ("Mây24.com", "may24"),
        ("Mây Trắng Lab.com", "may_trang_lab"),
        ("Tiệm Hoa Mộc", "tiem_hoa_moc"),
        ("ben-thanh", "ben_thanh"),
        ("acme_ltd", "acme"),
    ],
)
def test_v12_check2_negative_non_slug_blocked_with_suggestion(raw_code: str, expected_slug: str) -> None:
    assert not is_valid_v12_org_id(raw_code)
    assert suggest_v12_org_id(raw_code) == expected_slug

    rec = _base_v12_record(
        primary_org_status="identified",
        primary_org=raw_code,
        org_targets=[raw_code],
        catalog_status="outside_catalog",
        org_evidence=[{"org_id": raw_code, "evidence_basis": "heading", "evidence_quote": "Demo"}],
    )
    with pytest.raises(ValueError, match=expected_slug):
        validate_annotation_record(rec)


def test_v12_check2_positive_valid_slugs() -> None:
    for slug in ("ben_thanh_books", "may24", "may_trang_lab", "tiem_hoa_moc", "x_twitter", "7_eleven", "3m", "24h"):
        assert is_valid_v12_org_id(slug)


@pytest.mark.parametrize(
    ("raw_org", "expected_slug"),
    [
        ("7-Eleven", "7_eleven"),
        ("3M", "3m"),
        ("24h", "24h"),
        ("24h.com.vn", "24h"),
        ("3M Co., Ltd.", "3m"),
    ],
)
def test_v12_leading_digit_org_slugs_end_to_end(raw_org: str, expected_slug: str) -> None:
    suggested = suggest_v12_org_id(raw_org)
    assert suggested == expected_slug
    assert is_valid_v12_org_id(suggested)
    rec = _base_v12_record(
        primary_org_status="identified",
        primary_org=suggested,
        org_targets=[suggested],
        catalog_status="outside_catalog",
        org_evidence=[{"org_id": suggested, "evidence_basis": "heading", "evidence_quote": raw_org}],
    )
    parsed = validate_annotation_record(rec)
    assert parsed.primary_org == expected_slug


@pytest.mark.parametrize(
    "raw_input",
    [
        "7-Eleven",
        "3M",
        "24h",
        "Bến Thành Books Co., Ltd.",
        "Mây Trắng Lab.com",
        "Tiệm Hoa Mộc",
        "123Pay.vn",
        "Acme JSC",
        "Demo_Corp_Ltd",
        "Shop 99 TNHH",
        "Alpha & Beta Co.",
        "foo.co.uk",
        "www.bar-77.io",
        "__Double__Spaces__",
    ],
)
def test_v12_suggest_always_produces_valid_org_id(raw_input: str) -> None:
    suggested = suggest_v12_org_id(raw_input)
    assert suggested
    assert is_valid_v12_org_id(suggested), f"Suggested slug {suggested!r} from {raw_input!r} failed is_valid_v12_org_id"


# --- Kiểm tra 3 (§9.3): identity_role khớp bảng §4 ---

def test_v12_check3_negative_mismatch_without_difficult_warns() -> None:
    rec = _base_v12_record(
        class_label="benign",
        primary_org_status="unknown",
        primary_org="unknown",
        org_targets=[],
        catalog_status="unresolved",
        identity_role="mention_only",
        domain_role="unverified",
        difficult_case=False,
        org_evidence=[],
        primary_phishing_type=None,
        hard_benign_type=None,
    )
    blocking, warnings = evaluate_v12_section9_checks(rec)
    assert not blocking
    assert any("§9.3" in w for w in warnings)


def test_v12_check3_positive_table_match_and_difficult_exception() -> None:
    matched = _base_v12_record(
        class_label="benign",
        primary_org_status="no_clear_target",
        primary_org="no_clear_target",
        org_targets=[],
        catalog_status="unresolved",
        identity_role="mention_only",
        domain_role="unverified",
        difficult_case=False,
        org_evidence=[],
        primary_phishing_type=None,
        hard_benign_type="brand_mention_news",
    )
    blocking, warnings = evaluate_v12_section9_checks(matched)
    assert not blocking and not warnings

    exc = _base_v12_record(
        class_label="benign",
        primary_org_status="unknown",
        primary_org="unknown",
        org_targets=[],
        catalog_status="unresolved",
        identity_role="mention_only",
        domain_role="unverified",
        difficult_case=True,
        org_evidence=[],
        primary_phishing_type=None,
        hard_benign_type=None,
    )
    blocking2, warnings2 = evaluate_v12_section9_checks(exc)
    assert not blocking2 and not warnings2
    assert validate_annotation_record(exc).difficult_case is True


# --- Kiểm tra 4 (§9.4): phishing + identity_claim + domain_role chính chủ/ủy quyền ---

@pytest.mark.parametrize("dom_role", ["first_party_identity", "first_party_content", "authorized_service"])
def test_v12_check4_negative_phishing_identity_claim_blocked(dom_role: str) -> None:
    rec = _base_v12_record(
        class_label="phishing",
        identity_role="identity_claim",
        domain_role=dom_role,
        difficult_case=False,
    )
    with pytest.raises(ValueError, match="§9.4"):
        validate_annotation_record(rec)


def test_v12_check4_positive_allowed_with_difficult_or_hosting() -> None:
    compromised = validate_annotation_record(
        _base_v12_record(domain_role="first_party_identity", difficult_case=True)
    )
    assert compromised.domain_role == "first_party_identity"

    ugc = validate_annotation_record(
        _base_v12_record(domain_role="user_content_hosting", difficult_case=False)
    )
    assert ugc.domain_role == "user_content_hosting"


# --- Kiểm tra 5 (§9.5): credential_collection với 0 ô mật khẩu ---

def test_v12_check5_negative_credential_zero_password_warns() -> None:
    rec = _base_v12_record(primary_phishing_type="credential_collection")
    blocking, warnings = evaluate_v12_section9_checks(
        rec, structure_summary={"forms": 1, "inputs": 1, "password_inputs": 0}
    )
    assert not blocking
    assert any("§9.5" in w for w in warnings)


def test_v12_check5_positive_with_password_or_payment_no_warning() -> None:
    rec_pw = _base_v12_record(primary_phishing_type="credential_collection")
    b1, w1 = evaluate_v12_section9_checks(rec_pw, structure_summary={"password_inputs": 1})
    assert not b1 and not w1

    rec_pay = _base_v12_record(primary_phishing_type="payment_deception")
    b2, w2 = evaluate_v12_section9_checks(rec_pay, structure_summary={"password_inputs": 0})
    assert not b2 and not w2


# --- Kiểm tra 6 (§9.6): evidence_note chứa ](http ---

def test_v12_check6_negative_markdown_link_warns() -> None:
    rec = _base_v12_record(evidence_note="Xem tai [day](https://example.test/form) de kiem tra.")
    blocking, warnings = evaluate_v12_section9_checks(rec)
    assert not blocking
    assert any("§9.6" in w for w in warnings)


def test_v12_check6_positive_plain_text_no_warning() -> None:
    rec = _base_v12_record(evidence_note="Trang yeu cau email va mat khau voi tieu de 'Microsoft 365'.")
    blocking, warnings = evaluate_v12_section9_checks(rec)
    assert not blocking and not warnings


# --- Không áp dụng hồi tố trên 1.1.0 đã khóa ---

def test_v12_checks_do_not_retroactively_trigger_on_v1_1() -> None:
    rec_11 = _base_v12_record(
        codebook_version="1.1.0",
        domain_role="first_party_identity",
        difficult_case=False,
    )
    parsed = validate_annotation_record(rec_11, strict_identified_org_guard=True)
    assert parsed.codebook_version == "1.1.0"


# --- Kiểm tra tương tác CLI đầy đủ trên §9.2, §9.4, §9.5, §9.6 ---

def test_annotate_cli_v12_interactive_blocks_and_warns(tmp_path: Path, monkeypatch, capsys) -> None:
    sample = {
        "sample_id": "BLIND-abcd1234",
        "url": "https://sites.google.com/view/demo-maytranglab/step1",
        "page_text": "Mây Trắng Lab.com Sign in with ID",
        "structure_summary": {
            "forms": 1,
            "inputs": 1,
            "password_inputs": 0,
            "has_login_form": False,
            "title": "Mây Trắng Lab.com",
            "buttons": 1,
            "external_links": 0,
        },
        "codebook_version": "1.2.0",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "translation_provided": False,
    }
    view_path = tmp_path / "view_v12.json"
    view_payload = {
        "dataset_id": "CLI-V1.2-TEST",
        "dataset_type": "synthetic_calibration_scaffold",
        "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
        "codebook_version": "1.2.0",
        "sampling_plan_version": "CALIBRATION-V1.2-TEST",
        "is_synthetic": True,
        "samples": [sample],
    }
    view_bytes = json.dumps(view_payload, ensure_ascii=False).encode("utf-8")
    view_path.write_bytes(view_bytes)

    cb_bytes = (ROOT / "docs" / "CODEBOOK_V1_2.md").read_bytes()
    dict_bytes = (ROOT / "configs" / "dictionary_v1.json").read_bytes()
    manifest_path = tmp_path / "manifest_v12.json"
    manifest_path.write_text(
        json.dumps(
            {
                "dataset_id": "CLI-V1.2-TEST",
                "dataset_type": "synthetic_calibration_scaffold",
                "blind_contract_version": BLIND_CONTRACT_VERSION_V1_2_0,
                "blind_view_path": str(view_path),
                "blind_view_sha256": hashlib.sha256(view_bytes).hexdigest(),
                "codebook_version": "1.2.0",
                "codebook_status": "locked",
                "codebook_sha256": hashlib.sha256(cb_bytes).hexdigest(),
                "dictionary_version": "1.0.0",
                "dictionary_status": "locked",
                "dictionary_sha256": hashlib.sha256(dict_bytes).hexdigest(),
                "sampling_plan_version": "CALIBRATION-V1.2-TEST",
                "sample_count": 1,
                "sample_ids": ["BLIND-abcd1234"],
                "is_synthetic": True,
                "strict_identified_org_guard": True,
                "ready_for_annotation": True,
                "acceptance": {"A": "approved", "B": "approved", "D": "approved"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out_jsonl = tmp_path / "out_v12.jsonl"
    answers = "\n".join([
        "1",                     # class_label: phishing
        "1",                     # primary_org_status: identified
        "Mây Trắng Lab",         # observed_service
        "unknown",               # Check 1 blocked
        "Mây Trắng Lab.com",     # Check 2 blocked -> suggest may_trang_lab
        "y",                     # accept suggestion may_trang_lab
        "2",                     # org_evidence basis: heading
        "Mây Trắng Lab.com",     # org_evidence quote
        "1",                     # primary_phishing_type: credential_collection (0 pw -> Check 5!)
        "1",                     # identity_role: identity_claim
        "1",                     # domain_role: first_party_identity (blocked by Check 4!)
        "Xem [x](http://t)",     # evidence_note with ](http (Check 6!)
        "n",                     # difficult_case: false
        "2",                     # confidence: medium
        "n",                     # Check 4 prompt: do not mark difficult_case
        "3",                     # re-pick domain_role: user_content_hosting
        "y",                     # Check 5 prompt: confirm ID-step despite 0 pw
        "y",                     # Check 6 prompt: rewrite evidence_note
        "Trang gia mao May Trang Lab yeu cau nhap ID tren Google Sites.",
    ]) + "\n"

    monkeypatch.setattr(sys, "stdin", io.StringIO(answers))
    annotate_cli.annotate_interactive_session(
        annotator_id="A",
        input_path=view_path,
        output_path=out_jsonl,
        manifest_path=manifest_path,
        pass_id=1,
        dry_run=False,
    )

    stdout_text = capsys.readouterr().out
    assert "[GUARD] Kiểm tra Codebook V1.2 (§9): ON" in stdout_text
    assert "[CHẶN V1.2 §3]" in stdout_text
    assert "may_trang_lab" in stdout_text
    assert "V1.2 §9.4" in stdout_text
    assert "V1.2 §9.5" in stdout_text
    assert "V1.2 §9.6" in stdout_text

    lines = out_jsonl.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    saved = json.loads(lines[0])
    assert saved["primary_org"] == "may_trang_lab"
    assert saved["domain_role"] == "user_content_hosting"
    assert saved["primary_phishing_type"] == "credential_collection"
    assert saved["sample_content_hash"] == compute_sample_content_hash(sample)


# --- Đề xuất public cloud storage buckets (Dương & Âm) ---

@pytest.mark.parametrize(
    ("url", "expected_provider"),
    [
        ("https://pub-0123456789abcdef0123456789abcdef.r2.dev/login.html", "cloudflare_r2"),
        ("https://portal-assets.s3.us-east-1.amazonaws.com/form.html", "aws_s3"),
        ("https://s3.amazonaws.com/portal-assets/form.html", "aws_s3"),
        ("https://storage.googleapis.com/demo-bucket/page.html", "gcs"),
        ("https://demo-bucket.storage.googleapis.com/page.html", "gcs"),
        ("https://acctdemo.blob.core.windows.net/site/index.html", "azure_blob"),
        ("https://acctdemo.z6.web.core.windows.net/index.html", "azure_web"),
    ],
)
def test_cloud_bucket_proposal_positive_tenant_scoped(url: str, expected_provider: str) -> None:
    res = classify_public_cloud_bucket_url(url)
    assert res["domain_role"] == "user_content_hosting"
    assert res["provider"] == expected_provider
    assert res["tenant_key"]


@pytest.mark.parametrize(
    "url",
    [
        "https://r2.dev/",
        "https://login.r2.dev/verify",
        "https://my-bucket.0123456789abcdef0123456789abcdef.r2.dev/doc.html",
        "https://pub-0123456789abcdef0123456789abcdef.r2.dev.evil.test/",
        "https://s3.amazonaws.com/",
        "https://storage.googleapis.com/",
        "https://storage.googleapis.com/storage/v1/b",
        "https://blob.core.windows.net/",
        "https://cdn.example-custom-domain.test/assets/index.html",
    ],
)
def test_cloud_bucket_proposal_negative_unverified(url: str) -> None:
    res = classify_public_cloud_bucket_url(url)
    assert res["domain_role"] == "unverified"
    assert res["tenant_key"] is None


# --- Khung gói hiệu chuẩn 8 ca giả lập ---

def test_calibration_v12_scaffold_integrity_and_fail_closed(tmp_path: Path) -> None:
    scaffold_dir = ROOT / "data" / "restricted" / "codebook_v1_2_calibration_scaffold"
    view_path = scaffold_dir / "calibration_v1_2_blind_view_scaffold.json"
    manifest_path = scaffold_dir / "calibration_v1_2_manifest_scaffold.json"
    assert view_path.exists() and manifest_path.exists()

    view_text = view_path.read_text(encoding="utf-8")
    view_data = json.loads(view_text)
    manifest_data = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert_no_label_leak(view_data)
    assert view_data["is_synthetic"] is True
    assert view_data["codebook_version"] == "1.2.0"
    assert 6 <= len(view_data["samples"]) <= 8
    assert len({s["sample_id"] for s in view_data["samples"]}) == len(view_data["samples"])
    assert manifest_data["ready_for_annotation"] is False
    assert manifest_data["dictionary_sha256"] == "7aa83b68fdb4bb288460c00523e38e0779e8cbeb81ae879e7a5d27e771fcd3b3"
    assert manifest_data["cloud_bucket_proposal_applied"] is False
    for hint in (
        "No password is collected on this page before redirect",
        "(ban biên tập độc lập)",
        "Next step will verify your password",
    ):
        assert hint not in view_text

    # Fail-closed while pending
    with pytest.raises(ValueError, match="CHƯA NGHIỆM THU"):
        annotate_cli.validate_manifest_preflight(
            manifest_path, view_path, view_data
        )

    # Passes preflight cleanly once approved in-memory copy
    approved_manifest = dict(manifest_data)
    approved_manifest["ready_for_annotation"] = True
    approved_manifest["acceptance"] = {"A": "approved", "B": "approved", "D": "approved"}
    approved_path = tmp_path / "approved_manifest.json"
    approved_path.write_text(json.dumps(approved_manifest, ensure_ascii=False), encoding="utf-8")

    verified = annotate_cli.validate_manifest_preflight(
        approved_path, view_path, view_data
    )
    assert verified["codebook_version"] == "1.2.0"
