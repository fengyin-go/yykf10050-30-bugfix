"""审核报告领域服务：报告采用复核凭据、签发核对与已签发版本回查。

核心契约
--------
* 报告草稿通过「采用复核凭据」把每条人工意见绑定到一份**具体的签字凭据**
  （凭据编号 + 当时等级 + 当时意见快照），而不是只绑定复核记录的当前值。
* 签发（动作「报告确认」或 ``/issue``）时用绑定的凭据回查人工复核的实际
  签字：凭据必须存在、未被合法撤回、意见与等级快照一致；任一采用项不通过
  即阻止签发。
* 签发成功生成不可变的签发版本快照（含全部采用凭据），撤回/重签都不会改动
  已签发版本，因此先前报告的采用依据始终可回查。
* 「整份草稿重开复核」后，所有采用项（含未受撤回影响的乙）都必须在同一
  报告上重新核对，旧草稿在重新核对完成前不得签发。
"""
from __future__ import annotations

from typing import Any

from app.services.audit import (
    active_signature,
    find_signature,
    issue_code,
    now_text,
)
from app.services.base import BaseModuleService
from app.store import store


ISSUE_ACTIONS = {"报告确认", "签发", "签发报告"}
REOPEN_ACTIONS = {"重开复核", "重新开复核"}
SUBMIT_ACTIONS = {"提交确认", "普通提交", "重送提交"}


