import { phoneHref } from "@/lib/site";

/** Câu có `{hotline}` ⇒ thay bằng số điện thoại sân, bấm để gọi. */
export function HotlineText({ text, hotline }: { text: string; hotline: string }) {
  const [before, after] = text.split("{hotline}");
  return (
    <>
      {before}
      <a
        href={phoneHref(hotline)}
        className="rounded-sm font-semibold whitespace-nowrap text-primary underline focus-ring"
      >
        {hotline}
      </a>
      {after}
    </>
  );
}
