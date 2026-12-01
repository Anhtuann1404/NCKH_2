"""Kiểm thử lọc chéo 5 tầng Đợt 2, lý do từ chối Gate 0/Intake và Blended Delivery -> Kappa 3x3."""

import json
from pathlib import Path
import sys

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from phishing.annotation.blind_view import assert_no_label_leak, compute_sample_content_hash  # noqa: E402
from phishing.annotation.kappa_3x3 import compute_kappa_3x3_from_records  # noqa: E402
from phishing.data.lot_ledger import LotManagementLedger  # noqa: E402
from phishing.data.main_sampling import filter_cross_batch_candidates, run_main_batch2_sampling  # noqa: E402
from phishing.data.selection_gate import SelectionGateError, SelectionGatePipeline  # noqa: E402
from scripts.data.receive_main_batch1 import receive_main_batch  # noqa: E402
from scripts.data.run_main_batch1_pipeline import export_main_batch1  # noqa: E402
from scripts.data.run_main_batch2_pipeline import export_main_batch2  # noqa: E402


def _make_clean_candidate(uid: str, idx: int, *, domain_prefix: str = "unique-org"):
    # Tạo HTML có cấu trúc thẻ DOM và từ vựng phân tán theo seed(idx) để không trùng template giả lập
    import random as _rnd

    rng = _rnd.Random(idx + 10000)
    tag_choices = ["article", "section", "nav", "aside", "header", "footer", "ul", "ol", "table", "form", "label", "blockquote", "code", "pre", "figure", "figcaption", "dl", "dt", "dd", "strong", "em"]
    chosen_tags = rng.sample(tag_choices, 7)
    vocab = [f"w{rng.randint(1000, 9999)}_{idx}_{k}" for k in range(36)]
    dom_blocks = "".join(f"<{t}>{vocab[j]} {vocab[j+1]}</{t}>" for j, t in enumerate(chosen_tags))
    return {
        "candidate_uid": uid,
        "url": f"https://{domain_prefix}-{idx:04d}.org/portal/path-{idx}",
        "html": (
            f"<html><head><title>Portal {uid} {vocab[0]}</title></head>"
            f"<body><main><h1>Service {vocab[1]}</h1><p>{' '.join(vocab)}</p>{dom_blocks}</main></body></html>"
        ),
        "source_label": "phish" if idx % 2 == 0 else "benign",
        "source_shard": "train-001.parquet",
        "source_row": 100 + idx,
        "source_revision": "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a",
    }


class _DummyExclusionRegistry:
    def __init__(self, excluded_uids):
        self._uids = set(excluded_uids)

    def is_excluded(self, sample):
        return sample.get("candidate_uid") in self._uids


