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

/* One language per KERN LIEBERS site language. `site` is what the presenter points at: "this is how Schramberg would log it". */
type Lang = { code: string; native: string; name: string; site: string; examples: string[] };
const REGIONS: { key: string; label: string; langs: Lang[] }[] = [
  { key: "in", label: "India", langs: [
    { code: "kn-IN", native: "ಕನ್ನಡ", name: "Kannada", site: "Tumkur", examples: ["MFA-1 ಪಂಚ್ ಮುರಿದಿದೆ ಇಪ್ಪತ್ತು ನಿಮಿಷ", "650 ton coil loading ಮೂವತ್ತು ನಿಮಿಷ"] },
    { code: "mr-IN", native: "मराठी", name: "Marathi", site: "Pune", examples: ["MFA-2 पंच तुटला पंधरा मिनिट", "Seyi coil loading 25 min"] },
    { code: "hi-IN", native: "हिन्दी", name: "Hindi", site: "India", examples: ["GKP पंच टूट गया बीस मिनट", "Doosan-2 मटेरियल नहीं चालीस मिनट"] },
    { code: "ta-IN", native: "தமிழ்", name: "Tamil", site: "India", examples: ["MFA-1 பஞ்ச் உடைந்தது இருபது நிமிடம்", "Schmid coil loading 30 min"] },
    { code: "en-IN", native: "English", name: "English", site: "India", examples: ["MFA-1 punch broken 20 minutes", "650 ton slow speed 15 min", "Setting scrap 12 pieces on MFA-2"] },
  ] },
  { key: "eu", label: "Europe", langs: [
    { code: "de-DE", native: "Deutsch", name: "German", site: "Schramberg-Sulgen · Augsburg · Schwabmünchen", examples: ["MFA-1 Stempelbruch 20 Minuten", "Coilwechsel an der GKP 30 Minuten", "Einrichtausschuss 12 Stück an MFA-2"] },
    { code: "fr-CH", native: "Français", name: "French", site: "Switzerland", examples: ["MFA-1 poinçon cassé 25 minutes", "GKP pas de matière 40 minutes"] },
    { code: "it-IT", native: "Italiano", name: "Italian", site: "Turin", examples: ["MFA-1 punzone rotto 15 minuti", "GKP scarto di attrezzaggio 8 pezzi"] },
    { code: "es-ES", native: "Español", name: "Spanish", site: "Spain", examples: ["MFA-1 punzón roto 20 minutos", "GKP cambio de bobina 35 minutos"] },
    { code: "pt-PT", native: "Português", name: "Portuguese", site: "Porto", examples: ["MFA-1 punção partido 20 minutos", "GKP sem material 30 minutos"] },
    { code: "ro-RO", native: "Română", name: "Romanian", site: "Bucharest", examples: ["MFA-1 poanson rupt 20 minute", "GKP lipsă material 30 minute"] },
    { code: "cs-CZ", native: "Čeština", name: "Czech", site: "Czech Republic", examples: ["MFA-1 zlomený razník 20 minut", "GKP výměna svitku 30 minut"] },
    { code: "pl-PL", native: "Polski", name: "Polish", site: "Poland", examples: ["MFA-1 złamany stempel 20 minut", "GKP brak materiału 30 minut"] },
    { code: "et-EE", native: "Eesti", name: "Estonian", site: "Estonia", examples: ["MFA-1 stants katki 20 minutit", "GKP materjal puudub 30 minutit"] },
    { code: "ru-RU", native: "Русский", name: "Russian", site: "Russia", examples: ["MFA-1 сломался пуансон 20 минут", "GKP переналадка 50 минут"] },
    { code: "en-GB", native: "English", name: "English", site: "United Kingdom", examples: ["MFA-1 punch broken 20 minutes", "GKP no material 30 minutes"] },
  ] },
  { key: "am", label: "Americas", langs: [
    { code: "en-US", native: "English", name: "English", site: "Toledo, Ohio", examples: ["MFA-1 punch broken 20 minutes", "GKP coil loading 30 minutes"] },
    { code: "es-MX", native: "Español (MX)", name: "Spanish", site: "Monterrey", examples: ["MFA-1 punzón roto 20 minutos", "GKP cambio de bobina 35 minutos"] },
  ] },
  { key: "as", label: "Asia & Africa", langs: [
    { code: "zh-CN", native: "中文", name: "Chinese", site: "Taicang · Tianjin · Guangzhou", examples: ["MFA-1冲头断了20分钟", "GKP换卷30分钟"] },
    { code: "ja-JP", native: "日本語", name: "Japanese", site: "Japan", examples: ["MFA-1 パンチ折れ 20分", "GKP 段取り不良 10個"] },
    { code: "ko-KR", native: "한국어", name: "Korean", site: "Korea", examples: ["MFA-1 펀치 파손 20분", "GKP 코일 교체 30분"] },
    { code: "th-TH", native: "ไทย", name: "Thai", site: "Thailand", examples: ["MFA-1 พันช์หัก 20 นาที", "GKP ของเสีย 6 ชิ้น"] },
    { code: "en-ZA", native: "English", name: "English", site: "Cape Town", examples: ["MFA-1 punch broken 20 minutes", "GKP slow speed 15 minutes"] },
  ] },
];
const ALL_LANGS = REGIONS.flatMap((r) => r.langs);
const regionOf = (code: string) => REGIONS.find((r) => r.langs.some((l) => l.code === code))?.key ?? "in";

