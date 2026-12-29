"""Danh mục loại thao tác + nội dung dòng chuẩn (SRS Lịch sử thao tác BR-005, BR-006, BR-008)."""

import ast
from pathlib import Path

from app.core.audit import ACTOR_TYPES, audit_change, audit_changes, audit_detail
from app.modules.audit_log import catalog


def test_each_audit_action_maps_to_one_type():
    actions = [a for t in catalog.TYPES.values() for a in t.actions]
    assert len(actions) == len(set(actions)), "một mã action chỉ thuộc một loại"
    assert len(catalog.TYPES) == sum(len(g.types) for g in catalog.GROUPS), "key không trùng"


def test_catalog_follows_srs_groups():
    assert [g.label for g in catalog.GROUPS] == [
        "Đăng nhập, đăng xuất",
        "Tài khoản",
        "Sân & bảng giá",
        "Hội viên",
        "Đặt sân & thanh toán",
        "Phòng chơi",  # mục 335: người quản trị điều khiển phòng
        "Kỷ lục",  # T-046: gắn / gỡ video kỷ lục
    ]
    assert [t.label for t in catalog.GROUPS[0].types] == [
        "Đăng nhập thành công",
        "Tạm khóa đăng nhập",
        "Chặn đăng nhập",
        "Đăng xuất",
        "Đăng xuất do đổi mật khẩu",
        "Đăng xuất thiết bị",
    ]
    assert [t.label for t in catalog.GROUPS[1].types] == [
        "Đổi mật khẩu",
        "Sửa hồ sơ",
        "Đổi ảnh đại diện",
        "Xóa ảnh đại diện",
        "Sửa phân quyền",
        "Thêm nhân viên",
        "Sửa nhân viên",
        "Khóa nhân viên",
        "Mở khóa nhân viên",
        "Đặt lại mật khẩu nhân viên",
        "Sắp xếp menu",
        "Đổi logo",
        "Xóa logo",
        "Thêm ảnh quảng cáo",
        "Sửa ảnh quảng cáo",
        "Thay ảnh quảng cáo",
        "Sắp xếp ảnh quảng cáo",
        "Xóa ảnh quảng cáo",
        "Sửa thông tin web",
        "Sửa cài đặt thanh toán",
        "Đổi mật khẩu Tài khoản tại máy",
        "Đặt máy quầy",
        "Gỡ SĐT khỏi tài khoản chưa xác minh",
    ]
    # Xem hồ sơ không hiện ở màn này (BR-002)
    assert "member.view" not in catalog.BY_ACTION


# Mã ghi audit nhưng cố ý KHÔNG hiện ở màn Lịch sử thao tác (BR-002: khách / hội viên tự làm,
# xem hồ sơ, dòng tổng trùng với từng khối...). Thêm mã ``audit(...)`` mới -> đưa vào danh mục
# hoặc ghi vào đây có lý do.
HIDDEN_ACTIONS = {
    "member.view",  # xem hồ sơ (BR-002)
    "payment.collect_order",  # dòng tổng của "Thu cả đơn" – màn hiện từng khối payment.collect
    # khách / hội viên tự làm trên web, khu hội viên
    "auth.register",
    "auth.phone_verified",
    "auth.account_merged",
    "auth.password_changed",
    "auth.password_reset_requested",
    "auth.password_reset_done",
    "auth.password_reset_cli",  # lệnh CLI trên máy chủ, không qua trang quản trị
    "checkout.create",
    "checkout.cancel",
    "member.self_register",
    "member.self_update",
    "member.email_verified",
    "member.avatar_update",
    "member.avatar_delete",
    "room.join_approved",
    "room.kicked",
    "room.host_transferred",
    "room.lineup_set",
    "room.match_saved",
}


def _audited_actions() -> dict[str, str]:
    """Mọi mã hằng truyền vào ``audit(...)`` / ``_audit(...)`` trong ``app/`` -> nơi ghi."""
    root = Path(__file__).resolve().parents[1] / "app"
    found: dict[str, str] = {}
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(node, ast.Call):
                continue
            name = getattr(node.func, "id", getattr(node.func, "attr", None))
            if name not in ("audit", "_audit") or len(node.args) < 3:
                continue
            arg = node.args[2]
            if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                found.setdefault(arg.value, f"{path.relative_to(root)}:{node.lineno}")
    return found


def test_every_audited_action_is_listed_or_deliberately_hidden():
    found = _audited_actions()
    assert len(found) > 40, "quét được các lời gọi audit()"
    missing = {a: where for a, where in found.items() if a not in catalog.BY_ACTION}
    assert set(missing) - HIDDEN_ACTIONS == set(), missing
    assert HIDDEN_ACTIONS.isdisjoint(catalog.BY_ACTION)
    # Mã ghi bằng biến (``action = ...``) – kiểm tay
    assert "member.temp.update" in catalog.BY_ACTION
    for action in ("racket.create", "racket.update", "racket.delete", "staff.create"):
        assert catalog.BY_ACTION[action].key == action


def test_actor_filter_uses_known_actor_types():
    assert set(catalog.ACTORS) <= set(ACTOR_TYPES)
    assert catalog.ACTORS["staff"] == "Nhân viên"


def test_actions_for_all_and_one_type():
    assert set(catalog.actions_for(None)) == set(catalog.BY_ACTION)
    assert catalog.actions_for("payment.collect") == (
        "payment.collect",
        "booking.online.paid",
        "ticket.online.paid",  # T-023: tiền về cho vé mua online
        "booking.counter_qr.paid",  # T-058: QR "Thu cả đơn" của đơn quầy
    )


def test_changes_keep_label_order_and_skip_unchanged():
    labels = {"full_name": "Họ tên", "phone": "SĐT", "tier": "Trình độ"}
    before = {"full_name": "An", "phone": "0901234567", "tier": "Khá"}
    after = {"full_name": "Bình", "phone": "0901234567", "tier": "Giỏi"}
    assert audit_changes(labels, before, after) == [
        audit_change("Họ tên", "An", "Bình"),
        audit_change("Trình độ", "Khá", "Giỏi"),
    ]


def test_create_has_empty_before():
    changes = audit_changes({"name": "Tên sân"}, {}, {"name": "Sân 1"})
    assert changes == [{"field": "Tên sân", "before": None, "after": "Sân 1"}]


def test_detail_snapshots_target_name():
    assert audit_detail("HV0001", "Nguyễn Văn An", [], kind="member") == {
        "target": {"code": "HV0001", "name": "Nguyễn Văn An"},
        "changes": [],
        "kind": "member",
    }
