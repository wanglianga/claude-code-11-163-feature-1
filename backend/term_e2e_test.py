"""概念术语治理端到端验证（FastAPI TestClient + 独立临时 SQLite）。

场景：
  term_scan     扫描路线：十候选、排除五个同形普通词、确认五网络用法、接口号违规精确定位、
                别处“端口”不掩盖本处错误、第 11 处新候选阻断发布、同句两个 Port 分别呈现
  term_explicit 显式路线：只标五处网络用法（旅游 Port 零打扰）、第 11 处未覆盖阻断、
                源句前插字致码点失配→停止旧位置核查→产品重挂
  term_rules    一个概念两种合法译法、逐项例外不解除全库禁用、例外不随键移动、禁用词撤销、
                收窄译法逐项再确认且不静默换字、发布包保当时规则版本

用法：python term_e2e_test.py [term_scan|term_explicit|term_rules|all]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile

SCENARIOS = ("term_scan", "term_explicit", "term_rules")


class Fail(AssertionError):
    pass


def check(cond: bool, msg: str) -> None:
    if not cond:
        raise Fail(msg)


def expect_error(client, method: str, url: str, status: int, contains: str, **kw):
    resp = getattr(client, method)(url, **kw)
    check(resp.status_code == status, f"{method} {url} 应 {status}，实际 {resp.status_code}: {resp.text}")
    check(contains in resp.text, f"{method} {url} 应含 {contains!r}，实际 {resp.text}")
    return resp


def login(client, username: str, password: str) -> dict[str, str]:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    check(r.status_code == 200, f"登录 {username} 失败: {r.text}")
    return {"X-Username": username}


def setup(client, h_pm, h_term):
    """装载 Port 演示夹具并批准两个概念，返回概念列表与键映射。"""
    r = client.post("/api/term/demo-fixture", headers=h_pm)
    check(r.status_code == 201, f"装载夹具失败: {r.text}")
    # 幂等：再装一次应跳过
    r2 = client.post("/api/term/demo-fixture", headers=h_pm)
    check(r2.json().get("loaded") is False, "夹具必须幂等")
    concepts = {c["concept_no"]: c for c in client.get("/api/term/concepts", headers=h_pm).json()}
    check(set(concepts) == {"CONC-0001", "CONC-0002"}, "应有网络/港口两个草稿概念")
    # 角色隔离：pm 不能批准术语
    expect_error(client, "post", f"/api/term/concepts/{concepts['CONC-0001']['id']}/approve",
                 403, "术语负责人", headers=h_pm, json={"reason": ""})
    for no in ("CONC-0001", "CONC-0002"):
        rr = client.post(f"/api/term/concepts/{concepts[no]['id']}/approve",
                         headers=h_term, json={"reason": f"批准 {no}"})
        check(rr.status_code == 200, rr.text)
        check(rr.json()["current_version"] == 1 and rr.json()["status"] == "approved", "批准后 v1 生效")
    keys = {k["key"]: k for k in client.get("/api/keys", headers=h_pm).json()}
    net_keys = sorted((d for k, d in keys.items() if k.startswith("net.port.")), key=lambda d: d["key"])
    trv_keys = sorted((d for k, d in keys.items() if k.startswith("trv.port.")), key=lambda d: d["key"])
    check(len(net_keys) == 5 and len(trv_keys) == 5, "夹具应各含 5 个网络/港口 Port 键")
    return concepts, keys, net_keys, trv_keys


def tid_map(client, h):
    return {r["key"]: r for r in client.get("/api/translations", params={"language": "zh-CN"}, headers=h).json()}


def save_draft(client, h_trans, key: str, text: str):
    tm = tid_map(client, h_trans)
    r = client.put(f"/api/translations/{tm[key]['id']}/draft", headers=h_trans,
                   json={"target_template": text})
    check(r.status_code == 200, f"保存译稿失败 {key}: {r.text}")


def manual_segment(client, h_trans, occ_id: int, text: str):
    r = client.post(f"/api/term/occurrences/{occ_id}/segments/manual", headers=h_trans,
                    json={"language": "zh-CN", "segment_text": text})
    check(r.status_code == 200, f"译者手划片段失败: {r.text}")
    return r.json()


def occ_map(client, h, **params):
    rows = client.get("/api/term/occurrences", params=params, headers=h).json()
    return rows


# ---------- 场景一：扫描路线 ----------

def scenario_term_scan() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    h_trans = login(c, "trans", "trans123")
    h_term = login(c, "term", "term123")
    counts = {"candidates": 0, "rejected": 0, "confirmed": 0, "violations": 0}

    concepts, keys, net_keys, trv_keys = setup(c, h_pm, h_term)
    net_cid = concepts["CONC-0001"]["id"]

    # 1. 扫描登记词形：恰好十个候选
    r = c.post("/api/term/scan", headers=h_pm)
    check(r.status_code == 200, r.text)
    check(r.json()["created_candidates"] == 10, f"扫描应得 10 候选，实际 {r.json()}")
    counts["candidates"] = 10
    pending = occ_map(c, h_pm, status="pending_candidate")
    check(len(pending) == 10, "待确认候选应为 10")

    # 2. 人工排除五个旅游 Port（同形普通词，不属网络概念）
    for o in pending:
        if o["key"].startswith("trv.port."):
            rr = c.post(f"/api/term/occurrences/{o['id']}/reject", headers=h_pm,
                        json={"note": "旅游港口义，排除出网络端口概念检查"})
            check(rr.status_code == 200 and rr.json()["status"] == "rejected", rr.text)
            counts["rejected"] += 1
    # 3. 确认五个网络 Port 归属网络接口概念
    for o in occ_map(c, h_pm, status="pending_candidate"):
        rr = c.post(f"/api/term/occurrences/{o['id']}/confirm", headers=h_pm,
                    json={"concept_id": net_cid, "note": "网络接口义"})
        check(rr.status_code == 200 and rr.json()["status"] == "active", rr.text)
        counts["confirmed"] += 1
    check(counts["rejected"] == 5 and counts["confirmed"] == 5, "五排除五确认")

    # 4. 译者把 net.port.01 译成禁用词“接口号”，且句中别处还出现了“端口”
    save_draft(c, h_trans, "net.port.01", "接口号（这里不是端口）")
    o01 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.01")
    manual_segment(c, h_trans, o01["id"], "接口号")
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "scan"}).json()
    check(run["ready"] is False and run["findings_count"] >= 1, "有禁用词应判未就绪")
    f01 = next(f for f in run["findings"] if f["key"] == "net.port.01")
    check(f01["bad_term"] == "接口号", "必须能定位不合规词“接口号”")
    check(f01["concept_no"] == "CONC-0001" and f01["source_excerpt"].lower() == "port",
          "必须能定位概念与具体原文用法")
    check(f01["target_segment"] == "接口号", "只核明确划出的片段")
    check("端口" in f01["allowed_terms"], "命中应回带允许译法")
    counts["violations"] += 1
    # 关键：消息别处恰有“端口”也不能掩盖本处仍错
    check(any(f["key"] == "net.port.01" and f["bad_term"] == "接口号" for f in run["findings"]),
          "别处出现“端口”不得掩盖本处禁用词违规")

    # 5. 译者逐处纠正为“端口”，五处全部合规
    for k in net_keys:
        save_draft(c, h_trans, k["key"], "开放端口")
        occ = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == k["key"])
        manual_segment(c, h_trans, occ["id"], "端口")
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "scan"}).json()
    check(run["ready"] is True and run["findings_count"] == 0,
          f"五处纠正后应就绪，实际 {run['blockers']} / {run['findings_count']}")

    # 6. 发布成功且冻结术语规则清单
    rel = c.post("/api/releases", headers=h_pm, json={"language": "zh-CN"})
    check(rel.status_code == 201, rel.text)
    manifest = {m["concept_no"]: m["rule_version"] for m in rel.json()["term_manifest"]}
    check(manifest.get("CONC-0001") == 1 and manifest.get("CONC-0002") == 1, "发布包保当时规则 v1")
    pkg = c.get(f"/api/releases/{rel.json()['id']}/package", headers=h_pm).json()
    check(pkg["term_manifest"], "语言包 JSON 带术语清单")

    # 7. 新增第十一处（实际网络含义）：扫描提出新候选，没核之前两路都不能宣称完成
    new_key = client_create_key(c, h_pm, "net.port.11", "net", "net-page", "Check the port status now")
    r = c.post("/api/term/scan", headers=h_pm)
    check(r.json()["created_candidates"] == 1, "第 11 处应产生 1 个新候选")
    run_scan = c.post("/api/term/checks", headers=h_term,
                      json={"language": "zh-CN", "route": "scan"}).json()
    run_expl = c.post("/api/term/checks", headers=h_term,
                      json={"language": "zh-CN", "route": "explicit"}).json()
    check(run_scan["ready"] is False, "扫描路线：新候选未确认不得就绪")
    check(run_expl["ready"] is False, "显式路线：新用法未标注不得就绪")
    gate = c.get("/api/term/release-gate", params={"language": "zh-CN"}, headers=h_pm).json()
    check(gate["ready"] is False, "闸门必须拦截")
    expect_error(c, "post", "/api/releases", 409, "术语检查尚未就绪",
                 headers=h_pm, json={"language": "zh-CN"})
    # 补齐第 11 处：确认概念 + 译文片段
    o11 = next(o for o in occ_map(c, h_pm, status="pending_candidate") if o["key"] == "net.port.11")
    c.post(f"/api/term/occurrences/{o11['id']}/confirm", headers=h_pm,
           json={"concept_id": net_cid, "note": "网络义"})
    save_draft(c, h_trans, "net.port.11", "检查端口状态")
    o11b = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.11")
    manual_segment(c, h_trans, o11b["id"], "端口")
    gate2 = c.get("/api/term/release-gate", params={"language": "zh-CN"}, headers=h_pm).json()
    check(gate2["ready"] is True, "补齐后两路线就绪")

    # 8. 同句两个 Port 不同义：分别呈现为两条独立用法
    client_create_key(c, h_pm, "mix.port.01", "net", "net-page",
                      "The network port forwards to the old harbor port")
    c.post("/api/term/scan", headers=h_pm)
    mix = [o for o in occ_map(c, h_pm) if o["key"] == "mix.port.01" and o["status"] == "pending_candidate"]
    check(len(mix) == 2 and mix[0]["start"] != mix[1]["start"], "同句两个 Port 是两个独立码点用法")
    travel_cid = concepts["CONC-0002"]["id"]
    c.post(f"/api/term/occurrences/{mix[0]['id']}/confirm", headers=h_pm, json={"concept_id": net_cid})
    c.post(f"/api/term/occurrences/{mix[1]['id']}/confirm", headers=h_pm, json={"concept_id": travel_cid})
    confirmed = {o["concept_no"] for o in occ_map(c, h_pm, key_id=mix[0]["key_id"]) if o["status"] == "active"}
    check(confirmed == {"CONC-0001", "CONC-0002"}, "同句异义必须分别挂到两个概念")
    return counts


def client_create_key(client, h, key: str, page: str, ctx: str, source: str) -> dict:
    r = client.post("/api/keys", headers=h, json={
        "key": key, "page_code": page, "context_tag": ctx,
        "description": key, "sample_data": {}, "source_template": source})
    check(r.status_code == 201, f"建键失败 {key}: {r.text}")
    return r.json()


# ---------- 场景二：显式路线 ----------

def scenario_term_explicit() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    h_trans = login(c, "trans", "trans123")
    h_term = login(c, "term", "term123")
    counts = {"annotated": 0, "reattached": 0}

    concepts, keys, net_keys, trv_keys = setup(c, h_pm, h_term)
    net_cid = concepts["CONC-0001"]["id"]

    # 1. 显式标注五处网络用法（产品在稳定码点标概念）；旅游 Port 一律不标
    uncovered = c.get("/api/term/uncovered", params={"language": "zh-CN"}, headers=h_pm).json()
    net_spans = [u for u in uncovered if u["key"].startswith("net.port.")]
    check(len(net_spans) == 5, "网络页应有 5 个可标注 Port 码点")
    for u in net_spans:
        r = c.post("/api/term/annotate", headers=h_pm, json={
            "key_id": u["key_id"], "branch": u["branch"],
            "start": u["start"], "end": u["end"], "concept_id": net_cid})
        check(r.status_code == 200 and r.json()["status"] == "active", r.text)
        counts["annotated"] += 1
    active = occ_map(c, h_pm, route="explicit", status="active")
    check(len(active) == 5, "显式路线只产生 5 条已核用法（旅游 Port 零提醒）")

    # 五处配译文片段
    for o in active:
        save_draft(c, h_trans, o["key"], "开放端口")
        manual_segment(c, h_trans, o["id"], "端口")

    # 2. 显式检查只看这五处：旅游 Port 不产生无关提醒，路线就绪
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "explicit"}).json()
    check(run["ready"] is True and run["active_usages"] == 5 and run["findings_count"] == 0,
          f"显式只核五处且应就绪: {run}")
    check(all("trv.port" not in b for b in run["blockers"]), "旅游 Port 不应出现在显式阻塞里")

    # 3. 新增第十一处网络 Port：未补标前显式路线以“未完成覆盖”精确阻塞
    client_create_key(c, h_pm, "net.port.11", "net", "net-page", "Check the port status now")
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "explicit"}).json()
    check(run["ready"] is False, "第 11 处未标注必须拦截")
    check(any("net.port.11" in b and "未完成覆盖" in b for b in run["blockers"]),
          f"应公开未覆盖消息: {run['blockers']}")
    u11 = next(u for u in c.get("/api/term/uncovered", params={"language": "zh-CN"}, headers=h_pm).json()
               if u["key"] == "net.port.11")
    c.post("/api/term/annotate", headers=h_pm, json={
        "key_id": u11["key_id"], "branch": u11["branch"], "start": u11["start"],
        "end": u11["end"], "concept_id": net_cid})
    save_draft(c, h_trans, "net.port.11", "检查端口状态")
    o11 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.11")
    manual_segment(c, h_trans, o11["id"], "端口")
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "explicit"}).json()
    check(run["ready"] is True, "补标并配片段后就绪")

    # 4. 源句前插字：旧码点范围失配，停止沿旧位置核查，交产品重挂（不猜相同下标）
    target = net_keys[0]
    old_occ = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == target["key"])
    old_start = old_occ["start"]
    prefix = "Please "
    cur = next(k for k in c.get("/api/keys", headers=h_pm).json() if k["key"] == target["key"])
    r = c.patch(f"/api/keys/{cur['id']}", headers=h_pm,
                json={"source_template": prefix + cur["source_template"]})
    check(r.status_code == 200, r.text)
    broken = occ_map(c, h_pm, status="broken")
    b = next((o for o in broken if o["key"] == target["key"]), None)
    check(b is not None, "前插字后旧标注必须置为失配 broken")
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "explicit"}).json()
    check(run["ready"] is False and any("失配" in x for x in run["blockers"]), "失配用法阻断就绪")
    # 产品在当前原文重新定位（新下标 = 旧下标 + 前缀长度），不沿用旧下标
    cur = next(k for k in c.get("/api/keys", headers=h_pm).json() if k["key"] == target["key"])
    check(cur["source_template"].startswith(prefix), "确认源文已前插字")
    new_text = cur["source_template"]
    idx = new_text.lower().find("port")
    rr = c.post(f"/api/term/occurrences/{b['id']}/reattach", headers=h_pm,
                json={"branch": "text", "start": idx, "end": idx + 4})
    check(rr.status_code == 200 and rr.json()["status"] == "active", rr.text)
    check(idx == old_start + len(prefix), "新码点随前插字后移，证明没有猜相同下标")
    # 重挂后旧译文片段已作废，须译者重新划出
    reattached = rr.json()
    check(not reattached["segments"], "重挂应清空旧片段，等待重新确认")
    save_draft(c, h_trans, target["key"], "请开放端口")
    o_new = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == target["key"])
    manual_segment(c, h_trans, o_new["id"], "端口")
    counts["reattached"] += 1
    run = c.post("/api/term/checks", headers=h_term,
                 json={"language": "zh-CN", "route": "explicit"}).json()
    check(run["ready"] is True, "重挂并重认片段后恢复就绪")
    return counts


# ---------- 场景三：译法规则、例外与收窄 ----------

def scenario_term_rules() -> dict:
    from fastapi.testclient import TestClient
    from app.main import app, SESSIONS
    from app.seed import seed

    seed()
    SESSIONS.clear()
    c = TestClient(app)
    h_pm = login(c, "pm", "pm123")
    h_trans = login(c, "trans", "trans123")
    h_term = login(c, "term", "term123")
    counts = {"exceptions": 0, "revoked": 0, "reopened": 0}

    concepts, keys, net_keys, trv_keys = setup(c, h_pm, h_term)
    net = concepts["CONC-0001"]
    net_cid = net["id"]
    c.post("/api/term/scan", headers=h_pm)
    for o in occ_map(c, h_pm, status="pending_candidate"):
        if o["key"].startswith("net.port."):
            c.post(f"/api/term/occurrences/{o['id']}/confirm", headers=h_pm,
                   json={"concept_id": net_cid})
        else:
            c.post(f"/api/term/occurrences/{o['id']}/reject", headers=h_pm,
                   json={"note": "港口义排除"})

    # 1. 一个概念两种合法译法：扩到 [端口, 通讯口] 并批准 v2
    r = c.patch(f"/api/term/concepts/{net_cid}", headers=h_term, json={
        "rules": {"zh-CN": {"allowed_terms": ["端口", "通讯口"], "forbidden_terms": ["接口号"]}}})
    check(r.status_code == 200 and r.json()["status"] == "draft", "编辑后回草稿")
    r = c.post(f"/api/term/concepts/{net_cid}/approve", headers=h_term, json={"reason": "增加合法译法通讯口"})
    check(r.json()["current_version"] == 2, "扩译法后 v2")
    save_draft(c, h_trans, "net.port.01", "开放端口")
    save_draft(c, h_trans, "net.port.02", "开放通讯口")
    for key, seg in (("net.port.01", "端口"), ("net.port.02", "通讯口")):
        occ = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == key)
        manual_segment(c, h_trans, occ["id"], seg)
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(run["findings_count"] == 0, "两种合法译法都应通过")

    # 2. 禁用词 + 逐项例外：只豁免一个键，不解除全库禁用
    save_draft(c, h_trans, "net.port.03", "接口号")
    o03 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.03")
    manual_segment(c, h_trans, o03["id"], "接口号")
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(any(f["key"] == "net.port.03" and f["bad_term"] == "接口号" for f in run["findings"]),
          "net.port.03 禁用词先判违规")
    # pm 无权批例外
    expect_error(c, "post", "/api/term/exceptions", 403, "术语负责人", headers=h_pm, json={
        "concept_id": net_cid, "key_id": o03["key_id"], "language": "zh-CN",
        "approved_text": "接口号", "reason": "x"})
    # 理由为空也要拒绝
    expect_error(c, "post", "/api/term/exceptions", 422, "理由", headers=h_term, json={
        "concept_id": net_cid, "key_id": o03["key_id"], "language": "zh-CN",
        "approved_text": "接口号", "reason": ""})
    er = c.post("/api/term/exceptions", headers=h_term, json={
        "concept_id": net_cid, "key_id": o03["key_id"], "language": "zh-CN",
        "approved_text": "接口号", "reason": "该键是已注册特殊品牌按钮，仅此键特批",
        "occurrence_id": o03["id"]})
    check(er.status_code == 201, er.text)
    counts["exceptions"] += 1
    # 另一个键同样写禁用词：例外不外溢，仍违规
    save_draft(c, h_trans, "net.port.04", "接口号")
    o04 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.04")
    manual_segment(c, h_trans, o04["id"], "接口号")
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(not any(f["key"] == "net.port.03" for f in run["findings"]), "例外键 net.port.03 被豁免")
    check(any(f["key"] == "net.port.04" for f in run["findings"]), "net.port.04 仍违规：例外不解除全库禁用")

    # 3. 例外不随产品“键移动”而迁移：把特批写法用到新键依然违规（例外绑定原 key_id）
    save_draft(c, h_trans, "net.port.05", "接口号")
    o05 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.05")
    manual_segment(c, h_trans, o05["id"], "接口号")
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(any(f["key"] == "net.port.05" for f in run["findings"]), "例外只认原键，不跟随产品移动到别的键")

    # 4. 撤销例外 → 禁用词立即重新适用
    exc_id = er.json()["id"]
    rr = c.post(f"/api/term/exceptions/{exc_id}/revoke", headers=h_term)
    check(rr.status_code == 200 and rr.json()["status"] == "revoked", rr.text)
    counts["revoked"] += 1
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(any(f["key"] == "net.port.03" and f["bad_term"] == "接口号" for f in run["findings"]),
          "撤销后 net.port.03 禁用词恢复拦截")

    # 5. 收窄可用译法（去掉通讯口）→ 已确认片段逐项重开，不静默全局换字；发布包保当时规则
    # 先让全部网络键合规并发布 B1（规则 v2，允许通讯口）
    for k in net_keys:
        occ = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == k["key"])
        if k["key"] == "net.port.02":
            save_draft(c, h_trans, k["key"], "开放通讯口")
            manual_segment(c, h_trans, occ["id"], "通讯口")
        elif k["key"] in ("net.port.03", "net.port.04", "net.port.05"):
            save_draft(c, h_trans, k["key"], "开放端口")
            manual_segment(c, h_trans, occ["id"], "端口")
        else:
            save_draft(c, h_trans, k["key"], "开放端口")
            manual_segment(c, h_trans, occ["id"], "端口")
    run = c.post("/api/term/checks", headers=h_term, json={"language": "zh-CN", "route": "scan"}).json()
    check(run["ready"] is True, f"收窄前应就绪: {run['blockers']}")
    b1 = c.post("/api/releases", headers=h_pm, json={"language": "zh-CN"}).json()
    check({m["concept_no"]: m["rule_version"] for m in b1["term_manifest"]}["CONC-0001"] == 2,
          "B1 冻结收窄前规则 v2")
    # 收窄到只剩“端口”，批准 v3
    r = c.patch(f"/api/term/concepts/{net_cid}", headers=h_term, json={
        "rules": {"zh-CN": {"allowed_terms": ["端口"], "forbidden_terms": ["接口号"]}}})
    check(r.status_code == 200, r.text)
    ap = c.post(f"/api/term/concepts/{net_cid}/approve", headers=h_term,
                json={"reason": "收窄：移除通讯口"})
    check(ap.status_code == 200, ap.text)
    check(ap.json()["current_version"] == 3 and ap.json()["narrowed_languages"] == ["zh-CN"],
          "应收窄 zh-CN 并报告")
    check(len(ap.json()["reopened_segments"]) >= 1, "受影响的已确认通讯口片段必须逐项重开")
    counts["reopened"] = len(ap.json()["reopened_segments"])
    # 译文没有被程序静默改写：net.port.02 仍是“通讯口”
    tm = tid_map(c, h_trans)
    check(tm["net.port.02"]["target_template"] == "开放通讯口", "严禁静默全局换字，译文保持人工原文")
    # 新发布被阻断：须逐项再确认
    expect_error(c, "post", "/api/releases", 409, "术语检查尚未就绪",
                 headers=h_pm, json={"language": "zh-CN"})
    # 译者逐项改回“端口”并重新确认后才放行
    o02 = next(o for o in occ_map(c, h_pm, status="active") if o["key"] == "net.port.02")
    save_draft(c, h_trans, "net.port.02", "开放端口")
    manual_segment(c, h_trans, o02["id"], "端口")
    gate = c.get("/api/term/release-gate", params={"language": "zh-CN"}, headers=h_pm).json()
    check(gate["ready"] is True, "逐项确认后就绪")
    b2 = c.post("/api/releases", headers=h_pm, json={"language": "zh-CN"}).json()
    check({m["concept_no"]: m["rule_version"] for m in b2["term_manifest"]}["CONC-0001"] == 3,
          "B2 采用新规则 v3")
    # 历史包 B1 仍保 v2
    b1_again = c.get(f"/api/releases/{b1['id']}", headers=h_pm).json()
    check({m["concept_no"]: m["rule_version"] for m in b1_again["term_manifest"]}["CONC-0001"] == 2,
          "发布包继续保当时规则，不收窄影响历史包")
    return counts


def run_one(name: str) -> dict:
    tmp = tempfile.mkdtemp(prefix=f"i18n-term-{name}-")
    env = {**os.environ, "APP_DATA_DIR": tmp}
    here = os.path.dirname(os.path.abspath(__file__))
    code = (
        "import sys, json; "
        f"sys.path.insert(0, {here!r}); "
        f"from term_e2e_test import scenario_{name} as f; "
        "print('RESULT=' + json.dumps(f(), ensure_ascii=False))"
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        print(proc.stdout)
        print(proc.stderr)
        raise Fail(f"场景 {name} 失败")
    line = next(l for l in proc.stdout.splitlines() if l.startswith("RESULT="))
    return json.loads(line[len("RESULT="):])


def main() -> None:
    target = sys.argv[1] if len(sys.argv) > 1 else "all"
    names = SCENARIOS if target == "all" else (target,)
    for name in names:
        print(f"[OK] 场景 {name}: {json.dumps(run_one(name), ensure_ascii=False)}")
    print("TERM_E2E_ALL_PASSED")


if __name__ == "__main__":
    main()
