import { useCallback, useEffect, useState } from "react";
import { createStateSocket, fetchState } from "./api";
import { Lang } from "./i18n";
import { AdminPage } from "./pages/AdminPage";
import { DisplayPage } from "./pages/DisplayPage";
import { GuestPage } from "./pages/GuestPage";
import { SetupPage } from "./pages/SetupPage";
import { AppState } from "./types";

export function App() {
  const [path, setPath] = useState(() => window.location.pathname);
  const [state, setState] = useState<AppState | null>(null);
  const [wsConnected, setWsConnected] = useState(false);

  const lang: Lang = state?.settings?.language === "en" ? "en" : "ru";

  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);

  const navigate = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
      setPath(nextPath);
    }
  }, []);

  useEffect(() => {
    const onPopState = () => setPath(window.location.pathname);
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, []);

  useEffect(() => {
    fetchState().then(setState).catch(() => {});
    return createStateSocket({
      onState: (next) => setState(next),
      onProgress: (player) =>
        setState((prev) => (prev ? { ...prev, player } : prev)),
      onStatusChange: setWsConnected,
    });
  }, []);

  if (path === "/setup") {
    return (
      <SetupPage
        lang={lang}
        onSuccess={() => fetchState().then(setState).catch(() => {})}
        onNavigate={navigate}
      />
    );
  }

  if (path === "/admin") {
    return <AdminPage lang={lang} state={state} wsConnected={wsConnected} onNavigate={navigate} />;
  }

  if (path === "/display") {
    return <DisplayPage lang={lang} state={state} onNavigate={navigate} />;
  }

  return <GuestPage lang={lang} state={state} wsConnected={wsConnected} onNavigate={navigate} />;
}

export default App;
