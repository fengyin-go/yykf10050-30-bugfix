"""验收场景：人工复核已签状态保护 + 复核凭据核对 + 报告签发采用依据。

测试覆盖任务描述中的完整业务剧本：
登记中风险意见并复核确认 → 普通提交两次状态/原签字不变 → 留撤回前已签发
历史报告 → 合法撤回甲 → 重放旧提交（不生成待签意见、旧签字可回查）→
续办甲乙草稿（保留乙核对结果 / 整份重开两条分支）→ 仅引用乙的独立报告
照常签发 → 甲补充新证据重签（V2）→ 签发甲乙报告并核对引用 → 历史报告
仍指向旧甲意见与当时等级。

HTTP 端到端走查见 ``backend/scripts/acceptance_scenario.py``。
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

# 独立的测试数据库，避免污染默认运行库；必须在导入 app.store 前设置。
os.environ.setdefault(
    "WORKBENCH_DB", str(Path(__file__).resolve().parent.parent / "runtime" / "pytest-flow.sqlite3")
)

from app.services import SERVICES  # noqa: E402
from app.store import store  # noqa: E402


@pytest.fixture(autouse=True)
def clean_seed():
    store.reset_seed()
    yield


review = SERVICES["review"]
report = SERVICES["report"]


def _create_review(code, party, grade, opinion, evidence, conclusion=None, owner="经办人"):
    entry, missing = review.create_entry(
        {
            "复核编号": code,
            "意见方": party,
            "风险等级": grade,
            "原评估结果": f"模型初判{grade}",
            "复核意见": opinion,
            "最终结论": conclusion or grade,
            "证据材料": evidence,
            "负责人": owner,
            "附注": f"{party}方人工意见",
        }
    )
    assert entry is not None, missing
    return entry


def _create_report(code, contract="CONT-2026-REVIEW"):
    entry, missing = report.create_entry(
        {
            "报告编号": code,
            "合同编号": contract,
            "风险汇总": f"{code} 风险汇总",
            "建议措施": "按复核结论处置",
            "负责人": "经办人",
            "附注": "验收场景报告",
        }
    )
    assert entry is not None, missing
    return entry


def _confirm(review_id):
    entry, message = review.run_action(review_id, "复核确认")
    assert entry is not None, message
    return entry


def _issue(report_id):
    entry, message = report.run_action(report_id, "报告确认")
    assert entry is not None, message
    return entry


class TestReviewSignedStateProtection:
    def test_confirm_then_plain_submits_keep_signed_credential(self):
        """登记中风险意见并复核确认；随后普通提交两次，状态与原签字不变。"""
        jia = _create_review(
            "REV-JIA-01", "甲", "中风险",
            "甲初始意见：违约金比例过高，建议调减至LPR四倍",
            "甲初始证据：合同第8条违约金条款、模型中风险判定",
        )
        entry = _confirm(jia["id"])
        assert entry["status"] == "已确认"
        code_v1 = entry["current_credential"]
        sig_v1 = entry["signatures"][-1]
        assert sig_v1["状态"] == "有效" and sig_v1["风险等级"] == "中风险"
        assert sig_v1["复核意见"].startswith("甲初始意见")

        for _ in range(2):
            entry, message = review.run_action(jia["id"], "提交确认")
            assert entry["status"] == "已确认", message
            assert entry["pending"] is False
            assert entry["current_credential"] == code_v1

        fresh = review.get_entry(jia["id"])
        assert len(fresh["signatures"]) == 1
        assert fresh["signatures"][0]["凭据编号"] == code_v1
        assert sum(1 for log in fresh["delivery_log"] if log["动作"] == "提交确认") == 2

    def test_withdraw_keeps_old_signature_and_stale_resend_creates_nothing(self):
        """撤回前已签发历史报告；合法撤回甲；重放旧提交；旧签字可回查、撤回保留、
        普通重送不生成待签意见。"""
        jia = _create_review(
            "REV-JIA-02", "甲", "中风险",
            "甲意见（撤回前版本）：建议调减违约金",
            "证据甲-1",
        )
        _confirm(jia["id"])
        code_old = review.get_entry(jia["id"])["current_credential"]

        history_report = _create_report("REPO-HIST-01")
        entry, message = report.adopt_credential(history_report["id"], review_id=jia["id"], code=code_old)
        assert entry is not None, message
        _issue(history_report["id"])
        hist = report.get_entry(history_report["id"])
        old_issue = hist["issuances"][-1]
        assert old_issue["采用凭据"][0]["凭据编号"] == code_old
        assert old_issue["采用凭据"][0]["当时等级"] == "中风险"
        assert "撤回前版本" in old_issue["采用凭据"][0]["当时意见"]

        entry, message = review.run_action(jia["id"], "撤回记录", remark="甲意见因关键证据瑕疵合法撤回")
        assert entry["status"] == "已撤回" and entry["abnormal"] is True
        withdrawn = review.get_entry(jia["id"])
        old_sig = next(s for s in withdrawn["signatures"] if s["凭据编号"] == code_old)
        assert old_sig["状态"] == "已撤回" and old_sig["撤回原因"]
        assert withdrawn["withdrawals"][0]["凭据编号"] == code_old

        entry, message = review.run_action(jia["id"], "提交确认")
        assert entry["status"] == "已撤回" and entry["pending"] is False
        fresh = review.get_entry(jia["id"])
        assert len(fresh["signatures"]) == 1
        assert not any(s["状态"] == "有效" for s in fresh["signatures"])
        assert fresh["delivery_log"][-1]["结果"] == "撤回重送忽略"

        history, _ = review.credential_history(jia["id"])
        assert code_old in [c["凭据编号"] for c in history["credentials"]]

        hist_after = report.get_entry(history_report["id"])
        snap = hist_after["issuances"][-1]["采用凭据"][0]
        assert snap["凭据编号"] == code_old and snap["当时等级"] == "中风险"
        assert "撤回前版本" in snap["当时意见"]


class TestContinuationBranches:
    def _setup(self, prefix="REV"):
        jia = _create_review(
            f"{prefix}-JIA", "甲", "中风险",
            "甲意见：违约金条款存在中风险，建议调整", "甲证据：条款原文+模型评估",
        )
        yi = _create_review(
            f"{prefix}-YI", "乙", "低风险",
            "乙意见：保密与交付条款完整，低风险", "乙证据：保密协议签署记录",
        )
        _confirm(jia["id"])
        _confirm(yi["id"])
        jia_v1 = review.get_entry(jia["id"])["current_credential"]
        yi_v1 = review.get_entry(yi["id"])["current_credential"]

        draft_ab = _create_report(f"REPO-{prefix}-AB")
        assert report.adopt_credential(draft_ab["id"], review_id=jia["id"])[0] is not None
        assert report.adopt_credential(draft_ab["id"], review_id=yi["id"])[0] is not None

        draft_reopen = _create_report(f"REPO-{prefix}-REOPEN")
        assert report.adopt_credential(draft_reopen["id"], review_id=jia["id"])[0] is not None
        assert report.adopt_credential(draft_reopen["id"], review_id=yi["id"])[0] is not None

        only_yi = _create_report(f"REPO-{prefix}-YIONLY")
        assert report.adopt_credential(only_yi["id"], review_id=yi["id"])[0] is not None

        review.run_action(jia["id"], "撤回记录", remark="甲意见合法撤回，待补充证据")
        return {
            "jia": jia["id"], "yi": yi["id"], "jia_v1": jia_v1, "yi_v1": yi_v1,
            "draft_ab": draft_ab["id"], "draft_reopen": draft_reopen["id"],
            "only_yi": only_yi["id"],
        }

    def test_retain_yi_result_and_independent_report_issues(self):
        """分支一：保留乙的核对结果，乙原凭据仍可用、只待甲重办；
        甲乙草稿甲未重签不可签发；仅引用乙的独立报告照常签发。"""
        ctx = self._setup("BRANCH1")

        payload, _ = report.credential_check(ctx["draft_ab"])
        states = {c["意见方"]: c for c in payload["checks"]}
        assert states["甲"]["ok"] is False and states["甲"]["state"] == "凭据已撤回"
        assert states["乙"]["ok"] is True and states["乙"]["采用凭据"] == ctx["yi_v1"]

        entry, _ = report.verify_credentials(ctx["draft_ab"])
        assert entry is not None
        draft = report.get_entry(ctx["draft_ab"])
        yi_adoption = next(a for a in draft["adoptions"] if a["意见方"] == "乙")
        assert yi_adoption["凭据编号"] == ctx["yi_v1"]
        assert any(rec["类型"] == "续办核对" and rec["结果"] == "通过"
                   for rec in yi_adoption["核对记录"])

        blocked, message = report.run_action(ctx["draft_ab"], "报告确认")
        assert blocked is None and "撤回" in message

        _issue(ctx["only_yi"])
        issued = report.get_entry(ctx["only_yi"])
        snap = issued["issuances"][-1]["采用凭据"]
        assert len(snap) == 1 and snap[0]["意见方"] == "乙" and snap[0]["凭据编号"] == ctx["yi_v1"]

    def test_reopen_whole_draft_forces_yi_recheck(self):
        """分支二：整份草稿重开后旧草稿不可直接签发，乙须在同一报告重新核对；
        仅引用乙的独立报告仍可签发。"""
        ctx = self._setup("BRANCH2")

        entry, message = report.reopen_review(ctx["draft_reopen"], remark="整份草稿重开复核")
        assert entry is not None, message
        reopened = report.get_entry(ctx["draft_reopen"])
        assert reopened["reopen_round"] == 1
        assert all(a["核对状态"] == "需重新核对" for a in reopened["adoptions"])

        blocked, message = report.run_action(ctx["draft_reopen"], "报告确认")
        assert blocked is None and ("重新核对" in message or "撤回" in message)

        entry, message = report.recheck_adoption(ctx["draft_reopen"], party="乙")
        assert entry is not None, message
        reopened = report.get_entry(ctx["draft_reopen"])
        yi_adoption = next(a for a in reopened["adoptions"] if a["意见方"] == "乙")
        assert yi_adoption["核对状态"] == "已核对"
        assert any(rec["轮次"] == 1 and rec["类型"] == "重新核对" and rec["结果"] == "通过"
                   for rec in yi_adoption["核对记录"])

        blocked, _ = report.run_action(ctx["draft_reopen"], "报告确认")
        assert blocked is None  # 甲仍未重办

        _issue(ctx["only_yi"])

    def test_full_narrative_resign_and_final_issuance(self):
        """完整主剧本：历史报告先签发 → 撤回甲 → 旧提交重放 → 续办保留乙 →
        甲补新证据重签 V2 → 签发甲乙报告（甲引用新签字、乙引用续办核对凭据）
        → 历史报告仍指向旧甲意见与当时等级 → 重开分支草稿也可在同报告补齐后签发。"""
        jia = _create_review(
            "REV-MAIN-JIA", "甲", "中风险",
            "甲初始意见：违约金条款中风险，建议调减",
            "甲初始证据：合同第8条",
        )
        yi = _create_review(
            "REV-MAIN-YI", "乙", "低风险",
            "乙意见：保密条款完备，低风险",
            "乙证据：保密协议",
        )
        _confirm(jia["id"])
        _confirm(yi["id"])
        jia_v1 = review.get_entry(jia["id"])["current_credential"]
        yi_v1 = review.get_entry(yi["id"])["current_credential"]

        # 任务第一步：甲复核确认后的两次普通提交，状态与原签字保持已确认。
        for _ in range(2):
            entry, _ = review.run_action(jia["id"], "提交确认")
            assert entry["status"] == "已确认"
            assert entry["current_credential"] == jia_v1

        # 留一份撤回前已签发的历史报告（只引用旧甲凭据）。
        hist = _create_report("REPO-MAIN-HIST")
        assert report.adopt_credential(hist["id"], review_id=jia["id"], code=jia_v1)[0] is not None
        _issue(hist["id"])

        # 一份甲乙两项意见都已核对、尚未签发的报告草稿（采用绑定在撤回前完成）。
        draft = _create_report("REPO-MAIN-AB")
        assert report.adopt_credential(draft["id"], review_id=jia["id"])[0] is not None
        assert report.adopt_credential(draft["id"], review_id=yi["id"])[0] is not None

        # 另一份只引用乙、待签的独立报告。
        yi_only = _create_report("REPO-MAIN-YIONLY")
        assert report.adopt_credential(yi_only["id"], review_id=yi["id"])[0] is not None

        # 之后甲意见被合法撤回，一次旧的提交确认重送。
        review.run_action(jia["id"], "撤回记录", remark="甲意见合法撤回")
        entry, _ = review.run_action(jia["id"], "提交确认")
        assert entry["status"] == "已撤回"
        assert len(review.get_entry(jia["id"])["signatures"]) == 1

        # 续办：核对甲乙草稿 —— 甲受影响，乙原凭据通过并留痕。
        payload, _ = report.credential_check(draft["id"])
        states = {c["意见方"]: c for c in payload["checks"]}
        assert not states["甲"]["ok"] and states["乙"]["ok"]
        report.verify_credentials(draft["id"])

        # 甲未重签前：甲乙草稿不能签发；仅乙独立报告照常签发。
        blocked, message = report.run_action(draft["id"], "报告确认")
        assert blocked is None and "撤回" in message
        _issue(yi_only["id"])

        # 甲补充新证据并重签。
        entry, message = review.supplement_evidence(
            jia["id"],
            {
                "证据材料": "甲新证据：违约函往来邮件与付款流水",
                "复核意见": "甲更正意见：新证据显示违约加重，上调为高风险",
                "风险等级": "高风险",
                "最终结论": "高风险",
            },
            remark="甲补充新证据",
        )
        assert entry is not None, message
        entry = _confirm(jia["id"])
        jia_v2 = entry["current_credential"]
        assert jia_v2 != jia_v1 and jia_v2.endswith("-V2")

        # 续办签发甲乙报告：甲改引新签字，乙沿用此次续办实际核对的原凭据。
        assert report.adopt_credential(draft["id"], review_id=jia["id"])[0] is not None
        entry, message = report.verify_credentials(draft["id"])
        assert entry is not None and "全部一致" in message
        entry, message = report.run_action(draft["id"], "报告确认")
        assert entry is not None, message

        issued = report.get_entry(draft["id"])
        refs = {c["意见方"]: c for c in issued["issuances"][-1]["采用凭据"]}
        assert refs["甲"]["凭据编号"] == jia_v2
        assert refs["甲"]["当时等级"] == "高风险"
        assert "更正意见" in refs["甲"]["当时意见"] and "新证据" in refs["甲"]["当时证据"]
        assert refs["乙"]["凭据编号"] == yi_v1
        assert refs["乙"]["当时等级"] == "低风险"
        assert any(rec["类型"] == "续办核对" and rec["结果"] == "通过"
                   for rec in refs["乙"]["核对记录"])

        # 撤回前的历史报告仍指向旧甲意见与当时（中风险）等级。
        hist_snap = report.get_entry(hist["id"])["issuances"][-1]["采用凭据"][0]
        assert hist_snap["凭据编号"] == jia_v1
        assert hist_snap["当时等级"] == "中风险"
        assert "违约金条款中风险，建议调减" in hist_snap["当时意见"]

        # 旧签字仍可回查且真实撤回保留；新签字有效。
        history, _ = review.credential_history(jia["id"])
        creds = {c["凭据编号"]: c for c in history["credentials"]}
        assert creds[jia_v1]["状态"] == "已撤回" and creds[jia_v1]["撤回原因"]
        assert creds[jia_v2]["状态"] == "有效" and creds[jia_v2]["风险等级"] == "高风险"


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-v"]))
