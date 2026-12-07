import { useEffect, useRef, useState } from "react";
import type { PageProps } from "../App";
import { post, useApi } from "../lib/api";
import { dshort, num } from "../lib/format";
import { AiChip, Badge, Card, Table } from "../components/ui";
import { Ring } from "../components/charts";
import { Icon } from "../components/Icon";
import { ChapterIntro, DetailDivider } from "../components/story-ui";
import { Handover } from "./Ask";

function speak(text: string, lang: string) {
  try {
    const synth = window.speechSynthesis;
    if (!synth || !text) return;
    synth.cancel();
    const u = new SpeechSynthesisUtterance(text);
    u.lang = lang;
    const v = synth.getVoices().find((x) => x.lang === lang) ?? synth.getVoices().find((x) => x.lang.startsWith(lang.slice(0, 2)));
    if (v) u.voice = v;
    u.rate = 0.95;
    synth.speak(u);
  } catch { /* no TTS */ }
}

const LANGS = [
  { code: "kn-IN", label: "ಕನ್ನಡ Kannada", examples: ["MFA-1 ಪಂಚ್ ಮುರಿದಿದೆ ಇಪ್ಪತ್ತು ನಿಮಿಷ", "650 ton coil loading ಮೂವತ್ತು ನಿಮಿಷ"] },
  { code: "hi-IN", label: "हिन्दी Hindi", examples: ["GKP पंच टूट गया बीस मिनट", "Doosan-2 मटेरियल नहीं चालीस मिनट"] },
  { code: "mr-IN", label: "मराठी Marathi", examples: ["MFA-2 पंच तुटला पंधरा मिनिट", "Seyi coil loading 25 min"] },
  { code: "ta-IN", label: "தமிழ் Tamil", examples: ["MFA-1 பஞ்ச் உடைந்தது இருபது நிமிடம்", "Schmid coil loading 30 min"] },
  { code: "en-IN", label: "English", examples: ["MFA-1 punch broken 20 minutes", "650 ton slow speed 15 min", "Setting scrap 12 pieces on MFA-2"] },
];

