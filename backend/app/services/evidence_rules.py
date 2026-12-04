"""现场取证移交的共享规则：架次、片段、覆盖区、缺片与签结口径。

无人机席、现场检查、移交单三个模块都按同一套口径判断：
- 片段必须属于移交单所在架次，且覆盖区与移交单一致；同点另一侧、另一架次
  即使文件名相同也不能替补。
- 只有已补核的有效区段才能计入采用；未核、资格受限、损坏待补采的片段
  只能留在缺片/补核清单里。
- 同一个有效区段只能签成一份当班结论；已签过的检查冻结所用片段和采集时间。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from app.store import store

SEGMENT_MODULE = "flight_segment"
SLIP_MODULE = "handover_slip"
CHECK_MODULE = "site_inspect"


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def normalize_values(values: dict[str, Any] | None, remark: str | None = None) -> dict[str, Any]:
    """把前端/接口里的常用叫法归一到领域字段；再从备注里兜底提取编号。"""
    raw = dict(values or {})
    aliases = {
        "移交单号": ("移交单号", "移交单", "现场取证移交单", "slip", "FL", "fl"),
        "片段编号": ("片段编号", "片段", "采用片段", "segment", "片段号"),
        "待签号": ("待签号", "签号", "pending_no", "ticket"),
        "现场结论": ("现场结论", "结论", "检查结论"),
        "处理报告": ("处理报告", "数据报告", "报告"),
        "资格结论": ("资格结论", "结论资格", "资格"),
        "补采片段编号": ("补采片段编号", "补采片段", "补采号"),
        "补图片段编号": ("补图片段编号", "补图片段", "补图号"),
        "覆盖区": ("覆盖区", "区段", "覆盖区域"),
        "操作员": ("操作员", "处理人", "无人机席"),
        "核对人": ("核对人", "审核人", "操作员"),
        "接收人": ("接收人", "签收人"),
        "文件清单": ("文件清单", "附件", "文件"),
        "采集时间": ("采集时间", "拍摄时间"),
    }
    for canonical, names in aliases.items():
        if raw.get(canonical):
            continue
        for name in names:
            if raw.get(name):
                raw[canonical] = raw[name]
                break
    text = " ".join(str(raw.get(name) or "") for name in aliases["处理报告"])
    text = f"{remark or ''} {text}"
    import re

    if not raw.get("移交单号"):
        match = re.search(r"FL[-\s]?(\d+)", text, re.IGNORECASE)
        if match:
            raw["移交单号"] = f"FL-{match.group(1)}"
    if not raw.get("片段编号"):
        match = re.search(r"(DR[-\s]?\d+[-\s]?[A-Za-z0-9]+)", text)
        if match:
            raw["片段编号"] = match.group(1).replace(" ", "")
    if not raw.get("待签号"):
        match = re.search(r"TQ[-\s]?\d{8}[-\s]?\d+", text)
        if match:
            raw["待签号"] = match.group(0).replace(" ", "")
    return raw


def area_code(text: Any) -> str:
    """从“危岩体A区/危岩体B区北段/HP-25002映秀崩塌区”等描述里取覆盖区代号。"""
    raw = str(text or "")
    for code in ("A", "B", "C", "D"):
        if f"{code}区" in raw:
            return code
    return ""


def find_slip(slip_no: str) -> dict[str, Any] | None:
    return next(
        (row for row in store.rows(SLIP_MODULE) if row.get("移交单号") == slip_no),
        None,
    )


def segments_of(slip: dict[str, Any]) -> list[dict[str, Any]]:
    """移交单名下的片段：按源移交单归属，兼容附件快照里登记过的片段。"""
    snapped = {
        str(item.get("片段编号"))
        for item in slip.get("附件快照") or []
        if isinstance(item, dict)
    }
    return [
        row for row in store.rows(SEGMENT_MODULE)
        if row.get("源移交单") == slip.get("移交单号")
        or row.get("片段编号") in snapped
    ]


def segment_ref(segment: dict[str, Any]) -> str:
    """附件引用：架次#片段（移交单），现场检查的附件列表据此定位到关联架次。"""
    return (
        f"{segment.get('架次编号', '')}#{segment.get('片段编号', '')}"
        f"（{segment.get('源移交单') or '未随单'}）"
    )


def attachment_snapshot(slip: dict[str, Any]) -> list[dict[str, Any]]:
    """签收时刻的附件快照，之后补图/补核不覆盖它，原移交材料仍按当时附件可查。

    快照只收接收时已经在移交单名下、且属于本单覆盖区的片段；补图件和
    其他覆盖区的片段不进快照。
    """
    code = area_code(slip.get("覆盖区"))
    items = []
    for segment in segments_of(slip):
        if code and area_code(segment.get("覆盖区")) != code:
            continue
        if segment.get("补图来源") or segment.get("补采来源"):
            continue
        items.append({
            "片段编号": segment.get("片段编号"),
            "架次编号": segment.get("架次编号"),
            "覆盖区": segment.get("覆盖区"),
            "文件清单": segment.get("文件清单"),
            "采集时间": segment.get("采集时间"),
            "资格状态": segment.get("签收时资格") or segment.get("资格状态"),
            "附件引用": segment_ref(segment),
        })
    return items


def is_valid_segment(segment: dict[str, Any]) -> bool:
    """可用于签结的有效区段：资格有效、已核、且尚未被采用。

    补采件在核准补采后状态是“已补采”，也按有效区段处理。
    """
    return (
        segment.get("资格状态") == "有效"
        and segment.get("status") in ("有效区段", "已补采")
        and segment.get("采用状态") in ("未采用", "待采用")
    )


