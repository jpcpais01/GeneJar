import { ArrowUp, Check, ChevronRight, Code2, PanelRightClose, RotateCcw, Sparkles, Wrench, X, Globe } from "lucide-react";
import { STEPS } from "./Sidebar";
import { useCallback, useEffect, useRef, useState } from "react";
import Markdown from "react-markdown";
import { api, streamSSE, type StepKey } from "../api";
import { useApp } from "../store";
import { Button, cx, Spinner } from "./ui";

type Item =
  | { role: "user"; text: string; id: string }
  | { role: "assistant"; text: string; id: string }
  | { role: "tool"; name: string; input?: any; ok?: boolean; running?: boolean; declined?: boolean; id: string }
  | { role: "ui"; action: any; id: string }
  | { role: "figure"; png: string; id: string }
  | { role: "approval"; items: { id: string; name: string; input: any }[]; id: string; resolved?: boolean }
  | { role: "error"; text: string; id: string };

const TOOL_LABEL: Record<string, string> = {
  get_project_overview: "Read the project overview", get_samples: "Looked at the samples", get_sample_qc: "Checked a sample's health",
  get_qc_overview: "Read the Sample doctor findings", get_deconvolution: "Read the cell-type results", list_contrasts: "Listed the comparisons",
  get_de_genes: "Read DESeq2 results", get_gene: "Looked up a gene", get_enrichment: "Read the enrichment results",
  get_stories: "Read the 'why' stories", get_virtual_lab: "Read the virtual lab", simulate_perturbation: "Simulated a perturbation",
  set_sample_exclusion: "Changed which samples are included", swap_sample_labels: "Swapped sample labels", run_step: "Ran a pipeline step",
  run_python: "Ran Python on your data", search_literature: "Searched the literature", web_search: "Searched the web",
};

const SUGGEST: Record<StepKey, string[]> = {
  upload: ["Is my sample sheet set up correctly?", "What did GeneJar fix in my files?"],
  qc: ["Which samples should I exclude, and why?", "Explain the batch effect in plain words", "Fix the label swap and re-run"],
  deconvolution: ["Do cell-type shifts explain my results?", "Which DE genes are just composition?"],
  de: ["Summarize the main comparison", "Which genes are most robust?", "Plot STAT1 across all groups"],
  why: ["What's the single most important story?", "Is any story driven by cell composition?"],
  virtual_lab: ["Which experiment should we do first, and why?", "Simulate knocking down JAK1"],
  report: ["Write a 5-line email summary for the wet lab", "What are the main caveats?"],
};

let nid = 0;
const newId = () => `l${++nid}${Date.now()}`;

