"""Xử lý ảnh tải lên – dùng chung cho ảnh đại diện (ADR-009 §5), logo, ảnh quảng cáo.

Không bao giờ lưu nguyên tệp người dùng gửi: kiểm magic bytes, giải mã bằng Pillow (đúng định dạng
khai), chặn ảnh > 40 MP (bom ảnh), xoay theo EXIF, cắt theo khung người dùng chọn (vuông
hoặc 2:1), thu nhỏ rồi **mã hóa lại** WebP không metadata. Tệp đa định dạng / SVG / HTML đổi đuôi
bị loại.
"""

import hashlib
import io
from dataclasses import dataclass

from PIL import Image, ImageCms, ImageOps, UnidentifiedImageError
from starlette.responses import Response

from app.core.config import settings
from app.core.errors import AppError

MAX_PIXELS = 40_000_000
OUT_SIZE = 512
WIDE_SIZE = (1600, 800)
# Link ảnh có ``?v={etag}``: nội dung không đổi
CACHE_IMMUTABLE = "public, max-age=31536000, immutable"
FAVICON_SIZE = 64
CONTENT_TYPE = "image/webp"
FAVICON_CONTENT_TYPE = "image/png"
_BAD_IMAGE = (
    UnidentifiedImageError,
    Image.DecompressionBombError,
    OSError,
    ValueError,
    SyntaxError,
)
# Pillow tự chặn ảnh quá lớn ngay lúc mở (cảnh báo > MAX, lỗi > 2×MAX); ta kiểm chặt hơn ở dưới
Image.MAX_IMAGE_PIXELS = MAX_PIXELS


def _rejected(message: str = "Ảnh phải là JPG, PNG hoặc WebP, tối đa 5 MB.") -> AppError:
    """Mọi màn tải ảnh dùng chung mã + câu: FE dùng chung hộp cắt ảnh."""
    return AppError("E-HV-13", message, 422)


@dataclass(frozen=True)
class Crop:
    x: int
    y: int
    size: int


@dataclass(frozen=True)
class WideCrop:
    """Khung 2:1; bề ngang lẻ -> bớt 1 px."""

    x: int
    y: int
    width: int


@dataclass(frozen=True)
class StoredImage:
    data: bytes
    etag: str
    content_type: str


def sniff(data: bytes) -> str | None:
    """Định dạng theo magic bytes (không tin đuôi tệp / Content-Type)."""
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _decode_crop(data: bytes, x: int, y: int, crop_w: int, crop_h: int) -> Image.Image:
    """Kiểm tệp, giải mã, xoay theo EXIF, cắt theo khung (chưa đổi cỡ, chưa đổi mode).

    Khung tính theo pixel của ảnh **sau khi xoay theo EXIF** (đúng như trình duyệt hiển thị).
    """
    if not data or len(data) > settings.AVATAR_MAX_BYTES:
        raise _rejected()
    fmt = sniff(data)
    if fmt is None:
        raise _rejected()
    try:
        with Image.open(io.BytesIO(data), formats=[fmt]) as img:
            width, height = img.size
            if width * height > MAX_PIXELS:
                raise _rejected("Ảnh quá lớn (tối đa 40 megapixel).")
            img.load()
            oriented = ImageOps.exif_transpose(img)
            width, height = oriented.size
            if (
                crop_w < 1
                or crop_h < 1
                or x < 0
                or y < 0
                or x + crop_w > width
                or y + crop_h > height
            ):
                raise _rejected("Vùng cắt ảnh không hợp lệ.")
            return oriented.crop((x, y, x + crop_w, y + crop_h))
    except _BAD_IMAGE:
        raise _rejected() from None


def _decode_square(data: bytes, crop: Crop) -> Image.Image:
    return _decode_crop(data, crop.x, crop.y, crop.size, crop.size)


def process_square(data: bytes, crop: Crop) -> bytes:
    """Tệp gốc -> WebP vuông ≤ 512 px (lỗi -> 422 ``E-HV-13``)."""
    square = _decode_square(data, crop)
    try:
        if crop.size > OUT_SIZE:
            square = square.resize((OUT_SIZE, OUT_SIZE), Image.Resampling.LANCZOS)
        has_alpha = square.mode in ("RGBA", "LA", "PA") or "transparency" in square.info
        square = square.convert("RGBA" if has_alpha else "RGB")
        out = io.BytesIO()
        # Không truyền exif / icc -> ảnh ra không mang metadata
        square.save(out, "WEBP", quality=85, method=4)
        return out.getvalue()
    except _BAD_IMAGE:
        raise _rejected() from None


