"""无人机影像移交单领域服务：签收、领号、补图，并给出现场取证移交单视图。

移交单是现场取证和后续核查的凭据：
- 签收时留存附件快照，之后补图/补核不改写原附件；原收到的材料仍可按当时的
  附件查。
- 附件列表里的每条都带架次、片段和附件引用，能定位到关联架次。
- 补图只对后续办理生效：补图件单独登记，已签结班次的采用结果不回溯改写。
- 未采用的片段始终留在缺片清单里，现场人员可接着核查缺片。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import evidence_rules as rules
from app.store import store


class HandoverSlipService(BaseModuleService):
    MODULE = "handover_slip"
    ENTITY = "移交单"
    OPERATION_TERM = "登记移交"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "移交单号", "架次编号", "覆盖区", "关联隐患点", "接收人",
        "接收时间", "待签号", "待签号状态", "附件清单", "关联附件",
        "检查班次", "签结结果", "缺片清单", "备注说明",
    ]
    # 接收人在「签收移交」时登记，登记新单时允许先留空。
    REQUIRED_FIELDS = ["移交单号", "架次编号", "覆盖区"]
    STATUS_ORDER = ["待签收", "已签收", "已签结", "已作废"]
    ACTION_RULES = {
        "签收移交": "已签收",
        "补充图件": "已签收",
        "作废移交": "已作废",
    }
    NEGATIVE_ACTIONS = ["作废移交"]

    def _create_entry(self, values: dict[str, Any]):
        entry, missing = super()._create_entry(values)
        if entry is None:
            return entry, missing
        entry["待签号状态"] = entry.get("待签号状态") or "未领"
        entry["签结结果"] = entry.get("签结结果") or ""
        entry["缺片清单"] = entry.get("缺片清单") or ""
        return entry, missing

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        # 签收快照留在移交单；补图会新登记片段，需要和片段表一起提交。
        with store.edit_many([self.MODULE, rules.SEGMENT_MODULE]):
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
        if action == "签收移交":
            return self._receive(entry, values)
        if action == "补充图件":
            return self._supplement(entry, values)
        return super()._run_action(entry_id, action, values)

    def _receive(
        self,
        slip: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if slip.get("status") == "已签结":
            return None, (
                f"移交单 {slip.get('移交单号')} 已签结，原附件仍可按当时的附件快照查"
            ), self._slip_view(slip)
        if slip.get("status") == "已签收":
            missing_after = rules.missing_text(slip)
            slip["缺片清单"] = missing_after
            return slip, (
                f"移交单 {slip.get('移交单号')} 已签收，待签号 {slip.get('待签号')}"
                f"（{slip.get('待签号状态')}）；{missing_after}"
            ), self._slip_view(slip)
        if slip.get("待签号状态") == "已作废":
            return None, (
                f"移交单 {slip.get('移交单号')} 的待签号已作废，本班次已由他人签结"
            ), self._slip_view(slip)
        if slip.get("待签号状态") == "已用":
            return None, (
                f"移交单 {slip.get('移交单号')} 的待签号 "
                f"{slip.get('待签号')} 已用于签结，不能重复签收"
            ), self._slip_view(slip)
        slip["附件快照"] = slip.get("附件快照") or rules.attachment_snapshot(slip)
        if slip.get("待签号状态") == "未领":
            slip["待签号"] = rules.next_pending_number()
            slip["待签号状态"] = "已领"
        slip["接收人"] = str(values.get("接收人") or slip.get("接收人") or "")
        slip["接收时间"] = str(values.get("接收时间") or rules.now_text())
        slip["status"] = "已签收"
        slip["pending"] = slip.get("待签号状态") != "已领"
        rules.refresh_slip(slip)
        return slip, (
            f"移交单 {slip.get('移交单号')} 已签收，待签号 {slip.get('待签号')}；"
            f"附件已按接收时刻留存；{slip['缺片清单']}"
        ), self._slip_view(slip)

    def _supplement(
        self,
        slip: dict[str, Any],
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        if slip.get("status") == "已作废":
            return None, f"移交单 {slip.get('移交单号')} 已作废，不能补图", None
        if slip.get("status") == "待签收":
            return None, (
                f"移交单 {slip.get('移交单号')} 尚未签收，请先签收再补图"
            ), self._slip_view(slip)
        segment_no = str(values.get("片段编号") or "")
        source = next(
            (
                row for row in rules.segments_of(slip)
                if row.get("片段编号") == segment_no
            ),
            None,
        )
        if source is None:
            expect = "、".join(str(row.get("片段编号")) for row in rules.segments_of(slip))
            return None, (
                f"补图必须指向移交单 {slip.get('移交单号')} 名下的片段（{expect}），"
                "其他架次/另一侧画面不能替补"
            ), self._slip_view(slip)
        if source.get("架次编号") != slip.get("架次编号"):
            return None, (
                f"片段 {segment_no} 属于架次 {source.get('架次编号')}，"
                f"不能替补移交单 {slip.get('移交单号')} 的架次 {slip.get('架次编号')}"
            ), None

        rows = store.rows(rules.SEGMENT_MODULE)
        new_id = max((int(row.get("id", 0)) for row in rows), default=0) + 1
        supplement = {
            "id": new_id,
            "status": "待核",
            "pending": True,
            "abnormal": False,
            "片段编号": str(values.get("补图片段编号") or f"{segment_no}-补图{new_id}"),
            "架次编号": source.get("架次编号"),
            "覆盖区": source.get("覆盖区"),
            "关联隐患点": source.get("关联隐患点"),
            "源移交单": slip.get("移交单号"),
            "文件清单": str(values.get("文件清单") or "补图件待回传"),
            "采集时间": str(values.get("采集时间") or "待回传"),
            "质量结论": "补图件待核",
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
            "补图来源": segment_no,
            "备注说明": (
                f"针对 {segment_no} 的补图，接收时不改写原附件快照；"
                "补图只对后续办理生效"
            ),
        }
        rows.append(supplement)
        supplements = list(slip.get("补图清单") or [])
        supplements.append({
            "补图片段编号": supplement["片段编号"],
            "针对片段": segment_no,
            "文件清单": supplement["文件清单"],
            "接收时间": rules.now_text(),
        })
        slip["补图清单"] = supplements
        rules.refresh_slip(slip)
        scope = "后续办理" if supplement.get("签结班次") == "后续办理" else str(
            slip.get("检查班次") or "")
        return slip, (
            f"已登记补图 {supplement['片段编号']}（针对 {segment_no}，{scope}），"
            "补图件未核前留在补核清单；已签结班次的采用结果不回溯改写"
        ), self._slip_view(slip)

    def _slip_view(self, slip: dict[str, Any]) -> dict[str, Any]:
        return {
            "移交单": slip.get("移交单号"),
            "架次": slip.get("架次编号"),
            "覆盖区": slip.get("覆盖区"),
            "待签号": slip.get("待签号"),
            "待签号状态": slip.get("待签号状态"),
            "附件快照": slip.get("附件快照") or rules.attachment_snapshot(slip),
            "补图清单": slip.get("补图清单") or [],
            "缺片": rules.missing_segments(slip),
            "缺片清单": rules.missing_text(slip),
        }
