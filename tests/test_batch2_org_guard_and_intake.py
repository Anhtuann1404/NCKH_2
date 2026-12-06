"""Kiểm thử rào chắn nhãn tổ chức Đợt 2 nối vào CLI, validator và intake (kèm hồi quy Batch 1)."""

import hashlib
import json
from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from phishing.annotation.blind_view import (  # noqa: E402
    compute_sample_content_hash,
    load_dictionary_alias_lookup,
    resolve_batch2_org_guard_from_manifest,
    suggest_canonical_org_id,
    validate_annotation_record,
)
from scripts.annotate_cli import annotate_interactive_session, validate_manifest_preflight  # noqa: E402
from scripts.data.receive_main_batch1 import receive_main_batch, receive_main_batch1  # noqa: E402
from scripts.data.run_main_batch1_pipeline import export_main_batch1  # noqa: E402
from scripts.data.run_main_batch2_pipeline import export_main_batch2  # noqa: E402


def _make_batch2_candidates(n: int = 120):
    return [
        {
            "candidate_uid": f"b2_cand_{i:04d}",
            "url": f"https://batch2-fixture-{i:04d}.example.test/auth",
            "html": f"<html><head><title>Portal {i}</title></head><body><h1>Account Service {i}</h1><p>Unique body token {i*97}</p></body></html>",
            "source_label": "phish" if i % 2 == 0 else "benign",
            "source_shard": "train-001.parquet",
            "source_row": 500 + i,
            "source_revision": "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a",
        }
        for i in range(n)
    ]


def _approve_restricted_manifests(rest_dir: Path) -> None:
    for name in ("manifest_a.json", "manifest_b.json"):
        p = rest_dir / name
        m = json.loads(p.read_text(encoding="utf-8"))
        m["ready_for_annotation"] = True
        m["acceptance"] = {"B": "approved", "D": "approved"}
        p.write_text(json.dumps(m, indent=2, ensure_ascii=False), encoding="utf-8")


def _make_valid_record(role: str, sample: dict, manifest: dict, **overrides) -> dict:
    rec = {
        "annotator_id": role,
        "sample_id": sample["sample_id"],
        "pass_id": 1,
        "class_label": "phishing",
        "primary_org_status": "identified",
        "catalog_status": "outside_catalog",
        "observed_service": "NorthStore",
        "org_targets": ["northstore"],
        "primary_org": "northstore",
        "identity_role": "identity_claim",
        "domain_role": "unverified",
        "evidence_note": "Fixture multi-signal claim on unverified domain",
        "seconds_spent": 48.0,
        "pause_count": 0,
        "paused_seconds": 0.0,
        "difficult_case": False,
        "codebook_version": "1.1.0",
        "org_evidence": [{"org_id": "northstore", "evidence_basis": "form", "evidence_quote": ""}],
        "primary_phishing_type": "credential_collection",
        "hard_benign_type": None,
        "confidence": "high",
        "dataset_id": manifest["dataset_id"],
        "dataset_hash": manifest["blind_view_sha256"],
        "codebook_hash": manifest["codebook_sha256"],
        "sampling_plan_version": manifest["sampling_plan_version"],
        "sample_content_hash": compute_sample_content_hash(sample),
        "timestamp_utc": "2026-12-01T15:00:00Z",
        "blind_contract_version": "1.2.0",
        "is_dry_run": False,
        "is_synthetic": False,
    }
    rec.update(overrides)
    return rec


def test_manifest_batch2_recognition_and_tamper_fail_closed():
    assert resolve_batch2_org_guard_from_manifest({"dataset_id": "MAIN-BATCH1-A"}) is False
    assert resolve_batch2_org_guard_from_manifest({"dataset_id": "MAIN-BATCH2-A"}) is True
    assert resolve_batch2_org_guard_from_manifest({"dataset_id": "CUSTOM-LOT", "batch_id": "main_batch_2"}) is True

    with pytest.raises(ValueError, match="Cấm tắt strict_identified_org_guard"):
        resolve_batch2_org_guard_from_manifest({
            "dataset_id": "MAIN-BATCH2-A",
            "batch_id": "main_batch_2",
            "strict_identified_org_guard": False,
        })