export default function Voice(_: PageProps) {
  const nudges = useApi<any[]>("/api/voice/nudges");
  const meta = useApi<any>("/api/meta");
  const recent = useApi<any[]>("/api/voice/recent");
  const [lang, setLang] = useState("kn-IN");
  const [region, setRegion] = useState(regionOf("kn-IN"));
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
  const L = ALL_LANGS.find((l) => l.code === lang) ?? ALL_LANGS[0];
  const pick = (code: string) => { if (live) rec.current?.stop(); setLang(code); setRes(null); setText(""); setSaved(null); };
  return (
    <>
    <ChapterIntro kicker="Chapter 4 · Act — the loop closes on the floor" />
    <div className="grid g-main-r" data-story="voice">
      <Card title="Speak a loss" sub="Hands-free logging for operators — closes the gap of uncoded entries" icon="mic">
        <div className="vl">
          <div className="seg vl-regions" role="tablist">
            {REGIONS.map((r) => (
              <button key={r.key} className={region === r.key ? "on" : ""} onClick={() => setRegion(r.key)} role="tab" aria-selected={region === r.key}>
                {r.label}{regionOf(lang) === r.key && region !== r.key ? " •" : ""}
              </button>
            ))}
          </div>
          <div className="vl-langs">
            {REGIONS.find((r) => r.key === region)!.langs.map((l) => (
              <button key={l.code} className={`vl-lang ${lang === l.code ? "on" : ""}`} onClick={() => pick(l.code)} title={`${l.name} · ${l.site}`}>
                <b>{l.native}</b><small>{l.site}</small>
              </button>
            ))}
          </div>
          <div className="vl-now"><Icon name="mic" size={12} /> Listening in <b>{L.native}</b>{L.native !== L.name ? ` (${L.name})` : ""} · {L.site} · {ALL_LANGS.length} languages across the KERN LIEBERS network</div>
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
        <div className="muted" style={{ fontSize: 11.5, margin: "12px 0 6px" }}>Try in {L.name}:</div>
        <div className="pill-list">{L.examples.map((e) => <span key={e} className="pill" onClick={() => { setText(e); parse(e); }}>{e}</span>)}</div>
      </Card>

      <div className="col" style={{ gap: 18 }}>
        <Card title="KERNEL AI understood" icon="spark" right={res?.ok ? <AiChip mode={res.mode} /> : null}>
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
    <Card title="Missing-loss nudges" sub="Where the record is incomplete — KERNEL AI asks the setter to fill the gap by voice" icon="alert">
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