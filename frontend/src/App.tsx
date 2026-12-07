import { useCallback, useEffect, useState } from "react";
import { session, type User } from "./lib/api";
import { PAGES, Shell, type PageKey } from "./components/Shell";
import Login from "./pages/Login";
import Brief from "./pages/Brief";
import ShopFloor from "./pages/ShopFloor";
import WhyEngine from "./pages/WhyEngine";
import Maintenance from "./pages/Maintenance";
import Quality from "./pages/Quality";
import ToolLife from "./pages/ToolLife";
import Demand from "./pages/Demand";
import Capacity from "./pages/Capacity";
import Coil from "./pages/Coil";
import Council from "./pages/Council";
import Ask from "./pages/Ask";
import Voice from "./pages/Voice";
import Impact from "./pages/Impact";
import Trust from "./pages/Trust";

export type Nav = (p: PageKey, params?: Record<string, string>) => void;

function parseHash(): { page: PageKey | null; params: Record<string, string> } {
  const h = typeof window === "undefined" ? "" : window.location.hash.replace(/^#\/?/, "");
  const [p, q] = h.split("?");
  const params: Record<string, string> = {};
  new URLSearchParams(q ?? "").forEach((v, k) => (params[k] = v));
  const page = PAGES.some((x) => x.key === p) ? (p as PageKey) : null;
  return { page, params };
}

export default function App({ initialUser, initialPage }: { initialUser?: User | null; initialPage?: PageKey } = {}) {
  const [user, setUser] = useState<User | null>(initialUser !== undefined ? initialUser : session.user);
  const [{ page, params }, setRoute] = useState(() => {
    const r = parseHash();
    return { page: initialPage ?? r.page, params: r.params };
  });
  const [curKey, setCurKey] = useState(0);

  const go: Nav = useCallback((p, prm = {}) => {
    const q = new URLSearchParams(prm).toString();
    window.location.hash = `/${p}${q ? "?" + q : ""}`;
    setRoute({ page: p, params: prm });
    window.scrollTo({ top: 0 });
  }, []);

  useEffect(() => {
    const onHash = () => setRoute(parseHash());
    const onLogout = () => setUser(null);
    const onCur = () => setCurKey((k) => k + 1);
    window.addEventListener("hashchange", onHash);
    window.addEventListener("kernel:logout", onLogout);
    window.addEventListener("kernel:currency", onCur);
    return () => {
      window.removeEventListener("hashchange", onHash);
      window.removeEventListener("kernel:logout", onLogout);
      window.removeEventListener("kernel:currency", onCur);
    };
  }, []);

  const landing = (u: User): PageKey => (u.pages.includes("command") ? "command" : (u.home_page as PageKey));

  if (!user) return <Login onLogin={(u) => { setUser(u); go(landing(u)); }} />;

  const current: PageKey = page && user.pages.includes(page) ? page : landing(user);
  const logout = () => { session.clear(); setUser(null); window.location.hash = ""; };
  const props = { user, go, params };
  const switchUser = (u: User) => { setUser(u); if (!u.pages.includes(current)) go(u.home_page as PageKey); };

  return (
    <>
      <Shell user={user} page={current} go={go} onLogout={logout} onUser={switchUser}>
        <div key={`${user.role}-${curKey}`} className="page-root">
          {current === "command" && <Brief {...props} />}
          {current === "oee" && <ShopFloor {...props} />}
          {current === "losses" && <WhyEngine {...props} />}
          {current === "breakdowns" && <Maintenance {...props} />}
          {current === "scrap" && <Quality {...props} />}
          {current === "tools" && <ToolLife {...props} />}
          {current === "forecast" && <Demand {...props} />}
          {current === "capacity" && <Capacity {...props} />}
          {current === "inventory" && <Coil {...props} />}
          {current === "council" && <Council {...props} />}
          {current === "ask" && <Ask {...props} />}
          {current === "voice" && <Voice {...props} />}
          {current === "impact" && <Impact {...props} />}
          {current === "trust" && <Trust {...props} />}
        </div>
      </Shell>
    </>
  );
}

export type PageProps = { user: User; go: Nav; params: Record<string, string> };
