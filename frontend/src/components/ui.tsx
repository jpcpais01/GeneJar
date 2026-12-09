import { Loader2, Sparkles } from "lucide-react";
import type { ReactNode } from "react";
import { useApp } from "../store";

export const cx = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ");

export function Card({ children, className, id, hl }: { children: ReactNode; className?: string; id?: string; hl?: boolean }) {
  return <div id={id} className={cx("rounded-xl border border-slate-200 bg-white shadow-[0_1px_0_rgba(15,23,42,.03)]", hl && "hl", className)}>{children}</div>;
}

export function CardHeader({ title, subtitle, right, icon }: { title: ReactNode; subtitle?: ReactNode; right?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex items-start justify-between gap-4 px-5 pt-4 pb-3">
      <div className="flex items-start gap-3 min-w-0">
        {icon && <div className="mt-0.5 text-slate-400">{icon}</div>}
        <div className="min-w-0">
          <h3 className="text-[15px] font-semibold tracking-tight text-slate-900">{title}</h3>
          {subtitle && <p className="mt-0.5 text-[13px] text-slate-500 leading-snug">{subtitle}</p>}
        </div>
      </div>
      {right && <div className="shrink-0 flex items-center gap-2">{right}</div>}
    </div>
  );
}

type BtnVariant = "primary" | "secondary" | "ghost" | "danger" | "soft";
export function Button({ children, onClick, variant = "secondary", disabled, icon, size = "md", className, title, type }: {
  children?: ReactNode; onClick?: () => void; variant?: BtnVariant; disabled?: boolean; icon?: ReactNode; size?: "sm" | "md" | "lg"; className?: string; title?: string; type?: "button" | "submit";
}) {
  const v = {
    primary: "bg-indigo-600 text-white hover:bg-indigo-500 shadow-sm shadow-indigo-600/20",
    secondary: "bg-white text-slate-700 border border-slate-200 hover:bg-slate-50 hover:border-slate-300",
    ghost: "text-slate-600 hover:bg-slate-100",
    danger: "bg-white text-red-600 border border-red-200 hover:bg-red-50",
    soft: "bg-indigo-50 text-indigo-700 hover:bg-indigo-100",
  }[variant];
  const s = { sm: "h-7 px-2.5 text-xs gap-1.5", md: "h-9 px-3.5 text-sm gap-2", lg: "h-11 px-5 text-[15px] gap-2" }[size];
  return (
    <button type={type || "button"} title={title} disabled={disabled} onClick={onClick}
      className={cx("inline-flex items-center justify-center rounded-lg font-medium transition-colors disabled:opacity-50 disabled:cursor-not-allowed whitespace-nowrap", v, s, className)}>
      {icon}{children}
    </button>
  );
}

const PILL: Record<string, string> = {
  slate: "bg-slate-100 text-slate-600", indigo: "bg-indigo-50 text-indigo-700", red: "bg-red-50 text-red-700",
  amber: "bg-amber-50 text-amber-700", green: "bg-emerald-50 text-emerald-700", blue: "bg-blue-50 text-blue-700",
  violet: "bg-violet-50 text-violet-700",
};
export function Pill({ children, color = "slate", className, icon }: { children: ReactNode; color?: keyof typeof PILL | string; className?: string; icon?: ReactNode }) {
  return <span className={cx("inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 font-mono text-[10.5px] font-medium", PILL[color] || PILL.slate, className)}>{icon}{children}</span>;
}

export function Stat({ label, value, hint, tone }: { label: ReactNode; value: ReactNode; hint?: ReactNode; tone?: "up" | "down" | "warn" }) {
  const t = tone === "up" ? "text-red-600" : tone === "down" ? "text-blue-600" : tone === "warn" ? "text-amber-600" : "text-slate-900";
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-3">
      <div className="font-mono text-[10.5px] uppercase tracking-[.12em] text-slate-400">{label}</div>
      <div className={cx("mt-1 font-mono text-[22px] font-semibold tracking-tight tnum", t)}>{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-500">{hint}</div>}
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cx("animate-spin", className || "h-4 w-4")} />;
}

const TONE = {
  good: { bar: "bg-emerald-500", tag: "text-emerald-700 bg-emerald-50", label: "OK" },
  warn: { bar: "bg-amber-400", tag: "text-amber-700 bg-amber-50", label: "CHECK" },
  bad: { bar: "bg-red-500", tag: "text-red-700 bg-red-50", label: "PROBLEM" },
  neutral: { bar: "bg-slate-300", tag: "text-slate-600 bg-slate-100", label: "NOTE" },
  info: { bar: "bg-indigo-500", tag: "text-indigo-700 bg-indigo-50", label: "RESULT" },
};

