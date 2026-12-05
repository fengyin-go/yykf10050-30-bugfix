"""人工复核领域服务：已签意见的状态保护与复核签字凭据管理。

修复要点
--------
1. 「提交确认」是普通提交/重送：意见一旦已经「复核确认」并生成签字凭据，
   普通提交及其重送都不得把状态退回「待确认」，原签字凭据保持有效。
2. 「撤回记录」是合法撤回：只把当前签字凭据标记为「已撤回」并保留全部
   历史版本；撤回后的旧提交重送被忽略，不会生成新的待签意见。
3. 补充新证据/更正意见后重新「复核确认」会生成新版本签字凭据，旧凭据、
   撤回记录与重送日志全部可回查。
"""
from __future__ import annotations

from typing import Any

from app.services.audit import active_signature, credential_code, find_signature, now_text
from app.services.base import BaseModuleService
from app.store import store


# 允许在更正时更新的意见字段
OPINION_FIELDS = ("复核意见", "最终结论", "风险等级", "证据材料", "原评估结果")

# 普通提交/重送动作的别名（统一走同一套状态保护）
SUBMIT_ACTIONS = {"提交确认", "普通提交", "重送提交"}
CONFIRM_ACTIONS = {"复核确认", "复核签字", "确认签字"}
WITHDRAW_ACTIONS = {"撤回记录", "撤回意见", "合法撤回"}
CORRECT_ACTIONS = {"补充证据", "补充新证据", "更正意见", "更正重签", "重新签字", "重签"}


