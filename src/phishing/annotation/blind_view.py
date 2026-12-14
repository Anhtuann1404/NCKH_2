"""Module quản lý và xuất giao diện gán nhãn mù an toàn (Blind View) theo Anti-Leakage Protocol.

Quy chuẩn ARS bắt buộc:
1. Zero Data Peeking / Anti-Leakage:
   - Ẩn hoàn toàn nhãn gốc (source_label, label), mục tiêu (target), điểm mô hình (score),
     và kết quả của đánh giá viên còn lại.
   - Kiểm tra rò rỉ dữ liệu triệt để (assert_no_label_leak) trước khi xuất view.
   - Bắt buộc kiểm tra allowlist chặt chẽ cho gói dữ liệu mù, ID mẫu trung tính do C cấp,
     cấm mọi tiền tố/hậu tố liên quan đến nhãn hoặc kết quả của người khác.
2. Safety First:
   - Không bao giờ thực thi JavaScript hoặc render HTML sống của trang phishing.
   - Loại bỏ toàn bộ script, iframe, inline event handlers, form prefilled values.
3. Codebook v1 Compliance:
   - Chuẩn hóa cấu trúc bản ghi gán nhãn (AnnotationRecord) với đầy đủ taxonomy và trường bấm giờ seconds_spent.
   - Tách biệt rạch ròi các bản ghi mô phỏng/dry-run qua cờ is_dry_run, cấm lẫn vào nhãn thật.
"""

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import html
from html.parser import HTMLParser
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence, Set, Tuple
import unicodedata
from urllib.parse import urljoin, urlparse

from phishing.preprocessing.html import clean_html
from phishing.preprocessing.urls import normalize_url


# Danh mục các trường được phép xuất hiện trong một mẫu BlindSample (Allowlist)
ALLOWED_BLIND_SAMPLE_KEYS: Set[str] = frozenset({
    "sample_id",
    "url",
    "page_text",
    "structure_summary",
    "random_subset",
    "codebook_version",
    "translation_provided",
    "translated_text",
    "translation_source_language",
    "translation_tool",
    "translation_tool_version",
    "translation_sha256",
})

# Danh mục allowlist cho Hợp đồng Blind View v1.2.0 (Khóa cứng: KHÔNG có random_subset)
BLIND_CONTRACT_VERSION_V1_2_0 = "1.2.0"
ALLOWED_BLIND_SAMPLE_KEYS_V1_2_0: Set[str] = frozenset({
    "sample_id",
    "url",
    "page_text",
    "structure_summary",
    "codebook_version",
    "blind_contract_version",
    "translation_provided",
    "translated_text",
    "translation_source_language",
    "translation_tool",
    "translation_tool_version",
    "translation_sha256",
})

TRANSLATION_FIELDS = (
    "translation_provided", "translated_text", "translation_source_language",
    "translation_tool", "translation_tool_version", "translation_sha256",
)

# Danh mục các trường được phép trong structure_summary (Allowlist)
ALLOWED_STRUCTURE_SUMMARY_KEYS: Set[str] = frozenset({
    "title",
    "forms",
    "inputs",
    "password_inputs",
    "has_login_form",
    "buttons",
    "external_links",
})

# Danh mục các trường cấm tuyệt đối xuất hiện trong Blind View (Chống rò rỉ nhãn)
FORBIDDEN_LEAK_KEYS: Set[str] = frozenset({
    "label",
    "source_label",
    "target",
    "targets",
    "org_target",
    "org_targets",
    "primary_org",
    "primary_org_status",
    "matcher_score",
    "model_score",
    "score",
    "verdict",
    "ground_truth",
    "annotator_results",
    "is_phish",
    "pilot_row_idx",
    "locator",
    "source_row",
    "parquet_file",
    "parquet_metadata",
    "strata",
    "lot",
    "selection_quota",
})

# Các tiền tố bị cấm tuyệt đối (Chống rò rỉ kết quả của người khác hoặc nguồn)
FORBIDDEN_PREFIXES: Tuple[str, ...] = (
    "annotation_",
    "annotation.",
    "rater_",
    "rater.",
    "pass_",
    "label_",
    "result_",
    "source_",
    "annotator_",
    "review_",
    "model_",
)

# Các hậu tố bị cấm
FORBIDDEN_SUFFIXES: Tuple[str, ...] = (
    "_label",
    ".class_label",
    ".label",
    "_target",
    ".target",
    "_score",
    ".score",
    "_verdict",
)

# Danh mục từ khóa nhãn và thương hiệu nhạy cảm bị cấm trong sample_id (Bắt buộc ID trung tính)
SENSITIVE_BRAND_AND_LABEL_TERMS: Set[str] = frozenset({
    "phish", "phishing", "benign", "malicious", "clean", "ham", "suspicious",
    "microsoft", "google", "meta", "facebook", "apple", "amazon",
    "linkedin", "x_twitter", "twitter", "paypal", "adobe",
    "booking", "dhl", "spotify", "alibaba", "mastercard",
})

# Bộ giá trị enum chuẩn hóa theo docs/CODEBOOK_V1.md
VALID_CLASS_LABELS = frozenset({"phishing", "benign", "insufficient_evidence"})
VALID_PRIMARY_ORG_STATUSES = frozenset({"identified", "unknown", "no_clear_target", "multi_target"})
VALID_CATALOG_STATUSES = frozenset({"in_catalog", "outside_catalog", "unresolved"})
VALID_IDENTITY_ROLES = frozenset({"identity_claim", "mention_only", "unclear"})
VALID_DOMAIN_ROLES = frozenset({
    "first_party_identity",
    "first_party_content",
    "user_content_hosting",
    "authorized_service",
    "unverified",
})
VALID_EVIDENCE_BASES = frozenset({"form", "heading", "body", "logo_with_text"})
VALID_PHISHING_TYPES = frozenset({
    "credential_collection", "impersonation_lure", "support_contact_lure",
    "payment_deception", "other_observed",
})
VALID_HARD_BENIGN_TYPES = frozenset({
    "official_login", "brand_mention_news", "reseller_or_partner", "sso_oauth",
    "payment_flow", "legitimate_ugc", "other",
})
VALID_CONFIDENCE = frozenset({"low", "medium", "high"})
FORBIDDEN_IDENTIFIED_ORG_CODES = frozenset({
    "",
    "unknown",
    "unkown",
    "none",
    "no_clear_target",
    "na",
    "n/a",
})

V12_EXPECTED_IDENTITY_ROLES: Dict[str, Set[str]] = {
    "identified": {"identity_claim"},
    "multi_target": {"identity_claim"},
    "no_clear_target": {"mention_only", "unclear"},
    "unknown": {"unclear"},
}
V12_BLOCKED_PHISHING_IDENTITY_DOMAIN_ROLES: Set[str] = frozenset({
    "first_party_identity",
    "first_party_content",
    "authorized_service",
})
_V12_LEGAL_SUFFIX_TOKENS: Set[str] = frozenset({
    "inc", "ltd", "llc", "pty", "co", "jsc", "tnhh",
    "corp", "corporation", "gmbh", "plc", "company", "limited",
    "sa", "ag", "bv", "nv",
})
_V12_DOMAIN_SUFFIX_TOKENS: Set[str] = frozenset({
    "com", "vn", "net", "org", "io", "dev", "app", "info", "biz", "edu", "gov",
})
_V12_ORG_TLD_RE = re.compile(
    r"\.(?:com|vn|net|org|io|co|uk|us|jp|kr|sg|dev|app|info|biz|edu|gov)(?:\.[a-z]{2})?(?![a-z0-9])"
)
_V12_MARKDOWN_LINK_RE = re.compile(r"\]\s*\(\s*http", re.IGNORECASE)


