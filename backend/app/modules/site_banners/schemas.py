from pydantic import BaseModel, Field

from app.core.schemas import StrictIn


class PublicBanner(BaseModel):
    """Ảnh quảng cáo cho hội viên."""

    id: int
    image_url: str = Field(description="WebP 2:1, đã gồm ?v={etag}: đổi ảnh thì link đổi")
    description: str = Field(description="Chữ thay ảnh (alt)")
    link: str | None = Field(
        description="/... = trang trong web; https://... = mở tab mới; null = không bấm được"
    )


class BannerOut(PublicBanner):
    """Ảnh quảng cáo ở màn quản lý; ``image_url`` xem được cả khi ảnh đang tắt (cần quyền)."""

    is_active: bool


class BannerListOut(BaseModel):
    items: list[BannerOut] = Field(description="Theo thứ tự hiện, gồm cả ảnh đang tắt")
    max_items: int


class BannerPatchIn(StrictIn):
    """Chỉ sửa trường có gửi. Độ dài, link kiểm ở ``service`` (lỗi theo ô, tiếng Việt)."""

    # default_factory: kiểu sinh cho FE để trường không bắt buộc; giá trị này không được dùng
    description: str = Field(default_factory=str)
    link: str | None = None
    is_active: bool = Field(default_factory=bool)


class BannerOrderIn(StrictIn):
    ids: list[int] = Field(description="Đủ mọi ảnh đang có, theo thứ tự mới")
