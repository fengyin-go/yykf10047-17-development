"""评审资料包与签收回执的业务测试。

覆盖题述场景：C-52 同次送审打包两项意见、按清册签号核对正文/落款/编号、
收到落款即撤回、缺正文只能部分接收、结论页补件、旧回执封存下载、退件重取，
以及撤回后未受理审核不能通过。
"""
import pytest
from fastapi.testclient import TestClient

from app.services import review_delivery as delivery


@pytest.fixture()
def api_client():
    # 所有服务共享同一个 store；autouse 的 _reset_state 已按用例重置数据。
    import app.main as main_module

    return TestClient(main_module.app)


@pytest.fixture(autouse=True)
def _reset_state():
    _seed_c52()
    yield


def _seed_c52():
    """在内存服务层造出 C-52 同次送审的两项意见。"""
    from app.store import store

    reviews = [
        {
            "id": 101, "status": "已确认", "pending": False, "abnormal": False,
            "评审编号": "REVI-C52-01", "评审意见": "意见一正文：方法可行",
            "评审日期": "2026-11-20", "评审结果": "修改后通过",
            "负责人": "评审员甲", "附注": "",
            "稿件": "C-52", "送审批次": "C-52", "落款": "评审员甲 2026-11-20",
            "编号核对": "一致",
        },
        {
            "id": 102, "status": "已确认", "pending": False, "abnormal": False,
            "评审编号": "REVI-C52-02", "评审意见": "意见二正文：补充对照",
            "评审日期": "2026-11-21", "评审结果": "修改后通过",
            "负责人": "评审员乙", "附注": "",
            "稿件": "C-52", "送审批次": "C-52", "落款": "评审员乙 2026-11-21",
            "编号核对": "一致",
        },
        {
            "id": 201, "status": "待确认", "pending": True, "abnormal": False,
            "评审编号": "REVI-C53-01", "评审意见": "别的批次意见",
            "评审日期": "2026-11-22", "评审结果": "通过",
            "负责人": "评审员丙", "附注": "",
            "稿件": "C-53", "送审批次": "C-53", "落款": "评审员丙",
            "编号核对": "一致",
        },
    ]
    conclusions = [
        {
            "id": 301, "status": "待确认", "pending": True, "abnormal": False,
            "结论编号": "CONC-C52", "关联方案": "PROT-0003",
            "结论摘要": "C-52 实验结论", "数据附件": "附件A",
            "负责人": "结论负责人", "附注": "", "送审批次": "C-52",
        },
        {
            "id": 302, "status": "待确认", "pending": True, "abnormal": False,
            "结论编号": "CONC-OTHER", "关联方案": "PROT-0001",
            "结论摘要": "另一结论", "数据附件": "附件B",
            "负责人": "结论负责人", "附注": "", "送审批次": "",
        },
    ]
    _write("review", reviews)
    _write("conclusion", conclusions)
    _write("review_packet", [])
    _write("review_receipt", [])


def _write(module, rows):
    from app.store import store

    with store.edit(module) as records:
        records.clear()
        records.extend(rows)


def test_pack_requires_same_submission():
    _seed_c52()
    packet, message = delivery.create_packet("C-52", "C-52", [101, 201])
    assert packet is None
    assert "同次送审" in message


def test_pack_manifest_checks_body_colophon_number():
    _seed_c52()
    packet, message = delivery.create_packet("C-52", "C-52", [101, 102])
    assert packet is not None, message
    manifest = delivery.packet_manifest(packet)
    assert [entry["签号"] for entry in manifest["entries"]]
    assert manifest["checked"] == {"正文": 2, "落款": 2, "编号": 2}
    assert manifest["submission"] == "C-52"
    assert manifest["manuscript"] == "C-52"


def test_retract_after_colophon_cannot_sign_complete():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    # 只领到落款，没有正文
    receipt, message = delivery.create_receipt(
        packet["id"], received=[{"签号": "C-52-01", "落款": True}]
    )
    assert receipt is not None, message
    assert receipt["status"] == delivery.RECEIPT_STATUS_PARTIAL
    assert "C-52-01" in receipt["欠正文"]
    assert "C-52-02" in receipt["欠正文"]

    # 收到落款后撤回：已撤回意见不能再作为通过依据
    delivery.run_packet_action(packet["id"], "撤回资料包")
    blocked, reason = delivery.create_receipt(packet["id"], received=[{"签号": "C-52-01", "正文": True}])
    assert blocked is None
    assert "撤回" in reason