def suggest_v12_org_id(raw_org: str) -> str:
    """Chuyển tên thương hiệu tự do thành slug chuẩn §3 Codebook v1.2."""
    text = str(raw_org or "").replace("đ", "d").replace("Đ", "d")
    text = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch))
    text = _V12_ORG_TLD_RE.sub("", text.lower())
    tokens = re.findall(r"[a-z0-9]+", text)
    while len(tokens) > 1 and tokens[-1] in (_V12_LEGAL_SUFFIX_TOKENS | _V12_DOMAIN_SUFFIX_TOKENS):
        tokens.pop()
    return "_".join(tokens)


def is_valid_v12_org_id(org_id: str) -> bool:
    """Kiểm tra mã tổ chức có đúng quy ước slug §3 Codebook v1.2 không."""
    if not isinstance(org_id, str) or not re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)*", org_id):
        return False
    parts = org_id.split("_")
    return not (len(parts) > 1 and parts[-1] in (_V12_LEGAL_SUFFIX_TOKENS | _V12_DOMAIN_SUFFIX_TOKENS))


def evaluate_v12_section9_checks(
    data: Mapping[str, Any],
    *,
    structure_summary: Mapping[str, Any] | None = None,
) -> Tuple[List[str], List[str]]:
    """Chạy 6 kiểm tra §9 Codebook v1.2; trả về (blocking_errors, warnings)."""
    blocking: List[str] = []
    warnings: List[str] = []

    p_status = str(data.get("primary_org_status") or "").strip()
    org_targets_raw = data.get("org_targets")
    org_targets = [str(x).strip() for x in org_targets_raw] if isinstance(org_targets_raw, list) else []
    codes_to_check = [str(data.get("primary_org") or "").strip()] if p_status == "identified" else org_targets

    if p_status in {"identified", "multi_target"}:
        if p_status == "identified" and (
            not codes_to_check or codes_to_check[0].casefold() in FORBIDDEN_IDENTIFIED_ORG_CODES
        ):
            blocking.append(
                "V1.2 §9.1 [CHẶN]: Đã chọn 'identified' thì cấm mã rỗng hoặc giá trị giữ chỗ ('unknown', 'none', 'n/a', ...)."
            )
        elif p_status == "multi_target" and (
            len(codes_to_check) < 2 or any(c.casefold() in FORBIDDEN_IDENTIFIED_ORG_CODES for c in codes_to_check)
        ):
            blocking.append(
                "V1.2 §9.1 [CHẶN]: Đã chọn 'multi_target' thì mọi mã phải cụ thể (tối thiểu 2 mã), cấm rỗng hoặc giá trị giữ chỗ."
            )
        for code in codes_to_check:
            if code and code.casefold() not in FORBIDDEN_IDENTIFIED_ORG_CODES and not is_valid_v12_org_id(code):
                suggested = suggest_v12_org_id(code)
                hint = f" Gợi ý dạng đúng: '{suggested}'." if suggested and suggested != code else ""
                blocking.append(
                    f"V1.2 §9.2 [CHẶN]: Mã tổ chức '{code}' không theo quy ước §3 (chữ thường ASCII không dấu, nối bằng '_', bỏ hậu tố pháp lý/tên miền).{hint}"
                )

    difficult_case = bool(data.get("difficult_case"))
    id_role = str(data.get("identity_role") or "").strip()
    expected_id_roles = V12_EXPECTED_IDENTITY_ROLES.get(p_status, set())
    if expected_id_roles and id_role not in expected_id_roles and not difficult_case:
        warnings.append(
            f"V1.2 §9.3 [CẢNH BÁO]: identity_role='{id_role}' không khớp bảng §4 cho primary_org_status='{p_status}' "
            f"(kỳ vọng: {sorted(expected_id_roles)}) khi chưa bật difficult_case."
        )

    c_label = str(data.get("class_label") or "").strip()
    dom_role = str(data.get("domain_role") or "").strip()
    if (
        c_label == "phishing"
        and id_role == "identity_claim"
        and dom_role in V12_BLOCKED_PHISHING_IDENTITY_DOMAIN_ROLES
        and not difficult_case
    ):
        blocking.append(
            f"V1.2 §9.4 [CHẶN]: phishing + identity_claim không thể đi với domain_role='{dom_role}' (chỉ cho phép user_content_hosting hoặc unverified), trừ khi bật difficult_case để chuyển QC."
        )

    p_type = data.get("primary_phishing_type")
    pw_inputs = None
    if isinstance(structure_summary, Mapping) and structure_summary.get("password_inputs") is not None:
        try:
            pw_inputs = int(structure_summary["password_inputs"])
        except (TypeError, ValueError):
            pw_inputs = None
    if c_label == "phishing" and p_type == "credential_collection" and pw_inputs == 0:
        warnings.append(
            "V1.2 §9.5 [CẢNH BÁO]: Chọn 'credential_collection' nhưng DOM có 0 ô mật khẩu — hỏi lại có bước nhập ID/email/SĐT tài khoản không?"
        )

    ev_note = str(data.get("evidence_note") or "")
    if _V12_MARKDOWN_LINK_RE.search(ev_note):
        warnings.append(
            "V1.2 §9.6 [CẢNH BÁO]: evidence_note có dạng liên kết Markdown '](http' — quy ước §8 yêu cầu chỉ viết văn bản thuần, không chèn liên kết."
        )

    return blocking, warnings


def resolve_batch2_org_guard_from_manifest(manifest_data: Dict[str, Any]) -> bool:
    """Xác định quy tắc chặn placeholder cho `identified` dựa trên ngữ cảnh manifest đã xác thực."""
    if not isinstance(manifest_data, dict):
        raise ValueError("Manifest không hợp lệ khi kiểm tra ngữ cảnh Đợt 2.")
    dataset_id = str(manifest_data.get("dataset_id") or "").strip()
    batch_id = str(manifest_data.get("batch_id") or "").strip().lower()
    explicit_flag = manifest_data.get("strict_identified_org_guard")
    if explicit_flag is not None and type(explicit_flag) is not bool:
        raise ValueError(
            f"LỖI MANIFEST: Trường strict_identified_org_guard phải là boolean (nhận: {explicit_flag!r})."
        )

    is_batch2_context = (batch_id in {"main_batch_2", "batch_2"}) or dataset_id.upper().startswith("MAIN-BATCH2")
    if is_batch2_context:
        if explicit_flag is False:
            raise ValueError(
                "LỖI CẤU HÌNH MANIFEST ĐỢT 2: Cấm tắt strict_identified_org_guard trên gói Đợt 2!"
            )
        return True
    return bool(explicit_flag is True)


def load_dictionary_alias_lookup(dictionary_path: Path | None = None) -> Dict[str, str]:
    """Tải bảng ánh xạ từ display_name/alias/service_name sang org_id chuẩn từ từ điển đã khóa."""
    resolved_path = dictionary_path or (Path(__file__).resolve().parents[3] / "configs" / "dictionary_v1.json")
    data = json.loads(resolved_path.read_text(encoding="utf-8"))
    if data.get("status") != "locked":
        raise ValueError("Codebook v1.1 yêu cầu từ điển tổ chức đã khóa.")
    alias_lookup: Dict[str, str] = {}
    for org in data.get("organizations", []):
        org_id = str(org["org_id"]).strip()
        candidates = [org.get("display_name", ""), *org.get("aliases", []), *org.get("service_names", [])]
        for cand in candidates:
            key = str(cand).strip().casefold()
            if key and key != org_id:
                alias_lookup[key] = org_id
    return alias_lookup


