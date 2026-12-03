"""统一资源接口：查询、导出、登记和动作按模块 key 分派到领域服务。"""
from __future__ import annotations

import csv
import io
from typing import Any

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from app.schemas import (
    ActionPayload, ActionResult, EntryPayload, PacketPayload, PageResult, ReceiptPayload,
)
from app.services import service_for
from app.store import PACKET_MODULE, RECEIPT_MODULE, store

router = APIRouter(prefix="/api", tags=["业务资源"])


def attachment_headers(filename: str) -> dict[str, str]:
    """中文文件名不能直接写进 latin-1 响应头；ASCII 回退 + RFC 5987 编码。"""
    from urllib.parse import quote

    ascii_name = "delivery.csv"
    return {
        "Content-Disposition": (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(filename)}"
        )
    }


def require_service(module: str):
    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


@router.get("/{module}", response_model=PageResult[dict])
def list_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=200),
) -> PageResult[dict]:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, total = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=page, size=size)
    return PageResult(items=items, total=total, page=page, size=size)


@router.get("/{module}/export")
def export_entries(
    module: str,
    request: Request,
    keyword: str | None = Query(default=None),
    status: str | None = Query(default=None),
) -> StreamingResponse:
    service = require_service(module)
    filters = {
        key: value.strip()
        for key, value in request.query_params.items()
        if key in service.LIST_FIELDS and value.strip()
    }
    items, _ = service.list_entries(
        filters=filters, keyword=keyword, status=status, page=1, size=1_000_000)
    output = io.StringIO()
    output.write("\ufeff")
    writer = csv.writer(output, lineterminator="\n")
    writer.writerow(["id", *service.LIST_FIELDS, "status"])
    for item in items:
        values = [item.get("id"), *(item.get(field, "") for field in service.LIST_FIELDS),
                  item.get("status", "")]
        writer.writerow([
            "'" + str(value) if str(value or "").startswith(("=", "+", "-", "@")) else value
            for value in values
        ])
    return StreamingResponse(
        iter([output.getvalue()]), media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{module}.csv"'},
    )


@router.get("/{module}/{entry_id}", response_model=dict)
def get_entry(module: str, entry_id: int) -> dict[str, Any]:
    service = require_service(module)
    entry = service.get_entry(entry_id)
    if entry is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return entry


@router.post("/{module}", response_model=ActionResult)
def create_entry(module: str, payload: EntryPayload) -> ActionResult:
    service = require_service(module)
    entry, missing = service.create_entry(payload.values)
    if missing:
        return ActionResult(ok=False, message=f"缺少必填字段：{'、'.join(missing)}")
    return ActionResult(ok=True, message=f"{service.ENTITY}已登记", entry=entry)


