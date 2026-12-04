"""现场检查领域服务：检查记录状态 + 用现场取证移交单对本点当前班次签结。

签结口径（与无人机席、移交单共用 evidence_rules）：
- 只能用本点、本班次对应的移交单签结；片段必须在同一架次、同一覆盖区。
- 只认已补核的有效区段；未核、资格已调低、损坏待补采的片段不能签结。
- 本点当前班次只能有一份签结结论；签结后检查冻结实际所用片段和采集时间，
  之后补图/补核只对后续办理生效。
- 处理报告与现场签字冲突时，以服务端记录为准，把实际采用结果写回检查、
  片段和移交单，并给客户端返回权威结果。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services import evidence_rules as rules
from app.store import store

SIGN_ACTION = "现场签认"
SIGN_ALIASES = ("现场签认", "签结", "现场取证签认", "现场提交")


class SiteInspectService(BaseModuleService):
    MODULE = "site_inspect"
    ENTITY = "检查记录"
    OPERATION_TERM = "开始检查"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "检查隐患点", "检查项目", "检查结果", "变形迹象", "裂缝描述",
        "检查人", "检查日期", "备注说明", "关联移交单", "采用片段",
        "采用采集时间", "签结班次", "签结状态", "处理报告",
    ]
    REQUIRED_FIELDS = ["检查隐患点", "检查项目", "检查结果"]
    STATUS_ORDER = ["待检查", "检查中", "情况稳定", "情况恶化", "需应急"]
    ACTION_RULES = {
        "开始检查": "检查中",
        "记录稳定": "情况稳定",
        "标记恶化": "情况恶化",
        "启动应急": "需应急",
        SIGN_ACTION: "情况稳定",
    }
    NEGATIVE_ACTIONS = ["标记恶化", "启动应急"]

    def run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        values = rules.normalize_values(values, remark)
        modules = [self.MODULE, rules.SEGMENT_MODULE, rules.SLIP_MODULE]
        with store.edit_many(modules):
            if action in SIGN_ALIASES:
                return self._sign(entry_id, values)
            return self._run_action(entry_id, action, values)

    def _run_action(
        self,
        entry_id: int,
        action: str,
        values: dict[str, Any] | None = None,
        remark: str | None = None,
    ):
        if action in SIGN_ALIASES:
            return None, f"请通过「{SIGN_ACTION}」并指定移交单与片段签结", None
        entry = store.find(self.MODULE, entry_id)
        if entry is not None and entry.get("签结状态") == "已签结":
            return None, (
                f"{self.ENTITY}#{entry_id} 已签结，保留实际所用片段 "
                f"{entry.get('采用片段') or '—'} 与采集时间 "
                f"{entry.get('采用采集时间') or '—'}；补图只对后续办理生效"
            ), None
        return super()._run_action(entry_id, action, values)

    # ── 现场签认 ────────────────────────────────────────────────
    def _sign(
        self,
        entry_id: int,
        values: dict[str, Any],
    ) -> tuple[dict[str, Any] | None, str, dict[str, Any] | None]:
        check = store.find(self.MODULE, entry_id)
        if check is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档", None
        if check.get("签结状态") == "已签结":
            return None, (
                f"{self.ENTITY}#{entry_id} 已签结，保留实际所用片段 "
                f"{check.get('采用片段') or '—'} 与采集时间 "
                f"{check.get('采用采集时间') or '—'}；补图只对后续办理生效"
            ), {**self._actual(check), "是否重复签结": True}

        slip = rules.find_slip(str(values.get("移交单号") or ""))
        if slip is None:
            own_slip = rules.find_slip(str(check.get("关联移交单") or ""))
            if own_slip is not None:
                slip = own_slip
        if slip is None:
            return None, "现场签认必须指定现场取证移交单（如 FL-610 / FL-611）", None
        if slip.get("关联隐患点") != check.get("检查隐患点"):
            return None, (
                f"移交单 {slip.get('移交单号')} 属于隐患点 {slip.get('关联隐患点')}，"
                f"不能用于本点 {check.get('检查隐患点')} 的检查"
            ), None
        shift = str(check.get("签结班次") or slip.get("检查班次") or "")
        if not shift:
            return None, "检查记录和移交单都没有登记签结班次，无法确认本点当前班次", None
        if check.get("签结班次") != shift:
            check["签结班次"] = shift
        if str(slip.get("检查班次")) != shift:
            return None, (
                f"移交单 {slip.get('移交单号')} 对应班次「{slip.get('检查班次')}」，"
                f"与本点当前班次「{shift}」不一致；只能对本点当前班次签结"
            ), None

        # 抢先签结的判断先于待签号校验：页面恢复时先告诉现场谁已签了本班结论。
        existing = self._signed_conclusion(check)
        if existing is not None:
            detail = self._actual(existing)
            detail["原待签号"] = str(slip.get("待签号") or "")
            detail["原待签号状态"] = str(slip.get("待签号状态") or "")
            detail["本班结论已由他人签结"] = True
            return None, (
                f"本点 {check.get('检查隐患点')} 班次「{check.get('签结班次')}」"
                f"已由{existing.get('检查人') or '现场人员'}用"
                f"{existing.get('采用片段') or '—'}签结；同一班次只能有一份结论，"
                "原待签页面不能再签"
            ), detail

        number = str(values.get("待签号") or "")
        if not number and slip.get("待签号状态") == "已领":
            number = str(slip.get("待签号") or "")
        if not number:
            return None, f"缺少待签号；本单当前待签号为 {slip.get('待签号') or '未领'}", None
        if number != str(slip.get("待签号") or ""):
            return None, (
                f"待签号 {number} 不是移交单 {slip.get('移交单号')} 的有效号"
            ), None
        if slip.get("待签号状态") in ("已用", "已作废"):
            return None, (
                f"待签号 {number} 当前为「{slip.get('待签号状态')}」，"
                "原待签页面已失效，不能再用它签结"
            ), self._actual_from_slip(slip)

        segment = self._resolve_segment(slip, values)
        if segment is None:
            return None, self._segment_hint(slip, values), None
        if not rules.is_valid_segment(segment):
            if segment.get("采用状态") == "已采用":
                return None, (
                    f"片段 {segment.get('片段编号')} 已被{segment.get('关联检查')} "
                    "采用，同一有效区段不能签成两份当班结论"
                ), self._actual_from_segment(segment)
            return None, (
                f"片段 {segment.get('片段编号')} 当前为「{rules._describe_pending(segment)}」，"
                "不得计入采用；未核画面留补核，损坏区段先补采"
            ), self._segment_detail(slip)

        conclusion = str(values.get("现场结论") or "情况稳定")
        if conclusion not in ("情况稳定", "情况恶化", "需应急"):
            return None, "现场结论只能是「情况稳定」「情况恶化」「需应急」", None

        # 写回实际采用结果：片段、检查、移交单在同一事务里保持一致。
        segment["采用状态"] = "已采用"
        segment["status"] = "已采用"
        segment["pending"] = False
        segment["abnormal"] = conclusion != "情况稳定"
        segment["关联检查"] = f"现场检查#{entry_id}"
        segment["签结班次"] = check.get("签结班次")
        segment["采用检查人"] = check.get("检查人")
        segment["采用时间"] = rules.now_text()

        check["采用片段"] = segment.get("片段编号")
        check["采用采集时间"] = segment.get("采集时间")
        check["关联移交单"] = slip.get("移交单号")
        check["签结状态"] = "已签结"
        check["签结时间"] = rules.now_text()
        check["status"] = conclusion
        check["pending"] = False
        check["abnormal"] = conclusion != "情况稳定"
        check["版本"] = int(check.get("版本") or 1) + 1

        report = str(values.get("处理报告") or check.get("处理报告") or "")
        actual = segment.get("片段编号")
        segment["现场结论"] = conclusion
        if report and segment.get("片段编号") not in report:
            conflict = (
                f"处理报告与签字冲突，服务端按实际采用结果写回："
                f"{actual}（{segment.get('采集时间')}）"
            )
            check["处理报告"] = report
            check["处理报告结论"] = conflict
            segment["处理报告结论"] = conflict

        slip["待签号状态"] = "已用"
        slip["签结检查"] = f"现场检查#{entry_id}"
        slip["签结时间"] = rules.now_text()
        slip["签结结果"] = (
            f"已签结，采用{segment.get('片段编号')}，"
            f"采集时间 {segment.get('采集时间')}；{rules.missing_text(slip)}"
        )
        # 覆盖区内全部片段都已采用才算整单签结；仍有缺片则保持已签收待补核。
        rules.refresh_slip(slip)
        if slip.get("status") != "已签结":
            slip["状态"] = "已签收"
            slip["pending"] = True
            slip["签结结果"] = slip["签结结果"] + "（缺片继续待核）"
        else:
            slip["pending"] = False

        # 同一班次的其他待签页面立即失效，恢复后不能再抢先签一份结论。
        voided = []
        for other in store.rows(rules.SLIP_MODULE):
            if other.get("id") == slip.get("id"):
                continue
            if (
                other.get("关联隐患点") == check.get("检查隐患点")
                and str(other.get("检查班次")) == str(check.get("签结班次"))
                and other.get("待签号状态") == "已领"
            ):
                other["待签号状态"] = "已作废"
                other["作废原因"] = (
                    f"本班次已由{check.get('检查人')}用{actual}签结"
                )
                voided.append(other.get("待签号"))

        message = (
            f"{check.get('检查人')}已用{actual}签结本点{check.get('签结班次')}结论，"
            f"采集时间 {segment.get('采集时间')}；{rules.missing_text(slip)}"
        )
        if voided:
            message += f"；作废待签号：{'、'.join(str(item) for item in voided)}"
        detail = self._actual(check)
        detail["缺片"] = rules.missing_segments(slip)
        detail["作废待签号"] = voided
        detail["移交单"] = slip.get("移交单号")
        detail["移交单缺片清单"] = slip.get("缺片清单")
        if check.get("处理报告结论"):
            detail["处理报告结论"] = check["处理报告结论"]
        return check, message, detail

    # ── 辅助 ────────────────────────────────────────────────────
    def _signed_conclusion(self, check: dict[str, Any]) -> dict[str, Any] | None:
        return next(
            (
                row for row in store.rows(self.MODULE)
                if row.get("id") != check.get("id")
                and row.get("检查隐患点") == check.get("检查隐患点")
                and str(row.get("签结班次")) == str(check.get("签结班次"))
                and row.get("签结状态") == "已签结"
            ),
            None,
        )

    def _resolve_segment(
        self,
        slip: dict[str, Any],
        values: dict[str, Any],
    ) -> dict[str, Any] | None:
        code = rules.area_code(slip.get("覆盖区"))
        wanted = str(values.get("片段编号") or "")
        segments = rules.segments_of(slip)
        if wanted:
            target = next(
                (row for row in segments if row.get("片段编号") == wanted), None
            )
            if target is None:
                return None
            if target.get("架次编号") != slip.get("架次编号"):
                return None
            if code and rules.area_code(target.get("覆盖区")) != code:
                return None
            return target
        valid = [row for row in segments if rules.is_valid_segment(row)]
        if len(valid) == 1:
            return valid[0]
        return None

    def _segment_hint(self, slip: dict[str, Any], values: dict[str, Any]) -> str:
        segments = rules.segments_of(slip)
        if not segments:
            return f"移交单 {slip.get('移交单号')} 名下没有片段，无法签结"
        wanted = str(values.get("片段编号") or "")
        if wanted:
            code = rules.area_code(slip.get("覆盖区"))
            for segment in segments:
                if segment.get("片段编号") != wanted:
                    continue
                if segment.get("架次编号") != slip.get("架次编号"):
                    return (
                        f"片段 {wanted} 属于架次 {segment.get('架次编号')}，"
                        f"不能替补移交单 {slip.get('移交单号')} 的架次 {slip.get('架次编号')}"
                    )
                if code and rules.area_code(segment.get("覆盖区")) != code:
                    return (
                        f"片段 {wanted} 覆盖 {segment.get('覆盖区')}，"
                        f"不在移交单 {slip.get('移交单号')} 的 {slip.get('覆盖区')} 范围"
                    )
            return f"移交单 {slip.get('移交单号')} 名下没有片段 {wanted}，不能替补"
        return (
            f"移交单 {slip.get('移交单号')} 的可签片段不唯一，"
            f"请指定片段编号：{'、'.join(str(row.get('片段编号')) for row in segments)}"
        )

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
                }
                for row in rules.segments_of(slip)
            ],
        }

    def _actual(self, check: dict[str, Any]) -> dict[str, Any]:
        return {
            "实际签结人": check.get("检查人"),
            "实际采用片段": check.get("采用片段"),
            "实际采集时间": check.get("采用采集时间"),
            "签结班次": check.get("签结班次"),
            "签结状态": check.get("签结状态"),
            "检查记录": f"现场检查#{check.get('id')}",
        }

    def _actual_from_segment(self, segment: dict[str, Any]) -> dict[str, Any]:
        return {
            "实际采用片段": segment.get("片段编号"),
            "实际采集时间": segment.get("采集时间"),
            "采用检查": segment.get("关联检查"),
            "签结班次": segment.get("签结班次"),
            "采用状态": segment.get("采用状态"),
        }

    def _actual_from_slip(self, slip: dict[str, Any]) -> dict[str, Any]:
        signed = next(
            (
                row for row in store.rows(self.MODULE)
                if row.get("关联移交单") == slip.get("移交单号")
                and row.get("签结状态") == "已签结"
            ),
            None,
        )
        if signed is not None:
            return self._actual(signed)
        return {
            "移交单": slip.get("移交单号"),
            "待签号状态": slip.get("待签号状态"),
            "签结结果": slip.get("签结结果"),
            "缺片": rules.missing_segments(slip),
        }
