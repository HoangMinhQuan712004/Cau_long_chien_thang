import { phoneHref } from "@/lib/site";

/** Câu có `{hotline}` ⇒ thay bằng số điện thoại sân, bấm để gọi. */
export function HotlineText({ text, hotline }: { text: string; hotline: string }) {
  const [before, after] = text.split("{hotline}");
  return (
    <>
      {before}
      <a
        href={phoneHref(hotline)}
        // Chữ nằm trong câu chỉ cao ~15px: nới vùng chạm vô hình lên ~44px, không đẩy các dòng khác
        className="relative rounded-sm font-semibold whitespace-nowrap text-primary underline focus-ring before:absolute before:-inset-x-2 before:-inset-y-3.5"
      >
        {hotline}
      </a>
      {after}
    </>
  );
}