def suggest_canonical_org_id(entered_code: str, alias_lookup: Dict[str, str]) -> str | None:
    """Chỉ gợi ý chuẩn hóa dựa trên đúng chuỗi mã người gán vừa nhập (không đọc nội dung trang)."""
    normalized = str(entered_code or "").strip().casefold()
    if not normalized:
        return None
    return alias_lookup.get(normalized)


def derive_catalog_status(status: str, primary_org: str, targets: List[str], catalog_ids: Set[str]) -> str | None:
    """Suy tư cách danh mục từ mã tổ chức theo danh mục đã khóa."""
    if status in {"unknown", "no_clear_target"}:
        return "unresolved"
    selected = targets if status == "multi_target" else [primary_org]
    membership = {org in catalog_ids for org in selected}
    if membership == {True}:
        return "in_catalog"
    if membership == {False}:
        return "outside_catalog"
    return None


def assert_pilot_review_status(manifest: Dict[str, Any]) -> None:
    """Common gate for annotation and evaluation; hashes alone do not confer approval."""
    if manifest.get("status") in {"invalidated", "blocked_rebuild_required"}:
        raise ValueError("PILOT BLOCKED: invalidated/unverified package cannot be opened")
    if manifest.get("dataset_id") == "REAL-PILOT-32-V2":
        if (manifest.get("status") != "approved"
                or manifest.get("source_verification_status") != "verified_pinned_train_rows"
                or manifest.get("exposure_review") != {"A": "approved", "B": "approved", "D": "approved"}
                or type(manifest.get("sample_count")) is not int or manifest["sample_count"] != 32):
            raise ValueError("PILOT V2 BLOCKED: source/exposure/count review incomplete")


def default_pilot_manifest_path(dataset_id: str, project_root: Path) -> Path:
    """Resolve only known real pilot versions; unknown real packages need --manifest."""
    names = {"REAL-PILOT-32-V1": "pilot_manifest.json",
             "REAL-PILOT-32-V2": "pilot_manifest_v2.json"}
    if dataset_id not in names:
        raise ValueError(f"LỖI MANIFEST: Gói thật '{dataset_id}' cần chỉ định --manifest.")
    return project_root / "configs" / names[dataset_id]


def assert_neutral_sample_id(sample_id: Any) -> None:
    """Kiểm tra mã định danh mẫu phải là ID trung tính do C cấp, cấm chứa nhãn hay tên tổ chức."""
    sid_str = str(sample_id).strip()
    if not sid_str:
        raise ValueError("sample_id không được để rỗng.")

    sid_lower = sid_str.lower()
    tokens = set(re.findall(r"[a-z0-9]+", sid_lower))
    matched_terms = [t for t in sorted(list(SENSITIVE_BRAND_AND_LABEL_TERMS)) if t in tokens or t in sid_lower]
    if matched_terms:
        raise ValueError(
            f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: sample_id '{sample_id}' chứa từ khóa định danh/nhãn nhạy cảm {matched_terms}. "
            f"sample_id phải là mã trung tính do C cấp (ví dụ: PILOT-001, SMP-101)."
        )


