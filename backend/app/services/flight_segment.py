"""影像片段领域服务：按区段维护资格、采用和补核状态。

片段是无人机处理的原子对象。同架次不同覆盖区的片段各自独立：
调低一个区段的资格不影响其他区段；未核的画面不能提前记成已采用。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import evidence_rules as rules
from app.store import store

QUALIFY_ACTION = "核对片段"


class FlightSegmentService(BaseModuleService):
    MODULE = "flight_segment"
    ENTITY = "影像片段"
    OPERATION_TERM = "核对片段"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "片段编号", "架次编号", "覆盖区", "关联隐患点", "源移交单",
        "文件清单", "采集时间", "质量结论", "资格状态", "采用状态",
        "关联检查", "签结班次", "补采状态", "处理报告", "备注说明",
    ]
    REQUIRED_FIELDS = ["片段编号", "架次编号", "覆盖区"]
    STATUS_ORDER = ["待核", "有效区段", "资格受限", "补采中", "已补采", "已采用"]
    ACTION_RULES = {
        QUALIFY_ACTION: "有效区段",
        "调低资格": "资格受限",
        "退回补核": "待核",
    }
    NEGATIVE_ACTIONS = ["调低资格", "退回补核"]

    def _create_entry(self, values: dict[str, Any]):
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        entry.setdefault("资格状态", "待核")
        entry.setdefault("采用状态", "未核")
        entry["资格状态"] = entry["资格状态"] or "待核"
        entry["采用状态"] = entry["采用状态"] or "未核"
        entry["status"] = "待核"
        entry.setdefault("补采状态", "")
        entry.setdefault("签收时资格", entry["资格状态"])
        return entry, missing

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        with store.edit_many([rules.SEGMENT_MODULE, rules.SLIP_MODULE]):
            result = self._run_action(entry_id, action, values or {})
            if result[0] is not None:
                slip = rules.find_slip(str(result[0].get("源移交单") or ""))
                if slip is not None:
                    rules.refresh_slip(slip)
            return result

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        values = rules.normalize_values(values, remark)
        if action in (QUALIFY_ACTION, "调低资格", "退回补核"):
            return self._verify(entry, action, values)
        return super()._run_action(entry_id, action, values)

    def _verify(
        self,
        segment: dict[str, Any],
        action: str,
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if segment.get("采用状态") == "已采用":
            return None, (
                f"片段 {segment.get('片段编号')} 已用于签结，资格和采用结果不能再改；"
                "补图/补核留给后续办理"
            ), self._detail(segment)
        if action == QUALIFY_ACTION:
            if segment.get("status") == "资格受限":
                return None, (
                    f"片段 {segment.get('片段编号')} 资格已调低，需补采后才能重新核对"
                ), self._detail(segment)
            if segment.get("status") == "补采中":
                return None, (
                    f"片段 {segment.get('片段编号')} 正在补采，补采件回传后才能核准"
                ), self._detail(segment)
            segment["status"] = "有效区段"
            segment["资格状态"] = "有效"
            segment["pending"] = False
            segment["abnormal"] = False
            segment["核对人"] = str(values.get("核对人") or "")
            segment["核对时间"] = rules.now_text()
            return segment, (
                f"片段 {segment.get('片段编号')} 已核对为有效区段，可用于本班签结"
            ), self._detail(segment)
        if action == "调低资格":
            segment["status"] = "资格受限"
            segment["资格状态"] = "已调低"
            segment["pending"] = True
            segment["abnormal"] = True
            segment["核对人"] = str(values.get("核对人") or "")
            segment["核对时间"] = rules.now_text()
            if values.get("处理报告"):
                segment["处理报告"] = str(values["处理报告"])
            return segment, (
                f"片段 {segment.get('片段编号')} 资格已调低，不得用于签结，损坏区域需补采"
                "（只影响本区段，同架次其他区段不受影响）"
            ), self._detail(segment)
        segment["status"] = "待核"
        segment["资格状态"] = "待核"
        segment["pending"] = True
        segment["abnormal"] = True
        segment["核对人"] = str(values.get("核对人") or "")
        segment["核对时间"] = rules.now_text()
        return segment, (
            f"片段 {segment.get('片段编号')} 退回补核，补核前不计入采用"
        ), self._detail(segment)

    def _detail(self, segment: dict[str, Any]) -> dict[str, Any]:
        return {
            "片段编号": segment.get("片段编号"),
            "架次": segment.get("架次编号"),
            "覆盖区": segment.get("覆盖区"),
            "status": segment.get("status"),
            "资格状态": segment.get("资格状态"),
            "采用状态": segment.get("采用状态"),
            "采集时间": segment.get("采集时间"),
        }
