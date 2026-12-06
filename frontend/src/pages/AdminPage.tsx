import { ChangeEvent, FormEvent, useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowLeft,
  ArrowUp,
  Bluetooth,
  Bot,
  Check,
  Cookie,
  Copy,
  Globe,
  KeyRound,
  Lock,
  LogOut,
  Moon,
  Music2,
  Pause,
  Play,
  QrCode,
  RefreshCw,
  Settings,
  SkipForward,
  Sliders,
  Trash2,
  Tv,
  Upload,
  Volume2,
} from "lucide-react";
import {
  adminClearQueue,
  adminConnectBluetooth,
  adminDeleteCookies,
  adminDisconnectBluetooth,
  adminGetAgentKey,
  adminGetSettings,
  adminListBluetooth,
  adminListSinks,
  adminMaintenanceStatus,
  adminMoveQueueItem,
  adminRemoveQueueItem,
  adminRevokeAgentKey,
  adminRotateAgentKey,
  adminScanBluetooth,
  adminSetSink,
  adminSetVolume,
  adminSkipTrack,
  adminTogglePause,
  adminUpdateSettings,
  adminUpdateYtdlp,
  adminUploadCookies,
  AgentKeyInfo,
  fetchAuthMe,
  fetchQrData,
  formatDuration,
  loginAdmin,
  logoutAdmin,
} from "../api";
import { getStrings, Lang } from "../i18n";
import { AdminSettings, AppState, AudioSink, BluetoothDevice, QrPayload } from "../types";

interface AdminPageProps {
  lang: Lang;
  state: AppState | null;
  wsConnected: boolean;
  onNavigate: (path: string) => void;
}

type AdminTab = "player" | "audio" | "qr" | "settings";

