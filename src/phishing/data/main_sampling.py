"""Module trích xuất mẫu ngẫu nhiên không hoàn lại (SRS) cho Main Annotation Đợt 1.

Tuân thủ nghiêm ngặt 6 chỉ đạo của Lead D và phản biện của Mô hình Duo:
1. SRS không hoàn lại: Rút 100 mẫu Main từ 1.232 ứng viên đã khóa, mọi ứng viên đồng xác suất.
2. Tập 30 mẫu cho B: Rút ngẫu nhiên độc lập 30 mẫu từ lô 100 mẫu Main trước Pass 1 để tính Cohen's Kappa chính.
3. ID trung tính không mã hóa lô: Định dạng BLIND-xxxxxxxx (8 ký tự hex), không chứa số lô, nhãn, nhóm hay phân tầng.
4. Ghép cặp nhất quán: Mẫu được A và B cùng gán dùng CHUNG blind_id, lưu mapping trong data/restricted/.
5. Xáo trộn phát hành: Dùng seed riêng để xáo trộn thứ tự hiển thị tránh order bias.
6. Bảo mật & Chống rò rỉ: URL quan sát được giữ nguyên; chặn tuyệt đối locator, metadata Parquet, nhãn nguồn, matcher, điểm mô hình.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import re
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from phishing.annotation.blind_view import (
    ALLOWED_BLIND_SAMPLE_KEYS,
    FORBIDDEN_LEAK_KEYS,
    assert_no_label_leak,
    compute_sample_content_hash,
    extract_safe_view_content,
    normalize_url,
)
from phishing.data.grouping import extract_group_id
from phishing.data.lot_ledger import LotManagementLedger
from phishing.data.template_similarity import TemplateSimilarityEngine
from phishing.preprocessing.html import clean_html


BLIND_ID_PATTERN = re.compile(r"^BLIND-[a-f0-9]{8}$")


def _resolve_candidate_uid(sample: Dict[str, Any]) -> str:
    return (
        sample.get("candidate_uid")
        or sample.get("sample_uid")
        or hashlib.sha256(str(sample.get("url") or sample.get("url_raw") or "").encode("utf-8")).hexdigest()[:16]
    )


def compute_separate_seed_commitments(
    seed_lot_100: int,
    seed_b_subset_30: int,
    seed_release_shuffle: int,
    salt: str,
    *,
    seed_blended_shuffle: Optional[int] = None,
) -> Dict[str, str]:
    """Tính các cam kết SHA-256 tách biệt cho chọn lô, chọn tập gán kép B và xáo trộn phát hành."""
    lot_commit = hashlib.sha256(f"lot_srs:{seed_lot_100}|salt:{salt}".encode("utf-8")).hexdigest()
    b_commit = hashlib.sha256(f"b_overlap_srs:{seed_b_subset_30}|salt:{salt}".encode("utf-8")).hexdigest()
    shuffle_commit = hashlib.sha256(f"release_shuffle:{seed_release_shuffle}|salt:{salt}".encode("utf-8")).hexdigest()
    result = {
        "lot_selection_seed_commitment": lot_commit,
        "b_overlap_seed_commitment": b_commit,
        "release_shuffle_seed_commitment": shuffle_commit,
    }
    if seed_blended_shuffle is not None:
        result["blended_delivery_seed_commitment"] = hashlib.sha256(
            f"blended_delivery:{seed_blended_shuffle}|salt:{salt}".encode("utf-8")
        ).hexdigest()
    result["combined_seed_commitment"] = hashlib.sha256(
        json.dumps(result, sort_keys=True).encode("utf-8")
    ).hexdigest()
    return result


def generate_blind_id(salt: str, candidate_uid: str) -> str:
    """Sinh ID trung tính định dạng BLIND-xxxxxxxx (8 ký tự hex), không mã hóa lô hay nhãn."""
    h = hashlib.sha256(f"{salt}:{candidate_uid}".encode("utf-8")).hexdigest()
    blind_id = f"BLIND-{h[:8]}"
    if not BLIND_ID_PATTERN.match(blind_id):
        raise ValueError(f"Định dạng blind_id không hợp lệ: {blind_id}")
    return blind_id


def compute_seed_commitment(
    seed_lot_100: int,
    seed_b_subset_30: int,
    seed_release_shuffle: int,
    salt: str,
) -> str:
    """Tạo cam kết băm SHA-256 công khai cho bộ seed lựa chọn trước khi rút mẫu."""
    payload = f"lot100:{seed_lot_100}|b30:{seed_b_subset_30}|shuffle:{seed_release_shuffle}|salt:{salt}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def compute_population_fingerprint(candidates: Sequence[Dict[str, Any]]) -> str:
    """Tính mã băm chuẩn hóa toàn vẹn của quần thể ứng viên đầu vào.
    
    Khóa cứng: candidate_uid, URL raw, URL normalized, URL SHA-256,
    HTML SHA-256, source_shard, source_row, source_revision.
    Bất kỳ sự thay đổi nào về nội dung HTML, URL, shard, dòng nguồn hay bản sửa đổi
    đều làm thay đổi mã băm quần thể. Raw bytes luôn là căn cứ tối thượng.
    """
    records = []
    for c in candidates:
        uid = str(c.get("candidate_uid") or c.get("sample_uid") or "")
        
        # Raw URL là căn cứ tối thượng
        raw_url = str(c.get("url") or c.get("url_raw") or "")
        url_hash = hashlib.sha256(raw_url.encode("utf-8")).hexdigest()
        if "url_sha256" in c and c["url_sha256"] and c["url_sha256"] != url_hash:
            raise ValueError(
                f"Dữ liệu mâu thuẫn cho ứng viên '{uid}': url_sha256 khai báo ('{c['url_sha256']}') "
                f"không khớp với hash tính từ URL thật ('{url_hash}')!"
            )
        norm_url = normalize_url(raw_url)
        if "url_normalized" in c and c["url_normalized"] and c["url_normalized"] != norm_url:
            raise ValueError(
                f"Dữ liệu mâu thuẫn cho ứng viên '{uid}': url_normalized khai báo ('{c['url_normalized']}') "
                f"không khớp với normalize_url(raw_url) ('{norm_url}')!"
            )

        # Raw HTML là căn cứ tối thượng
        if "html" in c and c.get("html") is not None:
            html_content = c.get("html") or ""
            html_hash = hashlib.sha256(html_content.encode("utf-8")).hexdigest()
            if "html_sha256" in c and c["html_sha256"] and c["html_sha256"] != html_hash:
                raise ValueError(
                    f"Dữ liệu mâu thuẫn cho ứng viên '{uid}': html_sha256 khai báo ('{c['html_sha256']}') "
                    f"không khớp với hash tính từ raw HTML ('{html_hash}')!"
                )
        else:
            # Thiếu raw HTML payload -> tính theo empty bytes
            html_hash = hashlib.sha256(b"").hexdigest()

        shard = str(c.get("source_shard", "train-001.parquet"))
        row = c.get("source_row")
        revision = str(c.get("source_revision", "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a"))

        records.append({
            "candidate_uid": uid,
            "url_raw": raw_url,
            "url_normalized": norm_url,
            "url_sha256": url_hash,
            "html_sha256": html_hash,
            "source_shard": shard,
            "source_row": row,
            "source_revision": revision,
        })

    # Sắp xếp canonical theo url_normalized, html_sha256, candidate_uid
    records.sort(key=lambda r: (r["url_normalized"], r["html_sha256"], r["candidate_uid"]))
    canonical_bytes = json.dumps(records, sort_keys=True, ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(canonical_bytes).hexdigest()


@dataclass
class SamplingResult:
    population_count: int
    population_hash: str
    lot_100_blind_ids: List[str]
    b_subset_30_blind_ids: List[str]
    seed_commitment: str
    mapping_restricted: List[Dict[str, Any]]
    blind_view_a: List[Dict[str, Any]]
    blind_view_b: List[Dict[str, Any]]
    ledger_event_seq: int
    blind_view_a_envelope: Optional[Dict[str, Any]] = None
    blind_view_b_envelope: Optional[Dict[str, Any]] = None


def run_main_batch1_sampling(
    candidates: List[Dict[str, Any]],
    *,
    seed_lot_100: int,
    seed_b_subset_30: int,
    seed_release_shuffle: int,
    blind_salt: str,
    ledger: Optional[LotManagementLedger] = None,
    lot_id: str = "main_lot_batch_001",
    actor: str = "Member C (Nguyễn Thắng)",
    codebook_version: str = "1.1.0",
    blind_contract_version: str = "1.2.0",
) -> SamplingResult:
    """Thực thi toàn bộ quy trình lấy mẫu ngẫu nhiên không hoàn lại cho Main Annotation Đợt 1."""
    if len(candidates) < 100:
        raise ValueError(f"Quần thể ứng viên ({len(candidates)}) không đủ 100 mẫu để rút!")

    # 1. Khóa và tính fingerprint của quần thể 1.232 ứng viên
    # Sắp xếp canonical theo url và hash nội dung để đảm bảo độc lập thứ tự đầu vào
    sorted_candidates = sorted(
        candidates,
        key=lambda s: (
            str(s.get("url") or s.get("url_raw") or ""),
            hashlib.sha256((s.get("html") or "").encode("utf-8")).hexdigest()
            if ("html" in s and s.get("html") is not None)
            else str(s.get("html_sha256") or hashlib.sha256(b"").hexdigest()),
        ),
    )
    pop_hash = compute_population_fingerprint(sorted_candidates)
    seed_commit = compute_seed_commitment(seed_lot_100, seed_b_subset_30, seed_release_shuffle, blind_salt)

    # Lập bản đồ tra cứu toàn bộ ứng viên theo candidate_uid và vị trí gốc trong quần thể
    cand_map: Dict[str, Dict[str, Any]] = {}
    pop_index_by_uid: Dict[str, int] = {}
    for idx, c in enumerate(sorted_candidates):
        c_uid = (
            c.get("candidate_uid")
            or c.get("sample_uid")
            or hashlib.sha256(c.get("url", "").encode("utf-8")).hexdigest()[:16]
        )
        cand_map[c_uid] = c
        pop_index_by_uid[c_uid] = idx

    existing_details = ledger.get_active_lot_details(lot_id) if ledger else None
    is_idempotent_rerun = False

    if existing_details:
        # Trường hợp 1: Chạy lại đúng lot đã niêm phong -> BẮT BUỘC BẢO TOÀN COHORT
        # Kiểm tra cam kết quần thể và cam kết seed/salt trước khi tiếp tục
        prior_pop_hash = existing_details.get("population_hash")
        if prior_pop_hash and prior_pop_hash != pop_hash:
            raise ValueError(
                f"TỪ CHỐI RERUN LOT '{lot_id}': population_hash không khớp với lot đã niêm phong "
                f"(kỳ vọng '{prior_pop_hash}', thực tế '{pop_hash}')!"
            )

        prior_seed_commit = existing_details.get("seed_commitment") or existing_details.get("new_seed_commitment")
        prior_seed_lot_100 = existing_details.get("seed_lot_100")
        if (prior_seed_commit and prior_seed_commit != seed_commit) or (prior_seed_lot_100 is not None and prior_seed_lot_100 != seed_lot_100):
            raise ValueError(
                f"TỪ CHỐI RERUN LOT '{lot_id}': seed_commitment không khớp với lot đã niêm phong "
                f"(kỳ vọng '{prior_seed_commit}', thực tế '{seed_commit}', seed_lot_100={seed_lot_100})! "
                "Tuyệt đối không được đổi seed để chọn lại mẫu cho lot cũ. Dùng supersede_lot_sampling nếu cần cấp lại ID."
            )

        # Nạp lại đúng 100 mẫu và 30 mẫu B đã khóa từ ledger, KHÔNG chạy random sampling lại
        allocated_uids = existing_details.get("allocated_candidate_ids", [])
        if len(allocated_uids) != 100:
            raise ValueError(f"Dữ liệu ledger hỏng: lot '{lot_id}' không có đủ 100 candidate_ids đã cấp.")

        lot_100 = [cand_map[uid] for uid in allocated_uids]
        b_subset_uids = set(existing_details.get("b_subset_candidate_ids", []))
        if b_subset_uids:
            b_subset_set = {i for i, sample in enumerate(lot_100) if (sample.get("candidate_uid") or sample.get("sample_uid") or hashlib.sha256(sample.get("url", "").encode("utf-8")).hexdigest()[:16]) in b_subset_uids}
        else:
            b_subset_set = set(existing_details.get("b_indices_in_lot100", []))

        is_idempotent_rerun = True

    else:
        # Trường hợp 2: Lô mới -> Rút từ các ứng viên chưa từng phân bổ cho bất kỳ lô nào
        other_lot_allocated = ledger.get_allocated_candidate_ids() if ledger else set()
        available_candidates = [
            c for c in sorted_candidates
            if (c.get("candidate_uid") or c.get("sample_uid") or hashlib.sha256(c.get("url", "").encode("utf-8")).hexdigest()[:16]) not in other_lot_allocated
        ]

        if len(available_candidates) < 100:
            raise ValueError(
                f"Quần thể ứng viên khả dụng sau khi trừ các lô khác ({len(available_candidates)}) không đủ 100 mẫu để rút!"
            )

        # Rút ngẫu nhiên không hoàn lại 100 mẫu Main cho Annotator A
        rng_lot = random.Random(seed_lot_100)
        selected_indices_100 = rng_lot.sample(range(len(available_candidates)), 100)
        selected_indices_100.sort()  # Sắp xếp chỉ số canonical trước khi gán
        lot_100 = [available_candidates[i] for i in selected_indices_100]

        # Rút ngẫu nhiên không hoàn lại 30 mẫu từ lô 100 cho Annotator B (tính Kappa chính)
        rng_b = random.Random(seed_b_subset_30)
        b_indices_in_lot100 = rng_b.sample(range(100), 30)
        b_indices_in_lot100.sort()
        b_subset_set = set(b_indices_in_lot100)

    # 4. Sinh Blind ID trung tính duy nhất (BLIND-xxxxxxxx) và thiết lập ánh xạ hạn chế
    mapping_restricted: List[Dict[str, Any]] = []
    lot_100_with_blind: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []

    seen_blind_ids: Set[str] = set()

    for idx, sample in enumerate(lot_100):
        c_uid = (
            sample.get("candidate_uid")
            or sample.get("sample_uid")
            or hashlib.sha256(sample.get("url", "").encode("utf-8")).hexdigest()[:16]
        )
        b_id = generate_blind_id(blind_salt, c_uid)
        if b_id in seen_blind_ids:
            # Xử lý va chạm cực hiếm bằng salt dẫn xuất
            alt_salt = f"{blind_salt}_{idx}"
            b_id = generate_blind_id(alt_salt, c_uid)
        seen_blind_ids.add(b_id)

        is_for_b = idx in b_subset_set
        assigned_to = ["A", "B"] if is_for_b else ["A"]

        # Blind View representation
        html_content = sample.get("html", "")
        cleaned_text, struct_summary = extract_safe_view_content(html_content, page_url=sample.get("url", ""))

        blind_sample = {
            "sample_id": b_id,
            "url": sample.get("url", ""),
            "page_text": cleaned_text,
            "structure_summary": struct_summary,
            "codebook_version": codebook_version,
            "blind_contract_version": blind_contract_version,
            "translation_provided": False,
        }

        # Kiểm tra chống rò rỉ nghiêm ngặt: không có bất kỳ trường cấm nào
        assert_no_label_leak(blind_sample)
        for forbidden in ("source_label", "locator", "parquet_file", "source_row", "model_score", "random_subset"):
            if forbidden in blind_sample:
                raise ValueError(f"RÒ RỈ DỮ LIỆU: Trường cấm '{forbidden}' xuất hiện trong Blind View!")

        # Kiểm tra bắt buộc provenance source_row
        s_row = sample.get("source_row")
        if s_row is None or type(s_row) is not int or s_row < 0:
            raise ValueError(
                f"THIẾU PROVENANCE: Mẫu '{c_uid}' thiếu hoặc có source_row không hợp lệ ({s_row!r}). "
                "Bắt buộc gắn locator dòng nguồn gốc trước khi lọc."
            )

        sample_content_hash = compute_sample_content_hash(blind_sample)
        # canonical_pop_index phải chỉ đúng vị trí trong quần thể gốc ban đầu (1.232 mẫu)
        canonical_pop_idx = pop_index_by_uid[c_uid]

        mapping_entry = {
            "blind_id": b_id,
            "candidate_uid": c_uid,
            "url": sample.get("url", ""),
            "url_normalized": normalize_url(sample.get("url", "")),
            "url_sha256": hashlib.sha256(sample.get("url", "").encode("utf-8")).hexdigest(),
            "html_sha256": hashlib.sha256((sample.get("html") or "").encode("utf-8")).hexdigest(),
            "sample_content_hash": sample_content_hash,
            "canonical_pop_index": canonical_pop_idx,
            "assigned_to": assigned_to,
            "is_b_kappa_sample": is_for_b,
            "source_label": sample.get("source_label") or sample.get("label"),
            "source_shard": sample.get("source_shard", "train-001.parquet"),
            "source_row": s_row,
            "source_revision": sample.get("source_revision", "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a"),
        }

        mapping_restricted.append(mapping_entry)
        lot_100_with_blind.append((blind_sample, mapping_entry))

    # 5. Xáo trộn thứ tự hiển thị phát hành (chống order bias)
    # A nhận đủ 100 mẫu xáo trộn theo seed_release_shuffle
    rng_shuffle_a = random.Random(seed_release_shuffle)
    shuffled_lot_a = list(lot_100_with_blind)
    rng_shuffle_a.shuffle(shuffled_lot_a)

    blind_view_a = [item[0] for item in shuffled_lot_a]

    # Cập nhật presentation_order_a trong mapping
    for order, (b_sample, m_entry) in enumerate(shuffled_lot_a):
        m_entry["presentation_order_a"] = order

    # B nhận đúng 30 mẫu xáo trộn theo stream riêng của seed_release_shuffle
    rng_shuffle_b = random.Random(seed_release_shuffle + 1000)
    b_candidates_with_blind = [item for item in lot_100_with_blind if item[1]["is_b_kappa_sample"]]
    if len(b_candidates_with_blind) != 30:
        raise ValueError(f"Số lượng mẫu cho B ({len(b_candidates_with_blind)}) không khớp 30!")

    shuffled_lot_b = list(b_candidates_with_blind)
    rng_shuffle_b.shuffle(shuffled_lot_b)

    blind_view_b = [item[0] for item in shuffled_lot_b]

    # Cập nhật presentation_order_b trong mapping
    for order, (b_sample, m_entry) in enumerate(shuffled_lot_b):
        m_entry["presentation_order_b"] = order

    # Tạo Envelope thống nhất cho Blind View A và B
    envelope_a = {
        "dataset_id": "MAIN-BATCH1-A",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": "MAIN-PLAN-V1.0",
        "sample_count": len(blind_view_a),
        "total_samples": len(blind_view_a),
        "is_synthetic": False,
        "samples": blind_view_a,
    }
    envelope_b = {
        "dataset_id": "MAIN-BATCH1-B",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": "MAIN-PLAN-V1.0",
        "sample_count": len(blind_view_b),
        "total_samples": len(blind_view_b),
        "is_synthetic": False,
        "samples": blind_view_b,
    }
    assert_no_label_leak(envelope_a)
    assert_no_label_leak(envelope_b)

    # 6. Ghi nhận vào Sổ quản lý lô (Append-only Ledger) nếu được cấp
    seq_num = -1
    if ledger:
        if not is_idempotent_rerun:
            event = ledger.append_event(
                event_type="REGISTER_MAIN_BATCH1_SAMPLES",
                actor=actor,
                lot_id=lot_id,
                status="RESERVED",
                details={
                    "population_count": len(sorted_candidates),
                    "population_hash": pop_hash,
                    "available_candidates_count": len(available_candidates),
                    "lot_size": 100,
                    "b_subset_size": 30,
                    "seed_lot_100": seed_lot_100,
                    "seed_b_subset_30": seed_b_subset_30,
                    "seed_release_shuffle": seed_release_shuffle,
                    "seed_commitment": seed_commit,
                    "cohort_seed_commitment": seed_commit,
                    "allocated_candidate_ids": [m["candidate_uid"] for m in mapping_restricted],
                    "b_subset_candidate_ids": [m["candidate_uid"] for m in mapping_restricted if m["is_b_kappa_sample"]],
                    "b_indices_in_lot100": [idx for idx, m in enumerate(mapping_restricted) if m["is_b_kappa_sample"]],
                    "blind_ids": [m["blind_id"] for m in mapping_restricted],
                },
            )
            seq_num = event.seq
        else:
            for ev in reversed(ledger.events):
                if ev.lot_id == lot_id:
                    seq_num = ev.seq
                    break

    return SamplingResult(
        population_count=len(sorted_candidates),
        population_hash=pop_hash,
        lot_100_blind_ids=[m["blind_id"] for m in mapping_restricted],
        b_subset_30_blind_ids=[m["blind_id"] for m in mapping_restricted if m["is_b_kappa_sample"]],
        seed_commitment=seed_commit,
        mapping_restricted=mapping_restricted,
        blind_view_a=blind_view_a,
        blind_view_b=blind_view_b,
        ledger_event_seq=seq_num,
        blind_view_a_envelope=envelope_a,
        blind_view_b_envelope=envelope_b,
    )


def supersede_lot_sampling(
    sorted_candidates: List[Dict[str, Any]],
    *,
    ledger: LotManagementLedger,
    lot_id: str,
    new_blind_salt: str,
    new_seed_release_shuffle: int,
    actor: str = "Member C (Nguyễn Thắng)",
    codebook_version: str = "1.1.0",
    blind_contract_version: str = "1.2.0",
) -> SamplingResult:
    """Tái cấp ID trung tính và thứ tự hiển thị phát hành cho một lô đã niêm phong (Supersede), bảo toàn 100% cohort A và B."""
    existing_details = ledger.get_active_lot_details(lot_id)
    if not existing_details:
        raise ValueError(f"Không tìm thấy lô đang hoạt động để supersede: '{lot_id}'")

    pop_hash = compute_population_fingerprint(sorted_candidates)
    prior_pop_hash = existing_details.get("population_hash")
    if prior_pop_hash and prior_pop_hash != pop_hash:
        raise ValueError(f"Không thể supersede lô '{lot_id}': Quần thể ứng viên không khớp hash đã niêm phong!")

    # Lập bản đồ tra cứu ứng viên
    cand_map: Dict[str, Dict[str, Any]] = {}
    pop_index_by_uid: Dict[str, int] = {}
    for idx, c in enumerate(sorted_candidates):
        c_uid = (
            c.get("candidate_uid")
            or c.get("sample_uid")
            or hashlib.sha256(c.get("url", "").encode("utf-8")).hexdigest()[:16]
        )
        cand_map[c_uid] = c
        pop_index_by_uid[c_uid] = idx

    # Bảo toàn nguyên vẹn 100 mẫu A và 30 mẫu B
    allocated_uids = existing_details.get("allocated_candidate_ids")
    if not allocated_uids or len(allocated_uids) != 100 or len(set(allocated_uids)) != 100:
        raise ValueError(f"LỖI SUPERSÈDE: Lô '{lot_id}' không có đủ 100 candidate_uids duy nhất!")

    b_subset_raw = existing_details.get("b_subset_candidate_ids")
    b_indices_raw = existing_details.get("b_indices_in_lot100")
    if not b_subset_raw and not b_indices_raw:
        raise ValueError(f"LỖI SUPERSÈDE: Lô '{lot_id}' thiếu thông tin niêm phong tập B30 (cả b_subset_candidate_ids và b_indices_in_lot100 đều thiếu)!")

    if b_subset_raw:
        b_subset_uids = set(b_subset_raw)
    elif b_indices_raw:
        b_subset_uids = {allocated_uids[i] for i in b_indices_raw if 0 <= i < len(allocated_uids)}
    else:
        raise ValueError(f"LỖI SUPERSÈDE: Lô '{lot_id}' thiếu tập B30!")

    if len(b_subset_uids) != 30 or not b_subset_uids.issubset(set(allocated_uids)):
        raise ValueError(f"LỖI SUPERSÈDE: Tập B30 không đủ 30 mẫu duy nhất hoặc không phải tập con của A100 ({len(b_subset_uids)} mẫu)!")

    lot_100 = [cand_map[uid] for uid in allocated_uids]
    b_subset_set = {i for i, c in enumerate(lot_100) if (c.get("candidate_uid") or c.get("sample_uid") or hashlib.sha256(c.get("url", "").encode("utf-8")).hexdigest()[:16]) in b_subset_uids}

    mapping_restricted: List[Dict[str, Any]] = []
    lot_100_with_blind: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    seen_blind_ids: Set[str] = set()

    for idx, sample in enumerate(lot_100):
        c_uid = (
            sample.get("candidate_uid")
            or sample.get("sample_uid")
            or hashlib.sha256(sample.get("url", "").encode("utf-8")).hexdigest()[:16]
        )
        b_id = generate_blind_id(new_blind_salt, c_uid)
        if b_id in seen_blind_ids:
            b_id = generate_blind_id(f"{new_blind_salt}_{idx}", c_uid)
        seen_blind_ids.add(b_id)

        is_for_b = idx in b_subset_set
        assigned_to = ["A", "B"] if is_for_b else ["A"]

        html_content = sample.get("html", "")
        cleaned_text, struct_summary = extract_safe_view_content(html_content, page_url=sample.get("url", ""))

        blind_sample = {
            "sample_id": b_id,
            "url": sample.get("url", ""),
            "page_text": cleaned_text,
            "structure_summary": struct_summary,
            "codebook_version": codebook_version,
            "blind_contract_version": blind_contract_version,
            "translation_provided": False,
        }
        assert_no_label_leak(blind_sample)

        s_row = sample.get("source_row")
        if s_row is None or type(s_row) is not int or s_row < 0:
            raise ValueError(f"THIẾU PROVENANCE: Mẫu '{c_uid}' thiếu locator source_row!")

        sample_content_hash = compute_sample_content_hash(blind_sample)
        mapping_entry = {
            "blind_id": b_id,
            "candidate_uid": c_uid,
            "url": sample.get("url", ""),
            "url_normalized": normalize_url(sample.get("url", "")),
            "url_sha256": hashlib.sha256(sample.get("url", "").encode("utf-8")).hexdigest(),
            "html_sha256": hashlib.sha256((sample.get("html") or "").encode("utf-8")).hexdigest(),
            "sample_content_hash": sample_content_hash,
            "canonical_pop_index": pop_index_by_uid[c_uid],
            "assigned_to": assigned_to,
            "is_b_kappa_sample": is_for_b,
            "source_label": sample.get("source_label") or sample.get("label"),
            "source_shard": sample.get("source_shard", "train-001.parquet"),
            "source_row": s_row,
            "source_revision": sample.get("source_revision", "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a"),
        }
        mapping_restricted.append(mapping_entry)
        lot_100_with_blind.append((blind_sample, mapping_entry))

    # Xáo trộn thứ tự phát hành mới
    rng_shuffle_a = random.Random(new_seed_release_shuffle)
    shuffled_lot_a = list(lot_100_with_blind)
    rng_shuffle_a.shuffle(shuffled_lot_a)
    blind_view_a = [item[0] for item in shuffled_lot_a]
    for order, (b_sample, m_entry) in enumerate(shuffled_lot_a):
        m_entry["presentation_order_a"] = order

    rng_shuffle_b = random.Random(new_seed_release_shuffle + 1000)
    b_candidates = [item for item in lot_100_with_blind if item[1]["is_b_kappa_sample"]]
    shuffled_lot_b = list(b_candidates)
    rng_shuffle_b.shuffle(shuffled_lot_b)
    blind_view_b = [item[0] for item in shuffled_lot_b]
    for order, (b_sample, m_entry) in enumerate(shuffled_lot_b):
        m_entry["presentation_order_b"] = order

    envelope_a = {
        "dataset_id": "MAIN-BATCH1-A",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": "MAIN-PLAN-V1.0",
        "sample_count": len(blind_view_a),
        "total_samples": len(blind_view_a),
        "is_synthetic": False,
        "samples": blind_view_a,
    }
    envelope_b = {
        "dataset_id": "MAIN-BATCH1-B",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": "MAIN-PLAN-V1.0",
        "sample_count": len(blind_view_b),
        "total_samples": len(blind_view_b),
        "is_synthetic": False,
        "samples": blind_view_b,
    }
    assert_no_label_leak(envelope_a)
    assert_no_label_leak(envelope_b)

    s_lot_100 = existing_details.get("seed_lot_100")
    s_b_30 = existing_details.get("seed_b_subset_30")
    if s_lot_100 is None or s_b_30 is None:
        raise ValueError(
            f"LỖI THIẾU SEED METADATA: Ledger thiếu 'seed_lot_100' hoặc 'seed_b_subset_30' cho lot '{lot_id}'. "
            "Dừng an toàn để khôi phục metadata có bằng chứng hoặc thực hiện quy trình migration riêng của Lead D."
        )
    new_seed_commit = compute_seed_commitment(s_lot_100, s_b_30, new_seed_release_shuffle, new_blind_salt)

    event = ledger.append_event(
        event_type="SUPERSEDE_LOT_BLIND_VIEW",
        actor=actor,
        lot_id=lot_id,
        status="RESERVED",
        details={
            "prior_seed_commitment": existing_details.get("seed_commitment"),
            "new_seed_commitment": new_seed_commit,
            "seed_commitment": new_seed_commit,
            "cohort_seed_commitment": existing_details.get("cohort_seed_commitment") or existing_details.get("seed_commitment"),
            "seed_lot_100": s_lot_100,
            "seed_b_subset_30": s_b_30,
            "seed_release_shuffle": new_seed_release_shuffle,
            "blind_salt_hash": hashlib.sha256(new_blind_salt.encode("utf-8")).hexdigest(),
            "population_hash": pop_hash,
            "allocated_candidate_ids": allocated_uids,
            "b_subset_candidate_ids": list(b_subset_uids),
            "b_indices_in_lot100": existing_details.get("b_indices_in_lot100", []),
            "blind_ids": [m["blind_id"] for m in mapping_restricted],
            "reason": "Supersede blind IDs and release shuffle after salt incident while preserving original cohort",
        },
    )

    return SamplingResult(
        population_count=len(sorted_candidates),
        population_hash=pop_hash,
        lot_100_blind_ids=[m["blind_id"] for m in mapping_restricted],
        b_subset_30_blind_ids=[m["blind_id"] for m in mapping_restricted if m["is_b_kappa_sample"]],
        seed_commitment=new_seed_commit,
        mapping_restricted=mapping_restricted,
        blind_view_a=blind_view_a,
        blind_view_b=blind_view_b,
        ledger_event_seq=event.seq,
        blind_view_a_envelope=envelope_a,
        blind_view_b_envelope=envelope_b,
    )


def _safe_clean_html_hash(raw_html: str, raw_url: str, *, max_html_chars: int = 1048576) -> str:
    page_url = (
        raw_url
        if isinstance(raw_url, str) and raw_url.startswith(("http://", "https://"))
        else (f"http://{raw_url}" if isinstance(raw_url, str) and raw_url.strip() else "http://placeholder.local")
    )
    cleaned = clean_html(raw_html or "", page_url=page_url, max_characters=max_html_chars)
    return hashlib.sha256(cleaned.encode("utf-8")).hexdigest()


def filter_cross_batch_candidates(
    candidates: Sequence[Dict[str, Any]],
    *,
    prior_mapping_entries: Sequence[Dict[str, Any]] = (),
    prior_raw_html_by_uid: Optional[Dict[str, str]] = None,
    exclusion_registry: Any = None,
    ledger: Optional[LotManagementLedger] = None,
    max_html_chars: int = 1048576,
) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Lọc chéo ứng viên Đợt 2 qua ExclusionRegistry, Ledger và 5 lớp dữ liệu các lô trước."""
    prior_uids: Set[str] = set(ledger.get_allocated_candidate_ids()) if ledger else set()
    prior_url_hashes: Set[str] = set()
    prior_html_hashes: Set[str] = set()
    prior_domains: Set[str] = set()
    template_engine = TemplateSimilarityEngine(
        max_allowed_simhash_distance=10,
        max_allowed_dom_jaccard=0.85,
    )
    raw_html_lookup = prior_raw_html_by_uid or {}

    for idx, entry in enumerate(prior_mapping_entries):
        uid = str(entry.get("candidate_uid") or "").strip()
        if uid:
            prior_uids.add(uid)
        u_raw = str(entry.get("url") or entry.get("url_raw") or "")
        if u_raw:
            prior_url_hashes.add(hashlib.sha256(u_raw.encode("utf-8")).hexdigest())
            try:
                u_norm = entry.get("url_normalized") or normalize_url(u_raw)
                prior_url_hashes.add(hashlib.sha256(u_norm.encode("utf-8")).hexdigest())
            except Exception:
                pass
            grp = str(entry.get("etld1_group") or extract_group_id(u_raw))
            if grp and grp != "unknown":
                prior_domains.add(grp)
        if entry.get("url_sha256"):
            prior_url_hashes.add(str(entry["url_sha256"]))
        if entry.get("html_sha256"):
            prior_html_hashes.add(str(entry["html_sha256"]))
        if entry.get("clean_html_sha256"):
            prior_html_hashes.add(str(entry["clean_html_sha256"]))

        prior_html = entry.get("html") or raw_html_lookup.get(uid)
        if isinstance(prior_html, str) and prior_html:
            prior_html_hashes.add(hashlib.sha256(prior_html.encode("utf-8")).hexdigest())
            prior_html_hashes.add(_safe_clean_html_hash(prior_html, u_raw, max_html_chars=max_html_chars))
            template_engine.register_template(
                template_id=uid or f"prior_{idx}",
                description="Prior batch sample",
                sample_html=prior_html,
            )
        elif entry.get("template_simhash") is not None:
            template_engine.register_template(
                template_id=uid or f"prior_{idx}",
                description="Prior batch fingerprint",
                sample_simhash=entry.get("template_simhash"),
                sample_dom_tags=entry.get("template_dom_tags") or [],
            )

    layer_names = (
        "exclusion_registry",
        "ledger_and_prior_uid",
        "prior_url_exact_or_normalized",
        "prior_html_exact_or_cleaned",
        "prior_etld1_domain_group",
        "prior_template_clone",
    )
    removed_by_layer: Dict[str, List[str]] = {name: [] for name in layer_names}
    layer_funnel: List[Dict[str, Any]] = []

    current: List[Dict[str, Any]] = list(candidates)
    for layer in layer_names:
        next_stage: List[Dict[str, Any]] = []
        in_count = len(current)
        for sample in current:
            uid = _resolve_candidate_uid(sample)
            u_raw = str(sample.get("url") or sample.get("url_raw") or "")
            raw_html = str(sample.get("html") or "")
            rejected = False

            if layer == "exclusion_registry":
                if exclusion_registry is not None and exclusion_registry.is_excluded(sample):
                    rejected = True
            elif layer == "ledger_and_prior_uid":
                if uid in prior_uids:
                    rejected = True
            elif layer == "prior_url_exact_or_normalized":
                u_sha = hashlib.sha256(u_raw.encode("utf-8")).hexdigest() if u_raw else ""
                u_norm_sha = ""
                if u_raw:
                    try:
                        u_norm_sha = hashlib.sha256(normalize_url(u_raw).encode("utf-8")).hexdigest()
                    except Exception:
                        u_norm_sha = ""
                if (u_sha and u_sha in prior_url_hashes) or (u_norm_sha and u_norm_sha in prior_url_hashes):
                    rejected = True
            elif layer == "prior_html_exact_or_cleaned":
                h_sha = (
                    str(sample.get("html_sha256"))
                    if sample.get("html_sha256")
                    else hashlib.sha256(raw_html.encode("utf-8")).hexdigest()
                )
                ch_sha = _safe_clean_html_hash(raw_html, u_raw, max_html_chars=max_html_chars) if raw_html else ""
                if (h_sha and h_sha in prior_html_hashes) or (ch_sha and ch_sha in prior_html_hashes):
                    rejected = True
            elif layer == "prior_etld1_domain_group":
                grp = extract_group_id(u_raw) if u_raw else "unknown"
                if grp != "unknown" and grp in prior_domains:
                    rejected = True
            elif layer == "prior_template_clone":
                if raw_html and template_engine.registered_templates:
                    sim_res = template_engine.check_candidate_similarity(candidate_html=raw_html)
                    if sim_res.get("is_clone_template"):
                        rejected = True

            if rejected:
                removed_by_layer[layer].append(uid)
            else:
                next_stage.append(sample)

        layer_funnel.append({
            "layer": layer,
            "in_count": in_count,
            "removed_count": len(removed_by_layer[layer]),
            "out_count": len(next_stage),
        })
        current = next_stage

    audit = {
        "input_count": len(candidates),
        "eligible_count": len(current),
        "removed_counts_by_layer": {k: len(v) for k, v in removed_by_layer.items()},
        "removed_uids_by_layer": removed_by_layer,
        "layer_funnel": layer_funnel,
    }
    return current, audit


