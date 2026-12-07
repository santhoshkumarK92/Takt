import { lazy, Suspense, useEffect, useState } from "react";
import type { FormEvent } from "react";
import { post, session, useApi, type User } from "../lib/api";
import { Icon, Logo } from "../components/Icon";

const Login3D = lazy(() => import("../components/Login3D"));

type Role = { code: string; name: string; persona: string; accent: string; email?: string | null; can_approve: boolean };

const ROLE_ICON: Record<string, string> = {
  admin: "settings", plant_head: "factory", supervisor: "clock", maintenance: "wrench", quality: "shield", planning: "calendar", stores: "box",
};

const LOGO_SOURCES = ["/kern-liebers-logo.svg", "/kern-liebers-logo.png"];

/** Official logo if dropped into frontend/public, otherwise a brand-coloured wordmark. */
function KernLiebersLogo() {
  const [i, setI] = useState(0);
  if (i < LOGO_SOURCES.length) {
    return (
      <span className="kl-logo">
        <img src={LOGO_SOURCES[i]} alt="KERN LIEBERS" onError={() => setI((v) => v + 1)} />
      </span>
    );
  }
  return (
    <span className="kl-word" aria-label="KERN LIEBERS">
      <span className="kl-mark">KL</span>
      <span>KERN <b>LIEBERS</b></span>
    </span>
  );
}

export default function Login({ onLogin }: { onLogin: (u: User) => void }) {
  const rolesApi = useApi<Role[]>("/api/auth/roles");
  const roles = rolesApi.data ?? [];
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [warp, setWarp] = useState(false);
  const [mounted, setMounted] = useState(false);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);

  useEffect(() => {
    setMounted(window.matchMedia?.("(min-width: 641px)").matches ?? true);
  }, []);
  useEffect(() => { if (rolesApi.error) setErr(`Backend not reachable: ${rolesApi.error}. Start the API on :8000.`); }, [rolesApi.error]);

  const signIn = async (key: string, body: Record<string, string>) => {
    setBusy(key);
    setErr(null);
    try {
      const r = await post<{ token: string; user: User }>("/api/auth/login", body);
      session.save(r.token, r.user);
      setWarp(true);
      setTimeout(() => onLogin(r.user), 900);
    } catch (e: any) {
      setErr(e.message);
      setBusy(null);
    }
  };

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!email.trim() || !password) { setErr("Enter your email and password."); return; }
    signIn("form", { email: email.trim(), password });
  };

  const ordered = [...roles.filter((r) => r.code !== "admin"), ...roles.filter((r) => r.code === "admin")];

  return (
    <div className="login">
      <div className="login-ui">
        <section className="hero">
          <div className="login-brand">
            <KernLiebersLogo />
            <span className="sep" />
            <span className="eyebrow"><span className="stripes"><i /><i /></span> KERNEL · Built for KERN LIEBERS</span>
          </div>
          <h1>TAKT</h1>
          <div className="tagline">Every loss, <b>explained</b>. Every fix, <b>in motion</b>.</div>
          <div className="login-stage" aria-hidden="true">
            {mounted && <Suspense fallback={null}><Login3D burst={warp} /></Suspense>}
          </div>
          <div className="hero-stats">
            <div><b>18</b><span>OEE machines</span></div>
            <div><b>222</b><span>breakdowns learned</span></div>
            <div><b>3</b><span>AI agents</span></div>
          </div>
        </section>

        <section className="signin" aria-labelledby="signin-title">
          <div className="signin-head">
            <div className="row signin-logo" style={{ gap: 12 }}>
              <Logo size={40} />
              <div>
                <div style={{ fontFamily: "var(--display)", fontWeight: 700, letterSpacing: ".24em", color: "var(--nile)" }}>KERNEL</div>
                <div className="muted" style={{ fontSize: 11.5 }}>Plant Intelligence Core</div>
              </div>
            </div>
            <div>
              <h2 id="signin-title">Sign in</h2>
              <div className="muted">Use your plant account to continue.</div>
            </div>
          </div>

          {err && <div className="error-box" role="alert" style={{ marginBottom: 14 }}>{err}</div>}

          <form onSubmit={submit} noValidate>
            <label className="field">
              <span>Email</span>
              <div className="input-ico">
                <Icon name="mail" size={16} />
                <input className="input" type="email" autoComplete="username" placeholder="you@kernel.demo" value={email}
                  onChange={(e) => setEmail(e.target.value)} disabled={!!busy} />
              </div>
            </label>
            <label className="field">
              <span>Password</span>
              <div className="input-ico">
                <Icon name="lock" size={16} />
                <input className="input" type={showPw ? "text" : "password"} autoComplete="current-password" placeholder="Password" value={password}
                  onChange={(e) => setPassword(e.target.value)} disabled={!!busy} />
                <button type="button" className="eye" onClick={() => setShowPw((v) => !v)} aria-label={showPw ? "Hide password" : "Show password"}>
                  <Icon name={showPw ? "eye-off" : "eye"} size={16} />
                </button>
              </div>
            </label>
            <button type="submit" className="btn btn-primary block" disabled={!!busy}>
              {busy === "form" ? "Signing in…" : <>Sign in <Icon name="arrow" size={15} /></>}
            </button>
          </form>

          <div className="or">or continue as</div>
          <div className="roles-grid">
            {ordered.length === 0 && !rolesApi.error && Array.from({ length: 7 }).map((_, i) => <div key={i} className={`skeleton ${i === 6 ? "role-card admin" : ""}`} style={{ height: 50 }} />)}
            {ordered.map((r) => (
              <button key={r.code} type="button" className={`role-card ${r.code === "admin" ? "admin" : ""} ${busy && busy !== r.code ? "busy" : ""}`}
                style={{ ["--rc" as any]: r.accent }} onClick={() => signIn(r.code, { role: r.code })} disabled={!!busy} title={r.persona}>
                <span className="role-ico"><Icon name={ROLE_ICON[r.code] ?? "user"} size={16} /></span>
                <span className="grow">
                  <div className="role-name ellipsis">{r.name}</div>
                  <div className="role-persona ellipsis">{busy === r.code ? "Signing in…" : r.persona}</div>
                </span>
              </button>
            ))}
          </div>
        </section>
      </div>
      <div className="login-foot"><span>KERNEL · v1.0</span><span>Built by UBTI AI · Neon Postgres</span></div>
      {warp && <div className="warp" />}
    </div>
  );
}
