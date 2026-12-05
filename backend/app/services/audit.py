"""复核凭据（人工签字）与报告签发快照共用的领域小工具。

凭据是不可变快照：复核确认时把当时的意见、等级、证据和签字人冻结成一份
「签字凭据」；撤回只把旧凭据标记为已撤回，不删除、不覆盖，因此旧签字和
报告先前的采用依据始终可以回查。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any


def now_text() -> str:
    """统一的本地时间文本，便于在 JSON 记录里直接展示与排序。"""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def credential_code(review_id: int, version: int) -> str:
    """复核签字凭据编号：绑定复核记录 id 与签字版本，全局可回查。"""
    return f"CR{int(review_id):04d}-V{int(version)}"


def issue_code(report_id: int, version: int) -> str:
    """报告签发版本编号。"""
    return f"BG{int(report_id):04d}-V{int(version)}"


def find_signature(review: dict[str, Any] | None, code: str | None) -> dict[str, Any] | None:
    """按凭据编号在复核记录的签字历史中找原始凭据（含已撤回版本）。"""
    if not review or not code:
        return None
    for signature in review.get("signatures") or []:
        if signature.get("凭据编号") == code:
            return signature
    return None


def active_signature(review: dict[str, Any] | None) -> dict[str, Any] | None:
    """返回当前仍有效的最新签字凭据；没有有效签字时返回 None。"""
    if not review:
        return None
    for signature in reversed(review.get("signatures") or []):
        if signature.get("状态") == "有效":
            return signature
    return find_signature(review, review.get("current_credential"))
