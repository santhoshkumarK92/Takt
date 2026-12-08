import { lazy, Suspense, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import { post, session, useApi, type User } from "../lib/api";
import { Icon, Logo } from "../components/Icon";

const Login3D = lazy(() => import("../components/Login3D"));

type Role = { code: string; name: string; persona: string; accent: string; email?: string | null; can_approve: boolean };

const ROLE_ICON: Record<string, string> = {
  admin: "settings", plant_head: "factory", supervisor: "clock", maintenance: "wrench", quality: "shield", planning: "calendar", stores: "box",
};
const STATS = [
  { v: "18", l: "machines tracked" },
  { v: "222", l: "breakdowns learned" },
  { v: "5", l: "AI agents" },
  { v: "22", l: "languages" },
];
const LOGO_SOURCES = ["/kern-liebers-logo.svg", "/kern-liebers-logo.png"];

/** Official logo if dropped into frontend/public, otherwise a brand-coloured wordmark. */
function KernLiebersLogo() {
  const [i, setI] = useState(0);
  if (i < LOGO_SOURCES.length) {
    return (
      <span className="lg-kl">
        <img src={LOGO_SOURCES[i]} alt="KERN LIEBERS" onError={() => setI((v) => v + 1)} />
      </span>
    );
  }
  return (
    <span className="lg-klword" aria-label="KERN LIEBERS">
      <span className="lg-klmark">KL</span>
      <span>KERN <b>LIEBERS</b></span>
    </span>
  );
}

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const rolesApi = useApi<Role[]>("/api/auth/roles");
  const roles = rolesApi.data ?? [];
  const [selected, setSelected] = useState<string | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [warp, setWarp] = useState(false);
  const [wide, setWide] = useState(false);
  const pwRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => { setWide(window.matchMedia?.("(min-width: 900px)").matches ?? true); }, []);
  useEffect(() => { if (rolesApi.error) setErr(`Can't reach the KERNEL server (${rolesApi.error}). Start the API on port 8000.`); }, [rolesApi.error]);

  const ordered = [...roles.filter((r) => r.code !== "admin"), ...roles.filter((r) => r.code === "admin")];
  const role = roles.find((r) => r.code === selected) ?? null;
  // a picked role signs in on its own; a typed password always goes through the password check
  const roleMode = !!role && !password && email.trim().toLowerCase() === (role.email ?? "").toLowerCase();

  const signIn = async (body: Record<string, string>) => {
    setBusy(true);
    setErr(null);
    try {
      const r = await post<{ token: string; user: User }>("/api/auth/login", body);
      session.save(r.token, r.user);
      setWarp(true);
      setTimeout(() => onLogin(r.user), 850);
    } catch (e: any) {
      const m = String(e.message ?? "");
      setErr(/not configured/i.test(m) ? "Password sign-in isn't set up on this server — pick a role above instead." : m);
      setBusy(false);
    }
  };

  /** Click a role: fill in that role's account and sign straight in (no password needed). */
  const pick = (r: Role) => {
    setSelected(r.code);
    setEmail(r.email ?? "");
    setPassword("");
    setErr(null);
    signIn({ role: r.code });
  };

  const onEmail = (v: string) => {
    setEmail(v);
    const match = roles.find((r) => (r.email ?? "").toLowerCase() === v.trim().toLowerCase());
    setSelected(match?.code ?? null);
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (roleMode && role) return signIn({ role: role.code });
    if (!email.trim()) return setErr("Pick a role, or enter your email.");
    if (!password) return setErr(selected ? "Clear the email to use the role's demo account, or enter your password." : "Enter your password.");
    signIn({ email: email.trim(), password });
  };

  return (
    <div className={`lg ${warp ? "is-leaving" : ""}`}>
      {/* ------------------------------------------------ brand panel */}
      <aside className="lg-brand">
        <div className="lg-brand-top">
          <KernLiebersLogo />
          <span className="lg-chip"><span className="lg-dot" /> Plant Intelligence Core</span>
        </div>

        <div className="lg-copy">
          <div className="lg-word"><Logo size={44} /> <span>PRÄZISION<br />INTELLIGENZ</span></div>
          <h1>Every loss, <em>explained</em>.<br />Every fix, <em>in motion</em>.</h1>
          <p>OEE, losses, tool life, demand and coil — read together, priced in rupees, and turned into actions your teams approve.</p>
        </div>

        <div className="lg-stage" aria-hidden="true">
          {wide && <Suspense fallback={null}><Login3D burst={warp} /></Suspense>}
        </div>

        <ul className="lg-stats">
          {STATS.map((s) => <li key={s.l}><b>{s.v}</b><span>{s.l}</span></li>)}
        </ul>
        <div className="lg-foot">PRÄZISION INTELLIGENZ v1.0 · built by UBTI for KERN LIEBERS India</div>
      </aside>

      {/* ------------------------------------------------ sign-in */}
      <main className="lg-main">
        <section className="lg-card" aria-labelledby="lg-title">
          <header>
            <h2 id="lg-title">Sign in</h2>
            <p>Choose your role — or use your plant account.</p>
          </header>

          <div className="lg-step"><span>1</span> Your role</div>
          <div className="lg-roles" role="listbox" aria-label="Roles">
            {ordered.length === 0 && !rolesApi.error && Array.from({ length: 7 }).map((_, i) => (
              <div key={i} className={`skeleton lg-role-sk ${i === 6 ? "wide" : ""}`} />
            ))}
            {ordered.map((r) => (
              <button key={r.code} type="button" role="option" aria-selected={selected === r.code}
                className={`lg-role ${r.code === "admin" ? "wide" : ""} ${selected === r.code ? "on" : ""}`}
                style={{ ["--rc" as any]: r.accent }} onClick={() => pick(r)}
                onMouseEnter={() => setHover(r.code)} onMouseLeave={() => setHover(null)} onFocus={() => setHover(r.code)} onBlur={() => setHover(null)}
                disabled={busy}>
                <span className="lg-role-ic"><Icon name={ROLE_ICON[r.code] ?? "user"} size={16} /><span className="lg-role-ok"><Icon name="check" size={10} /></span></span>
                <b>{r.name}</b>
              </button>
            ))}
          </div>
          {(() => {
            const shown = roles.find((r) => r.code === hover) ?? role;
            return (
              <div className="lg-persona" style={shown ? { ["--rc" as any]: shown.accent } : undefined} aria-live="polite">
                {shown ? <><b>{shown.name}</b> sees {shown.persona.charAt(0).toLowerCase() + shown.persona.slice(1)}</>
                  : "Each role opens KERNEL on its own pages and decisions."}
              </div>
            );
          })()}

          <form onSubmit={submit} noValidate>
            <div className="lg-step"><span>2</span> Your account</div>
            <label className="lg-field">
              <span>Email</span>
              <div className={`lg-input ${role ? "filled" : ""}`}>
                <Icon name="mail" size={16} />
                <input type="email" autoComplete="username" placeholder="you@kernel.demo" value={email}
                  onChange={(e) => onEmail(e.target.value)} disabled={busy} />
                {role && <span className="lg-tag" style={{ ["--rc" as any]: role.accent }}>{role.name}</span>}
              </div>
            </label>
            <label className="lg-field">
              <span>Password {roleMode && <em>optional for the demo account</em>}</span>
              <div className="lg-input">
                <Icon name="lock" size={16} />
                <input ref={pwRef} type={showPw ? "text" : "password"} autoComplete="current-password"
                  placeholder={roleMode ? "Not needed for the demo account" : "Password"} value={password}
                  onChange={(e) => setPassword(e.target.value)} disabled={busy} />
                <button type="button" className="lg-eye" onClick={() => setShowPw((v) => !v)} aria-label={showPw ? "Hide password" : "Show password"}>
                  <Icon name={showPw ? "eye-off" : "eye"} size={16} />
                </button>
              </div>
            </label>

            {err && <div className="lg-err" role="alert"><Icon name="alert" size={14} /> {err}</div>}

            <button type="submit" className="lg-go" disabled={busy} style={role ? { ["--rc" as any]: role.accent } : undefined}>
              {busy ? <><span className="lg-spin" /> Signing in…</>
                : roleMode && role ? <>Continue as {role.name} <Icon name="arrow" size={15} /></>
                : <>Sign in <Icon name="arrow" size={15} /></>}
            </button>
          </form>
        </section>
      </main>
      {warp && <div className="warp" />}
    </div>
  );
}