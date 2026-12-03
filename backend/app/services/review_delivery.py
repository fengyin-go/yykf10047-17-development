"""评审资料包与签收回执：从同次送审的稿件生成可签收交付文件。

资料包（目录）在打包时把当次的稿件和评审意见冻结成快照；签收回执再从快照
复制一份并计算校验码。此后即使评审意见被更正、资料包被撤回，凭旧回执仍能
下载到当时的封存材料并按原回执核对稿件和意见。
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime

from app.store import PACKET_MODULE, RECEIPT_MODULE, store

REVIEW_MODULE = "review"
CONCLUSION_MODULE = "conclusion"

PACKET_STATUS_PENDING = "待签收"
PACKET_STATUS_SIGNED = "已签收"
PACKET_STATUS_WITHDRAWN = "已撤回"
PACKET_STATUS_RETURNED = "已退件"

RECEIPT_STATUS_PARTIAL = "部分接收"
RECEIPT_STATUS_COMPLETE = "完整接收"
RECEIPT_STATUS_RETURNED = "已退件"

PACKET_ACTIONS = ("撤回资料包", "退件重取")
RECEIPT_ACTIONS = ("补件", "退件")
DELIVERY_PAGES = ("正文", "落款", "编号", "全部")


def _now() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S")


def _next_id(rows) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _clean(value) -> str:
    return str(value or "").strip()


def _body(row) -> str:
    # 正文以“评审意见”为准，正文栏留空时也兼容。
    return _clean(row.get("评审意见") or row.get("正文"))


def _colophon(row) -> str:
    return _clean(row.get("落款"))


def _number_state(row) -> str:
    explicit = _clean(row.get("编号核对"))
    if explicit:
        return explicit
    return "一致" if _clean(row.get("评审编号")) else "不符"


def packet_no_for(submission: str, version: int) -> str:
    return f"PKT-{submission.replace(' ', '')}-V{version:02d}"


def sign_no_for(submission: str, index: int) -> str:
    return f"{submission.replace(' ', '')}-{index:02d}"


def receipt_no_for(submission: str, rows) -> str:
    used = sum(1 for row in rows if row.get("submission") == submission)
    return f"RC-{submission.replace(' ', '')}-{used + 1:02d}"


def packets_for_submission(submission: str, rows=None) -> list[dict]:
    rows = store.rows(PACKET_MODULE) if rows is None else rows
    return [row for row in rows if row.get("submission") == submission]


def latest_packet_for_submission(submission: str, rows=None) -> dict | None:
    candidates = packets_for_submission(submission, rows)
    if not candidates:
        return None
    return max(candidates, key=lambda row: (int(row.get("version", 1)), int(row.get("id", 0))))


def packets_for_opinion(opinion_id: int, rows=None) -> list[dict]:
    rows = store.rows(PACKET_MODULE) if rows is None else rows
    return [row for row in rows if int(opinion_id) in (row.get("opinion_ids") or [])]


def receipts_for_submission(submission: str, rows=None) -> list[dict]:
    rows = store.rows(RECEIPT_MODULE) if rows is None else rows
    return [row for row in rows if row.get("submission") == submission]


def latest_receipt_for_submission(submission: str, rows=None) -> dict | None:
    candidates = receipts_for_submission(submission, rows)
    if not candidates:
        return None
    return max(candidates, key=lambda row: (int(row.get("id", 0)), int(row.get("revision", 0))))


def latest_receipt_for_packet(packet_id: int, rows=None) -> dict | None:
    rows = store.rows(RECEIPT_MODULE) if rows is None else rows
    candidates = [row for row in rows if int(row.get("packet_id", 0)) == int(packet_id)]
    if not candidates:
        return None
    return max(candidates, key=lambda row: int(row.get("id", 0)))


def _manifest_entries(review_rows, opinion_ids, manuscript, submission) -> list[dict]:
    entries = []
    for index, opinion_id in enumerate(opinion_ids, start=1):
        row = next(
            (item for item in review_rows if int(item.get("id", 0)) == int(opinion_id)),
            None,
        )
        if row is None:
            continue
        row_manuscript = _clean(row.get("稿件")) or manuscript
        body = _body(row)
        colophon = _colophon(row)
        number_state = _number_state(row)
        entries.append(
            {
                "签号": sign_no_for(submission, index),
                "稿件": row_manuscript,
                "意见id": int(opinion_id),
                "评审编号": _clean(row.get("评审编号")),
                "正文": "有" if body else "缺",
                "落款": "有" if colophon else "缺",
                "编号核对": number_state,
                "正文内容": body,
                "落款内容": colophon,
                "修订来源": _clean(row.get("修订来源")),
                "有效": str(row.get("status")) != "已撤回",
            }
        )
    return entries


def create_packet(
    submission: str,
    manuscript: str,
    opinion_ids: list[int],
    *,
    version: int | None = None,
) -> tuple[dict | None, str]:
    submission = _clean(submission)
    manuscript = _clean(manuscript)
    ids = [int(item) for item in (opinion_ids or [])]
    if not submission:
        return None, "缺少送审批次，无法打包"
    if not manuscript:
        return None, "缺少稿件，无法打包"
    if not ids:
        return None, "未选定评审意见，无法打包"

    with store.edit_many([REVIEW_MODULE, PACKET_MODULE]) as records:
        review_rows = records[REVIEW_MODULE]
        packets = records[PACKET_MODULE]
        selected = [
            next((row for row in review_rows if int(row.get("id", 0)) == oid), None)
            for oid in ids
        ]
        if any(row is None for row in selected):
            return None, "选定的评审意见不存在或已归档"
        rounds = {_clean(row.get("送审批次")) for row in selected}
        if len(rounds) != 1 or submission not in rounds:
            return None, "资料包目录、稿件和意见必须对应同次送审"
        manuscripts = {_clean(row.get("稿件")) or manuscript for row in selected}
        if len(manuscripts) != 1:
            return None, "所选意见来自不同稿件，不能打在同一资料包"
        withdrawn = [
            row.get("评审编号") or f"#{row.get('id')}"
            for row in selected
            if str(row.get("status")) == "已撤回"
        ]
        if withdrawn:
            return None, f"意见已撤回（{'、'.join(withdrawn)}），不能重新打包；请先更正意见"
        missing_body = [
            row.get("评审编号") or f"#{row.get('id')}"
            for row in selected
            if not _body(row)
        ]
        if missing_body:
            return None, f"正文未收齐（{'、'.join(missing_body)}），请退件后重新取件"

        if version is None:
            existing = packets_for_submission(submission, packets)
            version = max((int(row.get("version", 0)) for row in existing), default=0) + 1
        manifest = _manifest_entries(
            review_rows, ids, next(iter(manuscripts)), submission
        )
        packet = {
            "id": _next_id(packets),
            "packet_no": packet_no_for(submission, version),
            "submission": submission,
            "manuscript": next(iter(manuscripts)),
            "opinion_ids": ids,
            "version": version,
            "status": PACKET_STATUS_PENDING,
            "created_at": _now(),
            "manifest": manifest,
            "downloads": [],
            "revision_source": [
                {"意见id": item["意见id"], "修订来源": item["修订来源"]}
                for item in manifest
                if item.get("修订来源")
            ],
        }
        packets.append(packet)
        return packet, f"已按同次送审生成资料包 {packet['packet_no']}"


def packet_detail(packet_id: int) -> dict | None:
    return next(
        (row for row in store.rows(PACKET_MODULE) if int(row.get("id", 0)) == int(packet_id)),
        None,
    )


def packet_manifest(packet: dict) -> dict:
    manifest = packet.get("manifest") or []
    return {
        "packet_no": packet.get("packet_no"),
        "submission": packet.get("submission"),
        "manuscript": packet.get("manuscript"),
        "version": packet.get("version"),
        "status": packet.get("status"),
        "created_at": packet.get("created_at"),
        "entries": [
            {key: item.get(key) for key in (
                "签号", "稿件", "意见id", "评审编号", "正文", "落款",
                "编号核对", "修订来源", "有效",
            )}
            for item in manifest
        ],
        "checked": {
            "正文": sum(1 for entry in manifest if entry.get("正文") == "有"),
            "落款": sum(1 for entry in manifest if entry.get("落款") == "有"),
            "编号": sum(1 for entry in manifest if entry.get("编号核对") == "一致"),
        },
        "revision_source": packet.get("revision_source") or [],
        "downloads": packet.get("downloads") or [],
    }


def packet_summary(packet: dict, receipts=None) -> dict:
    receipts = store.rows(RECEIPT_MODULE) if receipts is None else receipts
    receipt = latest_receipt_for_packet(int(packet.get("id", 0)), receipts)
    manifest = packet.get("manifest") or []
    return {
        "id": packet.get("id"),
        "packet_no": packet.get("packet_no"),
        "submission": packet.get("submission"),
        "manuscript": packet.get("manuscript"),
        "version": packet.get("version"),
        "status": packet.get("status"),
        "opinion_count": len(packet.get("opinion_ids") or []),
        "sign_numbers": [item.get("签号") for item in manifest],
        "manifest_count": len(manifest),
        "receipt_no": receipt.get("receipt_no") if receipt else "",
        "receipt_status": receipt.get("status") if receipt else "",
        "downloads": packet.get("downloads") or [],
        "revision_source": packet.get("revision_source") or [],
        "created_at": packet.get("created_at"),
    }


def record_download(packet_id: int, sign_no: str, page: str) -> dict | None:
    with store.edit_many([PACKET_MODULE]) as records:
        packet = next(
            (row for row in records[PACKET_MODULE] if int(row.get("id", 0)) == int(packet_id)),
            None,
        )
        if packet is None:
            return None
        packet.setdefault("downloads", []).append(
            {"签号": sign_no, "页": page, "时间": _now()}
        )
        return packet


def delivery_file(packet: dict, sign_no: str | None = None, page: str = "全部") -> tuple[str, str] | None:
    """生成可签收的交付文件文本；sign_no 为空时输出整包目录。"""
    manifest = packet.get("manifest") or []
    targets = [entry for entry in manifest if sign_no in (None, entry.get("签号"))]
    if not targets:
        return None
    page = page if page in DELIVERY_PAGES else "全部"
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        ["资料包", "送审批次", "稿件", "签号", "评审编号", "页", "内容", "修订来源"]
    )
    for entry in targets:
        rows = []
        if page in ("正文", "全部"):
            rows.append(("正文", entry.get("正文内容", "")))
        if page in ("落款", "全部"):
            rows.append(("落款", entry.get("落款内容", "")))
        if page in ("编号", "全部"):
            rows.append(("编号", "核对" + entry.get("编号核对", "")))
        for label, content in rows:
            writer.writerow(
                [
                    packet.get("packet_no", ""),
                    packet.get("submission", ""),
                    entry.get("稿件", ""),
                    entry.get("签号", ""),
                    entry.get("评审编号", ""),
                    label,
                    content,
                    entry.get("修订来源", ""),
                ]
            )
    name = f"{packet.get('packet_no', 'packet')}-{sign_no or '目录'}-{page}.csv"
    return output.getvalue(), name


def run_packet_action(
    packet_id: int, action: str, remark: str | None = None
) -> tuple[dict | None, str]:
    if action not in PACKET_ACTIONS:
        return None, f"动作「{action}」不属于评审资料包可执行范围"
    with store.edit_many([PACKET_MODULE]) as records:
        packet = next(
            (row for row in records[PACKET_MODULE] if int(row.get("id", 0)) == int(packet_id)),
            None,
        )
        if packet is None:
            return None, f"评审资料包 {packet_id} 不存在或已归档"
        if action == "撤回资料包":
            if packet.get("status") == PACKET_STATUS_WITHDRAWN:
                return None, "资料包已经撤回"
            packet["status"] = PACKET_STATUS_WITHDRAWN
            packet["withdrawn_at"] = _now()
            packet["withdraw_remark"] = remark or ""
            return packet, "资料包已撤回，未受理的审核不得再以它作为通过依据"
        packet["status"] = PACKET_STATUS_RETURNED
        packet["returned_at"] = _now()
        packet["return_remark"] = remark or "正文未收齐，退回后重新取件"
        return packet, "资料包已退件，可重新打包取件"


def _claims(received: list[dict] | None) -> dict[str, dict]:
    supply = {}
    for item in received or []:
        key = _clean(item.get("签号") or item.get("sign_no"))
        if key:
            supply[key] = item
    return supply


def _reconcile(
    manifest: list[dict], received: list[dict] | None, review_rows=None
) -> list[dict]:
    """按清册签号逐项核对实际领到的正文、落款和编号。

    有一项意见在签收前被撤回时，以评审表的当前状态为准：该项证据失效，
    整包只能记部分接收。
    """
    supply = _claims(received)
    review_rows = store.rows(REVIEW_MODULE) if review_rows is None else review_rows
    live_status = {
        int(row.get("id", 0)): str(row.get("status")) for row in review_rows
    }
    results = []
    for entry in manifest:
        claim = supply.get(entry.get("签号"), {})
        usable = entry.get("有效", True) and live_status.get(
            int(entry.get("意见id", 0)), "已撤回"
        ) != "已撤回"
        got_body = bool(claim.get("正文", claim.get("body", False))) and usable and entry.get("正文") == "有"
        got_colophon = bool(claim.get("落款", claim.get("colophon", False))) and usable and entry.get("落款") == "有"
        got_number = bool(claim.get("编号", claim.get("number", False))) and usable and entry.get("编号核对") == "一致"
        results.append(
            {
                "签号": entry.get("签号"),
                "稿件": entry.get("稿件"),
                "意见id": entry.get("意见id"),
                "评审编号": entry.get("评审编号"),
                "正文": entry.get("正文"),
                "落款": entry.get("落款"),
                "编号核对": entry.get("编号核对"),
                "正文内容": entry.get("正文内容", ""),
                "落款内容": entry.get("落款内容", ""),
                "修订来源": entry.get("修订来源", ""),
                "有效": usable,
                "收到正文": got_body,
                "收到落款": got_colophon,
                "收到编号": got_number,
                "正文可接收": usable and entry.get("正文") == "有",
                "落款可接收": usable and entry.get("落款") == "有",
            }
        )
    return results


def _owed(entries: list[dict]) -> dict:
    return {
        "欠正文": [entry["签号"] for entry in entries if not entry.get("收到正文")],
        "欠落款": [entry["签号"] for entry in entries if not entry.get("收到落款")],
        "欠编号": [entry["签号"] for entry in entries if not entry.get("收到编号")],
    }


def _digest(receipt: dict) -> str:
    sealed = {
        "receipt_no": receipt.get("receipt_no"),
        "packet_no": receipt.get("packet_no"),
        "packet_version": receipt.get("packet_version"),
        "submission": receipt.get("submission"),
        "manuscript": receipt.get("manuscript"),
        "entries": [
            {key: entry.get(key) for key in (
                "签号", "稿件", "意见id", "评审编号", "正文内容", "落款内容",
                "正文", "落款", "编号核对",
            )}
            for entry in receipt.get("entries") or []
        ],
    }
    raw = json.dumps(sealed, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _sync_conclusions(records, submission: str, packet: dict, receipt: dict) -> None:
    for row in records[CONCLUSION_MODULE]:
        if _clean(row.get("送审批次")) != submission:
            continue
        row["资料签收状态"] = receipt.get("status")
        row["签收回执"] = receipt.get("receipt_no")
        row["评审资料包"] = packet.get("packet_no") or receipt.get("packet_no")
        row["资料校验码"] = receipt.get("digest")
        row["欠正文"] = "、".join(receipt.get("欠正文") or [])
        row["原稿处置"] = receipt.get("原稿处置", "")
        row["补件状态"] = receipt.get("补件状态", "")
        row["待审"] = receipt.get("status") != RECEIPT_STATUS_COMPLETE
        row["附注"] = (
            f"{_clean(row.get('附注'))} [资料{receipt.get('status')}·{receipt.get('receipt_no')}]"
        ).strip()
        receipt["conclusion_id"] = row.get("id")


def create_receipt(
    packet_id: int,
    *,
    action: str = "签收",
    received: list[dict] | None = None,
    remark: str | None = None,
) -> tuple[dict | None, str]:
    if action not in ("签收", "退件"):
        return None, f"动作「{action}」不属于签收范围"
    with store.edit_many(
        [REVIEW_MODULE, PACKET_MODULE, RECEIPT_MODULE, CONCLUSION_MODULE]
    ) as records:
        packet = next(
            (row for row in records[PACKET_MODULE] if int(row.get("id", 0)) == int(packet_id)),
            None,
        )
        if packet is None:
            return None, f"评审资料包 {packet_id} 不存在或已归档"
        if packet.get("status") == PACKET_STATUS_WITHDRAWN:
            return None, "资料包已撤回，不能作为通过依据签收"

        entries = _reconcile(
            packet.get("manifest") or [], received, records[REVIEW_MODULE]
        )
        owed = _owed(entries)
        complete = not owed["欠正文"] and not owed["欠落款"] and not owed["欠编号"]
        if action == "退件":
            status = RECEIPT_STATUS_RETURNED
        else:
            status = RECEIPT_STATUS_COMPLETE if complete else RECEIPT_STATUS_PARTIAL

        receipts = records[RECEIPT_MODULE]
        receipt = {
            "id": _next_id(receipts),
            "receipt_no": receipt_no_for(packet.get("submission", ""), receipts),
            "packet_id": packet.get("id"),
            "packet_no": packet.get("packet_no"),
            "packet_version": packet.get("version"),
            "submission": packet.get("submission"),
            "manuscript": packet.get("manuscript"),
            "status": status,
            "action": action,
            "created_at": _now(),
            "updated_at": _now(),
            "entries": entries,
            **owed,
            "原稿处置": "原件退回" if action == "退件" else "留存评审页",
            "补件状态": "无需补件" if complete else "待补",
            "remark": remark or "",
            "revision_source": packet.get("revision_source") or [],
        }
        receipt["digest"] = _digest(receipt)
        receipts.append(receipt)

        if status == RECEIPT_STATUS_COMPLETE:
            packet["status"] = PACKET_STATUS_SIGNED
            packet["signed_at"] = _now()
        elif status == RECEIPT_STATUS_RETURNED:
            packet["status"] = PACKET_STATUS_RETURNED
        _sync_conclusions(records, packet.get("submission", ""), packet, receipt)
        return receipt, f"签收结果：{status}"


def receipt_detail(receipt_id: int) -> dict | None:
    return next(
        (row for row in store.rows(RECEIPT_MODULE) if int(row.get("id", 0)) == int(receipt_id)),
        None,
    )


def receipt_file(receipt: dict) -> tuple[str, str]:
    """凭旧回执下载封存资料；内容取回执快照，不受之后更正/撤回影响。"""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(
        ["回执", "校验码", "资料包", "送审批次", "稿件", "签号", "评审编号",
         "正文", "落款", "编号核对", "修订来源"]
    )
    for entry in receipt.get("entries") or []:
        writer.writerow(
            [
                receipt.get("receipt_no", ""),
                receipt.get("digest", ""),
                receipt.get("packet_no", ""),
                receipt.get("submission", ""),
                entry.get("稿件", ""),
                entry.get("签号", ""),
                entry.get("评审编号", ""),
                entry.get("正文内容", ""),
                entry.get("落款内容", ""),
                entry.get("编号核对", ""),
                entry.get("修订来源", ""),
            ]
        )
    return output.getvalue(), f"{receipt.get('receipt_no', 'receipt')}-封存资料.csv"


def run_receipt_action(
    receipt_id: int,
    action: str,
    *,
    received: list[dict] | None = None,
    remark: str | None = None,
) -> tuple[dict | None, str]:
    if action not in RECEIPT_ACTIONS:
        return None, f"动作「{action}」不属于签收回执可执行范围"
    with store.edit_many([PACKET_MODULE, RECEIPT_MODULE, CONCLUSION_MODULE]) as records:
        receipt = next(
            (row for row in records[RECEIPT_MODULE] if int(row.get("id", 0)) == int(receipt_id)),
            None,
        )
        if receipt is None:
            return None, f"签收回执 {receipt_id} 不存在或已归档"
        packet = next(
            (row for row in records[PACKET_MODULE]
             if int(row.get("id", 0)) == int(receipt.get("packet_id", 0))),
            None,
        )
        if action == "退件":
            receipt["status"] = RECEIPT_STATUS_RETURNED
            receipt["原稿处置"] = "原件退回"
            receipt["补件状态"] = "待补"
            receipt["remark"] = remark if remark is not None else receipt.get("remark", "")
            receipt["updated_at"] = _now()
            if packet is not None:
                packet["status"] = PACKET_STATUS_RETURNED
        else:  # 补件：把新领到的正文/落款合并进原回执，仍按原签号核对
            merged = []
            supply = _claims(received)
            for entry in receipt.get("entries") or []:
                claim = supply.get(entry.get("签号"), {})
                got_body = bool(claim.get("正文", entry.get("收到正文"))) and entry.get("正文可接收", True)
                got_colophon = bool(claim.get("落款", entry.get("收到落款"))) and entry.get("落款可接收", True)
                got_number = bool(claim.get("编号", entry.get("收到编号"))) and entry.get("编号核对") == "一致"
                merged.append(
                    {**entry, "收到正文": got_body, "收到落款": got_colophon, "收到编号": got_number}
                )
            receipt["entries"] = merged
            receipt.update(_owed(merged))
            complete = not receipt["欠正文"] and not receipt["欠落款"] and not receipt["欠编号"]
            receipt["status"] = RECEIPT_STATUS_COMPLETE if complete else RECEIPT_STATUS_PARTIAL
            receipt["补件状态"] = "已补" if complete else "待补"
            receipt["remark"] = remark if remark is not None else receipt.get("remark", "")
            receipt["updated_at"] = _now()
            receipt["digest"] = _digest(receipt)
            if complete and packet is not None:
                packet["status"] = PACKET_STATUS_SIGNED
                packet["signed_at"] = _now()
        _sync_conclusions(records, receipt.get("submission", ""), packet or {}, receipt)
        return receipt, f"回执 {receipt.get('receipt_no')} 已{action}"


def pending_conclusions() -> list[dict]:
    """实验结论待审清单：资料包与签收结果同步进来，供结论负责人核对。"""
    conclusion_rows = store.rows(CONCLUSION_MODULE)
    packets = store.rows(PACKET_MODULE)
    receipts = store.rows(RECEIPT_MODULE)
    items = []
    for row in conclusion_rows:
        if row.get("status") in ("已确认", "已撤回"):
            continue
        submission = _clean(row.get("送审批次"))
        packet = latest_packet_for_submission(submission, packets) if submission else None
        receipt = latest_receipt_for_submission(submission, receipts) if submission else None
        reasons = []
        if not submission:
            reasons.append("未登记送审批次")
        elif packet is None:
            reasons.append("尚无评审资料包")
        elif packet.get("status") == PACKET_STATUS_WITHDRAWN:
            reasons.append("资料包已撤回，不能作为通过依据")
        elif packet.get("invalidated_by"):
            reasons.append(f"意见已撤回（{packet['invalidated_by']}），资料包失效")
        elif packet.get("status") == PACKET_STATUS_RETURNED:
            reasons.append("资料包已退件，待重取")
        if receipt is None:
            reasons.append("资料尚未签收")
        elif receipt.get("invalidated_by") and packet and packet.get("invalidated_by") == receipt.get("invalidated_by"):
            pass  # 与资料包失效同一原因，已经记过
        elif receipt.get("invalidated_by"):
            reasons.append(f"意见已撤回（{receipt['invalidated_by']}），原资料失效")
        elif receipt.get("status") != RECEIPT_STATUS_COMPLETE:
            owed = [
                f"{label}：{'、'.join(receipt.get(key) or [])}"
                for label, key in (("正文", "欠正文"), ("落款", "欠落款"), ("编号", "欠编号"))
                if receipt.get(key)
            ]
            reasons.append("资料未完整接收" + (f"（{'；'.join(owed)}）" if owed else ""))
        items.append(
            {
                "id": row.get("id"),
                "结论编号": row.get("结论编号"),
                "关联方案": row.get("关联方案"),
                "结论摘要": row.get("结论摘要"),
                "负责人": row.get("负责人"),
                "status": row.get("status"),
                "送审批次": submission,
                "资料包": packet.get("packet_no") if packet else "",
                "资料包id": packet.get("id") if packet else 0,
                "资料包状态": packet.get("status") if packet else "",
                "资料包版本": packet.get("version") if packet else "",
                "回执": receipt.get("receipt_no") if receipt else "",
                "回执id": receipt.get("id") if receipt else 0,
                "资料签收": (
                    "已失效" if receipt and receipt.get("invalidated_by")
                    else (receipt.get("status") if receipt else "未签收")
                ),
                "欠正文": "、".join(receipt.get("欠正文") or []) if receipt else "",
                "原稿处置": receipt.get("原稿处置") if receipt else "",
                "补件状态": receipt.get("补件状态") if receipt else "",
                "资料校验码": receipt.get("digest") if receipt else "",
                "可审核": not reasons,
                "不可审核原因": "；".join(reasons),
            }
        )
    return items