def test_cross_batch_five_layers_accept_clean_lot_and_reject_every_trap_with_different_uid(tmp_path: Path):
    # 1. Thiết lập Batch 1 gồm 100 mẫu đầu tiên
    b1_candidates = [_make_clean_candidate(f"b1_uid_{i:04d}", i, domain_prefix="b1-site") for i in range(100)]
    ledger_path = tmp_path / "ledger.json"
    export_main_batch1(
        b1_candidates,
        output_dir_restricted=tmp_path / "b1_rest",
        public_artifacts_dir=tmp_path / "b1_pub",
        seed_lot_100=11,
        seed_b_subset_30=12,
        seed_release_shuffle=13,
        blind_salt="fixture_b1_dedupe_salt",
        ledger_path=ledger_path,
    )
    b1_mapping = json.loads((tmp_path / "b1_rest" / "mapping_restricted.json").read_text(encoding="utf-8"))
    b1_raw_html_by_uid = {c["candidate_uid"]: c["html"] for c in b1_candidates}
    ledger = LotManagementLedger(ledger_path)

    ref_sample = b1_candidates[0]
    ref_sample_2 = b1_candidates[1]
    ref_sample_3 = b1_candidates[2]
    ref_sample_4 = b1_candidates[3]

    # 2. Tạo quần thể Đợt 2: 112 mẫu sạch + 6 bẫy tách biệt (mỗi bẫy có UID MỚI hoàn toàn với Batch 1, trừ bẫy Ledger UID)
    clean_pool = [_make_clean_candidate(f"b2_uid_{i:04d}", 1000 + i, domain_prefix="b2-fresh") for i in range(112)]
    traps = [
        {**_make_clean_candidate("trap_excl_uid", 2001, domain_prefix="excl-host")},
        {**_make_clean_candidate("b1_uid_0005", 2002, domain_prefix="ledger-uid-host")},  # trùng candidate_uid trong ledger
        {  # Trùng URL chuẩn hóa (khác UID, khác hoa thường host, default port :443, #fragment)
            **_make_clean_candidate("trap_norm_url_uid", 2003, domain_prefix="unused"),
            "url": f"HTTPS://{ref_sample['url'].split('/')[2].upper()}:443/portal/path-0#frag",
            "html": "<html><body><article>Unique prose completely unrelated to trap test content</article></body></html>",
        },
        {  # Trùng HTML (khác UID, khác URL hoàn toàn, khác eTLD+1)
            **_make_clean_candidate("trap_html_uid", 2004, domain_prefix="other-domain-html"),
            "html": ref_sample_2["html"],
        },
        {  # Trùng eTLD+1 với Batch 1 (khác UID, khác URL path, khác HTML hoàn toàn)
            **_make_clean_candidate("trap_domain_uid", 2005, domain_prefix="unused"),
            "url": f"https://sub.{ref_sample_3['url'].split('/')[2]}/completely-different-path",
        },
        {  # Trùng template clone với ref_sample_4 (khác UID, URL, miền và khác cleaned HTML nhưng Hamming <= 10 hoặc DOM Jaccard >= 0.85 & Hamming <= 12)
            **_make_clean_candidate("trap_template_uid", 2006, domain_prefix="clone-template-host"),
            "html": ref_sample_4["html"].replace("Service", "SupportNotice2026"),
        },
    ]

    eligible, audit = filter_cross_batch_candidates(
        clean_pool + traps,
        prior_mapping_entries=b1_mapping,
        prior_raw_html_by_uid=b1_raw_html_by_uid,
        exclusion_registry=_DummyExclusionRegistry({"trap_excl_uid"}),
        ledger=ledger,
    )

    assert audit["input_count"] == 118
    assert audit["eligible_count"] == 112
    assert audit["removed_uids_by_layer"]["exclusion_registry"] == ["trap_excl_uid"]
    assert audit["removed_uids_by_layer"]["ledger_and_prior_uid"] == ["b1_uid_0005"]
    assert audit["removed_uids_by_layer"]["prior_url_exact_or_normalized"] == ["trap_norm_url_uid"]
    assert audit["removed_uids_by_layer"]["prior_html_exact_or_cleaned"] == ["trap_html_uid"]
    assert audit["removed_uids_by_layer"]["prior_etld1_domain_group"] == ["trap_domain_uid"]
    assert audit["removed_uids_by_layer"]["prior_template_clone"] == ["trap_template_uid"]

    # Đường BỊ CHẶN thiếu chỉ tiêu (90 sạch < 100) phải dừng fail-closed
    with pytest.raises(ValueError, match="không đủ chỉ tiêu 100"):
        run_main_batch2_sampling(
            clean_pool[:90] + traps,
            seed_lot_100=201,
            seed_b_subset_30=202,
            seed_release_shuffle=203,
            blind_salt="fixture_b2_dedupe_salt",
            prior_mapping_entries=b1_mapping,
            prior_raw_html_by_uid=b1_raw_html_by_uid,
            exclusion_registry=_DummyExclusionRegistry({"trap_excl_uid"}),
            ledger=ledger,
        )

    # Đường ĐẠT: cấp đủ lô mới 100 mẫu và 30 mẫu B sau khi đã loại cả 6 bẫy
    lot_ok = run_main_batch2_sampling(
        clean_pool + traps,
        seed_lot_100=201,
        seed_b_subset_30=202,
        seed_release_shuffle=203,
        blind_salt="fixture_b2_dedupe_salt",
        prior_mapping_entries=b1_mapping,
        prior_raw_html_by_uid=b1_raw_html_by_uid,
        exclusion_registry=_DummyExclusionRegistry({"trap_excl_uid"}),
        ledger=ledger,
    )
    assert len(lot_ok.lot_blind_ids) == 100
    assert len(lot_ok.b_kappa_blind_ids) == 30


