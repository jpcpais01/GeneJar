import { Check, Fingerprint, FlaskConical, KeyRound, Power, ShieldCheck, X } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../store";
import { Button, ComingSoon, Pill, Spinner } from "./ui";

export function Settings() {
  const { settingsOpen, setSettingsOpen } = useApp();
  const [s, setS] = useState<any>(null);
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [saving, setSaving] = useState(false);
  const [auto, setAuto] = useState<{ on: boolean; message?: string } | null>(null);

  useEffect(() => {
    if (!settingsOpen) return;
    api.get("/api/settings").then((d) => { setS(d); setModel(d.claude.model); });
    api.get("/api/autostart").then(setAuto).catch(() => setAuto(null));
  }, [settingsOpen]);
  if (!settingsOpen) return null;

  const save = async (extra: any = {}) => {
    setSaving(true);
    const body: any = { model, ...extra };
    if (key) body.api_key = key;
    const d = await api.put("/api/settings", body);
    setS(d); setKey(""); setSaving(false);
  };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/30 backdrop-blur-sm" onClick={() => setSettingsOpen(false)}>
      <div className="fade-in w-[560px] max-h-[90vh] overflow-y-auto rounded-xl bg-white p-7 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h2 className="font-mono text-[15px] font-semibold tracking-tight">settings &amp; ai</h2>
          <button onClick={() => setSettingsOpen(false)} className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-100"><X className="h-5 w-5" /></button>
        </div>
        {!s ? <Spinner className="mt-6" /> : (
          <div className="mt-5 space-y-6">
            <section>
              <div className="flex items-center gap-2 font-semibold"><KeyRound className="h-4 w-4 text-indigo-600" /> Claude (explanations and sidekick)
                {s.claude.available ? <Pill color="green" icon={<Check className="h-3 w-3" />}>connected</Pill> : <Pill color="amber">not connected</Pill>}</div>
              <p className="mt-1 text-[13px] text-slate-500">GeneJar uses the Claude API to write the 'why' stories, review virtual-lab ideas, draft the report summary and power the sidekick. Only results summaries are sent (gene names, statistics, gene-set names), never your raw count files.</p>
              <div className="mt-3 flex gap-2">
                <input type="password" value={key} onChange={(e) => setKey(e.target.value)} placeholder={s.has_key ? "•••••••• (saved, enter a new one to replace)" : "Anthropic API key (sk-ant-…)"}
                  className="h-9 flex-1 rounded-xl border border-slate-200 px-3 text-sm outline-none focus:border-indigo-300" />
                <Button variant="primary" onClick={() => save()} disabled={saving}>{saving ? <Spinner /> : "Save"}</Button>
              </div>
              <p className="mt-1.5 text-[12px] text-slate-400">Or run <code className="rounded bg-slate-100 px-1">ant auth login</code> / set <code className="rounded bg-slate-100 px-1">ANTHROPIC_API_KEY</code> before starting GeneJar. The key is stored only on this machine.</p>
              <div className="mt-3 flex items-center gap-2 text-[13px]">
                <span className="text-slate-500">Model</span>
                <select value={model} onChange={(e) => setModel(e.target.value)} className="rounded-lg border border-slate-200 px-2 py-1">
                  <option value="claude-opus-5-5">Claude Opus 5.5 (best)</option>
                  <option value="claude-sonnet-5-5">Claude Sonnet 5.5 (faster, cheaper)</option>
                  <option value="claude-fable-5-2">Claude Fable 5.2 (most capable)</option>
                </select>
              </div>
              <label className="mt-3 flex items-center gap-2 text-[13px] text-slate-600">
                <input type="checkbox" checked={s.auto_approve_code} onChange={(e) => save({ auto_approve_code: e.target.checked })} />
                <ShieldCheck className="h-4 w-4 text-slate-400" /> Let the sidekick run Python without asking each time
              </label>
            </section>
            <section className="border-t border-slate-100 pt-5">
              <div className="mb-2 font-mono text-[11px] uppercase tracking-[.14em] text-slate-400">// on the way</div>
              <div className="space-y-2">
                <ComingSoon icon={<Fingerprint className="h-4 w-4" />} title="BulkFormer sample fingerprints">An AI model trained on hundreds of thousands of RNA-seq samples, as an extra check for odd samples in the sample doctor.</ComingSoon>
                <ComingSoon icon={<FlaskConical className="h-4 w-4" />} title="CellGemma second opinion">Google DeepMind's single-cell model, to double-check the top virtual-lab experiments.</ComingSoon>
              </div>
            </section>
            <section className="border-t border-slate-100 pt-5">
              <div className="mb-2 font-mono text-[11px] uppercase tracking-[.14em] text-slate-400">// this computer</div>
              {auto && (
                <label className="flex items-center gap-2 text-[13px] text-slate-700">
                  <input type="checkbox" checked={auto.on} onChange={async (e) => setAuto(await api.put("/api/autostart", { on: e.target.checked }))} />
                  <Power className="h-4 w-4 text-slate-400" /> Start GeneJar automatically when I log in
                </label>
              )}
              {auto?.message && <p className="mt-1 pl-6 text-[12px] text-emerald-700">{auto.message}</p>}
              <p className="mt-2 font-mono text-[11px] text-slate-400">runs locally · {s.cpus} cpu cores · data in ~/.genejar</p>
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
