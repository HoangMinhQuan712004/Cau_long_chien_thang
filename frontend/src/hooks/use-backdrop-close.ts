import { useRef } from "react";

/**
 * Đóng <dialog> khi bấm vùng tối bên ngoài: chỉ khi nhấn xuống VÀ bấm đều ở nền. Nhấn trong hộp (bôi đen chữ…) rồi thả ra
 * ngoài thì trình duyệt vẫn phát `click` trên <dialog> ⇒ không được đóng, mất dữ liệu đang nhập. Hộp con nằm trong cây React
 * không ảnh hưởng (target là hộp con). Dùng: `<dialog {...useBackdropClose(close)}>`.
 */
export function useBackdropClose(close: () => void) {
  const pressedOutside = useRef(false);
  return {
    onPointerDown: (e: React.PointerEvent<HTMLDialogElement>) => {
      pressedOutside.current = e.target === e.currentTarget;
    },
    onClick: (e: React.MouseEvent<HTMLDialogElement>) => {
      if (e.target === e.currentTarget && pressedOutside.current) close();
    },
  };
}