@router.post("/{module}/{entry_id}/actions", response_model=ActionResult)
def run_action(module: str, entry_id: int, payload: ActionPayload) -> ActionResult:
    service = require_service(module)
    entry, message = service.run_action(
        entry_id, payload.action.strip(), payload.remark
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


# ---- 评审资料包与签收回执：同次送审的交付文件 ----
router_packet = APIRouter(prefix="/api/review-packet", tags=["评审资料包"])
router_receipt = APIRouter(prefix="/api/review-receipt", tags=["签收回执"])


@router_packet.get("")
def list_packets(submission: str | None = Query(default=None)) -> dict[str, Any]:
    from app.services import review_delivery as delivery

    rows = store.rows(PACKET_MODULE)
    if submission:
        rows = delivery.packets_for_submission(submission, rows)
    receipts = store.rows(RECEIPT_MODULE)
    return {
        "items": [delivery.packet_summary(row, receipts) for row in reversed(rows)],
        "total": len(rows),
    }


@router_packet.post("", response_model=ActionResult)
def create_packet(payload: PacketPayload) -> ActionResult:
    from app.services import review_delivery as delivery

    packet, message = delivery.create_packet(
        payload.submission, payload.manuscript, payload.opinion_ids, version=payload.version
    )
    return ActionResult(ok=packet is not None, message=message, entry=packet)


@router_packet.get("/{packet_id}")
def get_packet(packet_id: int, page: str = Query(default="目录")) -> dict[str, Any]:
    from app.services import review_delivery as delivery

    packet = delivery.packet_detail(packet_id)
    if packet is None:
        raise HTTPException(status_code=404, detail=f"评审资料包 {packet_id} 不存在或已归档")
    manifest = delivery.packet_manifest(packet)
    file_text, filename = delivery.delivery_file(packet)
    return {**manifest, "file": file_text, "filename": filename}


@router_packet.get("/{packet_id}/download")
def download_packet(
    packet_id: int,
    sign_no: str | None = Query(default=None),
    page: str = Query(default="全部"),
) -> StreamingResponse:
    from app.services import review_delivery as delivery

    packet = delivery.packet_detail(packet_id)
    if packet is None:
        raise HTTPException(status_code=404, detail=f"评审资料包 {packet_id} 不存在或已归档")
    rendered = delivery.delivery_file(packet, sign_no, page)
    if rendered is None:
        raise HTTPException(status_code=404, detail=f"资料包中没有签号 {sign_no}")
    file_text, filename = rendered
    delivery.record_download(packet_id, sign_no or "目录", page)
    return StreamingResponse(
        iter([file_text]), media_type="text/csv; charset=utf-8",
        headers=attachment_headers(filename),
    )


@router_packet.post("/{packet_id}/actions", response_model=ActionResult)
def run_packet_action(packet_id: int, payload: ActionPayload) -> ActionResult:
    from app.services import review_delivery as delivery

    packet, message = delivery.run_packet_action(
        packet_id, payload.action.strip(), payload.remark
    )
    return ActionResult(ok=packet is not None, message=message, entry=packet)


@router_receipt.get("")
def list_receipts(submission: str | None = Query(default=None)) -> dict[str, Any]:
    from app.services import review_delivery as delivery

    rows = store.rows(RECEIPT_MODULE)
    if submission:
        rows = delivery.receipts_for_submission(submission, rows)
    return {"items": list(reversed(rows)), "total": len(rows)}


@router_receipt.post("/packets/{packet_id}", response_model=ActionResult)
def sign_packet(packet_id: int, payload: ReceiptPayload) -> ActionResult:
    """在结论页签收：缺正文只记部分接收，不能记成完整接收。"""
    from app.services import review_delivery as delivery

    receipt, message = delivery.create_receipt(
        packet_id,
        action=payload.action.strip() or "签收",
        received=payload.received,
        remark=payload.remark,
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


@router_receipt.get("/{receipt_id}")
def get_receipt(receipt_id: int) -> dict[str, Any]:
    from app.services import review_delivery as delivery

    receipt = delivery.receipt_detail(receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"签收回执 {receipt_id} 不存在或已归档")
    return receipt


@router_receipt.get("/{receipt_id}/download")
def download_receipt(receipt_id: int) -> StreamingResponse:
    """凭旧回执下载封存资料，按原回执核对稿件和意见。"""
    from app.services import review_delivery as delivery

    receipt = delivery.receipt_detail(receipt_id)
    if receipt is None:
        raise HTTPException(status_code=404, detail=f"签收回执 {receipt_id} 不存在或已归档")
    file_text, filename = delivery.receipt_file(receipt)
    return StreamingResponse(
        iter([file_text]), media_type="text/csv; charset=utf-8",
        headers=attachment_headers(filename),
    )


@router_receipt.post("/{receipt_id}/actions", response_model=ActionResult)
def run_receipt_action(receipt_id: int, payload: ActionPayload) -> ActionResult:
    from app.services import review_delivery as delivery

    receipt, message = delivery.run_receipt_action(
        receipt_id,
        payload.action.strip(),
        received=payload.received,
        remark=payload.remark,
    )
    return ActionResult(ok=receipt is not None, message=message, entry=receipt)


router_pending = APIRouter(prefix="/api/conclusion", tags=["实验结论"])


@router_pending.get("/pending-conclusions", response_model=list[dict])
def pending_conclusions() -> list[dict[str, Any]]:
    from app.services import review_delivery as delivery

    return delivery.pending_conclusions()
