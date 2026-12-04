"""无人机巡查领域服务：航拍任务状态 + 按覆盖区逐段核准数据处理结果。

同一架次可以带多个覆盖区（如 DR-229 的 A 区与 B 区），每个覆盖区有自己的
片段、资格和采用结果。无人机席处理的是“片段”，不是整个架次：
- 迟到移交带回坏帧报告时，只调低对应区段（如 B1）的资格，其他区段保持有效。
- 损坏区段需要补采；补采件核过之前不能计入采用。
- 同点另一侧、另一架次的画面不能替补本移交单的缺片。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import evidence_rules as rules
from app.store import store

PROCESS_ACTIONS = {
    "处理数据": "按覆盖区处理",
    "片段核准": "片段核准",
    "登记补采": "登记补采",
    "核准补采": "核准补采",
}


class DroneSurveyService(BaseModuleService):
    MODULE = "drone_survey"
    ENTITY = "航拍任务"
    OPERATION_TERM = "制定任务"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "任务区域", "飞行路线", "拍摄分辨率", "数据大小", "覆盖面积",
        "操作员", "飞行日期", "备注说明", "架次编号", "片段编号",
        "资格结论", "移交单",
    ]
    REQUIRED_FIELDS = ["任务区域", "飞行路线", "拍摄分辨率"]
    STATUS_ORDER = ["待执行", "飞行中", "已完成", "数据处理", "异常中断"]
    ACTION_RULES = {
        "制定任务": "飞行中",
        "开始飞行": "已完成",
        "完成飞行": "数据处理",
        "处理数据": "数据处理",
        "片段核准": "数据处理",
        "登记补采": "数据处理",
        "核准补采": "数据处理",
    }
    NEGATIVE_ACTIONS = ["处理数据"]

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        # 片段清单和资格结论落在 flight_segment，与任务记录同一事务写入。
        with store.edit_many([self.MODULE, rules.SEGMENT_MODULE, rules.SLIP_MODULE]):
            return self._run_action(entry_id, action, values or {}, remark)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        values = rules.normalize_values(values, remark)
        if action in PROCESS_ACTIONS:
            return self._process(entry, action, values)
        return super()._run_action(entry_id, action, values)

    # ── 数据处理 ────────────────────────────────────────────────
    def _process(
        self,
        entry: dict[str, Any],
        action: str,
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        slip = rules.find_slip(str(values.get("移交单号") or ""))
        if slip is None:
            slip = self._slip_from_subject(str(entry.get("移交单") or "") or str(entry.get("任务区域") or ""))
        if slip is None:
            return None, "请指定移交单号（如 FL-610 / FL-611），按移交单逐段处理", None
        segments = rules.segments_of(slip)
        if not segments:
            return None, f"移交单 {slip.get('移交单号')} 名下没有登记片段，无法处理", None
        segment = next(
            (row for row in segments
             if str(values.get("片段编号") or "") == row.get("片段编号")),
            None,
        )
        if segment is None:
            expect = "、".join(str(row.get("片段编号")) for row in segments)
            return None, (
                f"移交单 {slip.get('移交单号')} 覆盖 {slip.get('覆盖区')}，"
                f"可处理片段：{expect}；请按覆盖区指定片段编号"
            ), None

        sortie = str(slip.get("架次编号") or "")
        if segment.get("架次编号") != sortie:
            return None, (
                f"片段 {segment.get('片段编号')} 属于架次 {segment.get('架次编号')}，"
                f"与移交单 {slip.get('移交单号')} 的架次 {sortie} 不一致，不能替补"
            ), None
        code = rules.area_code(slip.get("覆盖区"))
        if code and rules.area_code(segment.get("覆盖区")) != code:
            return None, (
                f"片段 {segment.get('片段编号')} 覆盖 {segment.get('覆盖区')}，"
                f"不在移交单 {slip.get('移交单号')} 的 {slip.get('覆盖区')} 范围内，不能替补"
            ), None

        if action == "处理数据":
            result = self._approve_segment(entry, slip, segment, values)
        elif action == "片段核准":
            result = self._qualify_segment(entry, slip, segment, values)
        elif action == "登记补采":
            result = self._register_resupply(entry, slip, segment, values)
        elif action == "核准补采":
            result = self._confirm_resupply(entry, slip, segment, values)
        else:
            return None, f"动作「{action}」不属于数据处理可执行范围", None
        # 片段状态变了，同步刷新移交单上的缺片清单。
        if result[0] is not None:
            rules.refresh_slip(slip)
        return result

    def _approve_segment(
        self,
        entry: dict[str, Any],
        slip: dict[str, Any],
        segment: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if segment.get("采用状态") == "已采用":
            return None, f"片段 {segment.get('片段编号')} 已被采用，同一区段不能重复核准", None
        if not rules.is_valid_segment(segment):
            reason = rules._describe_pending(segment)
            return None, (
                f"片段 {segment.get('片段编号')} 当前为「{reason}」，不能核准为可用；"
                "未核的画面留补核，损坏区段先补采"
            ), None
        closed = rules.shift_closed_slip(slip)
        if closed is not None:
            return None, (
                f"本点班次「{slip.get('检查班次')}」已由"
                f"{closed.get('接收人') or '现场人员'}签结（{closed.get('签结结果')}），"
                "补核/补图只对后续办理生效，不能改写本班结论"
            ), self._segment_detail(slip)
        segment["采用状态"] = "待采用"
        segment["pending"] = False
        segment["核准人"] = str(values.get("操作员") or entry.get("操作员") or "")
        segment["核准时间"] = rules.now_text()
        if values.get("处理报告"):
            segment["处理报告"] = str(values["处理报告"])
        return entry, (
            f"片段 {segment.get('片段编号')}（{segment.get('覆盖区')}）已核准可用，"
            "等待现场检查签结后写回采用结果"
        ), self._segment_detail(slip)

    def _qualify_segment(
        self,
        entry: dict[str, Any],
        slip: dict[str, Any],
        segment: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        conclusion = str(values.get("资格结论") or "已调低")
        if conclusion not in ("有效", "已调低", "待核"):
            return None, "资格结论只能是「有效」「已调低」「待核」", None
        if segment.get("采用状态") == "已采用":
            return None, f"片段 {segment.get('片段编号')} 已用于签结，资格不能再调整", None
        closed = rules.shift_closed_slip(slip)
        if closed is not None and conclusion == "有效":
            return None, (
                f"本点班次「{slip.get('检查班次')}」已签结（{closed.get('签结结果')}），"
                "资格核准只对后续办理生效，不能把本班未采用的区段补成本班有效"
            ), self._segment_detail(slip)
        segment["资格状态"] = conclusion
        segment["status"] = {
            "有效": "有效区段", "已调低": "资格受限", "待核": "待核",
        }[conclusion]
        segment["abnormal"] = conclusion != "有效"
        segment["资格核准人"] = str(values.get("操作员") or entry.get("操作员") or "")
        segment["资格核准时间"] = rules.now_text()
        if values.get("处理报告"):
            segment["处理报告"] = str(values["处理报告"])
        note = {
            "有效": "保持有效，可用于本班签结",
            "已调低": "资格已调低，不得签结，损坏区域需补采",
            "待核": "退回待核，补核前不计入采用",
        }[conclusion]
        return entry, f"片段 {segment.get('片段编号')} 资格核准为「{conclusion}」：{note}", (
            self._segment_detail(slip)
        )

    def _register_resupply(
        self,
        entry: dict[str, Any],
        slip: dict[str, Any],
        segment: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if segment.get("status") not in ("资格受限", "待核") and (
            segment.get("资格状态") != "已调低"
        ):
            return None, (
                f"片段 {segment.get('片段编号')} 不是损坏/待核区段，无需登记补采"
            ), None
        if segment.get("采用状态") == "已采用":
            return None, f"片段 {segment.get('片段编号')} 已采用，不能再登记补采", None
        rows = store.rows(rules.SEGMENT_MODULE)
        new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        resupply = {
            "id": new_id,
            "status": "补采中",
            "pending": True,
            "abnormal": False,
            "片段编号": str(values.get("补采片段编号") or f"{segment.get('片段编号')}-补采"),
            "架次编号": segment.get("架次编号"),
            "覆盖区": segment.get("覆盖区"),
            "关联隐患点": segment.get("关联隐患点"),
            "源移交单": segment.get("源移交单"),
            "文件清单": str(values.get("文件清单") or "补采计划待回传"),
            "采集时间": str(values.get("采集时间") or "计划中"),
            "质量结论": "补采件待核",
            "资格状态": "待核",
            "采用状态": "未核",
            "关联检查": "",
            "签结班次": (
                "后续办理"
                if slip.get("待签号状态") in ("已用", "已作废")
                or rules.shift_closed_slip(slip) is not None
                else slip.get("检查班次")
            ),
            "处理报告": "",
            "补采状态": "补采中",
            "补采来源": segment.get("片段编号"),
            "备注说明": f"为 {segment.get('片段编号')} 损坏区域登记的补采件，核准前不得计入采用",
        }
        rows.append(resupply)
        segment["补采状态"] = "补采中"
        segment["补采片段编号"] = resupply["片段编号"]
        segment["pending"] = True
        return entry, (
            f"已为损坏区段 {segment.get('片段编号')} 登记补采 {resupply['片段编号']}，"
            "补采件需现场补核后才可计入采用"
        ), self._segment_detail(slip)

    def _confirm_resupply(
        self,
        entry: dict[str, Any],
        slip: dict[str, Any],
        segment: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        """核准补采件：只有补采件本身被核过，原损坏区段才算“已补采”。"""
        target_no = str(values.get("补采片段编号") or segment.get("补采片段编号") or "")
        resupply = next(
            (row for row in store.rows(rules.SEGMENT_MODULE)
             if row.get("片段编号") == target_no),
            None,
        )
        if resupply is None:
            return None, f"补采片段 {target_no or '（未指定）'} 不存在，无法核准", None
        if resupply.get("id") == segment.get("id"):
            return None, f"片段 {segment.get('片段编号')} 不是补采件，无需核准补采", None
        if resupply.get("采用状态") == "已采用":
            return None, f"补采片段 {target_no} 已采用，不能重复核准", None
        if resupply.get("资格状态") == "已调低":
            return None, f"补采片段 {target_no} 资格已调低，不能核准", None
        resupply["status"] = "已补采"
        resupply["资格状态"] = "有效"
        resupply["采用状态"] = "未采用"
        resupply["pending"] = False
        resupply["abnormal"] = False
        resupply["质量结论"] = str(values.get("质量结论") or "补采画面已核，覆盖损坏区段")
        resupply["核准人"] = str(values.get("操作员") or entry.get("操作员") or "")
        resupply["核准时间"] = rules.now_text()
        segment["补采状态"] = "已补采"
        segment["补采核对"] = f"{target_no} 已核准"
        return entry, (
            f"补采片段 {target_no} 已核准，原损坏区段 {segment.get('片段编号')} "
            f"的补采状态记为已补采；补采画面只对后续办理生效"
        ), self._segment_detail(slip)

    def _slip_from_subject(self, subject: str) -> dict[str, Any] | None:
        """任务记录里只写一个移交单时，允许不带移交单号直接处理。

        同一架次可能挂着多张移交单（A 区 FL-610、B 区 FL-611），这时任务记录
        里会并列多个单号，必须由调用方按覆盖区明确指定，不能猜。
        """
        import re

        numbers = {
            match.replace(" ", "")
            for match in re.findall(r"FL[-\s]?\d+", subject)
        }
        if len(numbers) != 1:
            return None
        return rules.find_slip(numbers.pop())

    def _segment_detail(self, slip: dict[str, Any]) -> dict[str, Any]:
        return {
            "移交单": slip.get("移交单号"),
            "架次": slip.get("架次编号"),
            "覆盖区": slip.get("覆盖区"),
            "片段": [
                {
                    "片段编号": row.get("片段编号"),
                    "覆盖区": row.get("覆盖区"),
                    "status": row.get("status"),
                    "资格状态": row.get("资格状态"),
                    "采用状态": row.get("采用状态"),
                    "补采状态": row.get("补采状态", ""),
                }
                for row in rules.segments_of(slip)
            ],
            "缺片": rules.missing_segments(slip),
        }
