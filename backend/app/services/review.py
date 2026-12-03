"""同行评审领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

评审意见是资料包的取材来源：撤回或更正都会留下修订来源，后续按旧回执封存
的资料仍可对照原意见，新领的资料包则能查到这次修订从哪来。
"""
from __future__ import annotations

from datetime import datetime

from app.services.base import BaseModuleService
from app.store import store

REVIEW_MODULE = "review"
PACKET_MODULE = "review_packet"
RECEIPT_MODULE = "review_receipt"


class ReviewService(BaseModuleService):
    def run_action(self, entry_id, action, remark=None):
        # 撤回意见会同步标记资料包/回执失效，必须和评审表落在同一事务里。
        with store.edit_many([REVIEW_MODULE, PACKET_MODULE, RECEIPT_MODULE]):
            return self._run_action(entry_id, action, remark)

    def before_action(self, entry, action, remark=None):
        if action == "更正意见" and not str(remark or "").strip():
            return "更正意见需要填写更正后的正文"
        return None

    def after_action(self, entry, action, remark=None):
        if action == "更正意见":
            revised_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            history = entry.setdefault("修订记录", [])
            history.append(
                {
                    "时间": revised_at,
                    "原正文": entry.get("评审意见", ""),
                    "新正文": str(remark or "").strip(),
                    "来源": entry.get("修正来源") or "评审页更正",
                }
            )
            entry["评审意见"] = str(remark or "").strip()
            entry["修订来源"] = (
                f"{entry.get('评审编号') or '评审意见'} 于 {revised_at} 更正"
                f"（原正文存档 {len(history)} 条）"
            )
            entry["status"] = "待确认"
            entry["pending"] = True
            entry["abnormal"] = False
            entry["附注"] = (
                f"{entry.get('附注', '')} [已更正·{revised_at}]"
            ).strip()
        if action == "撤回记录":
            withdrawn_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")
            entry["撤回时间"] = withdrawn_at
            # 撤回后，已签收但尚未被结论采用的资料包和回执一并标记失效。
            for packet in store.rows(PACKET_MODULE):
                if int(entry.get("id", 0)) in (packet.get("opinion_ids") or []):
                    packet["invalidated_by"] = entry.get("评审编号", "")
                    packet["invalidated_at"] = withdrawn_at
            for receipt in store.rows(RECEIPT_MODULE):
                if int(entry.get("id", 0)) in [
                    item.get("意见id") for item in receipt.get("entries") or []
                ]:
                    receipt["invalidated_by"] = entry.get("评审编号", "")
                    receipt["invalidated_at"] = withdrawn_at

    MODULE = "review"
    ENTITY = "同行评审"
    OPERATION_TERM = "评审确认"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "评审编号", "评审意见", "评审日期", "评审结果", "负责人", "附注",
        "稿件", "送审批次", "落款", "编号核对", "修订来源",
    ]
    REQUIRED_FIELDS = ["评审编号", "评审意见", "评审日期"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {
        "评审确认": "已确认",
        "提交确认": "待确认",
        "撤回记录": "已撤回",
        "更正意见": "待确认",
    }
    NEGATIVE_ACTIONS = ["撤回记录"]
