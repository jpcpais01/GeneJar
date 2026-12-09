import { Check, KeyRound, X, FlaskConical, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { api } from "../api";
import { useApp } from "../store";
import { Button, Pill, Spinner } from "./ui";

export function Settings() {
  const { settingsOpen, setSettingsOpen } = useApp();
  const [s, setS] = useState<any>(null);
  const [key, setKey] = useState("");
  const [model, setModel] = useState("");
  const [cg, setCg] = useState<any>(null);
  const [check, setCheck] = useState<any>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!settingsOpen) return;
    api.get("/api/settings").then((d) => { setS(d); setModel(d.claude.model); setCg(d.cellgemma); });
  }, [settingsOpen]);
  if (!settingsOpen) return null;

  const save = async (extra: any = {}) => {
    setSaving(true);
    const body: any = { model, cellgemma: cg, ...extra };
    if (key) body.api_key = key;
    const d = await api.put("/api/settings", body);
    setS(d); setKey(""); setSaving(false);
  };
  const test = async () => { setCheck({ loading: true }); setCheck(await api.get(`/api/cellgemma/check?url=${encodeURIComponent(cg.base_url)}`)); };

  return (
    <div className="fixed inset-0 z-50 grid place-items-center bg-slate-900/30 backdrop-blur-sm" onClick={() => setSettingsOpen(false)}>
      <div className="fade-in w-[560px] max-h-[90vh] overflow-y-auto rounded-3xl bg-white p-7 shadow-2xl" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-center justify-between">
          <h2 className="text-xl font-semibold tracking-tight">Settings & AI</h2>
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
              <div className="flex items-center gap-2 font-semibold"><FlaskConical className="h-4 w-4 text-indigo-600" /> CellGemma (optional, virtual lab)</div>
              <p className="mt-1 text-[13px] text-slate-500">Google DeepMind's open perturbation model. Run it locally (for example with the open-source <a className="text-indigo-600 underline" href="https://github.com/robert-mcdermott/cellgemma-mlx" target="_blank" rel="noreferrer">cellgemma-mlx</a> app on a Mac with 16 GB+) and GeneJar will ask it about the top virtual-lab candidates.</p>
              {cg && (
                <div className="mt-3 space-y-2 text-[13px]">
                  <label className="flex items-center gap-2"><input type="checkbox" checked={!!cg.enabled} onChange={(e) => setCg({ ...cg, enabled: e.target.checked })} /> Use CellGemma</label>
                  <div className="flex gap-2">
                    <input value={cg.base_url} onChange={(e) => setCg({ ...cg, base_url: e.target.value })} className="h-9 flex-1 rounded-xl border border-slate-200 px-3" />
                    <Button onClick={test}>Test</Button>
                  </div>
                  <div className="flex items-center gap-2"><span className="text-slate-500">Cell context (decoder)</span>
                    <input value={cg.decoder} onChange={(e) => setCg({ ...cg, decoder: e.target.value })} className="h-8 w-32 rounded-lg border border-slate-200 px-2" />
                    <span className="text-slate-500">Top candidates</span>
                    <input type="number" value={cg.top_n} onChange={(e) => setCg({ ...cg, top_n: Number(e.target.value) })} className="h-8 w-16 rounded-lg border border-slate-200 px-2" />
                  </div>
                  {check && (check.loading ? <Spinner /> : check.ok ? <div className="text-emerald-700">Connected: {check.info?.model || "CellGemma"}{check.info?.mock_mode ? " (mock mode)" : ""}</div> : <div className="text-amber-700">{check.error}</div>)}
                  <Button variant="primary" size="sm" onClick={() => save()}>Save CellGemma settings</Button>
                </div>
              )}
            </section>
            <section className="border-t border-slate-100 pt-5 text-[12px] text-slate-400">
              Analysis runs on this machine using {s.cpus} CPU cores. Data is stored in ~/.genejar.
            </section>
          </div>
        )}
      </div>
    </div>
  );
}