def assert_no_label_leak(data: Any, path: str = "root", is_main_context: bool = False) -> None:
    """Kiểm tra đệ quy đảm bảo không có bất kỳ trường nhãn hoặc metadata cấm nào xuất hiện trong Blind View."""
    if isinstance(data, dict):
        contract_ver = data.get("blind_contract_version")
        if contract_ver == BLIND_CONTRACT_VERSION_V1_2_0 or is_main_context:
            is_main_context = True

        if is_main_context:
            if "random_subset" in data or "random_subset_default" in data:
                raise ValueError(
                    f"RÒ RỈ DỮ LIỆU: random_subset bị cấm tuyệt đối trong Blind Contract v1.2.0 tại '{path}'!"
                )

        # 0. Nếu là envelope chứa danh sách mẫu
        if "samples" in data and isinstance(data["samples"], list):
            env_contract_ver = data.get("blind_contract_version")
            if env_contract_ver == BLIND_CONTRACT_VERSION_V1_2_0:
                # Bắt buộc TẤT CẢ các mẫu trong envelope Main 1.2.0 phải là mẫu Main 1.2.0 thống nhất (chống mixed version / sample legacy)
                for s_idx, sample_item in enumerate(data["samples"]):
                    if isinstance(sample_item, dict):
                        s_ver = sample_item.get("blind_contract_version")
                        if s_ver != BLIND_CONTRACT_VERSION_V1_2_0:
                            raise ValueError(
                                f"LỖI MIXED VERSION: Envelope Main 1.2.0 chứa mẫu tại vị trí {s_idx} không khớp phiên bản "
                                f"(nhận '{s_ver}', yêu cầu '{BLIND_CONTRACT_VERSION_V1_2_0}')!"
                            )
                        if "random_subset" in sample_item:
                            raise ValueError(
                                f"LỖI ENVELOPE MAIN: Mẫu tại vị trí {s_idx} trong envelope Main 1.2.0 chứa trường cấm 'random_subset'!"
                            )
            elif env_contract_ver is not None:
                if env_contract_ver not in ("1.0.0", "1.1.0"):
                    raise ValueError(f"LỖI PHIÊN BẢN HỢP ĐỒNG: Envelope có blind_contract_version không xác định: '{env_contract_ver}'.")
                for s_idx, sample_item in enumerate(data["samples"]):
                    if isinstance(sample_item, dict):
                        sid = str(sample_item.get("sample_id", "")).strip()
                        if re.match(r"^BLIND-[a-f0-9]{8}$", sid):
                            raise ValueError(
                                f"LỖI MIXED VERSION: Envelope legacy ('{env_contract_ver}') không được chứa mẫu mang định dạng Main BLIND-xxxxxxxx tại vị trí {s_idx}!"
                            )
            else:
                for s_idx, sample_item in enumerate(data["samples"]):
                    if isinstance(sample_item, dict):
                        sid = str(sample_item.get("sample_id", "")).strip()
                        if re.match(r"^BLIND-[a-f0-9]{8}$", sid) or sample_item.get("blind_contract_version") == BLIND_CONTRACT_VERSION_V1_2_0:
                            raise ValueError(
                                f"LỖI ENVELOPE: Envelope chứa mẫu Main tại vị trí {s_idx} nhưng envelope thiếu khai báo blind_contract_version='{BLIND_CONTRACT_VERSION_V1_2_0}'!"
                            )

        # 1. Nếu là từ điển của một mẫu (chứa sample_id và url), áp dụng Allowlist chặt chẽ
        if "sample_id" in data and "url" in data:
            contract_ver = data.get("blind_contract_version")
            sid_str = str(data["sample_id"]).strip()
            if contract_ver == BLIND_CONTRACT_VERSION_V1_2_0:
                current_allowlist = ALLOWED_BLIND_SAMPLE_KEYS_V1_2_0
                if not re.match(r"^BLIND-[a-f0-9]{8}$", sid_str):
                    raise ValueError(
                        f"sample_id '{sid_str}' trong Blind View v1.2.0 không đúng định dạng trung tính BLIND-xxxxxxxx!"
                    )
            else:
                if re.match(r"^BLIND-[a-f0-9]{8}$", sid_str):
                    raise ValueError(
                        f"Mẫu có sample_id '{sid_str}' mang định dạng Main BLIND-xxxxxxxx nhưng thiếu hoặc sai blind_contract_version (yêu cầu '{BLIND_CONTRACT_VERSION_V1_2_0}')! Fail-closed."
                    )
                if contract_ver is not None:
                    raise ValueError(f"Phiên bản hợp đồng blind_contract_version không xác định: '{contract_ver}' tại '{path}'!")
                current_allowlist = ALLOWED_BLIND_SAMPLE_KEYS

            extra_keys = set(data.keys()) - current_allowlist
            if extra_keys:
                raise ValueError(
                    f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: Mẫu tại '{path}' chứa các khóa ngoài allowlist: {sorted(list(extra_keys))}! "
                    f"Blind sample chỉ được phép chứa: {sorted(list(current_allowlist))}."
                )
            assert_neutral_sample_id(data["sample_id"])
            if str(data.get("codebook_version") or "").lstrip("v").startswith(("1.1.", "1.2.")) and "translation_provided" not in data:
                raise ValueError(f"LỖI BẢN DỊCH: Mẫu v1.1+ tại '{path}' thiếu translation_provided.")
            if "translation_provided" in data:
                provided = data["translation_provided"]
                if type(provided) is not bool:
                    raise ValueError(f"LỖI BẢN DỊCH: translation_provided tại '{path}' phải là boolean.")
                if provided:
                    for field in TRANSLATION_FIELDS[1:]:
                        if not isinstance(data.get(field), str) or not data[field].strip():
                            raise ValueError(f"LỖI BẢN DỊCH: Mẫu tại '{path}' thiếu {field}.")
                    actual_hash = hashlib.sha256(data["translated_text"].encode("utf-8")).hexdigest()
                    if data["translation_sha256"] != actual_hash:
                        raise ValueError(f"LỖI BẢN DỊCH: translation_sha256 tại '{path}' không khớp nội dung.")
                elif any(field in data for field in TRANSLATION_FIELDS[1:]):
                    raise ValueError(f"LỖI BẢN DỊCH: Mẫu tại '{path}' khai báo không dịch nhưng có metadata dịch.")
            elif any(field in data for field in TRANSLATION_FIELDS[1:]):
                raise ValueError(f"LỖI BẢN DỊCH: Mẫu tại '{path}' có bản dịch nhưng thiếu translation_provided.")

            summary = data.get("structure_summary")
            if isinstance(summary, dict):
                summary_extra = set(summary.keys()) - ALLOWED_STRUCTURE_SUMMARY_KEYS
                if summary_extra:
                    raise ValueError(
                        f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: structure_summary tại '{path}' chứa khóa ngoài allowlist: {sorted(list(summary_extra))}."
                    )

        # 2. Kiểm tra từng cặp khóa-giá trị
        for key, value in data.items():
            k_lower = str(key).lower()
            if k_lower in FORBIDDEN_LEAK_KEYS:
                raise ValueError(
                    f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: Khóa cấm '{key}' xuất hiện tại vị trí '{path}.{key}'! "
                    f"Quy chuẩn Blind View cấm hoàn toàn nhãn nguồn, target hoặc điểm mô hình."
                )

            for pfx in FORBIDDEN_PREFIXES:
                if k_lower.startswith(pfx):
                    raise ValueError(
                        f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: Khóa '{key}' mang tiền tố cấm '{pfx}' tại '{path}.{key}'! "
                        f"Không được để lộ kết quả của người khác hoặc thông tin nguồn."
                    )

            for sfx in FORBIDDEN_SUFFIXES:
                if k_lower.endswith(sfx) or sfx in k_lower:
                    raise ValueError(
                        f"RÒ RỈ DỮ LIỆU PHÁT HIỆN: Khóa '{key}' chứa hậu tố nhãn/mô hình '{sfx}' tại '{path}.{key}'!"
                    )

            if k_lower == "sample_id":
                assert_neutral_sample_id(value)

            assert_no_label_leak(value, path=f"{path}.{key}", is_main_context=is_main_context)
    elif isinstance(data, (list, tuple)):
        for idx, item in enumerate(data):
            assert_no_label_leak(item, path=f"{path}[{idx}]", is_main_context=is_main_context)