def test_code_only_alias_lookup_never_reads_page_content():
    lookup = load_dictionary_alias_lookup(PROJECT_ROOT / "configs" / "dictionary_v1.json")
    assert suggest_canonical_org_id("facebook", lookup) == "meta"
    assert suggest_canonical_org_id("WhatsApp", lookup) == "meta"
    assert suggest_canonical_org_id("Outlook", lookup) == "microsoft"
    assert suggest_canonical_org_id("Agoda", lookup) == "booking"
    assert suggest_canonical_org_id("Alipay", lookup) == "alibaba"
    assert suggest_canonical_org_id("northstore", lookup) is None


def test_cli_blocks_placeholder_before_jsonl_and_normalizes_entered_alias(tmp_path: Path, monkeypatch):
    res = export_main_batch2(
        _make_batch2_candidates(105),
        output_dir_restricted=tmp_path / "rest",
        public_artifacts_dir=tmp_path / "pub",
        seed_lot_100=301,
        seed_b_subset_30=302,
        seed_release_shuffle=303,
        blind_salt="fixture_b2_salt",
        ledger_path=tmp_path / "ledger.json",
    )
    assert res["status"] == "SUCCESS"
    _approve_restricted_manifests(tmp_path / "rest")

    # Cố tình bật tamper hash phụ lục -> preflight phải chặn
    m_a_path = tmp_path / "rest" / "manifest_a.json"
    m_a = json.loads(m_a_path.read_text(encoding="utf-8"))
    bad_m_path = tmp_path / "rest" / "manifest_a_bad_app.json"
    bad_m = dict(m_a, org_clarification_appendix_sha256="0" * 64)
    bad_m_path.write_text(json.dumps(bad_m, indent=2), encoding="utf-8")
    with pytest.raises(ValueError, match="SAI KHÁC MÃ BĂM PHỤ LỤC ĐỢT 2"):
        validate_manifest_preflight(
            bad_m_path,
            tmp_path / "rest" / "blind_view_a.json",
            json.loads((tmp_path / "rest" / "blind_view_a.json").read_text(encoding="utf-8")),
        )

    # Dùng 1 mẫu đầu để test CLI tương tác thật (sau mẫu 1 gửi EOF để dừng phiên sạch)
    # 1) Ở bước mã tổ chức, gõ "unknown" -> bị CLI chặn, gõ "unkown" -> bị CLI chặn,
    #    sau đó gõ "facebook" -> gợi ý "meta" -> xác nhận "y"
    # 2) Chứng minh không bị rò từ nội dung trang (chỉ lấy từ mã vừa gõ)
    inputs = iter([
        "",              # Page viewing Enter
        "1",             # class_label: phishing
        "1",             # primary_org_status: identified
        "Facebook Login",# observed_service
        "unknown",       # bị chặn tại bước mã Đợt 2
        "unkown",        # bị chặn tại bước mã Đợt 2
        "facebook",      # khớp alias của meta
        "y",             # đồng ý chuẩn hóa thành meta
        "1",             # evidence_basis: form
        "",              # evidence_quote (empty OK for form)
        "1",             # primary_phishing_type: credential_collection
        "1",             # identity_role: identity_claim
        "5",             # domain_role: unverified
        "Form đăng nhập mạo danh trên miền lạ",  # evidence_note
        "n",             # difficult_case
        "3",             # confidence: high
    ])

    def fake_input(_prompt=""):
        try:
            return next(inputs)
        except StopIteration:
            raise EOFError

    monkeypatch.setattr("builtins.input", fake_input)
    out_jsonl = tmp_path / "a_pass1.jsonl"
    annotate_interactive_session(
        annotator_id="A",
        input_path=tmp_path / "rest" / "blind_view_a.json",
        output_path=out_jsonl,
        manifest_path=m_a_path,
        pass_id=1,
        dry_run=False,
    )
    written_lines = [json.loads(line) for line in out_jsonl.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert len(written_lines) == 1
    assert written_lines[0]["primary_org"] == "meta"
    assert written_lines[0]["catalog_status"] == "in_catalog"
    assert written_lines[0]["blind_contract_version"] == "1.2.0"


def test_intake_batch2_three_paths_reject_placeholder_accept_valid_and_keep_batch1_legacy(tmp_path: Path):
    rest_b2 = tmp_path / "rest_b2"
    export_main_batch2(
        _make_batch2_candidates(105),
        output_dir_restricted=rest_b2,
        public_artifacts_dir=tmp_path / "pub_b2",
        seed_lot_100=401,
        seed_b_subset_30=402,
        seed_release_shuffle=403,
        blind_salt="fixture_b2_salt_2",
        ledger_path=tmp_path / "ledger_b2.json",
    )
    _approve_restricted_manifests(rest_b2)
    m_b = json.loads((rest_b2 / "manifest_b.json").read_text(encoding="utf-8"))
    v_b = json.loads((rest_b2 / "blind_view_b.json").read_text(encoding="utf-8"))

    # Đường 1: Đợt 2 từ chối placeholder identified + unknown tại validator và intake
    bad_recs = [_make_valid_record("B", s, m_b) for s in v_b["samples"]]
    bad_recs[0] = _make_valid_record(
        "B",
        v_b["samples"][0],
        m_b,
        primary_org="unknown",
        org_targets=["unknown"],
        org_evidence=[{"org_id": "unknown", "evidence_basis": "form", "evidence_quote": ""}],
    )
    with pytest.raises(ValueError, match="Đợt 2"):
        validate_annotation_record(bad_recs[0], strict_identified_org_guard=True)

    bad_path = tmp_path / "b2_bad.jsonl"
    bad_path.write_text("\n".join(json.dumps(r) for r in bad_recs) + "\n", encoding="utf-8")
    rec_bad = receive_main_batch(bad_path, "B", out_root=tmp_path / "intake", restricted_dir=rest_b2)
    assert rec_bad["status"] == "rejected"
    assert "Đợt 2" in rec_bad["reason"]

    # Đường 2: Đợt 2 hợp lệ (gồm identified+slug, no_clear_target, multi_target, unknown+insufficient_evidence) -> ACCEPTED
    good_recs = [_make_valid_record("B", s, m_b) for s in v_b["samples"]]
    good_recs[1] = _make_valid_record(
        "B",
        v_b["samples"][1],
        m_b,
        primary_org_status="no_clear_target",
        catalog_status="unresolved",
        observed_service="None",
        org_targets=[],
        primary_org="no_clear_target",
        identity_role="unclear",
        org_evidence=[],
    )
    good_recs[2] = _make_valid_record(
        "B",
        v_b["samples"][2],
        m_b,
        primary_org_status="multi_target",
        catalog_status="outside_catalog",
        observed_service="AcmeCloud, ZetaMail",
        org_targets=["acmecloud", "zetamail"],
        primary_org="unknown",
        org_evidence=[
            {"org_id": "acmecloud", "evidence_basis": "form", "evidence_quote": ""},
            {"org_id": "zetamail", "evidence_basis": "form", "evidence_quote": ""},
        ],
    )
    good_recs[3] = _make_valid_record(
        "B",
        v_b["samples"][3],
        m_b,
        class_label="insufficient_evidence",
        primary_org_status="unknown",
        catalog_status="unresolved",
        observed_service="None",
        org_targets=[],
        primary_org="unknown",
        identity_role="unclear",
        org_evidence=[],
        primary_phishing_type=None,
    )
    good_path = tmp_path / "b2_good.jsonl"
    good_path.write_text("\n".join(json.dumps(r) for r in good_recs) + "\n", encoding="utf-8")
    rec_good = receive_main_batch(good_path, "B", out_root=tmp_path / "intake", restricted_dir=rest_b2)
    assert rec_good["status"] == "accepted"
    assert rec_good["dataset_type"] == "main_annotation_batch2"
    assert rec_good["strict_identified_org_guard"] is True

    # Đường 3: Batch 1 cũ với identified + unknown vẫn đọc/tiếp nhận được nguyên trạng dưới manifest Batch 1
    rest_b1 = tmp_path / "rest_b1"
    export_main_batch1(
        _make_batch2_candidates(105),
        output_dir_restricted=rest_b1,
        public_artifacts_dir=tmp_path / "pub_b1",
        seed_lot_100=101,
        seed_b_subset_30=102,
        seed_release_shuffle=103,
        blind_salt="fixture_b1_legacy_salt",
        ledger_path=tmp_path / "ledger_b1.json",
    )
    _approve_restricted_manifests(rest_b1)
    m_b1 = json.loads((rest_b1 / "manifest_b.json").read_text(encoding="utf-8"))
    v_b1 = json.loads((rest_b1 / "blind_view_b.json").read_text(encoding="utf-8"))
    b1_legacy_recs = [
        _make_valid_record(
            "B",
            s,
            m_b1,
            primary_org="unknown",
            org_targets=["unknown"],
            org_evidence=[{"org_id": "unknown", "evidence_basis": "form", "evidence_quote": ""}],
            catalog_status="outside_catalog",
        )
        for s in v_b1["samples"]
    ]
    b1_path = tmp_path / "b1_legacy.jsonl"
    b1_path.write_text("\n".join(json.dumps(r) for r in b1_legacy_recs) + "\n", encoding="utf-8")
    rec_b1 = receive_main_batch1(b1_path, "B", out_root=tmp_path / "intake_b1", restricted_dir=rest_b1)
    assert rec_b1["status"] == "accepted"
    assert rec_b1["dataset_type"] == "main_annotation_batch1"
    assert rec_b1["strict_identified_org_guard"] is False


def test_real_batch1_pass1_and_locked_configs_regression():
    # Xác nhận Codebook v1.1.0 và Từ điển v1.0.0 khóa nguyên trạng
    cb_sha = hashlib.sha256((PROJECT_ROOT / "docs" / "CODEBOOK_V1_1.md").read_bytes()).hexdigest()
    dict_sha = hashlib.sha256((PROJECT_ROOT / "configs" / "dictionary_v1.json").read_bytes()).hexdigest()
    assert cb_sha == "e30871b87911992110e77ad0dcca8bbf64b916086f496555599e43730af0adbd"
    assert dict_sha == "7aa83b68fdb4bb288460c00523e38e0779e8cbeb81ae879e7a5d27e771fcd3b3"

    # Nếu tệp Pass 1 Batch 1 có trên đĩa cục bộ, xác nhận vẫn đọc/validate 100% không hồi quy
    a_file = PROJECT_ROOT / "data" / "annotations" / "A" / "main_batch1_pass1_A.jsonl"
    b_file = PROJECT_ROOT / "data" / "annotations" / "B" / "main_batch1_pass1_B.jsonl"
    if a_file.exists() and b_file.exists():
        a_recs = [json.loads(l) for l in a_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        b_recs = [json.loads(l) for l in b_file.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert len(a_recs) == 100 and len(b_recs) == 30
        for rec in a_recs + b_recs:
            validate_annotation_record(rec, strict_identified_org_guard=False)


def test_cli_synthetic_batch2_blocks_placeholder_for_both_a_and_b_even_without_manifest(tmp_path: Path, monkeypatch):
    synth_sample = {
        "sample_id": "BLIND-1234abcd",
        "url": "https://vendor-check.example.test/login",
        "page_text": "Vendor Check Portal Sign in",
        "structure_summary": {
            "title": "Vendor Check Portal",
            "forms": 1,
            "inputs": 2,
            "password_inputs": 1,
            "has_login_form": True,
            "buttons": 1,
            "external_links": 0,
        },
        "codebook_version": "1.1.0",
        "blind_contract_version": "1.2.0",
        "translation_provided": False,
    }
    view_obj = {
        "dataset_id": "MAIN-BATCH2-AB-RETEST-SYNTHETIC-V1",
        "batch_id": "main_batch_2_trial_synthetic",
        "dataset_type": "synthetic_trial",
        "blind_contract_version": "1.2.0",
        "codebook_version": "1.1.0",
        "sampling_plan_version": "RETEST-SYNTHETIC-BATCH2-V1.0",
        "sample_count": 1,
        "total_samples": 1,
        "is_synthetic": True,
        "samples": [synth_sample],
    }
    view_path = tmp_path / "synth_view.json"
    view_path.write_text(json.dumps(view_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    for role in ("A", "B"):
        inputs = iter([
            "",
            "1",             # phishing
            "1",             # identified
            "Vendor Check",  # observed_service
            "unknown",       # blocked by Batch 2 guard even without --manifest
            "vendor_check",  # accepted slug
            "1",             # form
            "",
            "1",             # credential_collection
            "1",             # identity_claim
            "5",             # unverified
            "Quan sát form đăng nhập giả mạo; Codebook §1-3; chọn phishing.",
            "n",
            "3",
        ])

        def fake_input(_prompt="", it=inputs):
            try:
                return next(it)
            except StopIteration:
                raise EOFError

        monkeypatch.setattr("builtins.input", fake_input)
        out_jsonl = tmp_path / f"retest_{role}.jsonl"
        annotate_interactive_session(
            annotator_id=role,
            input_path=view_path,
            output_path=out_jsonl,
            manifest_path=None,
            pass_id=1,
            dry_run=False,
        )
        rows = [json.loads(l) for l in out_jsonl.read_text(encoding="utf-8").splitlines() if l.strip()]
        assert len(rows) == 1
        assert rows[0]["annotator_id"] == role
        assert rows[0]["primary_org"] == "vendor_check"
        assert rows[0]["catalog_status"] == "outside_catalog"
        assert rows[0]["is_synthetic"] is True

