import { cn } from "@/lib/cn";

type SwitchProps = Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "onChange" | "children"> & {
  checked: boolean;
  onChange: (checked: boolean) => void;
};

/** Công tắc bật / tắt; tên đọc lên lấy từ `<label htmlFor>` hoặc `aria-label`. */
export function Switch({ checked, onChange, ...props }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative h-6 w-11 shrink-0 rounded-full focus-ring transition-colors",
        checked ? "bg-primary" : "bg-border-strong",
      )}
      {...props}
    >
      <span className={cn(
        "absolute top-0.5 left-0.5 size-5 rounded-full bg-surface shadow-card transition-transform",
        checked && "translate-x-5",
      )} />
    </button>
  );
}
