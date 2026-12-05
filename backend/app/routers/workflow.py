"""复核凭据与报告签发工作台接口。

这些接口把「人工复核签字凭据」和「报告采用凭据核对」显式暴露给工作台：
- GET  /api/review/{id}/credentials        回查全部签字版本、撤回与重送记录
- POST /api/review/{id}/correct            补充新证据/更正意见，重新打开签字
- GET  /api/report/{id}/credential-check   只读核对报告采用的凭据与实际签字
- POST /api/report/{id}/adopt             报告采用/续办更新一份复核凭据
- POST /api/report/{id}/verify             全量核对并留痕（续办核对）
- POST /api/report/{id}/recheck           重开复核后逐项重新核对
- POST /api/report/{id}/reopen            整份草稿重开复核
- POST /api/report/{id}/issue             按采用凭据核对后签发
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.schemas import (
    ActionResult,
    AdoptCredentialPayload,
    CorrectPayload,
    RecheckPayload,
)
from app.services import service_for

router = APIRouter(prefix="/api", tags=["复核凭据与报告签发"])


def _review_service():
    service = service_for("review")
    if service is None:  # pragma: no cover - 注册表固定包含 review
        raise HTTPException(status_code=404, detail="未知业务模块：review")
    return service


def _report_service():
    service = service_for("report")
    if service is None:  # pragma: no cover - 注册表固定包含 report
        raise HTTPException(status_code=404, detail="未知业务模块：report")
    return service


@router.get("/review/{entry_id}/credentials")
def review_credentials(entry_id: int) -> dict[str, Any]:
    payload, message = _review_service().credential_history(entry_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=message)
    return payload


@router.post("/review/{entry_id}/correct", response_model=ActionResult)
def correct_review(entry_id: int, payload: CorrectPayload) -> ActionResult:
    entry, message = _review_service().supplement_evidence(
        entry_id, payload.values, payload.remark
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/report/{entry_id}/credential-check")
def report_credential_check(entry_id: int) -> dict[str, Any]:
    payload, message = _report_service().credential_check(entry_id)
    if payload is None:
        raise HTTPException(status_code=404, detail=message)
    return payload


@router.post("/report/{entry_id}/adopt", response_model=ActionResult)
def adopt_report_credential(entry_id: int, payload: AdoptCredentialPayload) -> ActionResult:
    entry, message = _report_service().adopt_credential(
        entry_id,
        review_id=payload.review_id,
        code=payload.凭据编号,
        ref_code=payload.复核编号,
        party=payload.意见方,
        remark=payload.remark,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/report/{entry_id}/verify", response_model=ActionResult)
def verify_report_credentials(entry_id: int) -> ActionResult:
    entry, message = _report_service().verify_credentials(entry_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/report/{entry_id}/recheck", response_model=ActionResult)
def recheck_report_credential(entry_id: int, payload: RecheckPayload) -> ActionResult:
    entry, message = _report_service().recheck_adoption(
        entry_id,
        review_id=payload.review_id,
        party=payload.意见方,
        remark=payload.remark,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/report/{entry_id}/reopen", response_model=ActionResult)
def reopen_report_review(entry_id: int, payload: RecheckPayload | None = None) -> ActionResult:
    remark = payload.remark if payload is not None else None
    entry, message = _report_service().reopen_review(entry_id, remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/report/{entry_id}/issue", response_model=ActionResult)
def issue_report(entry_id: int, payload: RecheckPayload | None = None) -> ActionResult:
    remark = payload.remark if payload is not None else None
    entry, message = _report_service().issue_report(entry_id, remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