class _SafeContentExtractor(HTMLParser):
    """Bộ bóc tách văn bản an toàn và cấu trúc DOM tóm tắt, loại bỏ script/iframe/event/style."""

    def __init__(self, page_url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.page_url = page_url
        self.title: str = ""
        self._in_title = False
        self._text_chunks: List[str] = []
        self._suppress_depth = 0
        self.forms_count = 0
        self.inputs_count = 0
        self.password_inputs_count = 0
        self.has_login_form = False
        self.buttons_count = 0
        self.external_links_count = 0

        parsed_url = urlparse(page_url)
        self.page_domain = parsed_url.hostname or ""

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        tag_lower = tag.lower()
        attr_dict = {k.lower(): v for k, v in attrs if k}

        # Bỏ qua hoàn toàn các khối script, style, iframe, noscript, svg, object, embed
        if tag_lower in {"script", "style", "iframe", "noscript", "svg", "object", "embed"}:
            self._suppress_depth += 1
            return

        if self._suppress_depth > 0:
            return

        if tag_lower == "title":
            self._in_title = True
        elif tag_lower == "form":
            self.forms_count += 1
        elif tag_lower == "input":
            self.inputs_count += 1
            itype = (attr_dict.get("type") or "text").lower()
            if itype == "password":
                self.password_inputs_count += 1
                self.has_login_form = True
        elif tag_lower in {"button"}:
            self.buttons_count += 1
        elif tag_lower == "a":
            href = attr_dict.get("href")
            if href:
                try:
                    full_url = urljoin(self.page_url, href)
                    parsed_href = urlparse(full_url)
                    if parsed_href.hostname and parsed_href.hostname != self.page_domain:
                        self.external_links_count += 1
                except Exception:
                    pass

    def handle_endtag(self, tag: str) -> None:
        tag_lower = tag.lower()
        if tag_lower in {"script", "style", "iframe", "noscript", "svg", "object", "embed"}:
            if self._suppress_depth > 0:
                self._suppress_depth -= 1
            return

        if tag_lower == "title":
            self._in_title = False

    def handle_data(self, data: str) -> None:
        if self._suppress_depth > 0:
            return
        cleaned = data.strip()
        if not cleaned:
            return
        if self._in_title:
            self.title += " " + cleaned
        else:
            self._text_chunks.append(cleaned)

    def get_clean_text(self) -> str:
        raw_text = " ".join(self._text_chunks)
        return re.sub(r"\s+", " ", raw_text).strip()

    def get_structure_summary(self) -> Dict[str, Any]:
        return {
            "title": self.title.strip(),
            "forms": self.forms_count,
            "inputs": self.inputs_count,
            "password_inputs": self.password_inputs_count,
            "has_login_form": self.has_login_form,
            "buttons": self.buttons_count,
            "external_links": self.external_links_count,
        }


def extract_safe_view_content(html_content: str | None, page_url: str, *, max_html_characters: int = 1_000_000) -> Tuple[str, Dict[str, Any]]:
    """Trích xuất văn bản an toàn và cấu trúc DOM tóm tắt từ nội dung HTML đã cho.

    Không thực thi JavaScript, không nạp mạng, loại bỏ mọi thẻ nguy hiểm.
    """
    if not html_content:
        return "", {
            "title": "",
            "forms": 0,
            "inputs": 0,
            "password_inputs": 0,
            "has_login_form": False,
            "buttons": 0,
            "external_links": 0,
        }

    pre_cleaned = clean_html(html_content, page_url, max_characters=max_html_characters)
    parser = _SafeContentExtractor(page_url)
    parser.feed(pre_cleaned)
    parser.close()
    return parser.get_clean_text(), parser.get_structure_summary()


@dataclass(frozen=True, slots=True)
class BlindSample:
    """Mẫu dữ liệu mù an toàn trình bày cho đánh giá viên A và B."""
    sample_id: str
    url: str
    page_text: str
    structure_summary: Dict[str, Any]
    random_subset: bool = True
    codebook_version: str = "1.0.0"
    translated_text: str | None = None
    translation_source_language: str | None = None
    translation_tool: str | None = None
    translation_tool_version: str | None = None

    def to_dict(self) -> Dict[str, Any]:
        if self.translated_text is None and any(value is not None for value in (
            self.translation_source_language, self.translation_tool, self.translation_tool_version,
        )):
            raise ValueError("LỖI BẢN DỊCH: Có metadata dịch nhưng không có translated_text.")
        d = {
            "sample_id": self.sample_id,
            "url": self.url,
            "page_text": self.page_text,
            "structure_summary": self.structure_summary,
            "random_subset": self.random_subset,
            "codebook_version": self.codebook_version,
        }
        if self.translated_text is not None:
            d.update({
                "translation_provided": True,
                "translated_text": self.translated_text,
                "translation_source_language": self.translation_source_language,
                "translation_tool": self.translation_tool,
                "translation_tool_version": self.translation_tool_version,
                "translation_sha256": hashlib.sha256(self.translated_text.encode("utf-8")).hexdigest(),
            })
        elif self.codebook_version.lstrip("v").startswith(("1.1.", "1.2.")):
            d["translation_provided"] = False
        assert_no_label_leak(d)
        return d


def create_blind_sample(
    raw_sample: Dict[str, Any],
    sample_id: str | None = None,
    random_subset: bool = True,
    codebook_version: str = "1.0.0",
    translated_text: str | None = None,
    translation_source_language: str | None = None,
    translation_tool: str | None = None,
    translation_tool_version: str | None = None,
    max_html_characters: int = 2_000_000,
) -> BlindSample:
    """Tạo mẫu BlindSample an toàn từ bản ghi thô, loại bỏ triệt để mọi nhãn nguồn."""
    if translated_text is None and raw_sample.get("translated_text") is not None:
        raise ValueError("LỖI BẢN DỊCH: Phải bàn giao translated_text bằng tham số tường minh.")
    sid = sample_id or raw_sample.get("sample_id") or raw_sample.get("id") or str(raw_sample.get("row_idx", "SMP-001"))
    assert_neutral_sample_id(sid)

    url = raw_sample.get("url", "https://unknown.local/")
    try:
        norm_url = normalize_url(url)
    except Exception:
        norm_url = url

    html_content = raw_sample.get("html") or raw_sample.get("html_content")
    page_text = raw_sample["page_text"] if "page_text" in raw_sample else (raw_sample.get("text") or raw_sample.get("text_content"))

    if isinstance(raw_sample.get("structure_summary"), dict):
        raw_summary = raw_sample["structure_summary"]
        summary = {
            "title": str(raw_summary.get("title", "")).strip(),
            "forms": int(raw_summary.get("forms", 0)),
            "inputs": int(raw_summary.get("inputs", 0)),
            "password_inputs": int(raw_summary.get("password_inputs", 0)),
            "has_login_form": bool(raw_summary.get("has_login_form", int(raw_summary.get("password_inputs", 0)) > 0)),
            "buttons": int(raw_summary.get("buttons", 0)),
            "external_links": int(raw_summary.get("external_links", 0)),
        }
        if html_content and not page_text:
            extracted_text, _ = extract_safe_view_content(html_content, norm_url, max_html_characters=max_html_characters)
        else:
            extracted_text = re.sub(r"\s+", " ", str(page_text or "")).strip()
    elif html_content:
        extracted_text, summary = extract_safe_view_content(html_content, norm_url, max_html_characters=max_html_characters)
        if not extracted_text and page_text:
            extracted_text = re.sub(r"\s+", " ", str(page_text)).strip()
    else:
        extracted_text = re.sub(r"\s+", " ", str(page_text or "")).strip()
        summary = {
            "title": "",
            "forms": int(raw_sample.get("forms", 0)),
            "inputs": int(raw_sample.get("inputs", 0)),
            "password_inputs": int(raw_sample.get("password_inputs", 0)),
            "has_login_form": int(raw_sample.get("password_inputs", 0)) > 0,
            "buttons": 0,
            "external_links": 0,
        }

    is_random = raw_sample.get("random_subset", random_subset)
    cb_ver = raw_sample.get("codebook_version", codebook_version)

    blind = BlindSample(
        sample_id=str(sid),
        url=norm_url,
        page_text=extracted_text,
        structure_summary=summary,
        random_subset=bool(is_random),
        codebook_version=str(cb_ver),
        translated_text=translated_text,
        translation_source_language=translation_source_language,
        translation_tool=translation_tool,
        translation_tool_version=translation_tool_version,
    )
    assert_no_label_leak(blind.to_dict())
    return blind


def compute_sample_content_hash(sample: Any) -> str:
    """Tính mã băm toàn vẹn SHA-256 nội dung của một mẫu mà người gán nhãn nhìn thấy.

    Quy chuẩn ARS & Safety:
    Bao gồm toàn bộ các thành phần hiển thị thực tế cho annotator:
    - URL của trang (url)
    - Toàn bộ văn bản đã làm sạch an toàn (page_text)
    - Tóm tắt cấu trúc DOM (structure_summary), tuần tự hóa chuẩn canonical JSON
      với các khóa được sắp xếp (sort_keys=True, separators=(',', ':')).

    Hàm này được dùng chung thống nhất cho:
    1. Lưu trữ bản ghi gán nhãn (AnnotationRecord.sample_content_hash)
    2. Kiểm tra tính toàn vẹn khi tiếp tục phiên làm việc (Resume CLI)
    3. Đối soát khớp nội dung từng cặp mẫu giữa A và B trước khi tính Cohen's Kappa.
    """
    if hasattr(sample, "to_dict"):
        sample_dict = sample.to_dict()
    elif isinstance(sample, dict):
        sample_dict = sample
    else:
        sample_dict = {
            "url": getattr(sample, "url", ""),
            "page_text": getattr(sample, "page_text", ""),
            "structure_summary": getattr(sample, "structure_summary", None),
        }

    url_str = str(sample_dict.get("url") or "")
    text_str = str(sample_dict.get("page_text") or "")
    summary = sample_dict.get("structure_summary")
    if isinstance(summary, dict):
        summary_repr = json.dumps(summary, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    elif summary is not None:
        summary_repr = str(summary)
    else:
        summary_repr = ""

    payload = f"{url_str}\0{text_str}\0{summary_repr}".encode("utf-8")
    if sample_dict.get("translation_provided") is True:
        translation = {key: sample_dict.get(key) for key in TRANSLATION_FIELDS}
        payload += b"\0" + json.dumps(translation, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass(frozen=True, slots=True)
class AnnotationRecord:
    """Bản ghi gán nhãn độc lập chuẩn hóa theo đúng docs/CODEBOOK_V1.md."""
    annotator_id: str
    sample_id: str
    pass_id: int
    class_label: str
    primary_org_status: str
    catalog_status: str | None
    observed_service: str
    org_targets: List[str]
    primary_org: str
    identity_role: str
    domain_role: str
    evidence_note: str
    seconds_spent: float
    random_subset: Optional[bool] = None
    difficult_case: bool = False
    codebook_version: str = "1.0.0"
    is_dry_run: bool = False
    is_synthetic: bool = False
    dataset_id: str = ""
    dataset_hash: str = ""
    codebook_hash: str = ""
    sampling_plan_version: str = ""
    sample_content_hash: str = ""
    timestamp_utc: str = ""
    pause_count: int = 0
    paused_seconds: float = 0.0
    org_evidence: List[Dict[str, str]] | None = None
    primary_phishing_type: str | None = None
    hard_benign_type: str | None = None
    confidence: str | None = None
    blind_contract_version: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        result = {
            "annotator_id": self.annotator_id,
            "sample_id": self.sample_id,
            "pass_id": self.pass_id,
            "class_label": self.class_label,
            "primary_org_status": self.primary_org_status,
            "catalog_status": self.catalog_status,
            "observed_service": self.observed_service,
            "org_targets": list(self.org_targets),
            "primary_org": self.primary_org,
            "identity_role": self.identity_role,
            "domain_role": self.domain_role,
            "evidence_note": self.evidence_note,
            "seconds_spent": round(float(self.seconds_spent), 2),
            "pause_count": int(self.pause_count),
            "paused_seconds": round(float(self.paused_seconds), 2),
            "difficult_case": bool(self.difficult_case),
            "codebook_version": self.codebook_version,
            "is_dry_run": bool(self.is_dry_run),
            "is_synthetic": bool(self.is_synthetic),
            "dataset_id": self.dataset_id,
            "dataset_hash": self.dataset_hash,
            "codebook_hash": self.codebook_hash,
            "sampling_plan_version": self.sampling_plan_version,
            "sample_content_hash": self.sample_content_hash,
            "timestamp_utc": self.timestamp_utc or datetime.now(timezone.utc).isoformat(),
        }
        if self.blind_contract_version == BLIND_CONTRACT_VERSION_V1_2_0:
            result["blind_contract_version"] = BLIND_CONTRACT_VERSION_V1_2_0
        else:
            if self.random_subset is not None:
                result["random_subset"] = bool(self.random_subset)
            else:
                result["random_subset"] = False

        if self.codebook_version.lstrip("v").startswith(("1.1.", "1.2.")):
            result.update({
                "org_evidence": self.org_evidence or [],
                "primary_phishing_type": self.primary_phishing_type,
                "hard_benign_type": self.hard_benign_type,
                "confidence": self.confidence,
            })
        return result


def validate_annotation_record(
    data: Dict[str, Any],
    *,
    catalog_org_ids: Set[str] | None = None,
    strict_identified_org_guard: bool = False,
    structure_summary: Mapping[str, Any] | None = None,
) -> AnnotationRecord:
    """Xác thực và nạp bản ghi gán nhãn theo đúng các ràng buộc trong CODEBOOK_V1."""
    contract_ver = data.get("blind_contract_version")
    sample_id_str = str(data.get("sample_id", "")).strip()
    is_blind_main_id = bool(re.match(r"^BLIND-[a-f0-9]{8}$", sample_id_str))

    # Chặn hạ cấp Main xuống legacy: nếu mang ID Main BLIND-xxxxxxxx thì bắt buộc phải là 1.2.0
    if is_blind_main_id and contract_ver != BLIND_CONTRACT_VERSION_V1_2_0:
        raise ValueError(
            f"LỖI HỢP ĐỒNG MAIN: Mẫu '{sample_id_str}' mang định dạng Main BLIND-xxxxxxxx "
            f"nhưng có blind_contract_version={contract_ver!r}. "
            f"Cấm hạ cấp bản ghi Main xuống legacy bằng cách xóa hoặc đổi phiên bản hợp đồng!"
        )

    if contract_ver == BLIND_CONTRACT_VERSION_V1_2_0 and not is_blind_main_id:
        raise ValueError(
            f"LỖI HỢP ĐỒNG MAIN: Bản ghi khai báo blind_contract_version='{BLIND_CONTRACT_VERSION_V1_2_0}' "
            f"nhưng sample_id='{sample_id_str}' không đúng định dạng trung tính BLIND-xxxxxxxx!"
        )

    is_main_120 = (contract_ver == BLIND_CONTRACT_VERSION_V1_2_0)

    if is_main_120:
        if "random_subset" in data:
            raise ValueError("LỖI BẢN GHI MAIN 1.2.0: Trường 'random_subset' bị cấm tuyệt đối trong bản ghi Main 1.2.0!")
        
        # Bắt buộc các trường provenance trong Main 1.2.0 không được None hoặc chuỗi rỗng
        provenance_fields = (
            "dataset_id",
            "dataset_hash",
            "codebook_hash",
            "sample_content_hash",
            "sampling_plan_version",
            "timestamp_utc",
        )
        for pf in provenance_fields:
            pval = data.get(pf)
            if pval is None or not isinstance(pval, str) or not pval.strip():
                raise ValueError(
                    f"LỖI PROVENANCE MAIN 1.2.0: Bản ghi Main thiếu hoặc có trường provenance '{pf}' rỗng ({pval!r})!"
                )

        # Kiểm tra timestamp_utc chuẩn ISO 8601 có timezone
        ts_val = data.get("timestamp_utc")
        try:
            dt = datetime.fromisoformat(ts_val.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                raise ValueError("thiếu thông tin timezone")
        except Exception as e:
            raise ValueError(f"LỖI PROVENANCE MAIN 1.2.0: timestamp_utc={ts_val!r} không đúng định dạng ISO 8601 có timezone: {e}")

        # Kiểm tra định dạng hash SHA-256 (64 hex lowercase)
        for hf in ("dataset_hash", "codebook_hash", "sample_content_hash"):
            hval = data.get(hf)
            if not isinstance(hval, str) or not re.match(r"^[a-f0-9]{64}$", hval.lower()):
                raise ValueError(
                    f"LỖI PROVENANCE MAIN 1.2.0: Trường hash '{hf}'={hval!r} không đúng định dạng SHA-256 (64 hex lowercase)!"
                )

        required_keys = {
            "annotator_id", "sample_id", "pass_id", "class_label", "primary_org_status",
            "catalog_status", "observed_service", "org_targets", "primary_org",
            "identity_role", "domain_role", "evidence_note", "seconds_spent",
            "difficult_case",
        }
    else:
        required_keys = {
            "annotator_id", "sample_id", "pass_id", "class_label", "primary_org_status",
            "catalog_status", "observed_service", "org_targets", "primary_org",
            "identity_role", "domain_role", "evidence_note", "seconds_spent",
            "random_subset", "difficult_case",
        }
    missing = required_keys - set(data.keys())
    if missing:
        raise ValueError(f"Bản ghi gán nhãn thiếu các trường bắt buộc: {sorted(list(missing))}")

    class_label = data["class_label"]
    if class_label not in VALID_CLASS_LABELS:
        raise ValueError(f"class_label '{class_label}' không hợp lệ. Phải thuộc: {sorted(list(VALID_CLASS_LABELS))}")

    primary_org_status = data["primary_org_status"]
    if primary_org_status not in VALID_PRIMARY_ORG_STATUSES:
        raise ValueError(f"primary_org_status '{primary_org_status}' không hợp lệ. Phải thuộc: {sorted(list(VALID_PRIMARY_ORG_STATUSES))}")

    cb_ver_norm = str(data.get("codebook_version") or "").lstrip("v")
    v11 = cb_ver_norm.startswith(("1.1.", "1.2."))
    v12 = cb_ver_norm.startswith("1.2.")
    catalog_status = data["catalog_status"]
    if catalog_status not in VALID_CATALOG_STATUSES and not (v11 and catalog_status is None and primary_org_status == "multi_target"):
        raise ValueError(f"catalog_status '{catalog_status}' không hợp lệ. Phải thuộc: {sorted(list(VALID_CATALOG_STATUSES))}")

    identity_role = data["identity_role"]
    if identity_role not in VALID_IDENTITY_ROLES:
        raise ValueError(f"identity_role '{identity_role}' không hợp lệ. Phải thuộc: {sorted(list(VALID_IDENTITY_ROLES))}")

    domain_role = data["domain_role"]
    if domain_role not in VALID_DOMAIN_ROLES:
        raise ValueError(f"domain_role '{domain_role}' không hợp lệ. Phải thuộc: {sorted(list(VALID_DOMAIN_ROLES))}")

    # Kiểm tra seconds_spent fail-closed
    raw_seconds_spent = data.get("seconds_spent")
    if type(raw_seconds_spent) is bool or not isinstance(raw_seconds_spent, (int, float)):
        raise TypeError(f"Thời gian thao tác seconds_spent={raw_seconds_spent!r} phải là số thực hoặc nguyên, không được là boolean.")
    seconds_spent = float(raw_seconds_spent)
    if not math.isfinite(seconds_spent):
        raise ValueError(f"Thời gian thao tác seconds_spent={seconds_spent} phải là số hữu hạn.")
    if seconds_spent < 0.0:
        raise ValueError(f"Thời gian thao tác seconds_spent={seconds_spent} không được âm.")

    # Kiểm tra pause_count fail-closed
    if v11 and "pause_count" not in data:
        raise ValueError("Codebook v1.1 yêu cầu trường pause_count bắt buộc.")
    if "pause_count" in data:
        raw_pause_count = data["pause_count"]
        if type(raw_pause_count) is bool:
            raise TypeError(f"Số lần tạm dừng pause_count={raw_pause_count!r} không được là boolean.")
        if type(raw_pause_count) is not int:
            raise TypeError(f"Số lần tạm dừng pause_count={raw_pause_count!r} phải là số nguyên int, không được là float hay kiểu khác.")
        if raw_pause_count < 0:
            raise ValueError(f"Số lần tạm dừng pause_count={raw_pause_count} không được âm.")
        pause_count = raw_pause_count
    else:
        pause_count = 0

    # Kiểm tra paused_seconds fail-closed
    if v11 and "paused_seconds" not in data:
        raise ValueError("Codebook v1.1 yêu cầu trường paused_seconds bắt buộc.")
    if "paused_seconds" in data:
        raw_paused_seconds = data["paused_seconds"]
        if type(raw_paused_seconds) is bool:
            raise TypeError(f"Thời gian tạm dừng paused_seconds={raw_paused_seconds!r} không được là boolean.")
        if not isinstance(raw_paused_seconds, (int, float)):
            raise TypeError(f"Thời gian tạm dừng paused_seconds={raw_paused_seconds!r} phải là số thực hoặc nguyên.")
        paused_seconds = float(raw_paused_seconds)
        if not math.isfinite(paused_seconds):
            raise ValueError(f"Thời gian tạm dừng paused_seconds={raw_paused_seconds!r} phải là số hữu hạn.")
        if paused_seconds < 0.0:
            raise ValueError(f"Thời gian tạm dừng paused_seconds={raw_paused_seconds!r} không được âm.")
    else:
        paused_seconds = 0.0

    org_targets = data["org_targets"]
    if not isinstance(org_targets, list):
        raise TypeError("org_targets phải là danh sách (list) các chuỗi tổ chức.")

    org_evidence = data.get("org_evidence")
    phishing_type = data.get("primary_phishing_type")
    hard_benign_type = data.get("hard_benign_type")
    confidence = data.get("confidence")
    if v11:
        if type(data["pass_id"]) is not int or data["pass_id"] < 1:
            raise ValueError("Codebook v1.1 yêu cầu pass_id là số nguyên dương.")
        if not is_main_120:
            if type(data["random_subset"]) is not bool or type(data["difficult_case"]) is not bool:
                raise ValueError("Codebook v1.1 yêu cầu random_subset và difficult_case là boolean.")
        else:
            if type(data["difficult_case"]) is not bool:
                raise ValueError("Main 1.2.0 yêu cầu difficult_case là boolean.")
        if not math.isfinite(seconds_spent) or not str(data["evidence_note"]).strip():
            raise ValueError("Codebook v1.1 yêu cầu thời gian hữu hạn và ghi chú bằng chứng không rỗng.")
        if not isinstance(org_evidence, list):
            raise ValueError("Codebook v1.1 yêu cầu org_evidence là danh sách.")
        if any(not isinstance(x, str) for x in org_targets):
            raise ValueError("Codebook v1.1 yêu cầu org_targets là các mã chuỗi.")
        selected = [x.strip() for x in org_targets]
        if any(not x for x in selected) or len(selected) != len(set(selected)):
            raise ValueError("Codebook v1.1 yêu cầu org_targets không rỗng/trùng mã.")
        if v12:
            v12_blocking, _ = evaluate_v12_section9_checks(data, structure_summary=structure_summary)
            if v12_blocking:
                raise ValueError(v12_blocking[0])
        if primary_org_status == "identified":
            if len(selected) != 1 or selected[0] != str(data["primary_org"]).strip():
                raise ValueError("Codebook v1.1: identified phải có đúng một org_target khớp primary_org.")
            if strict_identified_org_guard:
                norm_porg = str(data["primary_org"]).strip().casefold()
                if norm_porg in FORBIDDEN_IDENTIFIED_ORG_CODES or any(x.casefold() in FORBIDDEN_IDENTIFIED_ORG_CODES for x in selected):
                    raise ValueError(
                        "Đợt 2 (Phụ lục v1.1): Khi primary_org_status='identified', cấm nhập 'unknown' hoặc placeholder cho primary_org/org_targets."
                    )
        elif primary_org_status == "multi_target":
            if len(selected) < 2 or str(data["primary_org"]).strip() not in {"unknown", ""}:
                raise ValueError("Codebook v1.1: multi_target phải có từ hai mục tiêu và không có primary_org đơn trị.")
            if strict_identified_org_guard and any(x.casefold() in FORBIDDEN_IDENTIFIED_ORG_CODES for x in selected):
                raise ValueError(
                    "Đợt 2 (Phụ lục v1.1): Các mã trong org_targets của multi_target không được chứa placeholder ('unknown', 'none', ...)."
                )
        elif selected or str(data["primary_org"]).strip() != primary_org_status or catalog_status != "unresolved":
            raise ValueError("Codebook v1.1: unknown/no_clear_target cần mã tương ứng, không có mục tiêu và catalog_status=unresolved.")
        if not v12 and (primary_org_status in {"identified", "multi_target"}) != (identity_role == "identity_claim"):
            raise ValueError("Codebook v1.1: identity_role phải phù hợp trạng thái nhận diện tổ chức.")
        evidence_ids = []
        for entry in org_evidence:
            if not isinstance(entry, dict) or set(entry) != {"org_id", "evidence_basis", "evidence_quote"}:
                raise ValueError("Codebook v1.1: org_evidence phải chứa org_id, evidence_basis, evidence_quote.")
            org_id = entry["org_id"]
            basis = entry["evidence_basis"]
            quote = entry["evidence_quote"]
            valid_org_id = is_valid_v12_org_id(org_id) if v12 else (
                isinstance(org_id, str) and bool(re.fullmatch(r"[a-z][a-z0-9_]*", org_id))
            )
            if not valid_org_id or basis not in VALID_EVIDENCE_BASES or not isinstance(quote, str):
                raise ValueError("Codebook v1.1: org_evidence có mã/căn cứ/trích dẫn không hợp lệ.")
            if basis in {"heading", "body", "logo_with_text"} and not quote.strip():
                raise ValueError("Codebook v1.1: căn cứ văn bản/logo cần trích dẫn.")
            evidence_ids.append(org_id)
        if set(evidence_ids) != set(selected) or len(evidence_ids) != len(selected):
            raise ValueError("Codebook v1.1: mỗi org_target cần đúng một org_evidence.")
        if catalog_org_ids is None:
            dictionary_path = Path(__file__).resolve().parents[3] / "configs" / "dictionary_v1.json"
            dictionary = json.loads(dictionary_path.read_text(encoding="utf-8"))
            if dictionary.get("status") != "locked":
                raise ValueError("Codebook v1.1 yêu cầu từ điển tổ chức đã khóa.")
            catalog_org_ids = {org["org_id"] for org in dictionary["organizations"]}
        expected_catalog = derive_catalog_status(primary_org_status, str(data["primary_org"]), selected, catalog_org_ids)
        if catalog_status != expected_catalog:
            raise ValueError("Codebook v1.1: catalog_status phải suy ra từ mã tổ chức và từ điển đã khóa.")
        if confidence not in VALID_CONFIDENCE:
            raise ValueError("Codebook v1.1 yêu cầu confidence low/medium/high.")
        if class_label == "phishing":
            if phishing_type not in VALID_PHISHING_TYPES or hard_benign_type is not None:
                raise ValueError("Codebook v1.1: phishing cần primary_phishing_type hợp lệ và không có hard_benign_type.")
        elif phishing_type is not None or (hard_benign_type is not None and (class_label != "benign" or hard_benign_type not in VALID_HARD_BENIGN_TYPES)):
            raise ValueError("Codebook v1.1: loại phishing/hard benign không phù hợp nhãn lớp.")

    if is_main_120:
        timestamp = str(data["timestamp_utc"]).strip()
    else:
        timestamp = data.get("timestamp_utc") or datetime.now(timezone.utc).isoformat()
    is_dry = bool(data.get("is_dry_run", False))
    is_synth = bool(data.get("is_synthetic", False))
    ds_id = str(data.get("dataset_id", ""))
    ds_hash = str(data.get("dataset_hash", ""))
    cb_hash = str(data.get("codebook_hash", ""))
    plan_ver = str(data.get("sampling_plan_version", ""))
    sample_hash = str(data.get("sample_content_hash", ""))

    return AnnotationRecord(
        annotator_id=str(data["annotator_id"]),
        sample_id=str(data["sample_id"]),
        pass_id=int(data["pass_id"]),
        class_label=str(class_label),
        primary_org_status=str(primary_org_status),
        catalog_status=catalog_status,
        observed_service=str(data["observed_service"]),
        org_targets=[str(x) for x in org_targets],
        primary_org=str(data["primary_org"]),
        identity_role=str(identity_role),
        domain_role=str(domain_role),
        evidence_note=str(data["evidence_note"]),
        seconds_spent=seconds_spent,
        pause_count=pause_count,
        paused_seconds=paused_seconds,
        random_subset=bool(data["random_subset"]) if not is_main_120 else None,
        difficult_case=bool(data["difficult_case"]),
        codebook_version=str(data.get("codebook_version", "1.0.0")),
        is_dry_run=is_dry,
        is_synthetic=is_synth,
        dataset_id=ds_id,
        dataset_hash=ds_hash,
        codebook_hash=cb_hash,
        sampling_plan_version=plan_ver,
        sample_content_hash=sample_hash,
        timestamp_utc=str(timestamp),
        org_evidence=org_evidence,
        primary_phishing_type=phishing_type,
        hard_benign_type=hard_benign_type,
        confidence=confidence,
        blind_contract_version=BLIND_CONTRACT_VERSION_V1_2_0 if is_main_120 else None,
    )


def export_blind_view(
    samples: Sequence[BlindSample | Dict[str, Any]],
    output_path: Path | str,
    *,
    version: str = "1.0.0",
    dataset_id: str = "BLIND-VIEW-V1",
    dataset_type: str = "blind_view",
    is_synthetic: bool = False,
    purpose: str = "Gói dữ liệu Blind View phục vụ gán nhãn mù độc lập (Task LABEL-01)",
    description: str = "",
    sampling_plan_version: str | None = None,
    max_html_characters: int = 2_000_000,
) -> Dict[str, Any]:
    """Xuất danh sách mẫu thành gói JSON Blind View an toàn cho A và B."""
    out_file = Path(output_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)

    clean_samples: List[Dict[str, Any]] = []
    for item in samples:
        if isinstance(item, BlindSample):
            clean_samples.append(item.to_dict())
        elif isinstance(item, dict):
            if "page_text" in item and "structure_summary" in item:
                assert_no_label_leak(item)
                clean_samples.append(dict(item))
                continue
            if item.get("translation_provided") is True and item.get("translated_text") is None:
                raise ValueError("LỖI BẢN DỊCH: translation_provided=true nhưng thiếu translated_text.")
            if item.get("translation_provided") is False and item.get("translated_text") is not None:
                raise ValueError("LỖI BẢN DỊCH: translation_provided=false nhưng có translated_text.")
            if "translation_sha256" in item and item.get("translated_text") is not None:
                actual_hash = hashlib.sha256(str(item["translated_text"]).encode("utf-8")).hexdigest()
                if item["translation_sha256"] != actual_hash:
                    raise ValueError("LỖI BẢN DỊCH: translation_sha256 không khớp nội dung.")
            blind = create_blind_sample(
                item,
                translated_text=item.get("translated_text"),
                translation_source_language=item.get("translation_source_language"),
                translation_tool=item.get("translation_tool"),
                translation_tool_version=item.get("translation_tool_version"),
                max_html_characters=max_html_characters,
            )
            clean_samples.append(blind.to_dict())
        else:
            raise TypeError(f"Mẫu không hợp lệ: kiểu {type(item)}")

    payload = {
        "version": version,
        "dataset_id": dataset_id,
        "dataset_type": dataset_type,
        "is_synthetic": is_synthetic,
        "purpose": purpose,
        "description": description or purpose,
        "created_at_utc": datetime.now(timezone.utc).isoformat(),
        "total_samples": len(clean_samples),
        "samples": clean_samples,
    }
    if sampling_plan_version:
        payload["sampling_plan_version"] = sampling_plan_version
    assert_no_label_leak(payload)

    with open(out_file, "w", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)
        f.write("\n")

    return payload
