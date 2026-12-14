"""Khóa kỹ thuật docs/CODEBOOK_V1_2.md từ docs/CODEBOOK_V1_2_DRAFT.md đã được Lead D duyệt.

Bảo toàn nguyên văn phần quy tắc (§0–§12) của bản dự thảo đã duyệt và ghi file bằng LF.
"""

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DRAFT_PATH = ROOT / "docs" / "CODEBOOK_V1_2_DRAFT.md"
LOCKED_PATH = ROOT / "docs" / "CODEBOOK_V1_2.md"
EXPECTED_DRAFT_SHA256 = "81ad294b57fda221edf3505c9f6a9e7c084c01e8444d4d2d4c627fd8aa69839f"


def build_locked_codebook_v1_2() -> tuple[Path, int, str]:
    draft_bytes = DRAFT_PATH.read_bytes()
    draft_sha = hashlib.sha256(draft_bytes).hexdigest()
    if draft_sha != EXPECTED_DRAFT_SHA256:
        raise ValueError(
            f"SHA-256 của {DRAFT_PATH} không khớp bản đã duyệt: {draft_sha} != {EXPECTED_DRAFT_SHA256}"
        )

    draft_text = draft_bytes.decode("utf-8")
    marker = "- **Kế thừa:**"
    idx = draft_text.find(marker)
    if idx < 0:
        raise ValueError(f"Không tìm thấy '{marker}' trong {DRAFT_PATH}")

    # Bảo toàn nguyên văn từng byte từ '- **Kế thừa:**' tới hết §12
    approved_tail = draft_text[idx:]
    locked_header = (
        "# CODEBOOK GÁN NHÃN TẬP DỮ LIỆU PHISHING (NCKH_2)\n\n"
        "**Phiên bản:** 1.2.0\n"
        "**Trạng thái:** locked (Khóa kỹ thuật từ `docs/CODEBOOK_V1_2_DRAFT.md` SHA-256 "
        f"`{EXPECTED_DRAFT_SHA256}`; chưa áp dụng cho Đợt 2; chỉ hiệu lực cho đợt tiếp theo theo §10)\n"
        f"**Nguồn bản duyệt:** `docs/CODEBOOK_V1_2_DRAFT.md` (SHA-256 `{EXPECTED_DRAFT_SHA256}`; "
        "Lead D duyệt ngày 14/12/2026)\n\n"
        "---\n\n"
    )
    locked_text = locked_header + approved_tail
    if not locked_text.endswith("\n"):
        locked_text += "\n"

    locked_bytes = locked_text.replace("\r\n", "\n").encode("utf-8")
    LOCKED_PATH.write_bytes(locked_bytes)
    locked_sha = hashlib.sha256(locked_bytes).hexdigest()
    return LOCKED_PATH, len(locked_bytes), locked_sha


if __name__ == "__main__":
    path, size, sha = build_locked_codebook_v1_2()
    print(f"LOCKED_PATH={path}")
    print(f"BYTES={size}")
    print(f"SHA256={sha}")