class ReportService(BaseModuleService):
    MODULE = "report"
    ENTITY = "审核报告"
    OPERATION_TERM = "报告确认"
    ACTION_HOLD = None
    LIST_FIELDS = ["报告编号", "合同编号", "风险汇总", "建议措施", "负责人", "附注"]
    REQUIRED_FIELDS = ["报告编号", "合同编号", "风险汇总"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "报告确认": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "签发": "已确认",
        "重开复核": "草稿",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------------ 登记
    def after_create(self, entry: dict[str, Any]) -> None:
        entry.setdefault("adoptions", [])      # 草稿当前采用的复核凭据（带核对记录）
        entry.setdefault("issuances", [])      # 历次签发的不可变版本快照
        entry.setdefault("workflow_log", [])
        entry.setdefault("reopen_round", 0)
        entry.setdefault("adoption_errors", [])

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        # 允许登记报告时直接携带采用清单：adoptions 或「采用凭据」。
        raw_adoptions = values.get("adoptions") or values.get("采用凭据") or []
        if isinstance(raw_adoptions, list):
            for item in raw_adoptions:
                if not isinstance(item, dict):
                    continue
                _, error = self._adopt(
                    entry,
                    review_id=item.get("review_id") or item.get("复核id"),
                    code=item.get("凭据编号"),
                    ref_code=item.get("复核编号"),
                    party=item.get("意见方"),
                    remark=item.get("备注") or item.get("remark"),
                )
                if error:
                    entry.setdefault("adoption_errors", []).append(error)
        return entry, missing

    # ------------------------------------------------------------ 读取核对
    def credential_check(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        report = store.find(self.MODULE, entry_id)
        if report is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        checks = [self._check_adoption(report, adoption) for adoption in report.get("adoptions") or []]
        return {
            "ok": True,
            "module": self.MODULE,
            "report_id": report["id"],
            "报告编号": report.get("报告编号"),
            "status": report.get("status"),
            "reopen_round": report.get("reopen_round", 0),
            "all_passed": all(item["ok"] for item in checks) and bool(checks),
            "checks": checks,
            "issuances": list(report.get("issuances") or []),
            "workflow_log": list(report.get("workflow_log") or []),
        }, "报告采用凭据核对结果"

    # ------------------------------------------------------------ 采用凭据
    def adopt_credential(
        self,
        entry_id: int,
        *,
        review_id: int | str | None = None,
        code: str | None = None,
        ref_code: str | None = None,
        party: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            report = store.find(self.MODULE, entry_id)
            if report is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            return self._adopt(report, review_id=review_id, code=code, ref_code=ref_code,
                               party=party, remark=remark)

    def _resolve_review(
        self,
        review_id: int | str | None,
        ref_code: str | None,
        party: str | None,
    ) -> tuple[dict[str, Any] | None, str | None]:
        if review_id is not None and str(review_id).strip() != "":
            try:
                review = store.find("review", int(review_id))
            except (TypeError, ValueError):
                review = None
            if review is None:
                return None, f"人工复核 {review_id} 不存在"
            return review, None
        rows = store.rows("review")
        if ref_code:
            text = str(ref_code).strip()
            match = next((r for r in rows if str(r.get("复核编号", "")) == text), None)
            if match is None:
                match = next(
                    (r for r in rows if text.casefold() in str(r.get("复核编号", "")).casefold()),
                    None,
                )
            if match is None:
                return None, f"复核编号「{ref_code}」不存在"
            return match, None
        if party:
            text = str(party).strip()
            matches = [r for r in rows if str(r.get("意见方", "")).strip() == text]
            if not matches:
                return None, f"未找到意见方为「{party}」的人工复核"
            return max(matches, key=lambda r: int(r.get("id", 0))), None
        return None, "采用凭据需要提供 review_id、复核编号或意见方之一"

    def _adopt(
        self,
        report: dict[str, Any],
        *,
        review_id: int | str | None,
        code: str | None,
        ref_code: str | None,
        party: str | None,
        remark: str | None,
    ) -> tuple[dict[str, Any] | None, str]:
        review, error = self._resolve_review(review_id, ref_code, party)
        if review is None:
            return None, error or "无法解析要采用的复核意见"

        signature = find_signature(review, code) if code else active_signature(review)
        if signature is None:
            return None, (
                f"复核 {review.get('复核编号') or review['id']} 尚无有效签字凭据，"
                "请先在人工复核页面执行复核确认"
            )
        if signature.get("状态") == "已撤回":
            return None, (
                f"凭据 {signature['凭据编号']}（{review.get('意见方') or ''}意见）已被合法撤回，"
                "报告不得采用此前已撤回的意见；请等待更正意见重新签字后采用新凭据"
            )

        adoption = self._build_adoption(report, review, signature, kind="采用核对", remark=remark)
        adoptions = report.setdefault("adoptions", [])
        # 同一复核意见在一份报告上只保留一条采用绑定；续办时更新到新凭据并保留核对轨迹。
        existing_index = next(
            (i for i, item in enumerate(adoptions) if item.get("复核id") == review["id"]),
            None,
        )
        if existing_index is None:
            adoptions.append(adoption)
            action_text = f"采用 {review.get('意见方') or review['id']} 意见凭据 {signature['凭据编号']}"
        else:
            old = adoptions[existing_index]
            old_code = old.get("凭据编号")
            adoption["核对记录"] = list(old.get("核对记录") or []) + adoption["核对记录"]
            adoptions[existing_index] = adoption
            action_text = (
                f"续办更新 {review.get('意见方') or review['id']} 采用凭据："
                f"{old_code} → {signature['凭据编号']}"
            )
        self._log(report, "workflow_log", "采用复核凭据", action_text, remark,
                  outcome="采用已核对", credential=signature["凭据编号"])
        return report, (
            f"已采用 {review.get('意见方') or ''}意见的签字凭据 {signature['凭据编号']}，"
            f"当时等级「{signature.get('风险等级') or '—'}」，凭据核对通过"
        )

    def _build_adoption(
        self,
        report: dict[str, Any],
        review: dict[str, Any],
        signature: dict[str, Any],
        *,
        kind: str,
        remark: str | None,
    ) -> dict[str, Any]:
        round_no = int(report.get("reopen_round", 0) or 0)
        check = {
            "时间": now_text(),
            "轮次": round_no,
            "类型": kind,
            "结果": "通过",
            "说明": f"{kind}：凭据 {signature['凭据编号']} 与人工复核实际签字一致",
            "备注": remark or "",
        }
        return {
            "意见方": signature.get("意见方") or review.get("意见方") or "",
            "复核id": review["id"],
            "复核编号": signature.get("复核编号") or review.get("复核编号") or "",
            "凭据编号": signature["凭据编号"],
            "版本": signature.get("版本"),
            "采用时等级": signature.get("风险等级") or "",
            "采用时意见": signature.get("复核意见") or "",
            "采用时结论": signature.get("最终结论") or "",
            "采用时证据": signature.get("证据材料") or "",
            "签字人": signature.get("签字人") or "",
            "签字时间": signature.get("签字时间") or "",
            "采用时间": now_text(),
            "采用人": report.get("负责人") or "经办人",
            "核对状态": "已核对",
            "最近核对时间": check["时间"],
            "核对记录": [check],
        }

    # ------------------------------------------------------------ 核对
    def _check_adoption(
        self, report: dict[str, Any], adoption: dict[str, Any]
    ) -> dict[str, Any]:
        review = store.find("review", adoption.get("复核id")) if adoption.get("复核id") is not None else None
        pinned_code = adoption.get("凭据编号")
        signature = find_signature(review, pinned_code) if review else None

        result: dict[str, Any] = {
            "意见方": adoption.get("意见方") or (review.get("意见方") if review else ""),
            "复核id": adoption.get("复核id"),
            "复核编号": adoption.get("复核编号") or (review.get("复核编号") if review else ""),
            "采用凭据": pinned_code,
            "采用时等级": adoption.get("采用时等级", ""),
            "核对状态": adoption.get("核对状态", ""),
            "reopen_round": report.get("reopen_round", 0),
            "ok": False,
            "state": "未核对",
            "reason": "",
            "实际凭据": None,
            "当前有效凭据": active_signature(review).get("凭据编号") if active_signature(review) else None,
        }
        if review is None:
            result.update(state="复核记录缺失", reason="绑定的人工复核记录不存在")
            return result
        if signature is None:
            result.update(state="凭据缺失", reason=f"签字凭据 {pinned_code} 在复核签字历史中不存在")
            return result
        result["实际凭据"] = self._credential_brief(signature)
        if signature.get("状态") == "已撤回":
            result.update(
                state="凭据已撤回",
                reason=f"采用的凭据 {pinned_code} 已被合法撤回（撤回时间 {signature.get('撤回时间') or '—'}），"
                       "报告不得继续采用该意见",
            )
            return result
        if (signature.get("风险等级") or "") != (adoption.get("采用时等级") or ""):
            result.update(
                state="等级不一致",
                reason=f"采用记录等级「{adoption.get('采用时等级')}」与凭据当时等级「{signature.get('风险等级')}」不一致",
            )
            return result
        if (signature.get("复核意见") or "") != (adoption.get("采用时意见") or ""):
            result.update(state="意见不一致", reason="采用记录的意见与签字凭据快照不一致")
            return result
        result.update(
            ok=True,
            state="核对通过",
            reason=f"凭据 {pinned_code} 为该复核的实际有效签字，意见与当时等级一致",
        )
        return result

    @staticmethod
    def _credential_brief(signature: dict[str, Any]) -> dict[str, Any]:
        return {
            "凭据编号": signature.get("凭据编号"),
            "版本": signature.get("版本"),
            "状态": signature.get("状态"),
            "风险等级": signature.get("风险等级"),
            "复核意见": signature.get("复核意见"),
            "最终结论": signature.get("最终结论"),
            "证据材料": signature.get("证据材料"),
            "签字人": signature.get("签字人"),
            "签字时间": signature.get("签字时间"),
            "撤回时间": signature.get("撤回时间"),
            "撤回原因": signature.get("撤回原因"),
        }

    def verify_credentials(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            report = store.find(self.MODULE, entry_id)
            if report is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            checks = self._verify_all(report, kind="续办核对")
            failed = [c for c in checks if not c["ok"]]
            if not checks:
                return report, "报告尚未采用任何复核凭据，无可核对项"
            if failed:
                reasons = "；".join(c["reason"] for c in failed)
                return report, (
                    f"核对完成：{len(checks) - len(failed)}/{len(checks)} 份凭据通过，"
                    f"{len(failed)} 份受影响（{reasons}）"
                )
            return report, f"核对完成：{len(checks)} 份采用凭据与实际签字、当时等级全部一致"

    def _verify_all(self, report: dict[str, Any], *, kind: str) -> list[dict[str, Any]]:
        checks: list[dict[str, Any]] = []
        round_no = int(report.get("reopen_round", 0) or 0)
        for adoption in report.get("adoptions") or []:
            check = self._check_adoption(report, adoption)
            checks.append(check)
            record = {
                "时间": now_text(),
                "轮次": round_no,
                "类型": kind,
                "结果": "通过" if check["ok"] else "未通过",
                "说明": check["reason"] or check["state"],
            }
            adoption.setdefault("核对记录", []).append(record)
            adoption["最近核对时间"] = record["时间"]
            adoption["核对状态"] = "已核对" if check["ok"] else "受撤回影响" if check["state"] == "凭据已撤回" else "核对未通过"
        report["last_verify_at"] = now_text()
        return checks

    def recheck_adoption(
        self,
        entry_id: int,
        *,
        review_id: int | str | None = None,
        party: str | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            report = store.find(self.MODULE, entry_id)
            if report is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            adoptions = report.get("adoptions") or []
            target = None
            if review_id is not None and str(review_id).strip():
                try:
                    rid = int(review_id)
                except (TypeError, ValueError):
                    rid = None
                target = next((a for a in adoptions if a.get("复核id") == rid), None)
            if target is None and party:
                target = next((a for a in adoptions if str(a.get("意见方", "")).strip() == str(party).strip()), None)
            if target is None and len(adoptions) == 1:
                target = adoptions[0]
            if target is None:
                return None, "报告上没有找到要重新核对的采用项（请指定 review_id 或意见方）"
            check = self._check_adoption(report, target)
            round_no = int(report.get("reopen_round", 0) or 0)
            target.setdefault("核对记录", []).append({
                "时间": now_text(),
                "轮次": round_no,
                "类型": "重新核对",
                "结果": "通过" if check["ok"] else "未通过",
                "说明": check["reason"] or check["state"],
                "备注": remark or "",
            })
            target["最近核对时间"] = now_text()
            target["核对状态"] = "已核对" if check["ok"] else "受撤回影响" if check["state"] == "凭据已撤回" else "核对未通过"
            self._log(report, "workflow_log", "重新核对",
                      f"{target.get('意见方') or target.get('复核编号')}凭据 {target.get('凭据编号')}：{check['state']}",
                      remark, outcome="重新核对" + ("通过" if check["ok"] else "未通过"))
            if check["ok"]:
                return report, f"{target.get('意见方') or ''}意见的原凭据 {target.get('凭据编号')} 仍可核对通过"
            return report, f"重新核对未通过：{check['reason']}"

    # ------------------------------------------------------------ 重开复核
    def reopen_review(self, entry_id: int, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            report = store.find(self.MODULE, entry_id)
            if report is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            return self._reopen(report, remark)

    def _reopen(self, report: dict[str, Any], remark: str | None) -> tuple[dict[str, Any] | None, str]:
        if report.get("status") == "已确认" and report.get("issuances"):
            return None, "报告已签发，已签发版本作为历史依据不可重开；受影响内容请新建报告或签发新版本"
        report["reopen_round"] = int(report.get("reopen_round", 0) or 0) + 1
        report["review_reopened"] = True
        round_no = report["reopen_round"]
        for adoption in report.get("adoptions") or []:
            adoption["核对状态"] = "需重新核对"
            adoption.setdefault("核对记录", []).append({
                "时间": now_text(),
                "轮次": round_no,
                "类型": "重开复核",
                "结果": "待核对",
                "说明": "整份草稿重开复核，该采用项须在同一报告上重新核对",
                "备注": remark or "",
            })
        self._log(report, "workflow_log", "重开复核",
                  f"整份草稿第 {round_no} 次重开复核，{len(report.get('adoptions') or [])} 项采用凭据全部须重新核对",
                  remark, outcome="草稿已重开")
        return report, (
            f"报告草稿已重开复核（第 {round_no} 轮）：旧草稿在全部采用凭据（含未受撤回影响的意见）"
            "于同一报告上重新核对通过前不可签发"
        )

    # ------------------------------------------------------------ 签发
    def issue_report(self, entry_id: int, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            report = store.find(self.MODULE, entry_id)
            if report is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            return self._issue(report, remark)

    def _issue(self, report: dict[str, Any], remark: str | None) -> tuple[dict[str, Any] | None, str]:
        if report.get("status") == "已确认" and report.get("issuances"):
            latest = report["issuances"][-1]
            return report, (
                f"报告已签发（签发编号 {latest.get('签发编号')}，版本 V{latest.get('版本')}），"
                "重复签发沿用已签发版本；历史签发版本可随时回查"
            )
        if report.get("status") == "已撤回":
            return None, "报告已撤回，不能签发；请重新登记或重开草稿后办理"

        adoptions = report.get("adoptions") or []
        if not adoptions:
            self._log(report, "workflow_log", "报告确认", "签发阻止：未采用任何复核凭据", remark, outcome="签发阻止")
            return None, "签发被阻止：报告尚未采用任何人工复核凭据，请先在报告工作台采用复核凭据并核对"

        checks = self._verify_all(report, kind="签发核对")
        round_no = int(report.get("reopen_round", 0) or 0)
        blocked: list[str] = []
        for adoption, check in zip(adoptions, checks):
            if not check["ok"]:
                blocked.append(check["reason"])
                continue
            if round_no > 0:
                rechecked = any(
                    rec.get("轮次") == round_no and rec.get("结果") == "通过"
                    for rec in adoption.get("核对记录") or []
                )
                if not rechecked:
                    blocked.append(
                        f"{adoption.get('意见方') or adoption.get('复核编号')}的凭据在整份草稿重开后"
                        "尚未在同一报告上重新核对"
                    )
        if blocked:
            self._log(report, "workflow_log", "报告确认",
                      "签发阻止：" + "；".join(blocked), remark, outcome="签发阻止")
            return None, "签发被阻止，报告采用的复核凭据核对未通过：" + "；".join(blocked)

        issue = self._build_issue_snapshot(report, checks, remark)
        report.setdefault("issuances", []).append(issue)
        report["current_issue"] = issue["签发编号"]
        report["status"] = "已确认"
        report["pending"] = False
        report["abnormal"] = False
        report["issued_at"] = issue["签发时间"]
        self._log(report, "workflow_log", "报告确认",
                  f"签发 {issue['签发编号']}：采用 {len(issue['采用凭据'])} 份复核凭据，全部核对通过",
                  remark, outcome="签发成功", credential=issue["签发编号"])
        return report, (
            f"报告签发完成，签发编号 {issue['签发编号']}（V{issue['版本']}）；"
            f"已按采用的 {len(issue['采用凭据'])} 份复核凭据核对实际签字与当时等级，"
            "签发快照已冻结，可回查"
        )

    def _build_issue_snapshot(
        self, report: dict[str, Any], checks: list[dict[str, Any]], remark: str | None
    ) -> dict[str, Any]:
        version = len(report.get("issuances") or []) + 1
        adopted: list[dict[str, Any]] = []
        for adoption, check in zip(report.get("adoptions") or [], checks):
            credential = check.get("实际凭据") or {}
            adopted.append({
                "意见方": adoption.get("意见方", ""),
                "复核id": adoption.get("复核id"),
                "复核编号": adoption.get("复核编号", ""),
                "凭据编号": adoption.get("凭据编号", ""),
                "凭据版本": adoption.get("版本"),
                # 当时等级与当时意见以凭据实际快照为准，保证报告引用与复核结论一致。
                "当时等级": credential.get("风险等级") or adoption.get("采用时等级", ""),
                "当时意见": credential.get("复核意见") or adoption.get("采用时意见", ""),
                "当时结论": credential.get("最终结论") or adoption.get("采用时结论", ""),
                "当时证据": credential.get("证据材料") or adoption.get("采用时证据", ""),
                "签字人": credential.get("签字人") or adoption.get("签字人", ""),
                "签字时间": credential.get("签字时间") or adoption.get("签字时间", ""),
                "凭据状态": credential.get("状态", "有效"),
                "最近核对时间": adoption.get("最近核对时间"),
                "核对记录": list(adoption.get("核对记录") or []),
            })
        return {
            "签发编号": issue_code(report["id"], version),
            "版本": version,
            "签发时间": now_text(),
            "签发人": report.get("负责人") or "经办人",
            "报告编号": report.get("报告编号", ""),
            "合同编号": report.get("合同编号", ""),
            "风险汇总": report.get("风险汇总", ""),
            "建议措施": report.get("建议措施", ""),
            "采用凭据": adopted,
            "核对结论": "全部采用复核凭据与人工复核实际签字一致，且未采用已撤回意见",
            "备注": remark or "",
        }

    # ------------------------------------------------------------ 动作分派
    def _run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None = None,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        report = store.find(self.MODULE, entry_id)
        if report is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action in ISSUE_ACTIONS:
            return self._issue(report, remark)
        if action in REOPEN_ACTIONS:
            return self._reopen(report, remark)
        if action in SUBMIT_ACTIONS:
            return self._submit_report(report, action, remark)
        if action in self.ACTION_RULES:
            target = self.ACTION_RULES[action]
            report["status"] = target
            report["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            report["abnormal"] = action in self.NEGATIVE_ACTIONS
            self._log(report, "workflow_log", action, f"状态流转为「{target}」", remark, outcome="状态流转")
            return report, f"{self.ENTITY}已{action}"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    def _submit_report(
        self, report: dict[str, Any], action: str, remark: str | None
    ) -> tuple[dict[str, Any], str]:
        status = report.get("status")
        if status == "已确认":
            self._log(report, "workflow_log", action, "已签发报告的普通提交/重送保持已确认，签发版本不变",
                      remark, outcome="已签保持")
            return report, "报告已签发，普通提交及其重送不会改变签发状态与采用依据"
        if status == "已撤回":
            self._log(report, "workflow_log", action, "已撤回报告的旧提交重送被忽略", remark, outcome="撤回重送忽略")
            return report, "报告已撤回，旧提交重送已忽略"
        report["status"] = "待确认"
        report["pending"] = True
        report["abnormal"] = False
        self._log(report, "workflow_log", action, "报告已提交，等待签发核对", remark, outcome="已提交待确认")
        return report, "报告已提交，可在工作台执行签发核对"

    @staticmethod
    def _log(
        report: dict[str, Any],
        bucket: str,
        action: str,
        detail: str,
        remark: str | None = None,
        *,
        outcome: str = "",
        credential: str | None = None,
    ) -> None:
        report.setdefault(bucket, []).append(
            {
                "时间": now_text(),
                "动作": action,
                "结果": outcome,
                "说明": detail,
                "备注": remark or "",
                **({"凭据编号": credential} if credential else {}),
            }
        )