@dataclass
class Batch2SamplingResult:
    population_count: int
    eligible_count: int
    population_hash: str
    lot_blind_ids: List[str]
    b_kappa_blind_ids: List[str]
    b_all_blind_ids: List[str]
    separate_seed_commitments: Dict[str, str]
    cross_batch_dedupe_audit: Dict[str, Any]
    mapping_restricted: List[Dict[str, Any]]
    supplemental_trace_entries: List[Dict[str, Any]]
    blind_view_a: List[Dict[str, Any]]
    blind_view_b: List[Dict[str, Any]]
    ledger_event_seq: int
    blind_view_a_envelope: Dict[str, Any]
    blind_view_b_envelope: Dict[str, Any]


def _build_blind_entry(
    sample: Dict[str, Any],
    *,
    blind_id: str,
    codebook_version: str,
    blind_contract_version: str,
) -> Tuple[Dict[str, Any], str]:
    """Tạo một phần tử Blind View trung tính đã khử toàn bộ script/nhãn và tính sample_content_hash."""
    html_content = str(sample.get("html") or "")
    url_val = str(sample.get("url") or "")
    cleaned_text, struct_summary = extract_safe_view_content(html_content, page_url=url_val)
    blind_sample = {
        "sample_id": blind_id,
        "url": url_val,
        "page_text": cleaned_text,
        "structure_summary": struct_summary,
        "codebook_version": codebook_version,
        "blind_contract_version": blind_contract_version,
        "translation_provided": False,
    }
    assert_no_label_leak(blind_sample)
    for forbidden in ("source_label", "locator", "parquet_file", "source_row", "model_score", "random_subset", "is_supplemental", "origin_lot_id"):
        if forbidden in blind_sample:
            raise ValueError(f"RÒ RỈ DỮ LIỆU: Trường cấm '{forbidden}' xuất hiện trong Blind View!")
    return blind_sample, compute_sample_content_hash(blind_sample)


