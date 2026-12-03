"""实验结论领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

结论审核以评审资料包的签收结果为依据：资料包一旦被撤回、或回执尚未完整
接收，未受理的审核不能通过；审核通过后回写方案与待审清单状态。
"""
from __future__ import annotations

from app.services.base import BaseModuleService
from app.store import store

CONCLUSION_MODULE = "conclusion"
PROTOCOL_MODULE = "protocol"
PACKET_MODULE = "review_packet"
RECEIPT_MODULE = "review_receipt"


class ConclusionService(BaseModuleService):
    def run_action(self, entry_id, action, remark=None):
        # 审核通过后会回写关联方案，资料校验也要读同一快照，整笔放在一个事务里。
        with store.edit_many(
            [CONCLUSION_MODULE, PROTOCOL_MODULE, PACKET_MODULE, RECEIPT_MODULE]
        ):
            return self._run_action(entry_id, action, remark)

    def before_action(self, entry, action, remark=None):
        if action != "结论审核":
            return None
        from app.services.review_delivery import (
            PACKET_STATUS_WITHDRAWN,
            RECEIPT_STATUS_COMPLETE,
            latest_packet_for_submission,
            latest_receipt_for_submission,
        )

        submission = str(entry.get("送审批次") or "").strip()
        if not submission:
            return None
        packet = latest_packet_for_submission(submission)
        if packet is None:
            return "尚无评审资料包，不能审核通过"
        if packet.get("status") == PACKET_STATUS_WITHDRAWN:
            return "资料包已撤回，未受理的审核不得再以它作为通过依据"
        receipt = latest_receipt_for_submission(submission)
        if receipt is None:
            return "资料尚未签收，缺正文的证据不能记成完整接收"
        if receipt.get("invalidated_by"):
            return f"意见已撤回（{receipt['invalidated_by']}），资料不能作为通过依据"
        if receipt.get("status") != RECEIPT_STATUS_COMPLETE:
            owed = [
                f"{label}：{'、'.join(receipt.get(key) or [])}"
                for label, key in (("正文", "欠正文"), ("落款", "欠落款"), ("编号", "欠编号"))
                if receipt.get(key)
            ]
            detail = f"（{'；'.join(owed)}）" if owed else ""
            return f"资料尚未完整签收{detail}，缺正文的证据不能记成完整接收"
        return None

    def after_action(self, entry, action, remark=None):
        if action == "结论审核" and entry.get("status") == "已确认":
            pref = entry.get("关联方案", "")
            for row in store.rows(PROTOCOL_MODULE):
                if row.get("方案编号") == pref:
                    row["附注"] = (row.get("附注", "") + " [已被结论锁定]").strip()
                break

    MODULE = "conclusion"
    ENTITY = "实验结论"
    OPERATION_TERM = "结论审核"
    ACTION_HOLD = None
    LIST_FIELDS = [
        "结论编号", "关联方案", "结论摘要", "数据附件", "负责人", "附注",
        "送审批次", "资料签收状态", "签收回执", "评审资料包", "欠正文",
        "原稿处置", "补件状态",
    ]
    REQUIRED_FIELDS = ["结论编号", "关联方案", "结论摘要"]
    STATUS_ORDER = ["草稿", "待确认", "已确认", "已撤回"]
    ACTION_RULES = {"结论审核": "已确认", "提交确认": "待确认", "撤回记录": "已撤回"}
    NEGATIVE_ACTIONS = ["撤回记录"]