export function AdminPage({ lang, state, wsConnected, onNavigate }: AdminPageProps) {
  const t = getStrings(lang);
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  const [password, setPassword] = useState("");
  const [loginError, setLoginError] = useState("");
  const [busy, setBusy] = useState(false);
  const [tab, setTab] = useState<AdminTab>("player");
  const [notice, setNotice] = useState<string | null>(null);

  // Smooth volume slider state
  const [volumeDraft, setVolumeDraft] = useState<number>(80);
  const isDraggingVolRef = useRef(false);
  const lastVolEditAtRef = useRef(0);
  const lastVolSentAtRef = useRef(0);

  // Bluetooth & Audio
  const [btDevices, setBtDevices] = useState<BluetoothDevice[]>([]);
  const [btScanning, setBtScanning] = useState(false);
  const [btBusyMac, setBtBusyMac] = useState<string | null>(null);
  const [sinks, setSinks] = useState<AudioSink[]>([]);

  // QR
  const [qr, setQr] = useState<QrPayload | null>(null);

  // Settings & Maintenance
  const [settings, setSettings] = useState<AdminSettings | null>(null);
  const [aiApiKeyInput, setAiApiKeyInput] = useState("");
  const [savingSettings, setSavingSettings] = useState(false);
  const [ytdlpVersion, setYtdlpVersion] = useState("");
  const [cookiesPresent, setCookiesPresent] = useState(false);
  const [updatingYtdlp, setUpdatingYtdlp] = useState(false);
  const [agentKeyInfo, setAgentKeyInfo] = useState<AgentKeyInfo | null>(null);
  const [agentKeyBusy, setAgentKeyBusy] = useState(false);

  const flashNotice = (msg: string) => {
    setNotice(msg);
    window.setTimeout(() => {
      setNotice((prev) => (prev === msg ? null : prev));
    }, 4000);
  };

  useEffect(() => {
    fetchAuthMe()
      .then((me) => {
        if (me.needs_setup) {
          onNavigate("/setup");
          return;
        }
        setIsAdmin(me.is_admin);
      })
      .catch(() => setIsAdmin(false));
  }, [onNavigate]);

  useEffect(() => {
    const srvVol = state?.player?.volume;
    if (srvVol === undefined) return;
    if (isDraggingVolRef.current) return;
    if (Date.now() - lastVolEditAtRef.current < 800) return;
    setVolumeDraft(srvVol);
  }, [state?.player?.volume]);

  const loadAudioAndBt = async () => {
    try {
      const [btRes, sinkRes] = await Promise.all([adminListBluetooth(), adminListSinks()]);
      setBtDevices(btRes.devices);
      setBtScanning(btRes.scanning);
      setSinks(sinkRes.sinks);
    } catch {
      // ignore
    }
  };

  const loadQr = async () => {
    try {
      setQr(await fetchQrData());
    } catch {
      // ignore
    }
  };

  const loadSettingsAndMaint = async () => {
    try {
      const [s, m, ak] = await Promise.all([
        adminGetSettings(),
        adminMaintenanceStatus(),
        adminGetAgentKey(),
      ]);
      setSettings(s);
      setYtdlpVersion(m.ytdlp_version);
      setCookiesPresent(m.cookies_present);
      setAgentKeyInfo(ak);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    if (!isAdmin) return;
    if (tab === "audio") loadAudioAndBt();
    if (tab === "qr") loadQr();
    if (tab === "settings") loadSettingsAndMaint();
  }, [isAdmin, tab]);

  useEffect(() => {
    if (!isAdmin || tab !== "audio" || !btScanning) return;
    const timer = window.setInterval(() => {
      adminListBluetooth()
        .then((res) => {
          setBtDevices(res.devices);
          setBtScanning(res.scanning);
        })
        .catch(() => {});
    }, 2500);
    return () => clearInterval(timer);
  }, [isAdmin, tab, btScanning]);

  const handleLogin = async (e: FormEvent) => {
    e.preventDefault();
    setLoginError("");
    setBusy(true);
    try {
      await loginAdmin(password);
      setIsAdmin(true);
      setPassword("");
    } catch (err) {
      setLoginError(err instanceof Error ? err.message : t.loginError);
    } finally {
      setBusy(false);
    }
  };

  const handleLogout = async () => {
    await logoutAdmin();
    setIsAdmin(false);
  };

  const commitVolume = (val: number, force = false) => {
    const now = Date.now();
    if (!force && now - lastVolSentAtRef.current < 140) return;
    lastVolSentAtRef.current = now;
    adminSetVolume(val).catch(() => {});
  };

  const handleScanBt = async () => {
    try {
      const res = await adminScanBluetooth();
      setBtScanning(res.scanning);
      flashNotice(t.btScanStarted);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : t.btScanError);
    }
  };

  const handleConnectBt = async (mac: string) => {
    setBtBusyMac(mac);
    try {
      await adminConnectBluetooth(mac);
      await loadAudioAndBt();
      flashNotice(t.btConnectedNotice);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : t.btConnectError);
    } finally {
      setBtBusyMac(null);
    }
  };

  const handleDisconnectBt = async (mac: string) => {
    setBtBusyMac(mac);
    try {
      await adminDisconnectBluetooth(mac);
      await loadAudioAndBt();
      flashNotice(t.btDisconnectedNotice);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : t.btDisconnectError);
    } finally {
      setBtBusyMac(null);
    }
  };

  const handleSaveSettings = async (e: FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setSavingSettings(true);
    try {
      const payload: Record<string, unknown> = { ...settings };
      delete payload.ai_api_key_set;
      if (aiApiKeyInput.trim()) {
        payload.ai_api_key = aiApiKeyInput.trim();
      }
      const updated = await adminUpdateSettings(payload);
      setSettings(updated);
      setAiApiKeyInput("");
      flashNotice(getStrings(updated.language).settingsSaved);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : t.settingsSaveError);
    } finally {
      setSavingSettings(false);
    }
  };

  const handleCookiesUpload = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    try {
      const res = await adminUploadCookies(file);
      setCookiesPresent(res.cookies_present);
      flashNotice(t.cookiesUploaded);
    } catch (err) {
      flashNotice(err instanceof Error ? err.message : t.cookiesUploadError);
    } finally {
      e.target.value = "";
    }
  };

  if (isAdmin === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-zinc-950 text-zinc-400 text-sm">
        {t.checkingAccess}
      </div>
    );
  }

  if (!isAdmin) {
    return (
      <div className="min-h-screen flex items-center justify-center p-4 bg-zinc-950">
        <div className="w-full max-w-sm rounded-3xl border border-white/10 bg-white/5 backdrop-blur-xl p-6 shadow-2xl space-y-5">
          <div className="flex items-center justify-between">
            <h1 className="text-lg font-bold text-white">{t.adminLoginTitle}</h1>
            <button
              onClick={() => onNavigate("/")}
              className="text-xs text-zinc-400 hover:text-white flex items-center gap-1"
            >
              <ArrowLeft className="w-3.5 h-3.5" /> {t.toGuests}
            </button>
          </div>
          <form onSubmit={handleLogin} className="space-y-4">
            <div className="relative">
              <Lock className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={t.passwordPlaceholder}
                className="w-full rounded-2xl bg-zinc-900/80 border border-white/10 pl-10 pr-4 py-3 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500"
                autoFocus
              />
            </div>
            {loginError && (
              <div className="rounded-2xl bg-rose-500/15 border border-rose-500/30 px-4 py-2 text-xs text-rose-200">
                {loginError}
              </div>
            )}
            <button
              type="submit"
              disabled={busy || !password}
              className="w-full rounded-2xl bg-gradient-to-r from-fuchsia-500 to-violet-600 py-3 text-sm font-semibold text-white disabled:opacity-50"
            >
              {busy ? t.loggingIn : t.loginBtn}
            </button>
          </form>
        </div>
      </div>
    );
  }

  const current = state?.current_track ?? null;
  const player = state?.player;
  const queue = state?.queue ?? [];

  return (
    <div className="min-h-screen bg-zinc-950 text-zinc-100 p-4 pb-20">
      <div className="mx-auto max-w-2xl space-y-5">
        <header className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <button
              onClick={() => onNavigate("/")}
              className="rounded-2xl border border-white/10 bg-white/5 p-2.5 text-zinc-300 hover:bg-white/10 transition"
              title={t.backHome}
            >
              <ArrowLeft className="w-4 h-4" />
            </button>
            <div>
              <h1 className="text-lg font-bold text-white">{t.adminPanelTitle}</h1>
              <div className="flex flex-wrap items-center gap-3 text-xs text-zinc-400">
                <span className={player?.connected ? "text-emerald-400" : "text-rose-400"}>
                  ● mpv {player?.connected ? t.mpvActive : t.mpvOffline}
                </span>
                <span className={wsConnected ? "text-emerald-400" : "text-amber-400"}>
                  ● WS {wsConnected ? t.wsConnected : t.wsOffline}
                </span>
                {state?.quiet_hours_active && (
                  <span className="text-indigo-300 flex items-center gap-1">
                    <Moon className="w-3 h-3" />
                    {t.quietHoursBadge(state.settings.quiet_hours_volume)}
                  </span>
                )}
              </div>
            </div>
          </div>
          <button
            onClick={handleLogout}
            className="flex items-center gap-1.5 rounded-2xl border border-white/10 bg-white/5 px-3 py-2 text-xs text-zinc-300 hover:bg-white/10"
          >
            <LogOut className="w-3.5 h-3.5" /> {t.logout}
          </button>
        </header>

        {notice && (
          <div className="rounded-2xl border border-fuchsia-500/30 bg-fuchsia-500/15 px-4 py-2.5 text-sm text-fuchsia-100">
            {notice}
          </div>
        )}

        {/* Admin Tabs */}
        <nav className="grid grid-cols-4 gap-1.5 rounded-2xl bg-white/[0.04] p-1 border border-white/10">
          {(
            [
              { id: "player", label: t.tabPlayer, icon: Sliders },
              { id: "audio", label: t.tabAudio, icon: Bluetooth },
              { id: "qr", label: t.tabQr, icon: QrCode },
              { id: "settings", label: t.tabSettings, icon: Settings },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                onClick={() => setTab(item.id)}
                className={`flex items-center justify-center gap-1.5 rounded-xl py-2 text-xs font-medium transition ${
                  tab === item.id
                    ? "bg-gradient-to-r from-fuchsia-500 to-violet-600 text-white shadow"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        {/* TAB 1: PLAYER & QUEUE */}
        {tab === "player" && (
          <>
            <section className="rounded-3xl border border-white/10 bg-white/[0.05] p-5 space-y-5">
              {current ? (
                <div className="flex items-center gap-4">
                  {current.thumbnail_url ? (
                    <img
                      src={current.thumbnail_url}
                      alt={current.title}
                      className="h-16 w-16 rounded-2xl object-cover shrink-0 bg-zinc-900"
                    />
                  ) : (
                    <div className="h-16 w-16 rounded-2xl bg-zinc-800 flex items-center justify-center shrink-0">
                      <Music2 className="w-7 h-7 text-zinc-500" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-xs text-fuchsia-400 font-medium">
                      {player?.paused ? t.paused : t.nowPlaying}
                    </div>
                    <div className="font-bold text-white truncate">{current.title}</div>
                    <div className="text-xs text-zinc-400 truncate">
                      {current.artist} · {formatDuration(player?.position_sec || 0)} /{" "}
                      {formatDuration(player?.duration_sec || current.duration_sec)}
                    </div>
                  </div>
                </div>
              ) : (
                <div className="text-sm text-zinc-400">{t.nothingPlaying}</div>
              )}

              <div className="flex flex-wrap items-center gap-3">
                <button
                  onClick={() => adminTogglePause()}
                  disabled={!current}
                  className="flex items-center gap-2 rounded-2xl bg-white text-zinc-950 px-5 py-2.5 text-sm font-semibold hover:bg-zinc-200 disabled:opacity-40 transition"
                >
                  {player?.paused ? <Play className="w-4 h-4" /> : <Pause className="w-4 h-4" />}
                  {player?.paused ? t.resume : t.pause}
                </button>

                <button
                  onClick={() => adminSkipTrack()}
                  disabled={!current && queue.length === 0}
                  className="flex items-center gap-2 rounded-2xl border border-white/15 bg-white/5 px-5 py-2.5 text-sm font-semibold text-white hover:bg-white/10 disabled:opacity-40 transition"
                >
                  <SkipForward className="w-4 h-4" />
                  {t.skip}
                </button>

                <div className="flex items-center gap-3 flex-1 min-w-[190px] rounded-2xl border border-white/10 bg-zinc-900/60 px-4 py-2">
                  <Volume2 className="w-4 h-4 text-zinc-400 shrink-0" />
                  <input
                    type="range"
                    min={0}
                    max={100}
                    value={volumeDraft}
                    onPointerDown={() => {
                      isDraggingVolRef.current = true;
                    }}
                    onMouseDown={() => {
                      isDraggingVolRef.current = true;
                    }}
                    onTouchStart={() => {
                      isDraggingVolRef.current = true;
                    }}
                    onChange={(e) => {
                      const val = Number(e.target.value);
                      lastVolEditAtRef.current = Date.now();
                      setVolumeDraft(val);
                      commitVolume(val, false);
                    }}
                    onPointerUp={(e) => {
                      isDraggingVolRef.current = false;
                      lastVolEditAtRef.current = Date.now();
                      commitVolume(Number((e.target as HTMLInputElement).value), true);
                    }}
                    onMouseUp={(e) => {
                      isDraggingVolRef.current = false;
                      lastVolEditAtRef.current = Date.now();
                      commitVolume(Number((e.target as HTMLInputElement).value), true);
                    }}
                    onTouchEnd={(e) => {
                      isDraggingVolRef.current = false;
                      lastVolEditAtRef.current = Date.now();
                      commitVolume(Number((e.target as HTMLInputElement).value), true);
                    }}
                    className="w-full accent-fuchsia-500 cursor-pointer"
                  />
                  <span className="w-9 text-right text-xs text-zinc-300 tabular-nums">
                    {volumeDraft}%
                  </span>
                </div>
              </div>
            </section>

            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-white">
                  {t.queueTitle} ({queue.length})
                </h2>
                {queue.length > 0 && (
                  <button
                    onClick={() => adminClearQueue()}
                    className="text-xs text-rose-400 hover:text-rose-300"
                  >
                    {t.clearQueue}
                  </button>
                )}
              </div>

              {queue.length === 0 ? (
                <div className="text-sm text-zinc-500 py-4 text-center">{t.queueEmpty}</div>
              ) : (
                <div className="space-y-2">
                  {queue.map((item, idx) => (
                    <div
                      key={item.id}
                      className="flex items-center gap-2.5 rounded-2xl border border-white/10 bg-zinc-900/60 p-2.5"
                    >
                      <span className="w-5 text-center text-xs text-zinc-500">{idx + 1}</span>
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium text-white truncate">{item.title}</div>
                        <div className="text-xs text-zinc-400 truncate">
                          {item.artist} · {item.requested_by_name} ·{" "}
                          {formatDuration(item.duration_sec)} · ♥ {item.votes_count}
                        </div>
                      </div>
                      <button
                        onClick={() => adminMoveQueueItem(item.id, "up")}
                        disabled={idx === 0}
                        className="rounded-xl p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white disabled:opacity-25"
                        title={t.moveUp}
                      >
                        <ArrowUp className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => adminMoveQueueItem(item.id, "down")}
                        disabled={idx === queue.length - 1}
                        className="rounded-xl p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white disabled:opacity-25"
                        title={t.moveDown}
                      >
                        <ArrowDown className="w-4 h-4" />
                      </button>
                      <button
                        onClick={() => adminRemoveQueueItem(item.id)}
                        className="rounded-xl p-1.5 text-zinc-400 hover:bg-rose-500/15 hover:text-rose-300 transition"
                        title={t.removeFromQueue}
                      >
                        <Trash2 className="w-4 h-4" />
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </section>
          </>
        )}

        {/* TAB 2: BLUETOOTH & AUDIO */}
        {tab === "audio" && (
          <div className="space-y-5">
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <h2 className="font-semibold text-white">{t.btDevicesTitle}</h2>
                  <p className="text-xs text-zinc-400">{t.btDevicesDesc}</p>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => loadAudioAndBt()}
                    className="rounded-xl border border-white/10 bg-white/5 p-2 text-zinc-300 hover:bg-white/10"
                    title={t.refreshList}
                  >
                    <RefreshCw className="w-4 h-4" />
                  </button>
                  <button
                    onClick={handleScanBt}
                    disabled={btScanning}
                    className="flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-fuchsia-500 to-violet-600 px-3.5 py-2 text-xs font-semibold text-white disabled:opacity-60"
                  >
                    <Bluetooth className="w-3.5 h-3.5" />
                    {btScanning ? t.scanning : t.scan}
                  </button>
                </div>
              </div>

              {btDevices.length === 0 ? (
                <div className="text-sm text-zinc-500 py-4 text-center">{t.btEmpty}</div>
              ) : (
                <div className="space-y-2">
                  {btDevices.map((dev) => (
                    <div
                      key={dev.mac}
                      className="flex items-center justify-between gap-3 rounded-2xl border border-white/10 bg-zinc-900/60 p-3"
                    >
                      <div className="min-w-0">
                        <div className="text-sm font-medium text-white truncate">{dev.name}</div>
                        <div className="text-xs text-zinc-400">
                          {dev.mac} ·{" "}
                          {dev.connected ? (
                            <span className="text-emerald-400">{t.btConnected}</span>
                          ) : dev.paired ? (
                            t.btPaired
                          ) : (
                            t.btAvailable
                          )}
                        </div>
                      </div>
                      {dev.connected ? (
                        <button
                          onClick={() => handleDisconnectBt(dev.mac)}
                          disabled={btBusyMac === dev.mac}
                          className="shrink-0 rounded-xl border border-rose-500/30 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25 disabled:opacity-50"
                        >
                          {btBusyMac === dev.mac ? "..." : t.disconnect}
                        </button>
                      ) : (
                        <button
                          onClick={() => handleConnectBt(dev.mac)}
                          disabled={btBusyMac === dev.mac}
                          className="shrink-0 rounded-xl border border-fuchsia-500/40 bg-fuchsia-500/20 px-3 py-1.5 text-xs font-medium text-fuchsia-100 hover:bg-fuchsia-500 hover:text-white disabled:opacity-50"
                        >
                          {btBusyMac === dev.mac ? t.connecting : t.connect}
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-3">
              <h2 className="font-semibold text-white">{t.audioOutputTitle}</h2>
              {sinks.length === 0 ? (
                <div className="text-sm text-zinc-500">{t.noAudioSinks}</div>
              ) : (
                <div className="space-y-2">
                  {sinks.map((s) => (
                    <button
                      key={s.id}
                      onClick={async () => {
                        const res = await adminSetSink(s.id);
                        setSinks(res.sinks);
                        flashNotice(t.sinkSwitched(s.name));
                      }}
                      className={`w-full flex items-center justify-between rounded-2xl border p-3 text-left transition ${
                        s.is_default
                          ? "border-emerald-500/40 bg-emerald-500/10 text-white"
                          : "border-white/10 bg-zinc-900/60 text-zinc-300 hover:bg-white/5"
                      }`}
                    >
                      <span className="text-sm font-medium">{s.name}</span>
                      {s.is_default && <Check className="w-4 h-4 text-emerald-400" />}
                    </button>
                  ))}
                </div>
              )}
            </section>
          </div>
        )}

        {/* TAB 3: QR & TV */}
        {tab === "qr" && (
          <div className="space-y-5">
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <div className="flex items-center justify-between">
                <h2 className="font-semibold text-white">{t.qrForGuestsTitle}</h2>
                <button
                  onClick={() => onNavigate("/display")}
                  className="flex items-center gap-1.5 rounded-xl bg-white/10 px-3 py-1.5 text-xs font-medium text-white hover:bg-white/20"
                >
                  <Tv className="w-3.5 h-3.5" /> {t.openTvScreen}
                </button>
              </div>

              {qr ? (
                <div className="grid gap-5 sm:grid-cols-2">
                  <div className="rounded-3xl bg-white p-4 flex flex-col items-center justify-center text-zinc-900">
                    <div
                      className="w-48 h-48 flex items-center justify-center [&>svg]:w-full [&>svg]:h-full [&>svg]:block"
                      dangerouslySetInnerHTML={{ __html: qr.guest_qr_svg }}
                    />
                    <div className="mt-2 text-xs font-bold">{t.enterJukebox}</div>
                    <div className="text-[11px] text-zinc-600 break-all text-center">
                      {qr.guest_url}
                    </div>
                  </div>

                  {qr.wifi_qr_svg ? (
                    <div className="rounded-3xl bg-white p-4 flex flex-col items-center justify-center text-zinc-900">
                      <div
                        className="w-48 h-48 flex items-center justify-center [&>svg]:w-full [&>svg]:h-full [&>svg]:block"
                        dangerouslySetInnerHTML={{ __html: qr.wifi_qr_svg }}
                      />
                      <div className="mt-2 text-xs font-bold">Wi-Fi: {qr.wifi_ssid}</div>
                      <div className="text-[11px] text-zinc-600">{t.scanToConnectWifi}</div>
                    </div>
                  ) : (
                    <div className="rounded-3xl border border-dashed border-white/15 p-5 flex flex-col items-center justify-center text-center text-xs text-zinc-400">
                      {t.wifiQrHint}
                    </div>
                  )}
                </div>
              ) : (
                <div className="text-sm text-zinc-500">{t.generatingQr}</div>
              )}
            </section>
          </div>
        )}

        {/* TAB 4: SETTINGS & MAINTENANCE */}
        {tab === "settings" && settings && (
          <form onSubmit={handleSaveSettings} className="space-y-5">
            {/* Language Switcher */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-3">
              <div className="flex items-center justify-between gap-4 flex-wrap">
                <div className="flex items-center gap-2.5">
                  <Globe className="w-4 h-4 text-fuchsia-400 shrink-0" />
                  <div>
                    <div className="font-semibold text-white text-sm">
                      {t.languageSectionTitle}
                    </div>
                    <div className="text-xs text-zinc-400">{t.languageSectionDesc}</div>
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-1.5 rounded-2xl bg-zinc-900/80 p-1 border border-white/10">
                  {(
                    [
                      { id: "ru", label: "Русский (RU)" },
                      { id: "en", label: "English (EN)" },
                    ] as const
                  ).map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setSettings({ ...settings, language: opt.id })}
                      className={`rounded-xl px-3.5 py-1.5 text-xs font-semibold transition ${
                        settings.language === opt.id
                          ? "bg-gradient-to-r from-fuchsia-500 to-violet-600 text-white shadow"
                          : "text-zinc-400 hover:text-white"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>
            </section>

            {/* Party Mechanics */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <h2 className="font-semibold text-white">{t.partyMechanicsTitle}</h2>

              {(
                [
                  {
                    key: "fair_queue",
                    title: t.fairQueueTitle,
                    desc: t.fairQueueDesc,
                  },
                  {
                    key: "voting_enabled",
                    title: t.votingTitle,
                    desc: t.votingDesc,
                  },
                  {
                    key: "auto_dj",
                    title: t.autoDjTitle,
                    desc: t.autoDjDesc,
                  },
                  {
                    key: "guest_volume_control",
                    title: t.guestVolumeTitle,
                    desc: t.guestVolumeDesc,
                  },
                ] as const
              ).map((toggle) => (
                <label
                  key={toggle.key}
                  className="flex items-center justify-between gap-4 rounded-2xl border border-white/10 bg-zinc-900/50 p-3.5 cursor-pointer"
                >
                  <div>
                    <div className="text-sm font-medium text-white">{toggle.title}</div>
                    <div className="text-xs text-zinc-400">{toggle.desc}</div>
                  </div>
                  <input
                    type="checkbox"
                    checked={Boolean(settings[toggle.key])}
                    onChange={(e) =>
                      setSettings({ ...settings, [toggle.key]: e.target.checked })
                    }
                    className="h-5 w-5 accent-fuchsia-500"
                  />
                </label>
              ))}

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.maxTracksLabel}
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={50}
                    value={settings.max_tracks_per_guest}
                    onChange={(e) =>
                      setSettings({ ...settings, max_tracks_per_guest: Number(e.target.value) })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.maxDurationLabel}
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={7200}
                    value={settings.max_duration_sec}
                    onChange={(e) =>
                      setSettings({ ...settings, max_duration_sec: Number(e.target.value) })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.repeatCooldownLabel}
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={1440}
                    value={settings.repeat_cooldown_min}
                    onChange={(e) =>
                      setSettings({ ...settings, repeat_cooldown_min: Number(e.target.value) })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
            </section>

            {/* Quiet Hours */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-3">
              <label className="flex items-center justify-between gap-4 cursor-pointer">
                <div className="flex items-center gap-2.5">
                  <Moon className="w-4 h-4 text-indigo-400 shrink-0" />
                  <div>
                    <div className="font-semibold text-white text-sm">{t.quietHoursTitle}</div>
                    <div className="text-xs text-zinc-400">{t.quietHoursDesc}</div>
                  </div>
                </div>
                <input
                  type="checkbox"
                  checked={settings.quiet_hours_enabled}
                  onChange={(e) =>
                    setSettings({ ...settings, quiet_hours_enabled: e.target.checked })
                  }
                  className="h-5 w-5 accent-fuchsia-500"
                />
              </label>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-1">
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">{t.quietFromLabel}</label>
                  <input
                    type="time"
                    value={settings.quiet_hours_start}
                    onChange={(e) =>
                      setSettings({ ...settings, quiet_hours_start: e.target.value })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">{t.quietToLabel}</label>
                  <input
                    type="time"
                    value={settings.quiet_hours_end}
                    onChange={(e) =>
                      setSettings({ ...settings, quiet_hours_end: e.target.value })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.quietVolumeLabel}
                  </label>
                  <input
                    type="number"
                    min={0}
                    max={100}
                    value={settings.quiet_hours_volume}
                    onChange={(e) =>
                      setSettings({ ...settings, quiet_hours_volume: Number(e.target.value) })
                    }
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>
            </section>

            {/* AI Config */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-3">
              <label className="flex items-center justify-between gap-4 cursor-pointer">
                <div>
                  <div className="font-semibold text-white">{t.aiTitle}</div>
                  <div className="text-xs text-zinc-400">{t.aiDesc}</div>
                </div>
                <input
                  type="checkbox"
                  checked={settings.ai_enabled}
                  onChange={(e) => setSettings({ ...settings, ai_enabled: e.target.checked })}
                  className="h-5 w-5 accent-fuchsia-500"
                />
              </label>

              <div className="grid gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">Base URL</label>
                  <input
                    type="text"
                    value={settings.ai_base_url}
                    onChange={(e) => setSettings({ ...settings, ai_base_url: e.target.value })}
                    placeholder="https://api.openai.com/v1 or http://192.168.0.x:11434/v1"
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">Model</label>
                  <input
                    type="text"
                    value={settings.ai_model}
                    onChange={(e) => setSettings({ ...settings, ai_model: e.target.value })}
                    placeholder="gpt-4o-mini / qwen2.5:7b"
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs text-zinc-400 mb-1">
                  API Key {settings.ai_api_key_set ? t.apiKeySet : t.apiKeyUnset}
                </label>
                <input
                  type="password"
                  value={aiApiKeyInput}
                  onChange={(e) => setAiApiKeyInput(e.target.value)}
                  placeholder={t.apiKeyPlaceholder}
                  className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                />
              </div>
            </section>

            {/* Wi-Fi QR Config */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-3">
              <h2 className="font-semibold text-white">{t.wifiQrTitle}</h2>
              <div className="grid gap-3 sm:grid-cols-3">
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">{t.wifiSsidLabel}</label>
                  <input
                    type="text"
                    value={settings.wifi_ssid}
                    onChange={(e) => setSettings({ ...settings, wifi_ssid: e.target.value })}
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.wifiPasswordLabel}
                  </label>
                  <input
                    type="password"
                    value={settings.wifi_password}
                    onChange={(e) => setSettings({ ...settings, wifi_password: e.target.value })}
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  />
                </div>
                <div>
                  <label className="block text-xs text-zinc-400 mb-1">
                    {t.wifiSecurityLabel}
                  </label>
                  <select
                    value={settings.wifi_security}
                    onChange={(e) => setSettings({ ...settings, wifi_security: e.target.value })}
                    className="w-full rounded-xl bg-zinc-900 border border-white/10 px-3 py-2 text-sm text-white"
                  >
                    <option value="WPA">WPA / WPA2 / WPA3</option>
                    <option value="WEP">WEP</option>
                    <option value="NOPASS">{t.wifiNoPass}</option>
                  </select>
                </div>
              </div>
            </section>

            <button
              type="submit"
              disabled={savingSettings}
              className="w-full rounded-2xl bg-gradient-to-r from-fuchsia-500 to-violet-600 py-3 text-sm font-semibold text-white shadow-lg disabled:opacity-50"
            >
              {savingSettings ? t.saving : t.saveSettings}
            </button>

            {/* Home AI Agent / MCP API */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <div className="flex items-center justify-between gap-3 flex-wrap">
                <div className="flex items-center gap-2.5">
                  <Bot className="w-4 h-4 text-fuchsia-400 shrink-0" />
                  <div>
                    <h2 className="font-semibold text-white text-sm">{t.agentApiTitle}</h2>
                    <p className="text-xs text-zinc-400">{t.agentApiDesc}</p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={agentKeyBusy}
                    onClick={async () => {
                      setAgentKeyBusy(true);
                      try {
                        const res = await adminRotateAgentKey();
                        setAgentKeyInfo(res);
                        flashNotice(t.agentKeyCreated);
                      } finally {
                        setAgentKeyBusy(false);
                      }
                    }}
                    className="flex items-center gap-1.5 rounded-xl bg-fuchsia-500/20 border border-fuchsia-500/40 px-3 py-1.5 text-xs font-medium text-fuchsia-100 hover:bg-fuchsia-500 hover:text-white disabled:opacity-50 transition"
                  >
                    <KeyRound className="w-3.5 h-3.5" />
                    {agentKeyInfo?.enabled ? t.rotateKey : t.generateKey}
                  </button>
                  {agentKeyInfo?.enabled && (
                    <button
                      type="button"
                      disabled={agentKeyBusy}
                      onClick={async () => {
                        setAgentKeyBusy(true);
                        try {
                          await adminRevokeAgentKey();
                          setAgentKeyInfo((prev) =>
                            prev ? { ...prev, enabled: false, api_key: null } : null
                          );
                          flashNotice(t.agentKeyRevoked);
                        } finally {
                          setAgentKeyBusy(false);
                        }
                      }}
                      className="rounded-xl border border-rose-500/30 bg-rose-500/15 px-3 py-1.5 text-xs text-rose-200 hover:bg-rose-500/25"
                    >
                      {t.revokeKey}
                    </button>
                  )}
                </div>
              </div>

              {agentKeyInfo?.enabled && agentKeyInfo.api_key ? (
                <div className="space-y-2.5 rounded-2xl border border-white/10 bg-zinc-900/70 p-3.5 text-xs">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-400">API Key:</span>
                    <div className="flex items-center gap-2 min-w-0">
                      <code className="text-emerald-300 truncate">{agentKeyInfo.api_key}</code>
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard?.writeText(agentKeyInfo.api_key || "");
                          flashNotice(t.copied);
                        }}
                        className="shrink-0 rounded-lg border border-white/10 bg-white/5 p-1.5 text-zinc-300 hover:bg-white/10"
                        title={t.copy}
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-400">MCP URL:</span>
                    <div className="flex items-center gap-2 min-w-0">
                      <code className="text-zinc-200 truncate">{agentKeyInfo.mcp_url}</code>
                      <button
                        type="button"
                        onClick={() => {
                          navigator.clipboard?.writeText(agentKeyInfo.mcp_url);
                          flashNotice(t.copied);
                        }}
                        className="shrink-0 rounded-lg border border-white/10 bg-white/5 p-1.5 text-zinc-300 hover:bg-white/10"
                        title={t.copy}
                      >
                        <Copy className="w-3.5 h-3.5" />
                      </button>
                    </div>
                  </div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-zinc-400">WebSocket:</span>
                    <code className="text-zinc-300 truncate">
                      {agentKeyInfo.ws_url}?token=&lt;API_KEY&gt;
                    </code>
                  </div>
                </div>
              ) : (
                <div className="text-xs text-zinc-500">{t.agentKeyDisabled}</div>
              )}
            </section>

            {/* Maintenance */}
            <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-5 space-y-4">
              <h2 className="font-semibold text-white">{t.maintenanceTitle}</h2>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="text-xs text-zinc-400">
                  {t.ytdlpVersionLabel} <code className="text-zinc-200">yt-dlp</code>:{" "}
                  {ytdlpVersion || "..."}
                </div>
                <button
                  type="button"
                  disabled={updatingYtdlp}
                  onClick={async () => {
                    setUpdatingYtdlp(true);
                    try {
                      const res = await adminUpdateYtdlp();
                      flashNotice(`yt-dlp: ${res.output}`);
                      await loadSettingsAndMaint();
                    } catch (err) {
                      flashNotice(err instanceof Error ? err.message : t.updateError);
                    } finally {
                      setUpdatingYtdlp(false);
                    }
                  }}
                  className="flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-medium text-white hover:bg-white/10 disabled:opacity-50"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${updatingYtdlp ? "animate-spin" : ""}`} />
                  {updatingYtdlp ? t.updating : t.updateYtdlp}
                </button>
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 pt-2 border-t border-white/10">
                <div className="flex items-center gap-2 text-xs text-zinc-300">
                  <Cookie className="w-4 h-4 text-amber-400" />
                  <span>
                    YouTube cookies.txt:{" "}
                    {cookiesPresent ? (
                      <span className="text-emerald-400">{t.cookiesLoaded}</span>
                    ) : (
                      <span className="text-zinc-500">{t.cookiesNotSet}</span>
                    )}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  <label className="flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/5 px-3 py-2 text-xs font-medium text-white hover:bg-white/10 cursor-pointer">
                    <Upload className="w-3.5 h-3.5" />
                    {t.upload}
                    <input
                      type="file"
                      accept=".txt"
                      onChange={handleCookiesUpload}
                      className="hidden"
                    />
                  </label>
                  {cookiesPresent && (
                    <button
                      type="button"
                      onClick={async () => {
                        await adminDeleteCookies();
                        setCookiesPresent(false);
                        flashNotice(t.cookiesDeleted);
                      }}
                      className="rounded-xl border border-rose-500/30 bg-rose-500/15 px-3 py-2 text-xs text-rose-200 hover:bg-rose-500/25"
                    >
                      {t.delete}
                    </button>
                  )}
                </div>
              </div>
            </section>
          </form>
        )}
      </div>
    </div>
  );
}