def run_main_batch2_sampling(
    candidates: List[Dict[str, Any]],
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
    ledger: Optional[LotManagementLedger] = None,
    lot_id: str = "main_lot_batch_002",
    actor: str = "Member C (Nguyễn Thắng)",
    codebook_version: str = "1.1.0",
    blind_contract_version: str = "1.2.0",
    sampling_plan_version: str = "PLAN-MAIN-BATCH2-V1.1",
) -> Batch2SamplingResult:
    """Thực thi lấy mẫu Đợt 2 (SRS 100 mới, 30% whole-lot B, lọc chéo đa tầng & tùy chọn Blended Delivery)."""
    if lot_size <= 0 or b_subset_size <= 0 or b_subset_size > lot_size:
        raise ValueError(f"Thông số lot_size={lot_size}, b_subset_size={b_subset_size} không hợp lệ.")

    sorted_candidates = sorted(
        candidates,
        key=lambda s: (
            str(s.get("url") or s.get("url_raw") or ""),
            hashlib.sha256((s.get("html") or "").encode("utf-8")).hexdigest()
            if ("html" in s and s.get("html") is not None)
            else str(s.get("html_sha256") or hashlib.sha256(b"").hexdigest()),
        ),
    )
    pop_hash = compute_population_fingerprint(sorted_candidates)
    effective_blend_seed = seed_blended_shuffle if seed_blended_shuffle is not None else (seed_release_shuffle + 1000)
    seed_commitments = compute_separate_seed_commitments(
        seed_lot_100,
        seed_b_subset_30,
        seed_release_shuffle,
        blind_salt,
        seed_blended_shuffle=effective_blend_seed if supplemental_prior_samples else None,
    )

    eligible_candidates, cross_audit = filter_cross_batch_candidates(
        sorted_candidates,
        prior_mapping_entries=prior_mapping_entries,
        prior_raw_html_by_uid=prior_raw_html_by_uid,
        exclusion_registry=exclusion_registry,
        ledger=ledger,
    )
    if len(eligible_candidates) < lot_size:
        raise ValueError(
            f"LỆNH CHẶN ĐỢT 2 (Fail-Closed): Sau lọc chéo còn {len(eligible_candidates)} ứng viên, "
            f"không đủ chỉ tiêu {lot_size} mẫu để rút! Báo Lead D trước khi đổi hạn ngạch hoặc mở shard khác."
        )

    pop_index_by_uid = {_resolve_candidate_uid(c): idx for idx, c in enumerate(sorted_candidates)}
    rng_lot = random.Random(seed_lot_100)
    selected_indices = sorted(rng_lot.sample(range(len(eligible_candidates)), lot_size))
    lot_samples = [eligible_candidates[i] for i in selected_indices]

    rng_b = random.Random(seed_b_subset_30)
    b_subset_set = set(rng_b.sample(range(lot_size), b_subset_size))

    mapping_restricted: List[Dict[str, Any]] = []
    lot_with_blind: List[Tuple[Dict[str, Any], Dict[str, Any]]] = []
    seen_blind_ids: Set[str] = set()

    for idx, sample in enumerate(lot_samples):
        c_uid = _resolve_candidate_uid(sample)
        s_row = sample.get("source_row")
        if s_row is None or type(s_row) is not int or s_row < 0:
            raise ValueError(f"THIẾU PROVENANCE: Mẫu '{c_uid}' thiếu hoặc có source_row không hợp lệ ({s_row!r}).")

        b_id = generate_blind_id(blind_salt, c_uid)
        if b_id in seen_blind_ids:
            b_id = generate_blind_id(f"{blind_salt}_{idx}", c_uid)
        seen_blind_ids.add(b_id)

        is_for_b = idx in b_subset_set
        blind_sample, content_hash = _build_blind_entry(
            sample,
            blind_id=b_id,
            codebook_version=codebook_version,
            blind_contract_version=blind_contract_version,
        )
        raw_url = str(sample.get("url") or "")
        raw_html = str(sample.get("html") or "")
        mapping_entry = {
            "blind_id": b_id,
            "candidate_uid": c_uid,
            "origin_lot_id": lot_id,
            "prior_blind_id": None,
            "is_supplemental_from_prior_lot": False,
            "url": raw_url,
            "url_normalized": normalize_url(raw_url),
            "url_sha256": hashlib.sha256(raw_url.encode("utf-8")).hexdigest(),
            "html_sha256": hashlib.sha256(raw_html.encode("utf-8")).hexdigest(),
            "clean_html_sha256": _safe_clean_html_hash(raw_html, raw_url),
            "etld1_group": extract_group_id(raw_url),
            "sample_content_hash": content_hash,
            "canonical_pop_index": pop_index_by_uid[c_uid],
            "assigned_to": ["A", "B"] if is_for_b else ["A"],
            "is_b_kappa_sample": is_for_b,
            "source_label": sample.get("source_label") or sample.get("label"),
            "source_shard": sample.get("source_shard", "train-001.parquet"),
            "source_row": s_row,
            "source_revision": sample.get("source_revision", "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a"),
        }
        mapping_restricted.append(mapping_entry)
        lot_with_blind.append((blind_sample, mapping_entry))

    rng_shuffle_a = random.Random(seed_release_shuffle)
    shuffled_a = list(lot_with_blind)
    rng_shuffle_a.shuffle(shuffled_a)
    blind_view_a = [item[0] for item in shuffled_a]
    for order, (_, m_entry) in enumerate(shuffled_a):
        m_entry["presentation_order_a"] = order

    # Trộn gói B: 30 ngẫu nhiên Đợt 2 (+ tùy chọn ca khó bổ sung từ Batch 1, không đưa vào mẫu số Kappa)
    b_items = [item for item in lot_with_blind if item[1]["is_b_kappa_sample"]]
    supplemental_trace_entries: List[Dict[str, Any]] = []
    for s_idx, supp in enumerate(supplemental_prior_samples):
        origin_lot = str(supp.get("origin_lot_id") or "").strip()
        prior_bid = str(supp.get("prior_blind_id") or "").strip()
        c_uid = _resolve_candidate_uid(supp)
        if not origin_lot or not prior_bid:
            raise ValueError(f"Ca bổ sung '{c_uid}' bắt buộc khai báo origin_lot_id và prior_blind_id để truy nguyên lô gốc.")
        s_row = supp.get("source_row")
        if s_row is None or type(s_row) is not int or s_row < 0:
            raise ValueError(f"Ca bổ sung '{c_uid}' thiếu locator source_row hợp lệ.")

        new_bid = generate_blind_id(blind_salt, f"supp:{origin_lot}:{prior_bid}:{c_uid}")
        if new_bid in seen_blind_ids:
            new_bid = generate_blind_id(f"{blind_salt}_supp_{s_idx}", c_uid)
        seen_blind_ids.add(new_bid)

        blind_sample, content_hash = _build_blind_entry(
            supp,
            blind_id=new_bid,
            codebook_version=codebook_version,
            blind_contract_version=blind_contract_version,
        )
        raw_url = str(supp.get("url") or "")
        raw_html = str(supp.get("html") or "")
        supp_map = {
            "blind_id": new_bid,
            "candidate_uid": c_uid,
            "origin_lot_id": origin_lot,
            "prior_blind_id": prior_bid,
            "is_supplemental_from_prior_lot": True,
            "url": raw_url,
            "url_normalized": normalize_url(raw_url),
            "url_sha256": hashlib.sha256(raw_url.encode("utf-8")).hexdigest(),
            "html_sha256": hashlib.sha256(raw_html.encode("utf-8")).hexdigest(),
            "clean_html_sha256": _safe_clean_html_hash(raw_html, raw_url),
            "etld1_group": extract_group_id(raw_url),
            "sample_content_hash": content_hash,
            "canonical_pop_index": None,
            "assigned_to": ["B"],
            "is_b_kappa_sample": False,
            "source_label": supp.get("source_label") or supp.get("label"),
            "source_shard": supp.get("source_shard", "train-001.parquet"),
            "source_row": s_row,
            "source_revision": supp.get("source_revision", "eabec4b7a66324b79cc8a0ad856d1731dc26fe1a"),
        }
        mapping_restricted.append(supp_map)
        b_items.append((blind_sample, supp_map))
        supplemental_trace_entries.append({
            "batch2_blind_id": new_bid,
            "prior_blind_id": prior_bid,
            "candidate_uid": c_uid,
            "origin_lot_id": origin_lot,
        })

    rng_shuffle_b = random.Random(effective_blend_seed)
    shuffled_b = list(b_items)
    rng_shuffle_b.shuffle(shuffled_b)
    blind_view_b = [item[0] for item in shuffled_b]
    for order, (_, m_entry) in enumerate(shuffled_b):
        m_entry["presentation_order_b"] = order

    envelope_a = {
        "dataset_id": "MAIN-BATCH2-A",
        "batch_id": "main_batch_2",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": sampling_plan_version,
        "sample_count": len(blind_view_a),
        "total_samples": len(blind_view_a),
        "is_synthetic": False,
        "samples": blind_view_a,
    }
    envelope_b = {
        "dataset_id": "MAIN-BATCH2-B",
        "batch_id": "main_batch_2",
        "dataset_type": "main_annotation",
        "blind_contract_version": blind_contract_version,
        "codebook_version": codebook_version,
        "sampling_plan_version": sampling_plan_version,
        "sample_count": len(blind_view_b),
        "total_samples": len(blind_view_b),
        "is_synthetic": False,
        "samples": blind_view_b,
    }
    assert_no_label_leak(envelope_a)
    assert_no_label_leak(envelope_b)

    lot_new_entries = [m for m in mapping_restricted if not m["is_supplemental_from_prior_lot"]]
    b_kappa_blind_ids = [m["blind_id"] for m in lot_new_entries if m["is_b_kappa_sample"]]

    seq_num = -1
    if ledger:
        event = ledger.append_event(
            event_type="REGISTER_MAIN_BATCH2_SAMPLES",
            actor=actor,
            lot_id=lot_id,
            status="RESERVED",
            details={
                "population_count": len(sorted_candidates),
                "eligible_count_after_cross_dedupe": len(eligible_candidates),
                "population_hash": pop_hash,
                "lot_size": lot_size,
                "b_subset_size": b_subset_size,
                "b_delivered_total": len(blind_view_b),
                "seed_lot_100": seed_lot_100,
                "seed_b_subset_30": seed_b_subset_30,
                "seed_release_shuffle": seed_release_shuffle,
                "seed_blended_shuffle": effective_blend_seed if supplemental_prior_samples else None,
                "separate_seed_commitments": seed_commitments,
                "cross_batch_dedupe_audit": {
                    "input_count": cross_audit["input_count"],
                    "eligible_count": cross_audit["eligible_count"],
                    "removed_counts_by_layer": cross_audit["removed_counts_by_layer"],
                },
                "allocated_candidate_ids": [m["candidate_uid"] for m in lot_new_entries],
                "b_subset_candidate_ids": [m["candidate_uid"] for m in lot_new_entries if m["is_b_kappa_sample"]],
                "b_kappa_blind_ids": b_kappa_blind_ids,
                "blind_ids": [m["blind_id"] for m in lot_new_entries],
                "supplemental_deliveries": supplemental_trace_entries,
            },
        )
        seq_num = event.seq

    return Batch2SamplingResult(
        population_count=len(sorted_candidates),
        eligible_count=len(eligible_candidates),
        population_hash=pop_hash,
        lot_blind_ids=[m["blind_id"] for m in lot_new_entries],
        b_kappa_blind_ids=b_kappa_blind_ids,
        b_all_blind_ids=[s["sample_id"] for s in blind_view_b],
        separate_seed_commitments=seed_commitments,
        cross_batch_dedupe_audit=cross_audit,
        mapping_restricted=mapping_restricted,
        supplemental_trace_entries=supplemental_trace_entries,
        blind_view_a=blind_view_a,
        blind_view_b=blind_view_b,
        ledger_event_seq=seq_num,
        blind_view_a_envelope=envelope_a,
        blind_view_b_envelope=envelope_b,
    )
