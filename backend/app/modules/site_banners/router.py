"""Ảnh quảng cáo: Admin quản lý (``/admin/site/banners``); ảnh đang bật ai cũng tải được."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, File, Form, Header, Response, UploadFile, status

from app.core import images
from app.core.config import settings
from app.core.db import SessionDep
from app.core.middleware import require_origin
from app.core.params import path_id
from app.core.permissions import Perm, Principal, require
from app.core.ratelimit import rate_limit
from app.modules.site_banners import service
from app.modules.site_banners.schemas import (
    BannerListOut,
    BannerOrderIn,
    BannerOut,
    BannerPatchIn,
)

admin_router = APIRouter(prefix="/admin/site/banners", tags=["admin: site"])
public_router = APIRouter(prefix="/site/banners", tags=["site"])

SiteManager = Annotated[Principal, Depends(require(Perm.SETTINGS_SITE))]
BannerId = path_id("banner_id", service.not_found, max_value=2**31 - 1)
_WRITE = [Depends(require_origin), Depends(rate_limit("site.banner", 60, key="user"))]
_UPLOAD = [Depends(require_origin), Depends(rate_limit("site.banner_image", 20, key="user"))]
_IMAGE_RESPONSES = {200: {"content": {images.CONTENT_TYPE: {}}}, 304: {}, 404: {}}

ImageFile = Annotated[UploadFile, File(description="JPG / PNG / WebP ≤ 5 MB; không nhận SVG")]
CropX = Annotated[int, Form(ge=0, description="Theo pixel ảnh gốc, sau khi xoay theo EXIF")]
CropY = Annotated[int, Form(ge=0)]
CropWidth = Annotated[int, Form(ge=2, description="Bề ngang khung 2:1; bề cao = một nửa")]


@admin_router.get("", response_model=BannerListOut)
async def list_banners(_: SiteManager, session: SessionDep):
    """Mọi ảnh quảng cáo theo thứ tự hiện, gồm cả ảnh đang tắt (chỉ Admin)."""
    return BannerListOut(items=await service.list_all(session), max_items=service.MAX_BANNERS)


@admin_router.post(
    "", response_model=BannerOut, status_code=status.HTTP_201_CREATED, dependencies=_UPLOAD
)
async def add_banner(
    p: SiteManager,
    session: SessionDep,
    file: ImageFile,
    crop_x: CropX,
    crop_y: CropY,
    crop_width: CropWidth,
    description: Annotated[str, Form(description="Bắt buộc, tối đa 150 ký tự")] = "",
    link: Annotated[str, Form(description="/... hoặc https://...; trống = không bấm được")] = "",
    # Không dùng bool: form thiếu ô bool thì FastAPI hiểu là False (như checkbox), bỏ qua mặc định
    is_active: Annotated[Literal["true", "false"], Form()] = "true",
):
    """Thêm ảnh vào cuối (chỉ Admin). Ảnh cắt 2:1, tối đa 1600×800, không phóng to.

    422 E-001 kèm ``fields`` (description / link) · 422 / 413 E-HV-13 (ảnh) · 409 E-BANNER-1 (đủ
    8 ảnh) · 429 E-SEC-5.
    """
    data = await file.read(settings.AVATAR_MAX_BYTES + 1)
    values = {"description": description, "link": link, "is_active": is_active == "true"}
    crop = images.WideCrop(crop_x, crop_y, crop_width)
    return await service.create(session, p.audit_actor, data, crop, values)


# Đứng trước ``/{banner_id}``
@admin_router.put("/order", response_model=BannerListOut, dependencies=_WRITE)
async def order_banners(data: BannerOrderIn, p: SiteManager, session: SessionDep):
    """Lưu thứ tự (chỉ Admin). 409 E-012: danh sách vừa đổi ở nơi khác."""
    items = await service.reorder(session, p.audit_actor, data.ids)
    return BannerListOut(items=items, max_items=service.MAX_BANNERS)


@admin_router.patch("/{banner_id}", response_model=BannerOut, dependencies=_WRITE)
async def edit_banner(
    banner_id: BannerId, data: BannerPatchIn, p: SiteManager, session: SessionDep
):
    """Sửa mô tả / link / bật tắt (chỉ Admin), chỉ trường có gửi. 422 E-001 kèm ``fields``."""
    values = data.model_dump(exclude_unset=True)
    return await service.update(session, p.audit_actor, banner_id, values)


@admin_router.put("/{banner_id}/image", response_model=BannerOut, dependencies=_UPLOAD)
async def replace_banner_image(
    banner_id: BannerId,
    p: SiteManager,
    session: SessionDep,
    file: ImageFile,
    crop_x: CropX,
    crop_y: CropY,
    crop_width: CropWidth,
):
    """Đổi ảnh, giữ mô tả / link / thứ tự (chỉ Admin); ``image_url`` đổi theo."""
    data = await file.read(settings.AVATAR_MAX_BYTES + 1)
    crop = images.WideCrop(crop_x, crop_y, crop_width)
    return await service.replace_image(session, p.audit_actor, banner_id, data, crop)


@admin_router.delete("/{banner_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=_WRITE)
async def delete_banner(banner_id: BannerId, p: SiteManager, session: SessionDep):
    """Xóa ảnh (chỉ Admin). Đã xóa ở nơi khác -> 404."""
    await service.remove(session, p.audit_actor, banner_id)


@admin_router.get("/{banner_id}/image", response_class=Response, responses=_IMAGE_RESPONSES)
async def admin_banner_image(
    banner_id: BannerId,
    _: SiteManager,
    session: SessionDep,
    if_none_match: Annotated[str | None, Header()] = None,
):
    """Ảnh cho màn quản lý, cả khi đang tắt (chỉ Admin)."""
    stored = await service.load_image(session, banner_id, active_only=False)
    return images.image_response(stored, if_none_match, "private, no-cache")


@public_router.get("/{banner_id}/image", response_class=Response, responses=_IMAGE_RESPONSES)
async def banner_image(
    banner_id: BannerId,
    session: SessionDep,
    if_none_match: Annotated[str | None, Header()] = None,
    v: str | None = None,
):
    """Ảnh đang bật (công khai); tắt / đã xóa -> 404. ``v`` = etag: đúng thì cache 1 năm."""
    stored = await service.load_image(session, banner_id, active_only=True)
    cache = images.CACHE_IMMUTABLE if stored and v == stored.etag else "public, no-cache"
    return images.image_response(stored, if_none_match, cache)