export function Sidekick() {
  const app = useApp();
  const { project, step, contrast, gene, sidekickPrompt, setSidekickOpen, sidekickOpen } = app;
  const [items, setItems] = useState<Item[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [claude, setClaude] = useState<any>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const appRef = useRef(app);
  appRef.current = app;

  useEffect(() => {
    if (!project?.id) return;
    api.get(`/api/projects/${project.id}/agent`).then((d) => {
      const disp = d.display.map((x: any) => ({ ...x, id: x.id || newId() }));
      const lastApproval = disp.map((x: any) => x.role).lastIndexOf("approval");
      setItems(disp.map((x: any, i: number) => (x.role === "approval" ? { ...x, resolved: !(d.pending && i === lastApproval) } : x)));
      setClaude(d.claude);
    });
  }, [project?.id, app.settingsOpen]);

  useEffect(() => { scroller.current?.scrollTo({ top: scroller.current.scrollHeight, behavior: "smooth" }); }, [items]);

  const onEvent = useCallback((ev: string, data: any) => {
    const a = appRef.current;
    if (ev === "text") {
      setItems((it) => {
        const last = it[it.length - 1];
        if (last && last.role === "assistant") return [...it.slice(0, -1), { ...last, text: last.text + data.text }];
        return [...it, { role: "assistant", text: data.text, id: newId() }];
      });
    } else if (ev === "tool_start") {
      setItems((it) => [...it, { role: "tool", name: data.name, input: data.input, running: true, id: data.id || newId() }]);
    } else if (ev === "tool_done") {
      setItems((it) => it.map((x) => (x.role === "tool" && x.id === data.id ? { ...x, running: false, ok: data.ok } : x)));
    } else if (ev === "ui") {
      if (data.type === "navigate") { a.setStep(data.step); if (data.contrast_id) a.setContrast(data.contrast_id); }
      else if (data.type === "highlight") { a.setHighlight({ kind: data.kind, ids: data.ids, note: data.note, ts: Date.now() }); }
      else if (data.type === "gene") a.openGene(data.symbol);
      else if (data.type === "refresh") a.refresh();
      else if (data.type === "figure") setItems((it) => [...it, { role: "figure", png: data.png, id: newId() }]);
      if (data.type === "highlight" || data.type === "navigate")
        setItems((it) => [...it, { role: "ui", action: data, id: newId() }]);
    } else if (ev === "approval") {
      setItems((it) => [...it, { role: "approval", items: data.items, id: newId() }]);
    } else if (ev === "error") {
      setItems((it) => [...it, { role: "error", text: data.message, id: newId() }]);
    }
  }, []);

  const send = useCallback(async (text: string) => {
    if (!project || !text.trim() || busy) return;
    setItems((it) => [...it, { role: "user", text, id: newId() }]);
    setInput("");
    setBusy(true);
    try {
      await streamSSE(`/api/projects/${project.id}/agent/chat`, {
        message: text, ui_context: { current_step: step, selected_contrast: contrast, open_gene: gene, highlight: appRef.current.highlight },
      }, onEvent);
    } catch (e: any) {
      onEvent("error", { message: e.message });
    }
    setBusy(false);
  }, [project, busy, step, contrast, gene, onEvent]);

  const decide = async (approve: boolean, itemId: string) => {
    if (!project) return;
    setItems((it) => it.map((x) => (x.id === itemId ? { ...x, resolved: true } as Item : x)));
    setBusy(true);
    try { await streamSSE(`/api/projects/${project.id}/agent/approve`, { approve }, onEvent); }
    catch (e: any) { onEvent("error", { message: e.message }); }
    setBusy(false);
  };

  useEffect(() => { if (sidekickPrompt) send(sidekickPrompt.text); /* eslint-disable-next-line */ }, [sidekickPrompt?.ts]);

  const reset = async () => { if (project) { await api.del(`/api/projects/${project.id}/agent`); setItems([]); } };

  if (!project) return null;
  if (!sidekickOpen) {
    return (
      <button onClick={() => setSidekickOpen(true)} className="fixed right-5 bottom-5 z-30 flex items-center gap-2 rounded-full bg-indigo-600 px-4 py-3 text-sm font-medium text-white shadow-lg shadow-indigo-600/30 hover:bg-indigo-500">
        <Sparkles className="h-4 w-4" /> Sidekick
      </button>
    );
  }
  return (
    <aside className="flex w-[400px] shrink-0 flex-col border-l border-slate-200/80 bg-white">
      <div className="flex items-center justify-between border-b border-slate-100 px-4 py-3">
        <div className="flex items-center gap-2">
          <div className="grid h-7 w-7 place-items-center rounded-lg bg-[#0b1416] text-indigo-300"><Sparkles className="h-3.5 w-3.5" /></div>
          <div>
            <div className="font-mono text-[13px] font-semibold leading-tight">sidekick<span className="text-indigo-600">_</span></div>
            <div className="font-mono text-[10.5px] text-slate-400">{claude?.available ? `Claude · ${claude.model}` : "Claude not connected"}</div>
          </div>
        </div>
        <div className="flex items-center gap-1">
          <button title="New conversation" onClick={reset} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><RotateCcw className="h-4 w-4" /></button>
          <button title="Hide" onClick={() => setSidekickOpen(false)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><PanelRightClose className="h-4 w-4" /></button>
        </div>
      </div>
      <div ref={scroller} className="flex-1 space-y-3 overflow-y-auto scroll-thin px-4 py-4">
        {items.length === 0 && (
          <div className="rounded-xl border border-slate-200 bg-slate-50 p-4 text-[13px] text-slate-600 leading-relaxed">
            <div className="mb-1 font-semibold text-slate-900">Hi! I know this whole project.</div>
            I can read every result, explain it in plain words, point things out on screen, exclude samples, re-run steps,
            search papers and run custom analyses on your data (you approve each code run).
            {!claude?.available && <div className="mt-3 rounded-lg bg-white/80 p-2.5 text-amber-700">Connect Claude first: <button className="font-semibold underline" onClick={() => app.setSettingsOpen(true)}>open Settings</button>.</div>}
          </div>
        )}
        {items.map((m) => <Message key={m.id} m={m} busy={busy} decide={decide} />)}
        {busy && <div className="flex items-center gap-2 text-xs text-slate-400"><Spinner className="h-3.5 w-3.5" /> Working…</div>}
      </div>
      <div className="border-t border-slate-100 p-3">
        {!busy && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {SUGGEST[step].map((s) => (
              <button key={s} onClick={() => send(s)} className="rounded-full border border-slate-200 px-2.5 py-1 text-[11.5px] text-slate-600 hover:border-indigo-300 hover:text-indigo-700">{s}</button>
            ))}
          </div>
        )}
        <form onSubmit={(e) => { e.preventDefault(); send(input); }} className="flex items-end gap-2 rounded-xl border border-slate-200 bg-white p-1.5 pl-3 focus-within:border-indigo-300 focus-within:ring-4 focus-within:ring-indigo-50">
          <textarea value={input} onChange={(e) => setInput(e.target.value)} rows={1} placeholder="Ask anything about your data…"
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); send(input); } }}
            className="max-h-32 flex-1 resize-none bg-transparent py-1.5 text-[13.5px] outline-none placeholder:text-slate-400" />
          <button type="submit" disabled={busy || !input.trim()} className="grid h-8 w-8 place-items-center rounded-xl bg-indigo-600 text-white disabled:bg-slate-200"><ArrowUp className="h-4 w-4" /></button>
        </form>
      </div>
    </aside>
  );
}