class ReviewService(BaseModuleService):
    MODULE = "review"
    ENTITY = "人工复核"
    OPERATION_TERM = "复核确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        # 前六项保持人工复核原有登记/筛选契约（前三项为必填）。
        "复核编号",
        "原评估结果",
        "复核意见",
        "最终结论",
        "负责人",
        "附注",
        # 复核凭据业务扩展字段。
        "意见方",
        "风险等级",
        "证据材料",
    ]
    REQUIRED_FIELDS = ["复核编号", "原评估结果", "复核意见"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "复核确认": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "补充证据": "待确认",
        "更正重签": "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]

    # ------------------------------------------------------------------ 登记
    def after_create(self, entry: dict[str, Any]) -> None:
        entry.setdefault("signatures", [])       # 不可变签字凭据历史
        entry.setdefault("delivery_log", [])     # 普通提交/重送/确认的送达记录
        entry.setdefault("corrections", [])       # 补充证据与更正记录
        entry.setdefault("workflow_log", [])      # 其余状态事件

    # ------------------------------------------------------------ 凭据查询
    def credential_history(self, entry_id: int) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        current = active_signature(entry)
        return {
            "ok": True,
            "module": self.MODULE,
            "review_id": entry["id"],
            "复核编号": entry.get("复核编号"),
            "意见方": entry.get("意见方"),
            "status": entry.get("status"),
            "current_credential": current.get("凭据编号") if current else None,
            "credentials": list(entry.get("signatures") or []),
            "delivery_log": list(entry.get("delivery_log") or []),
            "corrections": list(entry.get("corrections") or []),
            "workflow_log": list(entry.get("workflow_log") or []),
        }, "复核签字凭据历史"

    # ------------------------------------------------------------ 更正重签
    def supplement_evidence(
        self,
        entry_id: int,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        with store.edit(self.MODULE):
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            return self._apply_correction(entry, values or {}, remark)

    def after_update(self, entry: dict[str, Any], values: dict[str, Any]) -> None:
        # 通用登记更新接口：对已撤回意见的实质修改视同补充更正，重新打开待签。
        if entry.get("status") == "已撤回" and any(key in values for key in OPINION_FIELDS):
            self._open_correction(entry, values, "通过登记更新补充更正材料")

    # ------------------------------------------------------------ 动作分派
    def _run_action(
        self,
        entry_id: int,
        action: str,
        remark: str | None = None,
        values: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"

        if action in SUBMIT_ACTIONS:
            return self._submit(entry, action, remark)
        if action in CONFIRM_ACTIONS:
            return self._confirm(entry, remark, values or {})
        if action in WITHDRAW_ACTIONS:
            return self._withdraw(entry, remark)
        if action in CORRECT_ACTIONS:
            return self._apply_correction(entry, values or {}, remark)
        if action in self.ACTION_RULES:
            # 兼容配置内的标准动作名走基类语义（本模块目前无额外标准动作）。
            target = self.ACTION_RULES[action]
            entry["status"] = target
            entry["pending"] = target not in ("已确认", self.STATUS_ORDER[-1])
            entry["abnormal"] = action in self.NEGATIVE_ACTIONS
            self._log(entry, "workflow_log", action, f"状态流转为「{target}」", remark)
            return entry, f"{self.ENTITY}已{action}"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    # ------------------------------------------------------------ 提交/重送
    def _submit(
        self, entry: dict[str, Any], action: str, remark: str | None
    ) -> tuple[dict[str, Any], str]:
        status = entry.get("status")
        code = entry.get("current_credential")
        if status == "已确认":
            # 核心修复：已签意见的普通提交与重送不得覆盖已确认状态。
            self._log(
                entry,
                "delivery_log",
                action,
                f"已确认意见的普通提交/重送保持已签状态，原签字凭据 {code or '—'} 不变",
                remark,
                outcome="已签保持",
            )
            current = active_signature(entry)
            return entry, (
                f"复核意见已确认并签字（凭据 {current.get('凭据编号') if current else code or '—'}，"
                f"等级 {current.get('风险等级') if current else entry.get('风险等级') or '—'}）；"
                "普通提交及其重送不会把已签意见退回待确认，原签字保持有效"
            )
        if status == "已撤回":
            # 合法撤回之后到达的旧提交/旧重送：忽略，绝不生成待签意见。
            self._log(
                entry,
                "delivery_log",
                action,
                "意见已合法撤回，旧提交重送被忽略，未生成待签意见；需补充证据后重新复核签字",
                remark,
                outcome="撤回重送忽略",
            )
            return entry, (
                "该复核意见已合法撤回，旧提交重送已忽略，未生成待签意见；"
                "请补充新证据或更正意见后重新执行复核确认"
            )
        # 草稿/待确认状态下的正常提交。
        entry["status"] = "待确认"
        entry["pending"] = True
        entry["abnormal"] = False
        self._log(entry, "delivery_log", action, "普通提交成功，意见进入待确认", remark, outcome="已提交待确认")
        return entry, "复核意见已提交，等待复核确认签字"

    # ------------------------------------------------------------ 复核确认签字
    def _confirm(
        self,
        entry: dict[str, Any],
        remark: str | None,
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str]:
        status = entry.get("status")
        if status == "已确认" and active_signature(entry):
            current = active_signature(entry) or {}
            self._log(
                entry,
                "workflow_log",
                "复核确认",
                f"重复复核确认幂等处理：沿用原签字凭据 {current.get('凭据编号')}，不重复签发",
                remark,
                outcome="已签幂等",
            )
            return entry, (
                f"复核意见已确认，原签字凭据 {current.get('凭据编号')} 仍有效，"
                "重复确认不会更换签字或等级"
            )
        if status == "已撤回":
            # 允许在同一次确认里携带更正材料，等价于「补充证据并重签」。
            content = {k: v for k, v in values.items() if k in self.LIST_FIELDS and v is not None}
            if content:
                self._open_correction(entry, content, remark or "复核确认时一并提交更正材料")
            elif not entry.get("correction_ready"):
                return None, (
                    "该复核意见已合法撤回，不能直接用旧意见重新签字；"
                    "请先补充新证据或更正复核意见，再执行复核确认"
                )

        signature = self._mint_signature(entry, remark)
        entry["status"] = "已确认"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["correction_ready"] = False
        entry["last_confirmed_at"] = signature["签字时间"]
        self._log(
            entry,
            "workflow_log",
            "复核确认",
            f"生成签字凭据 {signature['凭据编号']}（版本 V{signature['版本']}，等级 {signature['风险等级']}）",
            remark,
            outcome="签字已生成",
            credential=signature["凭据编号"],
        )
        return entry, (
            f"复核确认完成，已生成签字凭据 {signature['凭据编号']}；"
            f"冻结意见「{signature['复核意见'] or '—'}」与当时等级「{signature['风险等级'] or '—'}」"
        )

    def _mint_signature(self, entry: dict[str, Any], remark: str | None) -> dict[str, Any]:
        signatures = entry.setdefault("signatures", [])
        version = len(signatures) + 1
        signature = {
            "凭据编号": credential_code(entry["id"], version),
            "版本": version,
            "复核id": entry["id"],
            "复核编号": entry.get("复核编号") or "",
            "意见方": entry.get("意见方") or "",
            "风险等级": entry.get("风险等级") or "",
            "原评估结果": entry.get("原评估结果") or "",
            "复核意见": entry.get("复核意见") or "",
            "最终结论": entry.get("最终结论") or "",
            "证据材料": entry.get("证据材料") or "",
            "签字人": entry.get("负责人") or "经办人",
            "签字时间": now_text(),
            "状态": "有效",
            "来源动作": "复核确认",
            "备注": remark or "",
            "撤回时间": None,
            "撤回原因": None,
        }
        signatures.append(signature)
        entry["current_credential"] = signature["凭据编号"]
        return signature

    # ------------------------------------------------------------ 合法撤回
    def _withdraw(
        self, entry: dict[str, Any], remark: str | None
    ) -> tuple[dict[str, Any], str]:
        entry["status"] = "已撤回"
        entry["pending"] = False
        entry["abnormal"] = True
        entry["correction_ready"] = False
        code = entry.get("current_credential")
        signature = find_signature(entry, code) or active_signature(entry)
        if signature is not None and signature.get("状态") == "有效":
            signature["状态"] = "已撤回"
            signature["撤回时间"] = now_text()
            signature["撤回原因"] = remark or "经办人依法撤回该条人工复核意见"
            entry.setdefault("withdrawals", []).append(
                {
                    "凭据编号": signature["凭据编号"],
                    "撤回时间": signature["撤回时间"],
                    "撤回原因": signature["撤回原因"],
                    "备注": remark or "",
                }
            )
            self._log(
                entry,
                "workflow_log",
                "撤回记录",
                f"合法撤回签字凭据 {signature['凭据编号']}；旧签字保留可回查，等待更正后重新签字",
                remark,
                outcome="凭据已撤回",
                credential=signature["凭据编号"],
            )
            return entry, (
                f"复核意见 {entry.get('复核编号') or entry['id']} 已合法撤回，"
                f"原签字凭据 {signature['凭据编号']} 标记为已撤回但仍可回查；"
                "撤回不删除旧签字，补充新证据后可重新复核签字"
            )
        self._log(entry, "workflow_log", "撤回记录", "撤回复核记录（尚无有效签字凭据）", remark, outcome="记录已撤回")
        return entry, f"{self.ENTITY}已撤回（该记录尚无签字凭据），可登记更正后重新复核"

    # ------------------------------------------------------------ 补充证据/更正
    def _apply_correction(
        self,
        entry: dict[str, Any],
        values: dict[str, Any],
        remark: str | None,
    ) -> tuple[dict[str, Any] | None, str]:
        allowed = {
            key: value
            for key, value in (values or {}).items()
            if key in self.LIST_FIELDS and value is not None and str(value).strip() != ""
        }
        if not allowed and not (remark and remark.strip()):
            return None, "请提供新证据材料或更正后的复核意见，再重新签字"
        self._open_correction(entry, allowed, remark or "补充新证据并更正复核意见")
        return entry, (
            f"已为 {entry.get('复核编号') or entry['id']} 登记更正材料（第 "
            f"{entry.get('correction_round', 1)} 轮），意见已重新置为待确认/待签；"
            "请执行复核确认生成新版本签字凭据，旧签字继续保留可回查"
        )

    def _open_correction(
        self, entry: dict[str, Any], values: dict[str, Any], note: str
    ) -> None:
        changed = [key for key in OPINION_FIELDS if key in values]
        entry.update(values)
        entry["correction_round"] = int(entry.get("correction_round", 0)) + 1
        entry["correction_ready"] = True
        if entry.get("status") == "已撤回":
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = False
        entry.setdefault("corrections", []).append(
            {
                "轮次": entry["correction_round"],
                "时间": now_text(),
                "变更字段": changed,
                "新证据": values.get("证据材料") or "",
                "更正意见": values.get("复核意见") or "",
                "新等级": values.get("风险等级") or "",
                "说明": note,
            }
        )
        self._log(
            entry,
            "workflow_log",
            "补充证据",
            f"第 {entry['correction_round']} 轮更正：更新字段 {('、'.join(changed)) or '仅备注'}；等待重新签字",
            note,
            outcome="已开启纠正重签",
        )

    # ------------------------------------------------------------ 日志
    @staticmethod
    def _log(
        entry: dict[str, Any],
        bucket: str,
        action: str,
        detail: str,
        remark: str | None = None,
        *,
        outcome: str = "",
        credential: str | None = None,
    ) -> None:
        entry.setdefault(bucket, []).append(
            {
                "时间": now_text(),
                "动作": action,
                "结果": outcome,
                "说明": detail,
                "备注": remark or "",
                **({"凭据编号": credential} if credential else {}),
            }
        )