/** The one-line answer at the top of every step: status tag, plain-language headline, details, next actions. */
export function Verdict({ tone = "neutral", title, children, actions }: { tone?: "good" | "warn" | "bad" | "neutral" | "info"; title: ReactNode; children?: ReactNode; actions?: ReactNode }) {
  const t = TONE[tone];
  return (
    <div className="relative overflow-hidden rounded-xl border border-slate-200 bg-white pl-6 pr-6 py-5">
      <div className={cx("absolute inset-y-0 left-0 w-[3px]", t.bar)} />
      <div className={cx("mb-2 inline-flex rounded px-1.5 py-0.5 font-mono text-[10px] font-semibold tracking-[.14em]", t.tag)}>{t.label}</div>
      <div className="text-[19px] font-semibold leading-snug tracking-tight text-slate-900 text-balance">{title}</div>
      {children && <div className="mt-2 text-[14px] text-slate-600 leading-relaxed">{children}</div>}
      {actions && <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-slate-100 pt-4">{actions}</div>}
    </div>
  );
}

export function AskButton({ q, label = "Ask the sidekick" }: { q: string; label?: string }) {
  const { askSidekick } = useApp();
  return <Button size="sm" variant="soft" icon={<Sparkles className="h-3.5 w-3.5" />} onClick={() => askSidekick(q)}>{label}</Button>;
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: ReactNode; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center text-center py-16 px-6">
      {icon && <div className="mb-4 rounded-xl border border-indigo-100 bg-indigo-50 p-4 text-indigo-600">{icon}</div>}
      <div className="text-lg font-semibold text-slate-900">{title}</div>
      {children && <div className="mt-2 max-w-md text-sm text-slate-500 leading-relaxed">{children}</div>}
      {action && <div className="mt-6">{action}</div>}
    </div>
  );
}

export function Tabs<T extends string>({ value, onChange, items }: { value: T; onChange: (v: T) => void; items: { value: T; label: ReactNode }[] }) {
  return (
    <div className="inline-flex rounded-lg border border-slate-200 bg-slate-50 p-0.5">
      {items.map((it) => (
        <button key={it.value} onClick={() => onChange(it.value)}
          className={cx("rounded-md px-2.5 py-1 text-[12.5px] font-medium transition-all", value === it.value ? "bg-white text-slate-900 shadow-sm ring-1 ring-slate-200" : "text-slate-500 hover:text-slate-800")}>
          {it.label}
        </button>
      ))}
    </div>
  );
}

export function GeneChip({ g, lfc }: { g: string; lfc?: number }) {
  const { openGene, isHl } = useApp();
  return (
    <button onClick={() => openGene(g)} className={cx("inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 text-[12px] font-medium font-mono transition-colors",
      lfc == null ? "border-slate-200 text-slate-700 hover:border-indigo-300 hover:text-indigo-700" : lfc > 0 ? "border-red-200 bg-red-50/60 text-red-700 hover:bg-red-100" : "border-blue-200 bg-blue-50/60 text-blue-700 hover:bg-blue-100",
      isHl("gene", g) && "hl")}>
      {g}
    </button>
  );
}

export const slug = (t: string) => t.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/(^-|-$)/g, "");

/** A titled block of a page. Sections also feed the "on this page" bar in the header. */
export function Section({ title, children, right }: { title: string; children: ReactNode; right?: ReactNode }) {
  return (
    <section className="mt-10 scroll-mt-28" id={`sec-${slug(title)}`} data-nav={title}>
      <div className="mb-3 flex items-center gap-3">
        <h2 className="shrink-0 font-mono text-[11px] font-medium uppercase tracking-[.14em] text-slate-500"><span className="text-indigo-600">//</span> {title}</h2>
        <div className="h-px flex-1 bg-slate-200" />
        {right && <div className="shrink-0">{right}</div>}
      </div>
      {children}
    </section>
  );
}

export function RunPrompt({ step, label, desc, icon, disabled, body }: { step: string; label: string; desc: ReactNode; icon: ReactNode; disabled?: string | false; body?: any }) {
  const { runStep, jobs } = useApp();
  const running = jobs.some((j) => j.kind === step && (j.status === "running" || j.status === "queued"));
  return (
    <Card className="mt-2">
      <Empty icon={icon} title={label} action={
        <Button variant="primary" size="lg" disabled={!!disabled || running} onClick={() => runStep(step, body)} icon={running ? <Spinner /> : undefined}>
          {running ? "Running…" : "Run this step"}
        </Button>}>
        {desc}
        {disabled && <div className="mt-3 text-amber-600">{disabled}</div>}
      </Empty>
    </Card>
  );
}

export function StaleBanner({ step }: { step: string }) {
  const { project, runStep, jobs } = useApp();
  const st = project?.steps?.[step as keyof typeof project.steps]?.status;
  const running = jobs.some((j) => j.kind === step && (j.status === "running" || j.status === "queued"));
  if (st !== "stale" && !running) return null;
  return (
    <div className="mb-4 flex items-center justify-between rounded-xl border border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-800">
      <span>{running ? "Updating with your latest changes…" : "Something earlier changed (for example excluded samples). These results are out of date."}</span>
      {!running && <Button size="sm" variant="secondary" onClick={() => runStep(step)}>Re-run</Button>}
      {running && <Spinner />}
    </div>
  );
}

/** A feature that is planned but switched off for now: shown greyed out so people know it's coming. */
export function ComingSoon({ icon, title, children, className }: { icon?: ReactNode; title: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cx("flex items-start gap-3 rounded-lg border border-dashed border-slate-300 bg-slate-50/60 px-4 py-3 text-slate-400 select-none", className)} aria-disabled>
      {icon && <div className="mt-0.5 shrink-0 opacity-70">{icon}</div>}
      <div className="min-w-0">
        <div className="flex items-center gap-2 text-[13px] font-semibold text-slate-500">{title}
          <span className="rounded bg-slate-200/70 px-1.5 py-0.5 font-mono text-[9.5px] font-semibold uppercase tracking-[.14em] text-slate-500">coming soon</span>
        </div>
        <div className="mt-0.5 text-[12.5px] leading-snug">{children}</div>
      </div>
    </div>
  );
}