function Message({ m, busy, decide }: { m: Item; busy: boolean; decide: (a: boolean, id: string) => void }) {
  const { openGene, setStep } = useApp();
  if (m.role === "user") return <div className="fade-in ml-10 rounded-xl rounded-br-sm bg-[#0b1416] px-3.5 py-2 text-[13.5px] text-white">{m.text}</div>;
  if (m.role === "assistant") return (
    <div className="fade-in prose-chat text-[13.5px] leading-relaxed text-slate-800">
      <Markdown components={{ a: ({ href, children }) => <a href={href} target="_blank" rel="noreferrer" className="text-indigo-600 underline">{children}</a> }}>{m.text}</Markdown>
    </div>
  );
  if (m.role === "tool") return (
    <div className="fade-in flex items-center gap-2 text-[12px] text-slate-500">
      <div className={cx("grid h-5 w-5 place-items-center rounded-md", m.declined ? "bg-slate-100" : m.ok === false ? "bg-red-50 text-red-500" : "bg-slate-100")}>
        {m.running ? <Spinner className="h-3 w-3" /> : m.name === "run_python" ? <Code2 className="h-3 w-3" /> : m.name === "web_search" || m.name === "search_literature" ? <Globe className="h-3 w-3" /> : m.ok === false ? <X className="h-3 w-3" /> : <Wrench className="h-3 w-3" />}
      </div>
      <span>{TOOL_LABEL[m.name] || m.name}{m.declined ? " (declined)" : ""}</span>
      {m.input?.symbol && <button className="font-mono text-indigo-600" onClick={() => openGene(m.input.symbol)}>{m.input.symbol}</button>}
      {m.input?.step && m.name === "run_step" && <span className="text-slate-400">· {m.input.step}</span>}
    </div>
  );
  if (m.role === "ui") {
    const a = m.action;
    return (
      <div className="fade-in flex items-center gap-1.5 text-[12px] text-indigo-600">
        <ChevronRight className="h-3.5 w-3.5" />
        {a.type === "navigate" ? <button onClick={() => setStep(a.step)}>Opened {STEPS.find((s) => s.key === a.step)?.label ?? a.step}</button> :
          <span>Highlighted {a.ids?.length} {a.kind}{a.ids?.length > 1 ? "s" : ""}{a.note ? `: ${a.note}` : ""}</span>}
      </div>
    );
  }
  if (m.role === "figure") return <img src={`data:image/png;base64,${m.png}`} className="fade-in w-full rounded-xl border border-slate-200" />;
  if (m.role === "error") return <div className="rounded-xl bg-red-50 px-3 py-2 text-[12.5px] text-red-700">{m.text}</div>;
  if (m.role === "approval") return (
    <div className="fade-in rounded-xl border border-amber-200 bg-amber-50/60 p-3">
      {m.items.map((it) => (
        <div key={it.id}>
          <div className="mb-1.5 flex items-center gap-1.5 text-[12.5px] font-semibold text-amber-900"><Code2 className="h-3.5 w-3.5" /> Run code on your data? {it.input?.purpose && <span className="font-normal text-amber-800">· {it.input.purpose}</span>}</div>
          <pre className="max-h-56 overflow-auto scroll-thin rounded-lg bg-slate-900 p-2.5 text-[11px] leading-relaxed text-slate-100">{it.input?.code}</pre>
        </div>
      ))}
      {!m.resolved ? (
        <div className="mt-2.5 flex gap-2">
          <Button size="sm" variant="primary" disabled={busy} icon={<Check className="h-3.5 w-3.5" />} onClick={() => decide(true, m.id)}>Run it</Button>
          <Button size="sm" disabled={busy} onClick={() => decide(false, m.id)}>Don't run</Button>
        </div>
      ) : <div className="mt-2 text-[11px] text-amber-700">Answered</div>}
    </div>
  );
  return null;
}
