#!/usr/bin/env python3
"""验收走查脚本：通过 HTTP 完整演练「复核已签保护 + 凭据核对 + 报告签发」剧本。

用法：
    # 先启动后端（建议用独立数据库）：
    WORKBENCH_DB=/tmp/accept.sqlite3 .venv/bin/uvicorn app.main:app --port 8000
    # 另一个终端执行：
    .venv/bin/python scripts/acceptance_scenario.py --base-url http://127.0.0.1:8000

脚本只使用标准库；任何一步断言失败都会以非零码退出并打印原因。
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request


class Client:
    def __init__(self, base_url: str):
        self.base = base_url.rstrip("/")
        self.checks = 0

    def call(self, method: str, path: str, body: dict | None = None):
        data = None
        headers = {"Accept": "application/json"}
        if body is not None:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, (json.loads(raw) if raw else None)
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                return exc.code, json.loads(raw)
            except json.JSONDecodeError:
                return exc.code, {"_raw": raw}

    def get(self, path):
        status, payload = self.call("GET", path)
        assert status == 200, f"GET {path} -> {status}: {payload}"
        return payload

    def post(self, path, body=None):
        status, payload = self.call("POST", path, body or {})
        assert status == 200, f"POST {path} -> {status}: {payload}"
        return payload

    def check(self, condition: bool, label: str, detail: str = ""):
        self.checks += 1
        if not condition:
            raise AssertionError(f"❌ 断言失败：{label} {detail}")
        print(f"  ✅ {label}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--tag", default=time.strftime("%m%d%H%M%S"))
    args = parser.parse_args()
    c = Client(args.base_url)
    tag = args.tag

    health = c.get("/api/health")
    c.check(health.get("ok") is True, "后端健康检查通过", str(health))

    print("\n[1] 登记甲（中风险）、乙（低风险）两条人工意见并执行复核确认")
    jia = c.post("/api/review", {"values": {
        "复核编号": f"REV-{tag}-JIA", "意见方": "甲", "风险等级": "中风险",
        "原评估结果": "模型初判：违约金条款中风险",
        "复核意见": "甲初始意见：违约金比例过高，建议调减",
        "最终结论": "中风险", "证据材料": "甲初始证据：合同第8条",
        "负责人": "经办人",
    }})["entry"]
    yi = c.post("/api/review", {"values": {
        "复核编号": f"REV-{tag}-YI", "意见方": "乙", "风险等级": "低风险",
        "原评估结果": "模型初判：保密条款低风险",
        "复核意见": "乙意见：保密与交付条款完备",
        "最终结论": "低风险", "证据材料": "乙证据：保密协议签署记录",
        "负责人": "经办人",
    }})["entry"]
    c.check(jia["status"] == "草稿" and yi["status"] == "草稿", "两条意见登记为草稿")

    r = c.post(f"/api/review/{jia['id']}/actions", {"action": "复核确认"})
    c.check(r["ok"], "甲执行复核确认成功", r.get("message", ""))
    jia = r["entry"]
    jia_v1 = jia["current_credential"]
    c.check(jia["status"] == "已确认" and jia_v1.endswith("-V1"), "甲状态已确认并生成 V1 签字凭据", jia_v1)

    r = c.post(f"/api/review/{yi['id']}/actions", {"action": "复核确认"})
    yi = r["entry"]
    yi_v1 = yi["current_credential"]
    c.check(r["ok"] and yi["status"] == "已确认", "乙执行复核确认成功", r.get("message", ""))

    print("\n[2] 甲确认后普通提交两次：状态与原签字保持已确认")
    for i in (1, 2):
        r = c.post(f"/api/review/{jia['id']}/actions", {"action": "提交确认"})
        row = c.get(f"/api/review/{jia['id']}")
        c.check(r["ok"] and row["status"] == "已确认", f"第 {i} 次普通提交后甲仍为已确认", r.get("message", ""))
        c.check(row["current_credential"] == jia_v1, f"第 {i} 次提交后原签字凭据不变", row["current_credential"])
    hist = c.get(f"/api/review/{jia['id']}/credentials")
    c.check(len(hist["credentials"]) == 1, "仍只有一份签字凭据（未重复签发）")
    c.check(sum(1 for log in hist["delivery_log"] if log["动作"] == "提交确认") == 2, "两次普通提交均留送达记录")

    print("\n[3] 留一份撤回前已签发的历史报告 H（采用甲 V1）")
    h = c.post("/api/report", {"values": {
        "报告编号": f"REPO-{tag}-HIST", "合同编号": f"CONT-{tag}-1",
        "风险汇总": "撤回前历史报告：甲中风险意见", "建议措施": "调减违约金", "负责人": "经办人",
    }})["entry"]
    r = c.post(f"/api/report/{h['id']}/adopt", {"review_id": jia["id"], "凭据编号": jia_v1})
    c.check(r["ok"], "历史报告采用甲旧凭据 V1", r.get("message", ""))
    r = c.post(f"/api/report/{h['id']}/actions", {"action": "报告确认"})
    c.check(r["ok"], "历史报告在撤回前签发成功", r.get("message", ""))
    h = c.get(f"/api/report/{h['id']}")
    h_issue = h["issuances"][-1]
    c.check(h["status"] == "已确认" and h_issue["采用凭据"][0]["凭据编号"] == jia_v1,
            "历史签发快照指向甲 V1")

    print("\n[4] 准备甲乙草稿 D、整份重开草稿 D2、仅引用乙的独立报告 R/R2（均在撤回前绑定）")
    d = c.post("/api/report", {"values": {
        "报告编号": f"REPO-{tag}-AB", "合同编号": f"CONT-{tag}-AB",
        "风险汇总": "甲乙两项意见综合草稿", "建议措施": "合并处置", "负责人": "经办人",
    }})["entry"]
    c.post(f"/api/report/{d['id']}/adopt", {"review_id": jia["id"]})
    c.post(f"/api/report/{d['id']}/adopt", {"review_id": yi["id"]})

    d2 = c.post("/api/report", {"values": {
        "报告编号": f"REPO-{tag}-AB-REOPEN", "合同编号": f"CONT-{tag}-AB2",
        "风险汇总": "甲乙草稿（将整份重开）", "建议措施": "合并处置", "负责人": "经办人",
    }})["entry"]
    c.post(f"/api/report/{d2['id']}/adopt", {"review_id": jia["id"]})
    c.post(f"/api/report/{d2['id']}/adopt", {"review_id": yi["id"]})

    r_yi = c.post("/api/report", {"values": {
        "报告编号": f"REPO-{tag}-YI", "合同编号": f"CONT-{tag}-YI",
        "风险汇总": "只引用乙的独立报告", "建议措施": "确认保密条款", "负责人": "经办人",
    }})["entry"]
    c.post(f"/api/report/{r_yi['id']}/adopt", {"review_id": yi["id"]})

    r_yi2 = c.post("/api/report", {"values": {
        "报告编号": f"REPO-{tag}-YI2", "合同编号": f"CONT-{tag}-YI2",
        "风险汇总": "重开分支下只引用乙的独立报告", "建议措施": "确认保密条款", "负责人": "经办人",
    }})["entry"]
    c.post(f"/api/report/{r_yi2['id']}/adopt", {"review_id": yi["id"]})

    print("\n[5] 合法撤回甲意见，并重放一次旧的提交确认")
    r = c.post(f"/api/review/{jia['id']}/actions",
               {"action": "撤回记录", "remark": "甲意见关键证据瑕疵，经办人合法撤回"})
    c.check(r["ok"] and r["entry"]["status"] == "已撤回", "甲已合法撤回", r.get("message", ""))
    r = c.post(f"/api/review/{jia['id']}/actions", {"action": "提交确认"})
    row = c.get(f"/api/review/{jia['id']}")
    c.check(r["ok"] and row["status"] == "已撤回", "旧提交重送后甲仍为已撤回（未退回待确认）", r.get("message", ""))
    c.check(len(row["signatures"]) == 1, "普通重送没有生成新的待签意见/新凭据")
    cred = c.get(f"/api/review/{jia['id']}/credentials")
    v1 = next(x for x in cred["credentials"] if x["凭据编号"] == jia_v1)
    c.check(v1["状态"] == "已撤回" and bool(v1.get("撤回原因")), "旧签字仍可回查且真实撤回保留")
    c.check(cred["delivery_log"][-1]["结果"] == "撤回重送忽略", "重送留痕为『撤回重送忽略』")

    print("\n[6] 分支一：续办甲乙草稿，核对凭据（甲受影响、乙原凭据可用）")
    check = c.get(f"/api/report/{d['id']}/credential-check")
    states = {x["意见方"]: x for x in check["checks"]}
    c.check(states["甲"]["ok"] is False and states["甲"]["state"] == "凭据已撤回",
            "核对出甲 V1 已撤回，报告不得采用")
    c.check(states["乙"]["ok"] is True and states["乙"]["采用凭据"] == yi_v1,
            "乙原凭据核对通过，仍可使用")
    r = c.post(f"/api/report/{d['id']}/verify", {})
    c.check(r["ok"], "续办核对已留痕", r.get("message", ""))
    d_row = c.get(f"/api/report/{d['id']}")
    yi_adopt = next(a for a in d_row["adoptions"] if a["意见方"] == "乙")
    c.check(any(rec["类型"] == "续办核对" and rec["结果"] == "通过" for rec in yi_adopt["核对记录"]),
            "乙引用此次续办实际核对过的凭据（留痕）")

    r = c.post(f"/api/report/{d['id']}/issue", {})
    c.check(r["ok"] is False and "撤回" in r["message"], "甲未重签前甲乙草稿签发被阻止", r.get("message", ""))
    r = c.post(f"/api/report/{r_yi['id']}/issue", {})
    c.check(r["ok"], "只引用乙的独立报告（分支一）照常签发", r.get("message", ""))

    print("\n[7] 分支二：整份草稿重开复核，乙也须在同一报告重新核对")
    r = c.post(f"/api/report/{d2['id']}/reopen", {"remark": "整份草稿重开复核"})
    c.check(r["ok"], "D2 已重开复核", r.get("message", ""))
    d2_row = c.get(f"/api/report/{d2['id']}")
    c.check(d2_row["reopen_round"] == 1 and all(a["核对状态"] == "需重新核对" for a in d2_row["adoptions"]),
            "重开后全部采用项（含乙）标记需重新核对")
    r = c.post(f"/api/report/{d2['id']}/issue", {})
    c.check(r["ok"] is False, "旧草稿重开后不可直接签发", r.get("message", ""))
    r = c.post(f"/api/report/{d2['id']}/recheck", {"意见方": "乙"})
    c.check(r["ok"], "乙在同一报告上重新核对通过", r.get("message", ""))
    d2_row = c.get(f"/api/report/{d2['id']}")
    yi2_adopt = next(a for a in d2_row["adoptions"] if a["意见方"] == "乙")
    c.check(yi2_adopt["核对状态"] == "已核对"
            and any(rec["轮次"] == 1 and rec["类型"] == "重新核对" for rec in yi2_adopt["核对记录"]),
            "乙的重新核对记录属于重开第 1 轮")
    r = c.post(f"/api/report/{d2['id']}/issue", {})
    c.check(r["ok"] is False, "甲仍未重办时 D2 签发仍被阻止", r.get("message", ""))
    r = c.post(f"/api/report/{r_yi2['id']}/issue", {})
    c.check(r["ok"], "重开分支下只引用乙的独立报告照常签发", r.get("message", ""))

    print("\n[8] 为甲补充新证据并重签（V2 新签字）")
    r = c.post(f"/api/review/{jia['id']}/correct", {"values": {
        "证据材料": "甲新证据：违约函往来邮件与付款流水",
        "复核意见": "甲更正意见：新证据显示违约情节加重，风险上调为高风险",
        "风险等级": "高风险", "最终结论": "高风险",
    }, "remark": "甲补充新证据后重新签字"})
    c.check(r["ok"] and r["entry"]["status"] == "待确认", "更正材料已登记，甲重新待签", r.get("message", ""))
    r = c.post(f"/api/review/{jia['id']}/actions", {"action": "复核确认"})
    c.check(r["ok"] and r["entry"]["status"] == "已确认", "甲更正意见重签完成", r.get("message", ""))
    jia_v2 = r["entry"]["current_credential"]
    c.check(jia_v2 != jia_v1 and jia_v2.endswith("-V2"), "甲生成 V2 新签字凭据", jia_v2)
    cred = c.get(f"/api/review/{jia['id']}/credentials")
    by_code = {x["凭据编号"]: x for x in cred["credentials"]}
    c.check(by_code[jia_v1]["状态"] == "已撤回", "旧甲签字保持已撤回可回查")
    c.check(by_code[jia_v2]["状态"] == "有效" and by_code[jia_v2]["风险等级"] == "高风险",
            "新甲签字有效且等级为高风险")

    print("\n[9] 续办签发甲乙报告 D：甲引用新签字，乙引用续办核对过的原凭据")
    r = c.post(f"/api/report/{d['id']}/adopt", {"review_id": jia["id"]})
    c.check(r["ok"], "D 的甲采用更新到 V2 新签字", r.get("message", ""))
    r = c.post(f"/api/report/{d['id']}/verify", {})
    c.check(r["ok"] and "全部一致" in r["message"], "D 全部凭据核对通过", r.get("message", ""))
    r = c.post(f"/api/report/{d['id']}/issue", {"remark": "甲重签后续办签发"})
    c.check(r["ok"], "甲乙报告 D 签发成功", r.get("message", ""))
    d_row = c.get(f"/api/report/{d['id']}")
    refs = {x["意见方"]: x for x in d_row["issuances"][-1]["采用凭据"]}
    c.check(refs["甲"]["凭据编号"] == jia_v2, "D 甲引用新签字 V2")
    c.check(refs["甲"]["当时等级"] == "高风险" and "更正意见" in refs["甲"]["当时意见"],
            "D 甲冻结的是更正后意见与当时高风险等级")
    c.check(refs["乙"]["凭据编号"] == yi_v1, "D 乙引用原凭据 V1（此次续办实际核对）")
    c.check(any(rec["类型"] == "续办核对" and rec["结果"] == "通过" for rec in refs["乙"]["核对记录"]),
            "D 乙快照携带续办核对记录")

    print("\n[10] 回查撤回前历史报告 H：仍指向旧甲意见和当时中风险等级")
    h = c.get(f"/api/report/{h['id']}")
    old_ref = h["issuances"][-1]["采用凭据"][0]
    c.check(old_ref["凭据编号"] == jia_v1, "历史报告 H 仍指向旧甲凭据 V1")
    c.check(old_ref["当时等级"] == "中风险" and "违约金比例过高" in old_ref["当时意见"],
            "H 冻结的旧甲意见与当时中风险等级未被后续重签改写")

    print("\n[11] 分支二草稿 D2 在甲重签后补齐同报告核对并签发")
    r = c.post(f"/api/report/{d2['id']}/adopt", {"review_id": jia["id"]})
    c.check(r["ok"], "D2 甲更新采用 V2", r.get("message", ""))
    r = c.post(f"/api/report/{d2['id']}/recheck", {"意见方": "乙"})
    c.check(r["ok"], "D2 乙在重开轮次重新核对通过", r.get("message", ""))
    r = c.post(f"/api/report/{d2['id']}/issue", {})
    c.check(r["ok"], "D2 补齐核对后签发成功", r.get("message", ""))
    d2_row = c.get(f"/api/report/{d2['id']}")
    rrefs = {x["意见方"]: x for x in d2_row["issuances"][-1]["采用凭据"]}
    c.check(rrefs["甲"]["凭据编号"] == jia_v2 and rrefs["乙"]["凭据编号"] == yi_v1,
            "D2 甲乙分别引用新甲签字与原乙凭据")

    print(f"\n🎉 验收走查全部通过：{c.checks} 项断言。tag={tag}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
