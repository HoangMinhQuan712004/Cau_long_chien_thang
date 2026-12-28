"""Link của ảnh quảng cáo: đường dẫn trong web (``/...``) hoặc ``https://``.

Link được đặt vào ``href`` trên máy hội viên nên chỉ nhận dạng mà mọi trình duyệt hiểu như nhau:
không khoảng trắng, ký tự ẩn, ``\\`` (trình duyệt coi như ``/``), không ``//`` hay ``..`` trong
đường dẫn (``/.//x`` rút gọn thành ``//x`` = web khác), không tên đăng nhập trước tên miền.
"""

import ipaddress
import re
import unicodedata
from urllib.parse import urlsplit

MAX_LINK = 500
_HTTPS = "https://"
_HOST = re.compile(r"[a-z0-9_-]+(\.[a-z0-9_-]+)*")
# Nhãn cuối là số (thập phân / 0x…) -> trình duyệt coi cả tên miền là IPv4
_ENDS_IN_NUMBER = re.compile(r"(^|\.)(\d+|0x[0-9a-f]*)$")
# Không hiện gì nhưng Unicode xếp là chữ / dấu / ký hiệu: chữ Hangul, Khmer đệm, ô Braille trống,
# dấu chọn kiểu chữ
_BLANK = frozenset(
    "\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180f\u2800\u3164\uffa0"
    + "".join(map(chr, range(0xFE00, 0xFE10)))
)


def is_invisible(char: str) -> bool:
    # C*: ký tự điều khiển, định dạng ẩn (zero-width, đảo chiều chữ); Z*: mọi loại khoảng trắng
    return unicodedata.category(char)[0] in "CZ" or char in _BLANK


def _internal_ok(link: str) -> bool:
    path = re.split(r"[?#]", link, maxsplit=1)[0]
    segments = path.lower().replace("%2e", ".").split("/")
    return "//" not in path and "." not in segments and ".." not in segments


def _external_ok(link: str) -> bool:
    try:
        parts = urlsplit(link)
        host = (parts.hostname or "").encode("idna").decode()
        _ = parts.port  # cổng sai -> ValueError
        if _ENDS_IN_NUMBER.search(host.lower()):
            ipaddress.IPv4Address(host)  # sai -> ValueError
    except ValueError:  # gồm UnicodeError
        return False
    return "@" not in parts.netloc and _HOST.fullmatch(host.lower()) is not None


def clean_link(raw: str | None) -> tuple[str | None, str | None]:
    """``(link đã chuẩn hóa, lỗi)``; trống -> ``(None, None)`` = ảnh không bấm được."""
    link = (raw or "").strip()
    if not link:
        return None, None
    if len(link) > MAX_LINK:
        return None, f"Link tối đa {MAX_LINK} ký tự."
    if link[: len(_HTTPS)].lower() == _HTTPS:
        link = _HTTPS + link[len(_HTTPS) :]
        ok = _external_ok(link)
    else:
        ok = link.startswith("/") and _internal_ok(link)
    if not ok or "\\" in link or any(map(is_invisible, link)):
        return None, "Link phải bắt đầu bằng / (trang trong web) hoặc https:// và viết đúng."
    return link, None
