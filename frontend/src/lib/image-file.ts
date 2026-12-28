// Tệp ảnh được phép tải lên (ảnh đại diện, logo, ảnh quảng cáo) – khớp backend core/images.py

export const IMAGE_ACCEPT = "image/jpeg,image/png,image/webp";
export const BAD_IMAGE = "Ảnh phải là JPG, PNG hoặc WebP, tối đa 5 MB.";
const MAX_FILE = 5 * 1024 * 1024;

export const isImageFile = (f: File) => IMAGE_ACCEPT.split(",").includes(f.type) && f.size <= MAX_FILE;
