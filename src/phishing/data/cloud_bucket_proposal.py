"""Đề xuất quy tắc phân loại public cloud storage buckets cho Codebook V1.2 (chờ Lead D duyệt riêng).

Không sửa `configs/dictionary_v1.json` hoặc `src/phishing/data/grouping.py` trước khi Lead D duyệt.
"""

from __future__ import annotations

import re
from typing import Any, Dict
from urllib.parse import urlparse

_R2_PUB_RE = re.compile(r"^(pub-[a-f0-9]{32})\.r2\.dev$")
_R2_ACCT_RE = re.compile(r"^([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])\.([a-f0-9]{32})\.r2\.dev$")
_S3_VHOST_RE = re.compile(r"^([a-z0-9][a-z0-9.-]{1,61}[a-z0-9])\.s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com$")
_S3_PATH_HOST_RE = re.compile(r"^s3(?:[.-][a-z0-9-]+)?\.amazonaws\.com$")
_GCS_VHOST_RE = re.compile(r"^([a-z0-9][a-z0-9._-]{1,61}[a-z0-9])\.storage\.googleapis\.com$")
_AZURE_BLOB_RE = re.compile(r"^([a-z0-9]{3,24})\.blob\.core\.windows\.net$")
_AZURE_WEB_RE = re.compile(r"^([a-z0-9]{3,24})\.z[0-9]+\.web\.core\.windows\.net$")
_GCS_RESERVED_PREFIXES = frozenset({"storage", "upload", "download", "batch"})


def classify_public_cloud_bucket_url(url: str) -> Dict[str, Any]:
    """Đánh giá URL bucket công khai cho đề xuất bổ sung `user_content_hosting` (chưa kích hoạt chính thức)."""
    parsed = urlparse(str(url or "").strip())
    host = (parsed.hostname or "").lower().rstrip(".")
    segments = [seg for seg in parsed.path.split("/") if seg]
    if not host:
        return {"domain_role": "unverified", "provider": None, "tenant_key": None, "reason": "missing_host"}

    if m := _R2_PUB_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "cloudflare_r2", "tenant_key": f"tenant:r2:{m.group(1)}", "reason": "r2_pub_bucket_subdomain"}
    if m := _R2_ACCT_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "cloudflare_r2", "tenant_key": f"tenant:r2:{m.group(2)}:{m.group(1)}", "reason": "r2_account_bucket_subdomain"}

    if m := _S3_VHOST_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "aws_s3", "tenant_key": f"tenant:s3:{m.group(1)}", "reason": "s3_virtual_hosted_bucket"}
    if _S3_PATH_HOST_RE.fullmatch(host) and segments:
        return {"domain_role": "user_content_hosting", "provider": "aws_s3", "tenant_key": f"tenant:s3:{segments[0]}", "reason": "s3_path_style_bucket"}

    if m := _GCS_VHOST_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "gcs", "tenant_key": f"tenant:gcs:{m.group(1)}", "reason": "gcs_virtual_hosted_bucket"}
    if host in {"storage.googleapis.com", "storage.cloud.google.com"} and segments and segments[0] not in _GCS_RESERVED_PREFIXES:
        return {"domain_role": "user_content_hosting", "provider": "gcs", "tenant_key": f"tenant:gcs:{segments[0]}", "reason": "gcs_path_style_bucket"}

    if m := _AZURE_BLOB_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "azure_blob", "tenant_key": f"tenant:azure_blob:{m.group(1)}", "reason": "azure_blob_storage_account"}
    if m := _AZURE_WEB_RE.fullmatch(host):
        return {"domain_role": "user_content_hosting", "provider": "azure_web", "tenant_key": f"tenant:azure_web:{m.group(1)}", "reason": "azure_static_web_account"}

    return {"domain_role": "unverified", "provider": None, "tenant_key": None, "reason": "unverified_or_missing_tenant_boundary"}
