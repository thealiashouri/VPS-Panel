import { Loader2, X } from "lucide-react";
import { ReactNode, SelectHTMLAttributes, TextareaHTMLAttributes, InputHTMLAttributes, ButtonHTMLAttributes, useEffect } from "react";
import { cx } from "../lib/format";

type ButtonVariant = "primary" | "secondary" | "ghost" | "danger" | "success";
type ButtonSize = "sm" | "md";

const buttonStyles: Record<ButtonVariant, string> = {
  primary:
    "bg-brand-600 text-white hover:bg-brand-500 shadow-sm shadow-brand-900/20 disabled:bg-brand-600/50",
  secondary:
    "border border-slate-300 bg-white text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-[#111a2c] dark:text-slate-200 dark:hover:bg-[#162138]",
  ghost: "text-slate-600 hover:bg-slate-200/70 dark:text-slate-300 dark:hover:bg-white/5",
  danger: "bg-rose-600 text-white hover:bg-rose-500 disabled:bg-rose-600/50",
  success: "bg-emerald-600 text-white hover:bg-emerald-500",
};

export function Button({
  variant = "primary",
  size = "md",
  loading = false,
  className,
  children,
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: ButtonVariant;
  size?: ButtonSize;
  loading?: boolean;
}) {
  return (
    <button
      type={props.type ?? "button"}
      className={cx(
        "inline-flex items-center justify-center gap-2 rounded-lg font-medium transition disabled:cursor-not-allowed disabled:opacity-60",
        size === "sm" ? "px-2.5 py-1.5 text-xs" : "px-3.5 py-2 text-sm",
        buttonStyles[variant],
        className,
      )}
      {...props}
      disabled={props.disabled || loading}
    >
      {loading ? <Loader2 size={size === "sm" ? 13 : 15} className="animate-spin" /> : null}
      {children}
    </button>
  );
}