def process_logo(data: bytes, crop: Crop) -> tuple[bytes, bytes]:
    """Tệp gốc -> (WebP vuông ≤ 512 px, PNG favicon) đều giữ nền trong suốt, không metadata.

    Đổi sang RGBA **trước** khi thu nhỏ: ảnh bảng màu (PNG 8-bit) thu nhỏ trực tiếp bị răng cưa.
    """
    square = _decode_square(data, crop)
    try:
        rgba = square.convert("RGBA")
        rgba.info.clear()  # PNG tự chép ICC / văn bản từ ``info`` nếu không xóa
        main = rgba
        if crop.size > OUT_SIZE:
            main = rgba.resize((OUT_SIZE, OUT_SIZE), Image.Resampling.LANCZOS)
        webp = io.BytesIO()
        main.save(webp, "WEBP", quality=90, method=4)
        favicon = rgba.resize((FAVICON_SIZE, FAVICON_SIZE), Image.Resampling.LANCZOS)
        png = io.BytesIO()
        favicon.save(png, "PNG", optimize=True)
        return webp.getvalue(), png.getvalue()
    except _BAD_IMAGE:
        raise _rejected() from None


def _to_srgb(img: Image.Image, icc: bytes) -> Image.Image:
    """Đổi màu theo ICC của ảnh sang sRGB (CMYK của nhà in, Display P3 của iPhone), giữ độ trong
    suốt. ICC hỏng hoặc không hợp mode -> trả ảnh như cũ."""
    alpha = img.getchannel("A") if img.mode == "RGBA" else None
    try:
        rgb = ImageCms.profileToProfile(
            img.convert("RGB") if alpha else img,
            ImageCms.ImageCmsProfile(io.BytesIO(icc)),
            ImageCms.createProfile("sRGB"),
            outputMode="RGB",
        )
    except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
        return img
    if alpha:
        rgb.putalpha(alpha)
    return rgb


def process_wide(data: bytes, crop: WideCrop) -> bytes:
    """Tệp gốc -> WebP 2:1 ≤ 1600×800, không phóng to, không metadata (lỗi -> 422 ``E-HV-13``)."""
    height = crop.width // 2
    wide = _decode_crop(data, crop.x, crop.y, height * 2, height)
    try:
        icc = wide.info.get("icc_profile")
        if wide.mode.startswith("I"):  # xám 16 bit: ``convert`` cắt ngọn thành trắng xóa
            wide = wide.point(lambda v: v * (1 / 256) + 0).convert("L")
            wide.info.pop("transparency", None)
        # Đổi mode trước khi thu nhỏ: ảnh bảng màu thu nhỏ trực tiếp bị răng cưa
        if wide.mode in ("RGBA", "LA", "PA") or "transparency" in wide.info:
            wide = wide.convert("RGBA")
        elif wide.mode not in ("L", "CMYK"):  # hai mode này để nguyên cho ICC của nó
            wide = wide.convert("RGB")
        if wide.width > WIDE_SIZE[0]:
            wide = wide.resize(WIDE_SIZE, Image.Resampling.LANCZOS)
        if icc:
            wide = _to_srgb(wide, icc)
        if wide.mode != "RGBA":
            wide = wide.convert("RGB")
        out = io.BytesIO()
        # Không truyền exif / icc -> ảnh ra không mang metadata
        wide.save(out, "WEBP", quality=85, method=4)
        return out.getvalue()
    except _BAD_IMAGE:
        raise _rejected() from None


def etag_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def image_response(
    stored: StoredImage | None, if_none_match: str | None, cache_control: str
) -> Response:
    """Trả ảnh đã lưu: 404 nếu chưa có, 304 nếu trình duyệt đã có đúng etag."""
    if stored is None:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    etag = f'"{stored.etag}"'
    headers = {
        "ETag": etag,
        "Cache-Control": cache_control,
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
        "Content-Disposition": "inline",
    }
    if if_none_match and etag in [t.strip() for t in if_none_match.split(",")]:
        return Response(status_code=304, headers=headers)
    return Response(content=stored.data, media_type=stored.content_type, headers=headers)