def test_withdrawn_opinion_invalidates_evidence():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    # 撤回其中一项意见后，原包内该项证据不再可接收
    from app.store import store

    with store.edit("review") as rows:
        for row in rows:
            if row["id"] == 102:
                row["status"] = "已撤回"
    receipt, message = delivery.create_receipt(
        packet["id"],
        received=[{"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
                  {"签号": "C-52-02", "正文": True, "落款": True, "编号": True}],
    )
    assert receipt is not None, message
    assert receipt["status"] == delivery.RECEIPT_STATUS_PARTIAL
    assert "C-52-02" in receipt["欠正文"]


def test_conclusion_audit_blocked_until_complete():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    delivery.create_receipt(packet["id"], received=[{"签号": "C-52-01", "正文": True}])

    from app.services import SERVICES

    svc = SERVICES["conclusion"]
    entry, message = svc.run_action(301, "结论审核")
    assert entry is None
    assert "完整" in message or "欠正文" in message


def test_conclusion_audit_allowed_when_receipt_complete():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    receipt, _ = delivery.create_receipt(
        packet["id"],
        received=[
            {"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
            {"签号": "C-52-02", "正文": True, "落款": True, "编号": True},
        ],
    )
    assert receipt["status"] == delivery.RECEIPT_STATUS_COMPLETE

    from app.services import SERVICES

    entry, message = SERVICES["conclusion"].run_action(301, "结论审核")
    assert entry is not None, message
    assert entry["status"] == "已确认"


def test_conclusion_audit_blocked_after_packet_withdrawn():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    delivery.create_receipt(
        packet["id"],
        received=[
            {"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
            {"签号": "C-52-02", "正文": True, "落款": True, "编号": True},
        ],
    )
    delivery.run_packet_action(packet["id"], "撤回资料包")

    from app.services import SERVICES

    entry, message = SERVICES["conclusion"].run_action(301, "结论审核")
    assert entry is None
    assert "撤回" in message


def test_reopen_returned_receipt_keeps_original_disposition():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    receipt, _ = delivery.create_receipt(
        packet["id"], action="退件", received=[{"签号": "C-52-01", "落款": True}]
    )
    assert receipt["status"] == delivery.RECEIPT_STATUS_RETURNED
    assert receipt["原稿处置"] == "原件退回"

    # 补件后仍可看出欠正文，原稿处置与补件状态分别可查
    _, message = delivery.run_receipt_action(
        receipt["id"], "补件", received=[{"签号": "C-52-01", "正文": True}]
    )
    refreshed = delivery.receipt_detail(receipt["id"])
    assert refreshed is not None
    assert "C-52-02" in refreshed["欠正文"]
    assert refreshed["补件状态"] == "待补"
    assert refreshed["status"] == delivery.RECEIPT_STATUS_PARTIAL


def test_old_receipt_download_survives_correction():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    receipt, _ = delivery.create_receipt(
        packet["id"],
        received=[
            {"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
            {"签号": "C-52-02", "正文": True, "落款": True, "编号": True},
        ],
    )
    old_digest = receipt["digest"]
    old_text, _ = delivery.receipt_file(receipt)

    from app.services import SERVICES

    SERVICES["review"].run_action(101, "更正意见", remark="意见一更正后的正文")
    packet2, _ = delivery.create_packet("C-52", "C-52", [101, 102])

    sealed = delivery.receipt_detail(receipt["id"])
    assert sealed["digest"] == old_digest
    assert "意见一正文：方法可行" in old_text
    assert "意见一更正后的正文" not in old_text
    # 新版资料包能看到修订来源
    assert any("更正" in item["修订来源"] for item in packet2["revision_source"])


def test_stale_receipt_matches_original_manuscript_and_opinion():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    receipt, _ = delivery.create_receipt(packet["id"], received=[{"签号": "C-52-01", "正文": True}])
    sealed_text, _ = delivery.receipt_file(receipt)
    assert "REVI-C52-01" in sealed_text
    assert receipt["manuscript"] == "C-52"
    assert receipt["packet_version"] == packet["version"]


def test_download_registers_page_signature():
    _seed_c52()
    from app.store import store

    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    delivery.record_download(packet["id"], "C-52-01", "落款")
    summary = delivery.packet_summary(delivery.packet_detail(packet["id"]))
    assert summary["downloads"][0]["签号"] == "C-52-01"
    assert summary["downloads"][0]["页"] == "落款"


def test_api_flow_c52(api_client):
    """HTTP 层走一遍：打包、目录、下载落款、撤回、签收、旧回执封存下载。"""
    client = api_client
    created = client.post(
        "/api/review-packet",
        json={"submission": "C-52", "manuscript": "C-52", "opinion_ids": [101, 102]},
    ).json()
    assert created["ok"] is True, created["message"]
    packet = created["entry"]

    detail = client.get(f"/api/review-packet/{packet['id']}").json()
    assert detail["packet_no"] == packet["packet_no"]
    assert detail["checked"] == {"正文": 2, "落款": 2, "编号": 2}

    download = client.get(
        f"/api/review-packet/{packet['id']}/download",
        params={"sign_no": "C-52-01", "page": "落款"},
    )
    assert download.status_code == 200
    assert "C-52-01" in download.text
    summary = client.get("/api/review-packet").json()["items"][0]
    assert summary["downloads"][0]["签号"] == "C-52-01"

    withdraw = client.post(
        f"/api/review-packet/{packet['id']}/actions", json={"action": "撤回资料包"}
    ).json()
    assert withdraw["ok"] is True

    blocked = client.post(
        "/api/review-receipt/packets/{}".format(packet["id"]),
        json={"action": "签收", "received": [{"签号": "C-52-01", "正文": True}]},
    ).json()
    assert blocked["ok"] is False
    assert "撤回" in blocked["message"]


def test_api_reject_cross_submission(api_client):
    client = api_client
    result = client.post(
        "/api/review-packet",
        json={"submission": "C-52", "manuscript": "C-52", "opinion_ids": [101, 201]},
    ).json()
    assert result["ok"] is False
    assert "同次送审" in result["message"]


def test_api_pending_conclusions_sync(api_client):
    client = api_client
    packet = client.post(
        "/api/review-packet",
        json={"submission": "C-52", "manuscript": "C-52", "opinion_ids": [101, 102]},
    ).json()["entry"]
    receipt = client.post(
        f"/api/review-receipt/packets/{packet['id']}",
        json={
            "action": "签收",
            "received": [
                {"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
                {"签号": "C-52-02", "正文": True, "落款": True, "编号": True},
            ],
        },
    ).json()
    assert receipt["ok"] is True
    assert receipt["entry"]["status"] == delivery.RECEIPT_STATUS_COMPLETE

    pending = client.get("/api/conclusion/pending-conclusions").json()
    c52 = next(item for item in pending if item["送审批次"] == "C-52")
    assert c52["可审核"] is True
    assert c52["回执"] == receipt["entry"]["receipt_no"]

    sealed = client.get(f"/api/review-receipt/{receipt['entry']['id']}/download")
    assert sealed.status_code == 200
    assert receipt["entry"]["digest"] in sealed.text


def test_pack_then_withdraw_invalidates_evidence():
    _seed_c52()
    packet, message = delivery.create_packet("C-52", "C-52", [101, 102])
    assert packet is not None, message
    receipt, _ = delivery.create_receipt(
        packet["id"],
        received=[
            {"签号": "C-52-01", "正文": True, "落款": True, "编号": True},
            {"签号": "C-52-02", "正文": True, "落款": True, "编号": True},
        ],
    )
    assert receipt["status"] == delivery.RECEIPT_STATUS_COMPLETE

    from app.services import SERVICES

    SERVICES["review"].run_action(102, "撤回记录")
    # 撤回落在同一事务里，资料包与回执都带上失效标记
    assert delivery.packet_detail(packet["id"])["invalidated_by"] == "REVI-C52-02"
    assert delivery.receipt_detail(receipt["id"])["invalidated_by"] == "REVI-C52-02"

    # 再尝试审核：即便回执曾记完整接收，也不得作为通过依据
    entry, message = SERVICES["conclusion"].run_action(301, "结论审核")
    assert entry is None
    assert "撤回" in message

    pending = delivery.pending_conclusions()
    c52 = next(item for item in pending if item["结论编号"] == "CONC-C52")
    assert c52["可审核"] is False
    assert c52["资料签收"] == "已失效"


def test_pack_after_withdraw_requires_revision():
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    delivery.run_packet_action(packet["id"], "撤回资料包")
    retake, message = delivery.create_packet("C-52", "C-52", [101, 102])
    # 资料包撤回不等于意见撤回，仍可重新取件
    assert retake is not None, message
    assert retake["version"] == 2

    from app.services import SERVICES

    SERVICES["review"].run_action(102, "撤回记录")
    blocked, reason = delivery.create_packet("C-52", "C-52", [101, 102])
    assert blocked is None
    assert "撤回" in reason


def test_resume_download_uses_original_receipt():
    """下载断线后按原回执核对：回执本身保留稿件与意见，无需重新打包。"""
    _seed_c52()
    packet, _ = delivery.create_packet("C-52", "C-52", [101, 102])
    receipt, _ = delivery.create_receipt(
        packet["id"], received=[{"签号": "C-52-01", "正文": True}]
    )
    first_text, _ = delivery.receipt_file(receipt)
    # 模拟重连：只凭回执 id 再取一次
    again = delivery.receipt_detail(receipt["id"])
    second_text, _ = delivery.receipt_file(again)
    assert first_text == second_text
    for entry in again["entries"]:
        assert entry["稿件"] == "C-52"
        assert entry["评审编号"] in ("REVI-C52-01", "REVI-C52-02")