export function Field({ label, hint, children, className }: { label: string; hint?: string; children: ReactNode; className?: string }) {
  return (
    <label className={cx("block", className)}>
      <span className="label">{label}</span>
      {children}
      {hint ? <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">{hint}</span> : null}
    </label>
  );
}

export function Input(props: InputHTMLAttributes<HTMLInputElement>) {
  return <input {...props} className={cx("input", props.className)} />;
}

export function Textarea(props: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea {...props} className={cx("input", props.className)} />;
}

export function Select(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select {...props} className={cx("input", props.className)} />;
}

const badgeTones: Record<string, string> = {
  green: "bg-emerald-500/10 text-emerald-600 ring-emerald-500/25 dark:text-emerald-300",
  red: "bg-rose-500/10 text-rose-600 ring-rose-500/25 dark:text-rose-300",
  amber: "bg-amber-500/10 text-amber-600 ring-amber-500/25 dark:text-amber-300",
  blue: "bg-brand-500/10 text-brand-600 ring-brand-500/25 dark:text-brand-300",
  slate: "bg-slate-500/10 text-slate-600 ring-slate-500/20 dark:text-slate-300",
  violet: "bg-violet-500/10 text-violet-600 ring-violet-500/25 dark:text-violet-300",
};

export function Badge({ tone = "slate", children, className }: { tone?: keyof typeof badgeTones; children: ReactNode; className?: string }) {
  return (
    <span className={cx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-medium ring-1 ring-inset", badgeTones[tone], className)}>
      {children}
    </span>
  );
}

export function StatusDot({ active, tone }: { active: boolean; tone?: "green" | "red" | "amber" }) {
  const color = active ? (tone ?? "green") : "red";
  return (
    <span
      className={cx(
        "inline-block h-2 w-2 rounded-full",
        color === "green" && "bg-emerald-500 shadow-[0_0_0_3px_rgba(16,185,129,0.15)]",
        color === "red" && "bg-rose-500 shadow-[0_0_0_3px_rgba(244,63,94,0.15)]",
        color === "amber" && "bg-amber-500",
      )}
    />
  );
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-10 text-sm text-slate-500 dark:text-slate-400">
      <Loader2 size={16} className="animate-spin" />
      {label ?? "Loading…"}
    </div>
  );
}

export function EmptyState({ title, description, action }: { title: string; description?: string; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <p className="text-sm font-medium text-slate-700 dark:text-slate-200">{title}</p>
      {description ? <p className="max-w-md text-sm text-slate-500 dark:text-slate-400">{description}</p> : null}
      {action ? <div className="mt-2">{action}</div> : null}
    </div>
  );
}

export function Alert({ tone = "blue", title, children }: { tone?: "blue" | "red" | "amber" | "green"; title?: string; children: ReactNode }) {
  const styles = {
    blue: "border-brand-500/30 bg-brand-500/5 text-brand-800 dark:text-brand-200",
    red: "border-rose-500/30 bg-rose-500/5 text-rose-700 dark:text-rose-200",
    amber: "border-amber-500/30 bg-amber-500/5 text-amber-800 dark:text-amber-200",
    green: "border-emerald-500/30 bg-emerald-500/5 text-emerald-800 dark:text-emerald-200",
  }[tone];
  return (
    <div className={cx("rounded-xl border px-4 py-3 text-sm", styles)}>
      {title ? <p className="mb-1 font-semibold">{title}</p> : null}
      <div className="leading-relaxed">{children}</div>
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  description,
  children,
  footer,
  size = "md",
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: string;
  children: ReactNode;
  footer?: ReactNode;
  size?: "sm" | "md" | "lg" | "xl";
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    document.body.style.overflow = "hidden";
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = "";
    };
  }, [open, onClose]);
  if (!open) return null;
  const sizes = { sm: "max-w-md", md: "max-w-xl", lg: "max-w-3xl", xl: "max-w-5xl" };
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-slate-950/60 p-4 backdrop-blur-sm sm:items-center" role="dialog" aria-modal="true">
      <div className={cx("panel my-8 w-full animate-fade-up p-0", sizes[size])}>
        <div className="flex items-start justify-between gap-4 border-b border-slate-200 px-5 py-4 dark:border-white/[0.07]">
          <div>
            <h2 className="text-base font-semibold text-slate-900 dark:text-white">{title}</h2>
            {description ? <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">{description}</p> : null}
          </div>
          <button onClick={onClose} aria-label="Close" className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-white/5">
            <X size={18} />
          </button>
        </div>
        <div className="px-5 py-4">{children}</div>
        {footer ? (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-slate-200 px-5 py-4 dark:border-white/[0.07]">{footer}</div>
        ) : null}
      </div>
    </div>
  );
}

export function Table({ head, children, className }: { head: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cx("overflow-x-auto", className)}>
      <table className="w-full min-w-[640px] text-left text-sm">
        <thead className="border-b border-slate-200 text-[11px] uppercase tracking-wide text-slate-500 dark:border-white/[0.07] dark:text-slate-400">
          {head}
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-white/[0.05]">{children}</tbody>
      </table>
    </div>
  );
}

export function CodeBlock({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <pre className={cx("mono max-h-96 overflow-auto rounded-lg border border-slate-200 bg-slate-50 p-3 text-slate-700 dark:border-white/[0.07] dark:bg-[#070c16] dark:text-slate-300", className)}>
      {children}
    </pre>
  );
}

export function Tabs<T extends string>({ tabs, value, onChange }: { tabs: { id: T; label: string }[]; value: T; onChange: (value: T) => void }) {
  return (
    <div className="flex flex-wrap gap-1 rounded-lg bg-slate-100 p-1 dark:bg-white/5">
      {tabs.map((tab) => (
        <button
          key={tab.id}
          onClick={() => onChange(tab.id)}
          className={cx(
            "rounded-md px-3 py-1.5 text-xs font-medium transition",
            value === tab.id
              ? "bg-white text-slate-900 shadow-sm dark:bg-[#1a2438] dark:text-white"
              : "text-slate-500 hover:text-slate-800 dark:text-slate-400 dark:hover:text-slate-200",
          )}
        >
          {tab.label}
        </button>
      ))}
    </div>
  );
}
