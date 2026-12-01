"""Kịch bản đóng gói và niêm phong Main Annotation Đợt 2 (Lọc chéo đa tầng & Blended Delivery)."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
from typing import Any, Dict, List, Optional, Sequence
import uuid

PROJECT_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(PROJECT_ROOT / "src"))

from phishing.annotation.blind_view import assert_no_label_leak  # noqa: E402
from phishing.data.lot_ledger import LotManagementLedger  # noqa: E402
from phishing.data.main_sampling import Batch2SamplingResult, run_main_batch2_sampling  # noqa: E402
from scripts.data.verify_git_isolation import verify_git_isolation  # noqa: E402


def _atomic_copy_dir(src_dir: Path, dst_dir: Path, stage_uuid: str) -> None:
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f_src in src_dir.iterdir():
        if not f_src.is_file():
            continue
        f_dst = dst_dir / f_src.name
        f_tmp = dst_dir / f".{f_src.name}_{stage_uuid}.tmp"
        shutil.copy2(f_src, f_tmp)
        os.replace(f_tmp, f_dst)


def export_main_batch2(
    candidates: List[Dict[str, Any]],
    output_dir_restricted: Path | str,
    public_artifacts_dir: Path | str,
    *,
    seed_lot_100: int,
    seed_b_subset_30: int,
    seed_release_shuffle: int,
    blind_salt: str,
    lot_size: int = 100,
    b_subset_size: int = 30,
    prior_mapping_entries: Sequence[Dict[str, Any]] = (),
    prior_raw_html_by_uid: Optional[Dict[str, str]] = None,
    exclusion_registry: Any = None,
    supplemental_prior_samples: Sequence[Dict[str, Any]] = (),
    seed_blended_shuffle: Optional[int] = None,
    ledger_path: Path | str = "data/restricted/main_annotation_lot_management_ledger.json",
    actor: str = "Member C (Nguyễn Thắng)",
    lot_id: str = "main_lot_batch_002",
    sampling_plan_version: str = "PLAN-MAIN-BATCH2-V1.1",
) -> Dict[str, Any]:
    """Thực thi đóng gói Đợt 2 (staging atomic, kiểm tra rò rỉ và cách ly Git)."""
    if not blind_salt:
        raise ValueError("Bắt buộc cung cấp blind_salt hợp lệ.")

    p_rest = Path(output_dir_restricted)
    p_pub = Path(public_artifacts_dir)
    p_ledger = Path(ledger_path)

    iso_preflight = verify_git_isolation()
    if iso_preflight.get("overall_status") != "PASS":
        raise RuntimeError(f"EXPORT BLOCKED: Kiểm tra cách ly Git thất bại trước khi đóng gói! {iso_preflight}")

    stage_uuid = uuid.uuid4().hex[:8]
    stage_base = p_rest.parent / f".staging_{lot_id}_{stage_uuid}"
    stage_rest = stage_base / "restricted"
    stage_pub = stage_base / "public"
    stage_rest.mkdir(parents=True, exist_ok=True)
    stage_pub.mkdir(parents=True, exist_ok=True)

    ledger_bytes_backup = p_ledger.read_bytes() if p_ledger.exists() else None
    try:
        ledger = LotManagementLedger(p_ledger)
        res: Batch2SamplingResult = run_main_batch2_sampling(
            candidates,
            seed_lot_100=seed_lot_100,
            seed_b_subset_30=seed_b_subset_30,
            seed_release_shuffle=seed_release_shuffle,
            blind_salt=blind_salt,
            lot_size=lot_size,
            b_subset_size=b_subset_size,
            prior_mapping_entries=prior_mapping_entries,
            prior_raw_html_by_uid=prior_raw_html_by_uid,
            exclusion_registry=exclusion_registry,
            supplemental_prior_samples=supplemental_prior_samples,
            seed_blended_shuffle=seed_blended_shuffle,
            ledger=ledger,
            lot_id=lot_id,
            actor=actor,
            sampling_plan_version=sampling_plan_version,
        )

        stg_mapping = stage_rest / "mapping_restricted.json"
        stg_mapping.write_text(json.dumps(res.mapping_restricted, indent=2, ensure_ascii=False), encoding="utf-8")

        stg_view_a = stage_rest / "blind_view_a.json"
        stg_view_a.write_text(json.dumps(res.blind_view_a_envelope, indent=2, ensure_ascii=False), encoding="utf-8")

        stg_view_b = stage_rest / "blind_view_b.json"
        stg_view_b.write_text(json.dumps(res.blind_view_b_envelope, indent=2, ensure_ascii=False), encoding="utf-8")

        stg_dedupe = stage_rest / "cross_batch_dedupe_audit.json"
        stg_dedupe.write_text(json.dumps(res.cross_batch_dedupe_audit, indent=2, ensure_ascii=False), encoding="utf-8")

        stg_kappa_ids = stage_rest / "b_kappa_target_ids.json"
        stg_kappa_ids.write_text(
            json.dumps(
                {
                    "lot_id": lot_id,
                    "batch2_random_target_ids": res.b_kappa_blind_ids,
                    "supplemental_excluded_count": len(res.supplemental_trace_entries),
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        view_a_hash = hashlib.sha256(stg_view_a.read_bytes()).hexdigest()
        view_b_hash = hashlib.sha256(stg_view_b.read_bytes()).hexdigest()
        mapping_hash = hashlib.sha256(stg_mapping.read_bytes()).hexdigest()

        cb_path = PROJECT_ROOT / "docs" / "CODEBOOK_V1_1.md"
        dict_path = PROJECT_ROOT / "configs" / "dictionary_v1.json"
        app_path = PROJECT_ROOT / "docs" / "CODEBOOK_V1_1_APPENDIX_BATCH2_V1_1.md"
        cb_sha = hashlib.sha256(cb_path.read_bytes()).hexdigest() if cb_path.exists() else ""
        dict_sha = hashlib.sha256(dict_path.read_bytes()).hexdigest() if dict_path.exists() else ""
        app_sha = hashlib.sha256(app_path.read_bytes()).hexdigest() if app_path.exists() else ""

        base_manifest = {
            "batch_id": "main_batch_2",
            "sampling_plan_version": sampling_plan_version,
            "codebook_version": "1.1.0",
            "codebook_status": "locked",
            "dictionary_version": "1.0.0",
            "dictionary_status": "locked",
            "strict_identified_org_guard": True,
            "org_clarification_appendix_version": "1.1.0",
            "org_clarification_appendix_sha256": app_sha,
            "acceptance": {"B": "pending", "D": "pending"},
            "ready_for_annotation": False,
            "codebook_sha256": cb_sha,
            "dictionary_sha256": dict_sha,
            "blind_contract_version": "1.2.0",
        }
        manifest_a = {
            **base_manifest,
            "dataset_id": "MAIN-BATCH2-A",
            "sample_count": len(res.blind_view_a),
            "blind_view_sha256": view_a_hash,
        }
        manifest_b = {
            **base_manifest,
            "dataset_id": "MAIN-BATCH2-B",
            "sample_count": len(res.blind_view_b),
            "blind_view_sha256": view_b_hash,
        }
        (stage_rest / "manifest_a.json").write_text(json.dumps(manifest_a, indent=2, ensure_ascii=False), encoding="utf-8")
        (stage_rest / "manifest_b.json").write_text(json.dumps(manifest_b, indent=2, ensure_ascii=False), encoding="utf-8")

        release_manifest = {
            "manifest_version": "1.0.0",
            "generated_at_utc": datetime.now(timezone.utc).isoformat(),
            "lot_id": lot_id,
            "batch_id": "main_batch_2",
            "actor": actor,
            "contract_versions": {
                "codebook_version": "1.1.0",
                "org_clarification_appendix_version": "1.1.0",
                "blind_contract_version": "1.2.0",
            },
            "sampling_specification": {
                "method": "Simple Random Sampling without Replacement (SRS)",
                "lot_size_a": lot_size,
                "b_random_subset_size": b_subset_size,
                "b_delivered_total": len(res.blind_view_b),
                "supplemental_from_prior_lot_count": len(res.supplemental_trace_entries),
                "separate_seed_commitments": res.separate_seed_commitments,
            },
            "cross_batch_dedupe_summary": {
                "input_count": res.cross_batch_dedupe_audit["input_count"],
                "eligible_count": res.cross_batch_dedupe_audit["eligible_count"],
                "removed_counts_by_layer": res.cross_batch_dedupe_audit["removed_counts_by_layer"],
            },
            "governance_flags": {
                "training_blocked": True,
                "official_test_used": False,
                "strict_identified_org_guard": True,
            },
            "restricted_package_fingerprints": {
                "blind_view_a_sha256": view_a_hash,
                "blind_view_b_sha256": view_b_hash,
                "mapping_restricted_sha256": mapping_hash,
                "ledger_event_sequence": res.ledger_event_seq,
            },
        }
        stg_pub = stage_pub / "main_batch2_release_manifest.json"
        stg_pub.write_text(json.dumps(release_manifest, indent=2, ensure_ascii=False), encoding="utf-8")

        assert_no_label_leak(json.loads(stg_view_a.read_text(encoding="utf-8")))
        assert_no_label_leak(json.loads(stg_view_b.read_text(encoding="utf-8")))
        for forbidden in ("\"source_label\"", "\"model_score\"", "\"is_phish\""):
            if forbidden in stg_pub.read_text(encoding="utf-8"):
                raise ValueError(f"Release manifest rò rỉ trường cấm: {forbidden}")

        _atomic_copy_dir(stage_rest, p_rest, stage_uuid)
        _atomic_copy_dir(stage_pub, p_pub, stage_uuid)
        iso_final = verify_git_isolation(p_pub / "isolation_verification_report.json")
        if iso_final.get("overall_status") != "PASS":
            raise RuntimeError(f"EXPORT BLOCKED: Vi phạm cách ly Git sau khi xuất gói! {iso_final}")

        return {
            "status": "SUCCESS",
            "manifest": release_manifest,
            "sampling_result": res,
            "isolation_status": iso_final["overall_status"],
        }
    except Exception:
        if ledger_bytes_backup is not None:
            p_ledger.write_bytes(ledger_bytes_backup)
        elif p_ledger.exists():
            try:
                p_ledger.unlink()
            except OSError:
                pass
        raise
    finally:
        shutil.rmtree(stage_base, ignore_errors=True)