def test_gate0_and_intake_reject_reasons_are_distinct(tmp_path: Path):
    gate = SelectionGatePipeline()

    with pytest.raises(SelectionGateError, match=r"(?i)cách ly"):
        gate.gate_0_source_and_shard("phreshphish", "data/raw/phreshphish/data/train-000.parquet")

    with pytest.raises(SelectionGateError, match="PhishVN|chưa được phê duyệt"):
        gate.gate_0_source_and_shard("phishvn", "data/raw/phreshphish/data/train-001.parquet")

    with pytest.raises(SelectionGateError, match="Revision"):
        gate.gate_0_source_and_shard("phreshphish", "data/raw/phreshphish/data/train-001.parquet", revision="0000000")

    bad_shard = tmp_path / "train-001.parquet"
    bad_shard.write_bytes(b"corrupted-shard")
    with pytest.raises(SelectionGateError, match="Mã băm byte thực tế"):
        gate.gate_0_source_and_shard("phreshphish", bad_shard)

    # Kiểm phân biệt lý do từ chối ở Intake
    rest_dir = tmp_path / "b2_rest"
    candidates = [_make_clean_candidate(f"c_{i:04d}", i, domain_prefix="b2-intake") for i in range(110)]
    export_main_batch2(
        candidates,
        output_dir_restricted=rest_dir,
        public_artifacts_dir=tmp_path / "b2_pub",
        seed_lot_100=501,
        seed_b_subset_30=502,
        seed_release_shuffle=503,
        blind_salt="fixture_b2_intake_salt",
        ledger_path=tmp_path / "ledger.json",
    )

    mb_path = rest_dir / "manifest_b.json"
    vb = json.loads((rest_dir / "blind_view_b.json").read_text(encoding="utf-8"))
    mb = json.loads(mb_path.read_text(encoding="utf-8"))

    def make_b_rec(s):
        return {
            "annotator_id": "B",
            "sample_id": s["sample_id"],
            "pass_id": 1,
            "class_label": "benign",
            "primary_org_status": "no_clear_target",
            "catalog_status": "unresolved",
            "observed_service": "None",
            "org_targets": [],
            "primary_org": "no_clear_target",
            "identity_role": "unclear",
            "domain_role": "unverified",
            "evidence_note": "Fixture benign record",
            "seconds_spent": 120.0,
            "pause_count": 0,
            "paused_seconds": 0.0,
            "difficult_case": False,
            "codebook_version": "1.1.0",
            "org_evidence": [],
            "primary_phishing_type": None,
            "hard_benign_type": None,
            "confidence": "high",
            "dataset_id": mb["dataset_id"],
            "dataset_hash": mb["blind_view_sha256"],
            "codebook_hash": mb["codebook_sha256"],
            "sampling_plan_version": mb["sampling_plan_version"],
            "sample_content_hash": compute_sample_content_hash(s),
            "timestamp_utc": "2026-12-01T16:00:00Z",
            "blind_contract_version": "1.2.0",
            "is_dry_run": False,
            "is_synthetic": False,
        }

    base_b = [make_b_rec(s) for s in vb["samples"]]
    p_pending = tmp_path / "b_ok.jsonl"
    p_pending.write_text("\n".join(json.dumps(r) for r in base_b) + "\n", encoding="utf-8")
    r_pending = receive_main_batch(p_pending, "B", out_root=tmp_path / "in1", restricted_dir=rest_dir)
    assert r_pending["status"] == "rejected" and "phê duyệt" in r_pending["reason"]

    # Duyệt manifest rồi kiểm các lỗi dữ liệu tách biệt
    mb["ready_for_annotation"] = True
    mb["acceptance"] = {"B": "approved", "D": "approved"}
    mb_path.write_text(json.dumps(mb, indent=2), encoding="utf-8")

    # Wrong role
    p_wrong_role = tmp_path / "b_wrong_role.jsonl"
    p_wrong_role.write_text("\n".join(json.dumps(dict(r, annotator_id="A")) for r in base_b) + "\n", encoding="utf-8")
    r1 = receive_main_batch(p_wrong_role, "B", out_root=tmp_path / "in2", restricted_dir=rest_dir)
    assert r1["status"] == "rejected" and "annotator_id" in r1["reason"]

    # Missing line
    p_missing = tmp_path / "b_missing.jsonl"
    p_missing.write_text("\n".join(json.dumps(r) for r in base_b[:-1]) + "\n", encoding="utf-8")
    r2 = receive_main_batch(p_missing, "B", out_root=tmp_path / "in2", restricted_dir=rest_dir)
    assert r2["status"] == "rejected" and "kỳ vọng đúng 30" in r2["reason"]

    # Duplicate ID
    dup = list(base_b)
    dup[-1] = dict(dup[0])
    p_dup = tmp_path / "b_dup.jsonl"
    p_dup.write_text("\n".join(json.dumps(r) for r in dup) + "\n", encoding="utf-8")
    r3 = receive_main_batch(p_dup, "B", out_root=tmp_path / "in2", restricted_dir=rest_dir)
    assert r3["status"] == "rejected" and "trùng lặp" in r3["reason"]

    # Bad content hash
    bad_hash = list(base_b)
    bad_hash[0] = dict(bad_hash[0], sample_content_hash="0" * 64)
    p_badhash = tmp_path / "b_badhash.jsonl"
    p_badhash.write_text("\n".join(json.dumps(r) for r in bad_hash) + "\n", encoding="utf-8")
    r4 = receive_main_batch(p_badhash, "B", out_root=tmp_path / "in2", restricted_dir=rest_dir)
    assert r4["status"] == "rejected" and "sample_content_hash" in r4["reason"]


