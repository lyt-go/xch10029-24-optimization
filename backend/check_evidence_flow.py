"""现场取证移交办理的端到端核对脚本（独立临时库，不动运行数据）。

用法：
    cd backend && .venv/bin/python check_evidence_flow.py

覆盖 DR-229 一同一架次两覆盖区的办理口径：
- 甲已收 FL-610 并领待签号；FL-611 迟到并带回前段坏帧报告。
- 无人机席只调低 B1；乙用仍有效的 B2 签本点当班结论；甲恢复原页面被拒。
- 未核 B3、坏帧 B1 不得计入采用；同架次另一覆盖区/上一批影像不能替补。
- 补采与补图只对后续办理生效；已签结检查保留实际片段和采集时间。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
os.environ["WORKBENCH_DB"] = str(
    Path(tempfile.mkdtemp(prefix="evidence-flow-")) / "workbench.sqlite3"
)

from app.services import service_for  # noqa: E402
from app.services import evidence_rules as rules  # noqa: E402
from app.store import store  # noqa: E402


def act(module: str, entry_id: int, action: str, values: dict | None = None):
    service = service_for(module)
    assert service is not None, module
    entry, message, detail = service.run_action(entry_id, action, values or {})
    return entry is not None, message, detail


def check(label: str, condition: bool, message: str = "") -> None:
    status = "PASS" if condition else "FAIL"
    print(f"[{status}] {label}")
    if not condition:
        raise SystemExit(f"核对失败：{label} {message}")


def main() -> None:
    # 1. 初始材料：甲已收 FL-610 并领待签号；FL-611 迟到移交。
    fl610 = rules.find_slip("FL-610")
    fl611 = rules.find_slip("FL-611")
    check("FL-610 已签收且有甲领取的待签号",
          fl610 is not None and fl610.get("待签号状态") == "已领")
    check("FL-611 迟到移交已签收，附件按接收时刻留存",
          fl611 is not None and fl611.get("status") == "已签收"
          and len(fl611.get("附件快照") or []) == 3)
    check("DR-229 同架次两覆盖区各自独立",
          {rules.area_code(s.get("覆盖区")) for s in store.rows("flight_segment")
           if s.get("架次编号") == "DR-229"} >= {"A", "B"})

    # 2. 无人机席核准迟到坏帧报告，只调低 B1，B2 保持有效。
    ok, message, _ = act("drone_survey", 4, "片段核准", {
        "移交单号": "FL-611", "片段编号": "DR-229-B1",
        "资格结论": "已调低", "处理报告": "迟到坏帧报告核准：B1 前段坏帧",
    })
    check("无人机席核准坏帧并调低 B1", ok, message)
    b1 = next(r for r in store.rows("flight_segment") if r["片段编号"] == "DR-229-B1")
    b2 = next(r for r in store.rows("flight_segment") if r["片段编号"] == "DR-229-B2")
    check("B1 资格受限", b1["status"] == "资格受限" and b1["资格状态"] == "已调低")
    check("同架次 B2 仍为有效区段", b2["status"] == "有效区段" and b2["资格状态"] == "有效")

    # 3. 未核/坏帧/别架次都不能用于签结。
    ok, message, _ = act("site_inspect", 6, "现场签认", {
        "移交单号": "FL-611", "片段编号": "DR-229-B1", "待签号": "TQ-20261204-02"})
    check("资格已调低的 B1 不能签结", not ok, message)
    ok, message, _ = act("site_inspect", 6, "现场签认", {
        "移交单号": "FL-611", "片段编号": "DR-229-B3", "待签号": "TQ-20261204-02"})
    check("未核 B3 不得计入采用", not ok, message)
    ok, message, _ = act("site_inspect", 6, "现场签认", {
        "移交单号": "FL-611", "片段编号": "DR-227-X", "待签号": "TQ-20261204-02"})
    check("同点另一侧/另一架次不能替补 FL-611", not ok, message)

    # 4. 乙抢先点现场签认，用仍有效的 B2 签本点当班结论。
    ok, message, detail = act("site_inspect", 6, "现场签认", {
        "移交单号": "FL-611", "片段编号": "DR-229-B2",
        "待签号": "TQ-20261204-02", "现场结论": "情况稳定"})
    check("乙用 B2 签结本点当前班次", ok, message)
    check("实际采用结果由服务端写回 B2",
          detail is not None and detail["实际采用片段"] == "DR-229-B2")
    check("已签结检查保留实际采集时间",
          store.find("site_inspect", 6)["采用采集时间"] == "2026-12-04 09:05 - 09:18")
    check("B2 只被采用一次",
          sum(1 for r in store.rows("flight_segment")
              if r.get("片段编号") == "DR-229-B2" and r.get("采用状态") == "已采用") == 1)

    # 5. 甲恢复原待签页面：不能再签一份当班结论。
    ok, message, detail = act("site_inspect", 5, "现场签认", {
        "移交单号": "FL-610", "片段编号": "DR-229-A", "待签号": "TQ-20261204-01"})
    check("甲恢复后不能再用原待签号签结", not ok, message)
    check("服务端返回实际签结人和片段",
          detail is not None and detail.get("实际签结人") == "现场乙"
          and detail.get("实际采用片段") == "DR-229-B2")
    check("甲的待签号已作废", rules.find_slip("FL-610")["待签号状态"] == "已作废")
    check("A 区片段未被采用", next(
        r for r in store.rows("flight_segment") if r["片段编号"] == "DR-229-A"
    )["采用状态"] == "未采用")

    # 6. 缺片继续待核，原附件仍可按当时的附件查。
    handover = rules.find_slip("FL-611")
    check("缺片清单包含 B1 与 B3",
          "DR-229-B1" in handover["缺片清单"] and "DR-229-B3" in handover["缺片清单"])
    snapshot_no = [a["片段编号"] for a in handover["附件快照"]]
    check("签收快照仍保留 B1/B2/B3", snapshot_no == ["DR-229-B1", "DR-229-B2", "DR-229-B3"])

    # 7. 损坏区域补采：登记后待核，核准后记为已补采，只对后续办理生效。
    ok, message, _ = act("drone_survey", 4, "登记补采", {
        "移交单号": "FL-611", "片段编号": "DR-229-B1",
        "补采片段编号": "DR-229-B1-R1"})
    check("登记损坏区域补采", ok, message)
    resupply = next(r for r in store.rows("flight_segment")
                    if r["片段编号"] == "DR-229-B1-R1")
    check("补采件核准前未计入采用", resupply["采用状态"] == "未核")
    ok, message, _ = act("drone_survey", 4, "核准补采", {
        "移交单号": "FL-611", "片段编号": "DR-229-B1",
        "补采片段编号": "DR-229-B1-R1", "质量结论": "补采画面已核"})
    check("核准补采件", ok, message)
    check("补采件归属后续办理", resupply.get("签结班次") == "后续办理")
    check("已签结检查不回溯改写",
          store.find("site_inspect", 6)["采用片段"] == "DR-229-B2")

    # 8. 补图只对后续办理生效。
    ok, message, _ = act("handover_slip", 2, "补充图件", {
        "片段编号": "DR-229-B3", "补图片段编号": "DR-229-B3-G1"})
    check("补图受理并标记后续办理", ok and "后续办理" in message, message)
    supplement = next(r for r in store.rows("flight_segment")
                      if r["片段编号"] == "DR-229-B3-G1")
    check("补图件未核且不进入已采用", supplement["采用状态"] == "未核")
    check("原签结结果保持 B2",
          store.find("site_inspect", 6)["采用片段"] == "DR-229-B2")

    # 9. 上一批已签范围不变，也不能替补。
    fl609 = rules.find_slip("FL-609")
    check("FL-609 仍为已签结且采用 DR-227-X",
          fl609["status"] == "已签结" and "DR-227-X" in fl609["签结结果"])
    check("上一批影像不属于 DR-229",
          next(r for r in store.rows("flight_segment")
               if r["片段编号"] == "DR-227-X")["架次编号"] == "DR-227")

    print("\n全部核对通过。")


if __name__ == "__main__":
    main()