def _describe_pending(segment: dict[str, Any]) -> str:
    status = str(segment.get("status") or "")
    qualification = str(segment.get("资格状态") or "")
    if status == "待核" or qualification == "待核":
        return "未核，留补核"
    if status == "资格受限" or qualification == "已调低":
        if segment.get("补采状态") == "已补采":
            return "资格已调低，损坏区域已补采"
        if segment.get("补采状态") == "补采中":
            return "资格已调低，损坏区域补采中"
        return "资格已调低，损坏区域待补采"
    if status == "补采中":
        return "补采中，待回传核对"
    if status == "已补采":
        if qualification == "有效" and segment.get("采用状态") != "已采用":
            return "补采已核，可签结"
        return "补采已核，原区段资格仍受限"
    if segment.get("采用状态") == "已采用":
        return "已采用"
    if segment.get("采用状态") == "待采用":
        return "已核准待签结"
    if qualification == "有效" and status in ("有效区段", "已补采"):
        return "已核有效，待签结"
    return status or "待核"


def refresh_slip(slip: dict[str, Any]) -> dict[str, Any]:
    """把移交单上的缺片清单与状态对齐当前片段表（未签名/补图后都可刷新）。"""
    if slip.get("status") == "已作废":
        slip["缺片清单"] = "移交单已作废"
        return slip
    slip["缺片清单"] = missing_text(slip)
    if slip.get("status") == "已签收" and slip_all_adopted(slip):
        slip["status"] = "已签结"
        slip["签结结果"] = slip.get("签结结果") or "全部片段已采用"
    return slip


def missing_segments(slip: dict[str, Any]) -> list[dict[str, Any]]:
    """本移交单覆盖范围内尚未被采用的片段，缺片继续待核/待补采。"""
    code = area_code(slip.get("覆盖区"))
    missing = []
    for segment in segments_of(slip):
        if code and area_code(segment.get("覆盖区")) != code:
            continue
        if segment.get("采用状态") == "已采用":
            continue
        pending_state = _describe_pending(segment)
        missing.append({
            "片段编号": segment.get("片段编号"),
            "覆盖区": segment.get("覆盖区"),
            "status": segment.get("status"),
            "资格状态": segment.get("资格状态"),
            "补采状态": segment.get("补采状态", ""),
            "可签结": pending_state in ("已核准待签结", "补采已核，可签结"),
            "说明": pending_state,
        })
    return missing


def missing_text(slip: dict[str, Any]) -> str:
    items = missing_segments(slip)
    if not items:
        return "无缺片"
    return "；".join(
        f"{item['片段编号']}（{item['说明']}）" for item in items
    )


def slip_all_adopted(slip: dict[str, Any]) -> bool:
    code = area_code(slip.get("覆盖区"))
    related = [
        segment for segment in segments_of(slip)
        if not code or area_code(segment.get("覆盖区")) == code
    ]
    return bool(related) and all(
        segment.get("采用状态") == "已采用" for segment in related
    )


def shift_closed_slip(slip: dict[str, Any], shift: str | None = None) -> dict[str, Any] | None:
    """指定班次（默认移交单自己的班次）在本点已签结的移交单。"""
    code = area_code(slip.get("覆盖区"))
    shift = str(shift or slip.get("检查班次") or "")
    for other in store.rows(SLIP_MODULE):
        if other.get("关联隐患点") != slip.get("关联隐患点"):
            continue
        if str(other.get("检查班次")) != shift:
            continue
        if other.get("待签号状态") != "已用":
            continue
        other_code = area_code(other.get("覆盖区"))
        if code and other_code and other_code != code:
            continue
        return other
    return None


def next_pending_number() -> str:
    prefix = f"TQ-{datetime.now().strftime('%Y%m%d')}-"
    issued = [
        str(row.get("待签号") or "")
        for row in store.rows(SLIP_MODULE)
        if str(row.get("待签号") or "").startswith(prefix)
    ]
    return f"{prefix}{len(issued) + 1:02d}"


def find_check(entry_id: int) -> dict[str, Any] | None:
    return store.find(CHECK_MODULE, entry_id)


def inspection_attachments(entry_id: int) -> dict[str, Any] | None:
    """现场检查的附件列表：每条都能定位到关联架次、片段和来源移交单。

    已签结时只列实际采用的片段（冻结所用片段和采集时间）；未签结时列出
    本单名下全部片段，并区分哪些还没核过。
    """
    check = find_check(entry_id)
    if check is None:
        return None
    slip = find_slip(str(check.get("关联移交单") or ""))
    signed = check.get("签结状态") == "已签结"
    items: list[dict[str, Any]] = []

    def add(segment: dict[str, Any], actual: bool) -> None:
        items.append({
            "片段编号": segment.get("片段编号"),
            "架次编号": segment.get("架次编号"),
            "覆盖区": segment.get("覆盖区"),
            "文件清单": segment.get("文件清单"),
            "采集时间": segment.get("采集时间"),
            "移交单号": segment.get("源移交单"),
            "附件引用": segment_ref(segment),
            "资格状态": segment.get("资格状态"),
            "采用状态": segment.get("采用状态"),
            "是否实际采用": actual,
        })

    segment_no = str(check.get("采用片段") or "")
    if segment_no:
        segment = next(
            (row for row in store.rows(SEGMENT_MODULE)
             if row.get("片段编号") == segment_no),
            None,
        )
        if segment:
            add(segment, True)
    if slip is not None and not signed:
        for segment in segments_of(slip):
            if segment.get("片段编号") == segment_no:
                continue
            add(segment, False)

    attachments = slip.get("附件快照") if slip is not None else None
    return {
        "inspection": check,
        "slip": slip,
        "sortie": (slip or {}).get("架次编号") or check.get("关联架次"),
        "signed": signed,
        "attachments": attachments or [],
        "missing": missing_segments(slip) if slip is not None and not signed else [],
        "items": items,
    }