def test_blended_delivery_e2e_from_build_to_intake_and_kappa_30_only(tmp_path: Path):
    # 1. Tạo Batch 1 trong ledger trước
    b1_pool = [_make_clean_candidate(f"b1_u_{i:04d}", i, domain_prefix="b1-orig") for i in range(100)]
    ledger_path = tmp_path / "ledger.json"
    export_main_batch1(
        b1_pool,
        output_dir_restricted=tmp_path / "b1_rest",
        public_artifacts_dir=tmp_path / "b1_pub",
        seed_lot_100=701,
        seed_b_subset_30=702,
        seed_release_shuffle=703,
        blind_salt="fixture_blended_b1_salt",
        ledger_path=ledger_path,
    )
    b1_mapping = json.loads((tmp_path / "b1_rest" / "mapping_restricted.json").read_text(encoding="utf-8"))
    b1_a_only = [m for m in b1_mapping if not m["is_b_kappa_sample"]][:2]
    b1_by_uid = {c["candidate_uid"]: c for c in b1_pool}

    supplemental_2 = [
        {
            **b1_by_uid[m["candidate_uid"]],
            "origin_lot_id": "main_lot_batch_001",
            "prior_blind_id": m["blind_id"],
        }
        for m in b1_a_only
    ]

    # 2. Dựng Batch 2 (100 mới + 30 random B + 2 ca khó từ Batch 1 -> gói B có 32 mẫu trộn mù)
    b2_pool = [_make_clean_candidate(f"b2_u_{i:04d}", 2000 + i, domain_prefix="b2-new") for i in range(110)]
    b2_rest = tmp_path / "b2_rest"
    exp2 = export_main_batch2(
        b2_pool,
        output_dir_restricted=b2_rest,
        public_artifacts_dir=tmp_path / "b2_pub",
        seed_lot_100=801,
        seed_b_subset_30=802,
        seed_release_shuffle=803,
        seed_blended_shuffle=804,
        blind_salt="fixture_blended_b2_salt",
        prior_mapping_entries=b1_mapping,
        prior_raw_html_by_uid={u: c["html"] for u, c in b1_by_uid.items()},
        supplemental_prior_samples=supplemental_2,
        ledger_path=ledger_path,
    )
    assert exp2["status"] == "SUCCESS"

    # Kiểm tra gói B và manifest không rò rỉ nguồn hay cờ ca bổ sung
    v_b_raw = (b2_rest / "blind_view_b.json").read_text(encoding="utf-8")
    m_b_raw = (b2_rest / "manifest_b.json").read_text(encoding="utf-8")
    v_b = json.loads(v_b_raw)
    assert len(v_b["samples"]) == 32
    assert_no_label_leak(v_b)
    for forbidden_str in ("is_supplemental", "main_lot_batch_001", b1_a_only[0]["blind_id"], b1_a_only[1]["blind_id"], "random_subset"):
        assert forbidden_str not in v_b_raw
        assert forbidden_str not in m_b_raw

    # Kiểm tra mapping hạn chế truy nguyên đúng 2 ca về main_lot_batch_001 và ledger giữ đúng 100 mẫu mới ở Batch 2
    b2_mapping = json.loads((b2_rest / "mapping_restricted.json").read_text(encoding="utf-8"))
    supp_map_entries = [m for m in b2_mapping if m["is_supplemental_from_prior_lot"]]
    assert len(supp_map_entries) == 2
    assert {m["origin_lot_id"] for m in supp_map_entries} == {"main_lot_batch_001"}
    assert {m["prior_blind_id"] for m in supp_map_entries} == {b1_a_only[0]["blind_id"], b1_a_only[1]["blind_id"]}

    ledger = LotManagementLedger(ledger_path)
    b2_ledger_details = ledger.get_active_lot_details("main_lot_batch_002")
    assert len(b2_ledger_details["allocated_candidate_ids"]) == 100
    assert len(b2_ledger_details["b_subset_candidate_ids"]) == 30
    assert len(b2_ledger_details["supplemental_deliveries"]) == 2
    # Bảo toàn cam kết tách biệt
    commits = b2_ledger_details["separate_seed_commitments"]
    assert len({commits["lot_selection_seed_commitment"], commits["b_overlap_seed_commitment"], commits["release_shuffle_seed_commitment"], commits["blended_delivery_seed_commitment"]}) == 4

    # 3. Duyệt manifest và chạy intake cho A (100) và B (32) -> ACCEPTED
    for mf_name in ("manifest_a.json", "manifest_b.json"):
        mp = b2_rest / mf_name
        md = json.loads(mp.read_text(encoding="utf-8"))
        md["ready_for_annotation"] = True
        md["acceptance"] = {"B": "approved", "D": "approved"}
        mp.write_text(json.dumps(md, indent=2), encoding="utf-8")

    m_a = json.loads((b2_rest / "manifest_a.json").read_text(encoding="utf-8"))
    m_b = json.loads((b2_rest / "manifest_b.json").read_text(encoding="utf-8"))
    v_a = json.loads((b2_rest / "blind_view_a.json").read_text(encoding="utf-8"))

    def make_rec(role, s, lbl, mf):
        return {
            "annotator_id": role,
            "sample_id": s["sample_id"],
            "pass_id": 1,
            "class_label": lbl,
            "primary_org_status": "no_clear_target",
            "catalog_status": "unresolved",
            "observed_service": "None",
            "org_targets": [],
            "primary_org": "no_clear_target",
            "identity_role": "unclear",
            "domain_role": "unverified",
            "evidence_note": "Fixture synthetic record",
            "seconds_spent": 90.0,
            "pause_count": 0,
            "paused_seconds": 0.0,
            "difficult_case": False,
            "codebook_version": "1.1.0",
            "org_evidence": [],
            "primary_phishing_type": "credential_collection" if lbl == "phishing" else None,
            "hard_benign_type": None,
            "confidence": "high",
            "dataset_id": mf["dataset_id"],
            "dataset_hash": mf["blind_view_sha256"],
            "codebook_hash": mf["codebook_sha256"],
            "sampling_plan_version": mf["sampling_plan_version"],
            "sample_content_hash": compute_sample_content_hash(s),
            "timestamp_utc": "2026-12-01T17:00:00Z",
            "blind_contract_version": "1.2.0",
            "is_dry_run": False,
            "is_synthetic": False,
        }

    recs_a = [make_rec("A", s, "phishing" if i % 3 == 0 else "benign", m_a) for i, s in enumerate(v_a["samples"])]
    a_lbl = {r["sample_id"]: r["class_label"] for r in recs_a}
    supp_ids = {m["blind_id"] for m in supp_map_entries}
    recs_b = [
        make_rec(
            "B",
            s,
            "insufficient_evidence" if s["sample_id"] in supp_ids else a_lbl[s["sample_id"]],
            m_b,
        )
        for s in v_b["samples"]
    ]

    pa = tmp_path / "b2_a.jsonl"
    pb = tmp_path / "b2_b.jsonl"
    pa.write_text("\n".join(json.dumps(r) for r in recs_a) + "\n", encoding="utf-8")
    pb.write_text("\n".join(json.dumps(r) for r in recs_b) + "\n", encoding="utf-8")
    assert receive_main_batch(pa, "A", out_root=tmp_path / "intake", restricted_dir=b2_rest)["status"] == "accepted"
    res_b_in = receive_main_batch(pb, "B", out_root=tmp_path / "intake", restricted_dir=b2_rest)
    assert res_b_in["status"] == "accepted"
    assert res_b_in["sample_count"] == 32

    # 4. Tính Kappa Đợt 2 chỉ dùng đúng 30 ID ngẫu nhiên Đợt 2 đã khóa (loại 2 ca bổ sung Batch 1)
    kappa_targets = json.loads((b2_rest / "b_kappa_target_ids.json").read_text(encoding="utf-8"))["batch2_random_target_ids"]
    assert len(kappa_targets) == 30
    assert supp_ids.isdisjoint(set(kappa_targets))

    kres = compute_kappa_3x3_from_records(
        recs_a,
        recs_b,
        target_sample_ids=kappa_targets,
        bootstrap_iterations=500,
        random_seed=2026,
    )
    assert kres.sample_count == 30
    assert kres.observed_agreement == 1.0

    # Trích riêng kết quả 2 ca bổ sung truy nguyên về Batch 1
    b_by_id = {r["sample_id"]: r for r in recs_b}
    supp_report = [
        {
            "origin_lot_id": m["origin_lot_id"],
            "prior_blind_id": m["prior_blind_id"],
            "b_class_label": b_by_id[m["blind_id"]]["class_label"],
        }
        for m in supp_map_entries
    ]
    assert len(supp_report) == 2
    assert all(item["origin_lot_id"] == "main_lot_batch_001" for item in supp_report)