export default function Voice(_: PageProps) {
  const nudges = useApi<any[]>("/api/voice/nudges");
  const meta = useApi<any>("/api/meta");
  const recent = useApi<any[]>("/api/voice/recent");
  const [lang, setLang] = useState("kn-IN");
  const [text, setText] = useState("");
  const [live, setLive] = useState(false);
  const [res, setRes] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [supported, setSupported] = useState(true);
  const rec = useRef<any>(null);

  useEffect(() => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    setSupported(!!SR);
  }, []);

  const parse = async (t: string) => {
    if (!t.trim()) return;
    setBusy(true); setSaved(null);
    try { const r = await post<any>("/api/voice/parse", { text: t, lang }); setRes(r); if (r?.talkback?.text) speak(r.talkback.text, r.talkback.lang || lang); } catch (e: any) { setRes({ ok: false, message: e.message }); }
    setBusy(false);
  };

  const toggle = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) return;
    if (live) { rec.current?.stop(); return; }
    const r = new SR();
    r.lang = lang; r.interimResults = true; r.maxAlternatives = 1; r.continuous = false;
    let finalText = "";
    r.onresult = (e: any) => {
      let s = "";
      for (let i = 0; i < e.results.length; i++) s += e.results[i][0].transcript;
      setText(s);
      if (e.results[e.results.length - 1].isFinal) finalText = s;
    };
    r.onend = () => { setLive(false); if (finalText) parse(finalText); };
    r.onerror = () => setLive(false);
    rec.current = r;
    setLive(true); setRes(null); setText("");
    r.start();
  };

  const save = async () => {
    if (!res?.ok || !res.machine_no || !res.value) return;
    setBusy(true);
    try {
      const r = await post<any>("/api/voice/log", { machine_no: res.machine_no, norm_code: res.norm_code, desc: res.desc, category: res.category, value: Number(res.value), unit: res.unit, transcript: text, lang });
      setSaved(`Logged to ${res.short} · ${dshort(r.prod_date)} ${r.shift}`);
      recent.reload();
    } catch (e: any) { setSaved(`Failed: ${e.message}`); }
    setBusy(false);
  };

  const machines = (meta.data?.machines ?? []);
  const L = LANGS.find((l) => l.code === lang)!;
  return (
    <>
    <ChapterIntro kicker="Chapter 4 · Act — the loop closes on the floor" />
    <div className="grid g-main-r" data-story="voice">
      <Card title="Speak a loss" sub="Hands-free logging for operators — closes the gap of uncoded entries" icon="mic">
        <div className="pill-list" style={{ justifyContent: "center" }}>
          {LANGS.map((l) => <span key={l.code} className={`pill ${lang === l.code ? "on" : ""}`} onClick={() => setLang(l.code)}>{l.label}</span>)}
        </div>
        <div className={`orb-wrap ${live ? "live" : ""}`}>
          <span className="ring" /><span className="ring" /><span className="ring" />
          <button className={`orb ${live ? "live" : ""}`} onClick={toggle} disabled={!supported} aria-label={live ? "Stop" : "Start speaking"}>
            <Icon name="mic" size={44} stroke={1.6} />
          </button>
        </div>
        {live && <div className="wave">{Array.from({ length: 22 }).map((_, i) => <i key={i} style={{ animationDelay: `${(i % 7) * 0.09}s` }} />)}</div>}
        <div className="muted" style={{ textAlign: "center", fontSize: 12.5 }}>
          {supported ? (live ? "Listening… speak the machine, the problem and the minutes" : "Tap the orb and speak — Chrome / Edge") : "Speech recognition isn't available in this browser — type below instead"}
        </div>
        <div className="row" style={{ marginTop: 14 }}>
          <input className="input" value={text} placeholder="…or type what the operator said" onChange={(e) => setText(e.target.value)} onKeyDown={(e) => e.key === "Enter" && parse(text)} />
          <button className="btn btn-primary" onClick={() => parse(text)} disabled={busy}><Icon name="spark" size={14} /> Understand</button>
        </div>
        <div className="muted" style={{ fontSize: 11.5, margin: "12px 0 6px" }}>Try in {L.label.split(" ").slice(-1)[0]}:</div>
        <div className="pill-list">{L.examples.map((e) => <span key={e} className="pill" onClick={() => { setText(e); parse(e); }}>{e}</span>)}</div>
      </Card>

      <div className="col" style={{ gap: 18 }}>
        <Card title="KERNEL understood" icon="spark" right={res?.ok ? <AiChip mode={res.mode} /> : null}>
          {!res && <div className="empty">The parsed loss appears here — machine, Kern loss code and minutes.</div>}
          {res && !res.ok && <div className="error-box">{res.message}</div>}
          {res?.ok && (
            <div className="col" style={{ gap: 14 }}>
              <div className="row" style={{ gap: 16 }}>
                <Ring value={res.confidence} size={78} stroke={7} color={res.confidence > 0.8 ? "#22C3A6" : "#F2A541"} label={`${Math.round(res.confidence * 100)}%`} />
                <div className="grow">
                  <div className="muted" style={{ fontSize: 11, letterSpacing: ".08em" }}>LOSS CODE</div>
                  <div style={{ fontFamily: "var(--display)", fontSize: 22, fontWeight: 700 }}>{res.desc}</div>
                  <div className="row wrap" style={{ gap: 6 }}><Badge kind="info">{res.norm_code}</Badge><Badge kind="muted">{res.category}</Badge>{res.translation && <span className="muted" style={{ fontSize: 12 }}>“{res.translation}”</span>}</div>
                </div>
              </div>
              <div className="grid g-3" style={{ gap: 10 }}>
                <label className="fld">Machine
                  <select className="select" value={res.machine_no ?? ""} onChange={(e) => setRes({ ...res, machine_no: e.target.value, short: machines.find((m: any) => m.machine_no === e.target.value)?.short })}>
                    <option value="">— pick —</option>
                    {machines.map((m: any) => <option key={m.machine_no} value={m.machine_no}>{m.short}</option>)}
                  </select>
                </label>
                <label className="fld">{res.unit === "pcs" ? "Pieces" : "Minutes"}
                  <input className="input" type="number" min={1} max={1440} value={res.value ?? ""} onChange={(e) => setRes({ ...res, value: e.target.value })} />
                </label>
                <label className="fld">Alternatives
                  <select className="select" value={res.norm_code} onChange={(e) => { const a = res.alternatives.find((x: any) => x.norm_code === e.target.value); setRes({ ...res, norm_code: e.target.value, desc: a?.desc ?? res.desc }); }}>
                    <option value={res.norm_code}>{res.norm_code} · {res.desc}</option>
                    {res.alternatives.map((a: any) => <option key={a.norm_code} value={a.norm_code}>{a.norm_code} · {a.desc}</option>)}
                  </select>
                </label>
              </div>
              <button className="btn btn-primary" style={{ justifyContent: "center" }} onClick={save} disabled={busy || !res.machine_no || !res.value}>
                <Icon name="check" size={15} /> Log to shop-floor record
              </button>
              {res.talkback?.text && (
                <div className="talkback"><button className="btn btn-sm" onClick={() => speak(res.talkback.text, res.talkback.lang || lang)} aria-label="Play reply"><Icon name="play" size={12} /></button><span>{res.talkback.text}</span></div>
              )}
              {saved && <div className={saved.startsWith("Failed") ? "error-box" : "badge b-good"} style={{ alignSelf: "flex-start" }}>{saved}</div>}
            </div>
          )}
        </Card>
        <Card title="Recent voice logs" icon="clock">
          <Table rows={recent.data ?? []} max={260} empty="No voice logs yet" cols={[
            { k: "short", l: "Machine", r: (r) => <b>{r.short}</b> }, { k: "loss_desc", l: "Loss" },
            { k: "loss_value", l: "Value", num: true, r: (r) => `${num(r.loss_value)} ${r.unit}` },
            { k: "logged_by", l: "By" }, { k: "transcript", l: "Said", r: (r) => <span className="muted" style={{ fontSize: 12 }}>{r.transcript}</span> },
          ]} />
        </Card>
      </div>
    </div>
    <Card title="Missing-loss nudges" sub="Where the record is incomplete — KERNEL asks the setter to fill the gap by voice" icon="alert">
      {!nudges.data && <div className="skeleton" style={{ height: 120 }} />}
      {nudges.data?.length === 0 && <div className="empty"><Icon name="check" /> Every shift is coded.</div>}
      <div className="grid g-3" style={{ gap: 10 }}>
        {(nudges.data ?? []).slice(0, 9).map((n: any, i: number) => (
          <div key={i} className={`unusual t-${n.kind === "silent" ? "watch" : "info"}`}>
            <Badge kind={n.kind === "silent" ? "watch" : "info"}>{n.kind === "silent" ? "Silent shift" : "Uncoded"}</Badge>
            <span style={{ fontSize: 12.5, lineHeight: 1.45 }}>{n.text}</span>
          </div>
        ))}
      </div>
    </Card>
    <DetailDivider>Voice shift handover · written from the shift's entries</DetailDivider>
    <Handover />
    </>
  );
}
