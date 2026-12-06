import { FormEvent, useEffect, useRef, useState } from "react";
import {
  Disc3,
  Download,
  Heart,
  History,
  Link2,
  Loader2,
  Moon,
  Music2,
  Plus,
  RefreshCw,
  Search,
  Shield,
  Sparkles,
  Tv,
  User,
  Volume2,
  Wifi,
  WifiOff,
  X,
} from "lucide-react";
import {
  addSearchTrack,
  addTrackByUrl,
  fetchHistory,
  fetchRecommendations,
  formatDuration,
  getSavedGuestName,
  guestSetVolume,
  saveGuestName,
  searchTracks,
  toggleVoteTrack,
} from "../api";
import { getStrings, Lang } from "../i18n";
import { AppState, HistoryItem, SearchTrack } from "../types";

interface GuestPageProps {
  lang: Lang;
  state: AppState | null;
  wsConnected: boolean;
  onNavigate: (path: string) => void;
}

type SourceTab = "ytmusic" | "youtube" | "soundcloud" | "url";

export function GuestPage({ lang, state, wsConnected, onNavigate }: GuestPageProps) {
  const t = getStrings(lang);
  const [tab, setTab] = useState<SourceTab>("ytmusic");
  const [query, setQuery] = useState("");
  const [urlInput, setUrlInput] = useState("");
  const [guestName, setGuestName] = useState(() => getSavedGuestName());

  const [searching, setSearching] = useState(false);
  const [results, setResults] = useState<SearchTrack[]>([]);
  const [addingId, setAddingId] = useState<string | null>(null);
  const [submittingUrl, setSubmittingUrl] = useState(false);

  const [recs, setRecs] = useState<SearchTrack[]>([]);
  const [recMode, setRecMode] = useState<string>("ytmusic_radio");
  const [loadingRecs, setLoadingRecs] = useState(false);

  const [historyOpen, setHistoryOpen] = useState(false);
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [loadingHistory, setLoadingHistory] = useState(false);

  const [toast, setToast] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const [volumeDraft, setVolumeDraft] = useState<number>(80);
  const isDraggingVolRef = useRef(false);
  const lastVolEditAtRef = useRef(0);
  const lastVolSentAtRef = useRef(0);

  const maxGuestVolume = state?.quiet_hours_active
    ? state.settings.quiet_hours_volume
    : 100;

  useEffect(() => {
    const srvVol = state?.player?.volume;
    if (srvVol === undefined) return;
    if (isDraggingVolRef.current) return;
    if (Date.now() - lastVolEditAtRef.current < 800) return;
    setVolumeDraft(srvVol);
  }, [state?.player?.volume]);

  const showToast = (type: "ok" | "err", text: string) => {
    setToast({ type, text });
    window.setTimeout(() => {
      setToast((prev) => (prev?.text === text ? null : prev));
    }, 4000);
  };

  const commitVolume = (val: number, force = false) => {
    const clamped = Math.min(val, maxGuestVolume);
    const now = Date.now();
    if (!force && now - lastVolSentAtRef.current < 140) return;
    lastVolSentAtRef.current = now;
    guestSetVolume(clamped).catch((err) => {
      showToast("err", err instanceof Error ? err.message : t.volumeError);
    });
  };

  const loadRecommendations = async (refresh = false) => {
    setLoadingRecs(true);
    try {
      const res = await fetchRecommendations(refresh);
      setRecs(res.items);
      setRecMode(res.mode);
    } catch {
      // ignore initial rec errors
    } finally {
      setLoadingRecs(false);
    }
  };

  useEffect(() => {
    loadRecommendations(false);
  }, [state?.current_track?.track_id]);

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!query.trim() || tab === "url" || searching) return;
    setSearching(true);
    try {
      const res = await searchTracks(query.trim(), tab);
      setResults(res.items);
      if (res.items.length === 0) {
        showToast("err", t.nothingFound);
      }
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : t.searchError);
    } finally {
      setSearching(false);
    }
  };

  const handleAddSearchResult = async (track: SearchTrack) => {
    if (addingId) return;
    setAddingId(track.track_id);
    try {
      saveGuestName(guestName);
      const res = await addSearchTrack(track, guestName);
      showToast("ok", res.message || `${t.addedPrefix} ${track.title}`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : t.addTrackError);
    } finally {
      setAddingId(null);
    }
  };

  const handleAddUrl = async (e: FormEvent) => {
    e.preventDefault();
    if (!urlInput.trim() || submittingUrl) return;
    setSubmittingUrl(true);
    try {
      saveGuestName(guestName);
      const res = await addTrackByUrl(urlInput.trim(), guestName);
      setUrlInput("");
      showToast("ok", res.message || `${t.addedPrefix} ${res.item.title}`);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : t.addTrackError);
    } finally {
      setSubmittingUrl(false);
    }
  };

  const handleVote = async (itemId: number) => {
    try {
      await toggleVoteTrack(itemId);
    } catch (err) {
      showToast("err", err instanceof Error ? err.message : t.voteError);
    }
  };

  const openHistory = async () => {
    setHistoryOpen(true);
    setLoadingHistory(true);
    try {
      const res = await fetchHistory(100);
      setHistoryItems(res.items);
    } catch {
      // ignore
    } finally {
      setLoadingHistory(false);
    }
  };

  const current = state?.current_track ?? null;
  const player = state?.player;
  const queue = state?.queue ?? [];
  const settings = state?.settings;
  const duration = player?.duration_sec || current?.duration_sec || 0;
  const position = player?.position_sec || 0;
  const progressPct = duration > 0 ? Math.min(100, Math.round((position / duration) * 100)) : 0;

  return (
    <div className="relative min-h-screen overflow-x-hidden bg-zinc-950 text-zinc-100">
      {/* Dynamic blurred cover backdrop */}
      {current?.thumbnail_url ? (
        <div
          className="pointer-events-none fixed inset-0 scale-115 opacity-40 blur-[48px] transition-all duration-1000"
          style={{
            backgroundImage: `url(${current.thumbnail_url})`,
            backgroundSize: "cover",
            backgroundPosition: "center",
          }}
        />
      ) : (
        <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(ellipse_at_top,_rgba(192,38,211,0.18),_transparent_60%)]" />
      )}
      <div className="pointer-events-none fixed inset-0 bg-gradient-to-b from-zinc-950/45 via-zinc-950/78 to-zinc-950" />

      {/* Floating toast */}
      {toast && (
        <div className="fixed bottom-5 left-1/2 z-50 w-[92%] max-w-md -translate-x-1/2">
          <div
            className={`rounded-2xl px-4 py-3 text-sm font-medium shadow-2xl backdrop-blur-xl border ${
              toast.type === "ok"
                ? "bg-emerald-950/85 border-emerald-500/40 text-emerald-100"
                : "bg-rose-950/85 border-rose-500/40 text-rose-100"
            }`}
          >
            {toast.text}
          </div>
        </div>
      )}

      <div className="relative z-10 mx-auto max-w-xl px-4 pb-24 pt-5 space-y-5">
        {/* Header */}
        <header className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-2xl bg-gradient-to-br from-fuchsia-500 to-violet-600 flex items-center justify-center shadow-lg shadow-fuchsia-500/20">
              <Disc3
                className={`w-5 h-5 text-white ${
                  player?.is_playing && !player?.paused ? "animate-spin" : ""
                }`}
                style={{ animationDuration: "6s" }}
              />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-white leading-none">
                Jukebox
              </h1>
              <span className="text-[11px] text-zinc-400 flex items-center gap-1 mt-1">
                {wsConnected ? (
                  <>
                    <Wifi className="w-3 h-3 text-emerald-400" /> {t.live}
                  </>
                ) : (
                  <>
                    <WifiOff className="w-3 h-3 text-amber-400" /> {t.reconnecting}
                  </>
                )}
              </span>
            </div>
          </div>

          <div className="flex items-center gap-1.5">
            <button
              onClick={openHistory}
              className="flex items-center gap-1 rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-zinc-300 hover:bg-white/10 transition"
              title={t.partyHistory}
            >
              <History className="w-3.5 h-3.5 text-violet-400" />
              <span className="hidden sm:inline">{t.history}</span>
              {(state?.history_count ?? 0) > 0 && (
                <span className="text-[10px] text-zinc-400">({state?.history_count})</span>
              )}
            </button>
            <button
              onClick={() => onNavigate("/display")}
              className="rounded-full border border-white/10 bg-white/5 p-1.5 text-zinc-300 hover:bg-white/10 transition"
              title={t.tvMode}
            >
              <Tv className="w-3.5 h-3.5 text-zinc-300" />
            </button>
            <button
              onClick={() => onNavigate("/admin")}
              className="flex items-center gap-1 rounded-full border border-white/10 bg-white/5 px-3 py-1.5 text-xs font-medium text-zinc-300 hover:bg-white/10 transition"
            >
              <Shield className="w-3.5 h-3.5 text-fuchsia-400" />
              {t.admin}
            </button>
          </div>
        </header>

        {state?.needs_setup && (
          <div className="rounded-3xl border border-amber-500/30 bg-amber-500/10 p-4 text-sm text-amber-200 flex items-center justify-between gap-3">
            <span>{t.notConfiguredBanner}</span>
            <button
              onClick={() => onNavigate("/setup")}
              className="shrink-0 rounded-xl bg-amber-500 px-3 py-1.5 text-xs font-semibold text-zinc-950"
            >
              {t.configureBtn}
            </button>
          </div>
        )}

        {/* Now Playing Card */}
        <section className="rounded-3xl border border-white/10 bg-white/[0.06] backdrop-blur-2xl p-4 sm:p-5 shadow-2xl">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <span className="text-[11px] font-semibold uppercase tracking-wider text-fuchsia-400">
              {current ? (player?.paused ? t.paused : t.nowPlaying) : t.airFree}
            </span>
            <div className="flex flex-wrap items-center gap-1.5">
              {state?.quiet_hours_active && (
                <span className="flex items-center gap-1 rounded-full bg-indigo-500/20 border border-indigo-400/30 px-2 py-0.5 text-[10px] font-medium text-indigo-200">
                  <Moon className="w-3 h-3" />
                  {t.quietHoursBadge(state.settings.quiet_hours_volume)}
                </span>
              )}
              {settings?.fair_queue && (
                <span className="rounded-full bg-violet-500/15 border border-violet-500/30 px-2 py-0.5 text-[10px] font-medium text-violet-200">
                  Fair Queue
                </span>
              )}
              {settings?.auto_dj && (
                <span className="rounded-full bg-fuchsia-500/15 border border-fuchsia-500/30 px-2 py-0.5 text-[10px] font-medium text-fuchsia-200">
                  Auto-DJ
                </span>
              )}
            </div>
          </div>

          {current ? (
            <div className="space-y-4">
              <div className="flex items-center gap-4">
                {current.thumbnail_url ? (
                  <img
                    src={current.thumbnail_url}
                    alt={current.title}
                    className="h-20 w-20 rounded-2xl object-cover shadow-lg shrink-0 bg-zinc-900"
                  />
                ) : (
                  <div className="h-20 w-20 rounded-2xl bg-zinc-800 flex items-center justify-center shrink-0">
                    <Music2 className="w-8 h-8 text-zinc-500" />
                  </div>
                )}
                <div className="min-w-0 flex-1">
                  <h2 className="font-bold text-base sm:text-lg text-white truncate">
                    {current.title}
                  </h2>
                  <p className="text-sm text-zinc-300 truncate">{current.artist}</p>
                  <p className="text-xs text-zinc-400 mt-1">
                    {t.requestedBy}{" "}
                    <span className="text-zinc-200 font-medium">
                      {current.requested_by_name}
                    </span>
                  </p>
                </div>
              </div>

              <div className="space-y-1.5">
                <div className="h-1.5 w-full overflow-hidden rounded-full bg-white/10">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-fuchsia-500 to-violet-400 transition-all duration-500"
                    style={{ width: `${progressPct}%` }}
                  />
                </div>
                <div className="flex justify-between text-[11px] text-zinc-400 tabular-nums">
                  <span>{formatDuration(position)}</span>
                  <span>{formatDuration(duration)}</span>
                </div>
              </div>
            </div>
          ) : (
            <div className="py-5 text-center text-zinc-400 text-sm">{t.queueEmptyHero}</div>
          )}

          {settings?.guest_volume_control && (
            <div className="mt-4 pt-3 border-t border-white/10 flex items-center gap-3">
              <Volume2 className="w-4 h-4 text-zinc-400 shrink-0" />
              <input
                type="range"
                min={0}
                max={maxGuestVolume}
                value={Math.min(volumeDraft, maxGuestVolume)}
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
                {Math.min(volumeDraft, maxGuestVolume)}%
              </span>
            </div>
          )}
        </section>

        {/* Search & Add Section */}
        <section className="rounded-3xl border border-white/10 bg-white/[0.05] backdrop-blur-xl p-4 sm:p-5 space-y-3.5">
          <div className="flex items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white">{t.requestTrackTitle}</h3>
            <div className="relative w-40 sm:w-44">
              <User className="w-3.5 h-3.5 text-zinc-500 absolute left-2.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={guestName}
                onChange={(e) => {
                  setGuestName(e.target.value);
                  saveGuestName(e.target.value);
                }}
                placeholder={t.yourNamePlaceholder}
                maxLength={32}
                className="w-full rounded-full bg-zinc-900/80 border border-white/10 pl-8 pr-3 py-1 text-xs text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500"
              />
            </div>
          </div>

          {/* Source tabs */}
          <div className="grid grid-cols-4 gap-1 rounded-2xl bg-zinc-900/80 p-1 border border-white/5">
            {(
              [
                { id: "ytmusic", label: "YT Music" },
                { id: "youtube", label: "YouTube" },
                { id: "soundcloud", label: "SoundCloud" },
                { id: "url", label: t.linkTab },
              ] as const
            ).map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => {
                  setTab(item.id);
                  setResults([]);
                }}
                className={`rounded-xl py-1.5 text-xs font-medium transition ${
                  tab === item.id
                    ? "bg-gradient-to-r from-fuchsia-500 to-violet-600 text-white shadow"
                    : "text-zinc-400 hover:text-white"
                }`}
              >
                {item.label}
              </button>
            ))}
          </div>

          {tab === "url" ? (
            <form onSubmit={handleAddUrl} className="flex gap-2">
              <div className="relative flex-1">
                <Link2 className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="url"
                  value={urlInput}
                  onChange={(e) => setUrlInput(e.target.value)}
                  placeholder={t.linkPlaceholder}
                  className="w-full rounded-2xl bg-zinc-900/75 border border-white/10 pl-10 pr-3 py-3 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500"
                  required
                />
              </div>
              <button
                type="submit"
                disabled={submittingUrl || !urlInput.trim()}
                className="shrink-0 rounded-2xl bg-gradient-to-r from-fuchsia-500 to-violet-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-fuchsia-500/20 hover:opacity-95 active:scale-95 transition disabled:opacity-50 flex items-center gap-1.5"
              >
                {submittingUrl ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Plus className="w-4 h-4" />
                )}
              </button>
            </form>
          ) : (
            <form onSubmit={handleSearch} className="flex gap-2">
              <div className="relative flex-1">
                <Search className="w-4 h-4 text-zinc-500 absolute left-3.5 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder={t.searchPlaceholder}
                  className="w-full rounded-2xl bg-zinc-900/75 border border-white/10 pl-10 pr-3 py-3 text-sm text-white placeholder-zinc-500 focus:outline-none focus:border-fuchsia-500"
                />
              </div>
              <button
                type="submit"
                disabled={searching || !query.trim()}
                className="shrink-0 rounded-2xl bg-gradient-to-r from-fuchsia-500 to-violet-600 px-4 py-3 text-sm font-semibold text-white shadow-lg shadow-fuchsia-500/20 hover:opacity-95 active:scale-95 transition disabled:opacity-50 flex items-center gap-1.5"
              >
                {searching ? (
                  <Loader2 className="w-4 h-4 animate-spin" />
                ) : (
                  <Search className="w-4 h-4" />
                )}
              </button>
            </form>
          )}

          {/* Search results */}
          {results.length > 0 && (
            <div className="space-y-2 max-h-80 overflow-y-auto pr-1">
              {results.map((track) => (
                <div
                  key={`${track.source}-${track.track_id}`}
                  className="flex items-center gap-3 rounded-2xl border border-white/10 bg-zinc-900/70 p-2"
                >
                  {track.thumbnail_url ? (
                    <img
                      src={track.thumbnail_url}
                      alt={track.title}
                      className="h-12 w-12 rounded-xl object-cover shrink-0 bg-zinc-800"
                    />
                  ) : (
                    <div className="h-12 w-12 rounded-xl bg-zinc-800 flex items-center justify-center shrink-0">
                      <Music2 className="w-5 h-5 text-zinc-500" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-white truncate">{track.title}</div>
                    <div className="text-xs text-zinc-400 truncate">
                      {track.artist}
                      {track.duration_sec > 0 ? ` · ${formatDuration(track.duration_sec)}` : ""}
                    </div>
                  </div>
                  <button
                    onClick={() => handleAddSearchResult(track)}
                    disabled={addingId === track.track_id}
                    className="shrink-0 rounded-xl bg-fuchsia-500/20 border border-fuchsia-500/40 p-2 text-fuchsia-200 hover:bg-fuchsia-500 hover:text-white transition disabled:opacity-50"
                    title={t.addToQueueTitle}
                  >
                    {addingId === track.track_id ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Plus className="w-4 h-4" />
                    )}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Queue */}
        <section className="space-y-3">
          <div className="flex items-center justify-between px-1">
            <h3 className="text-sm font-semibold text-zinc-300">
              {t.upNext} <span className="text-zinc-500">({queue.length})</span>
            </h3>
          </div>

          {queue.length === 0 ? (
            <div className="rounded-3xl border border-white/5 bg-white/[0.03] p-5 text-center text-sm text-zinc-500">
              {t.noUpcomingTracks}
            </div>
          ) : (
            <div className="space-y-2">
              {queue.map((item, idx) => (
                <div
                  key={item.id}
                  className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.04] p-2.5 backdrop-blur-md"
                >
                  <span className="w-5 text-center text-xs font-semibold text-zinc-500 tabular-nums">
                    {idx + 1}
                  </span>
                  {item.thumbnail_url ? (
                    <img
                      src={item.thumbnail_url}
                      alt={item.title}
                      className="h-12 w-12 rounded-xl object-cover shrink-0 bg-zinc-900"
                    />
                  ) : (
                    <div className="h-12 w-12 rounded-xl bg-zinc-800 flex items-center justify-center shrink-0">
                      <Music2 className="w-5 h-5 text-zinc-500" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-white truncate">{item.title}</div>
                    <div className="text-xs text-zinc-400 truncate">
                      {item.artist} · {item.requested_by_name}
                    </div>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    <div className="text-right">
                      <div className="text-xs text-zinc-400 tabular-nums">
                        {formatDuration(item.duration_sec)}
                      </div>
                      {item.status === "downloading" && (
                        <div className="text-[10px] text-fuchsia-400">{t.downloading}</div>
                      )}
                      {item.status === "ready" && (
                        <div className="text-[10px] text-emerald-400">{t.ready}</div>
                      )}
                    </div>

                    {settings?.voting_enabled !== false && (
                      <button
                        onClick={() => handleVote(item.id)}
                        className={`flex items-center gap-1 rounded-xl border px-2.5 py-1.5 text-xs font-medium transition ${
                          item.votes_count > 0
                            ? "border-fuchsia-500/40 bg-fuchsia-500/15 text-fuchsia-200"
                            : "border-white/10 bg-white/5 text-zinc-400 hover:text-white"
                        }`}
                        title={t.upvoteTitle}
                      >
                        <Heart
                          className={`w-3.5 h-3.5 ${
                            item.votes_count > 0 ? "fill-fuchsia-400 text-fuchsia-400" : ""
                          }`}
                        />
                        <span className="tabular-nums">{item.votes_count}</span>
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>

        {/* Recommendations */}
        <section className="rounded-3xl border border-white/10 bg-white/[0.04] p-4 sm:p-5 space-y-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Sparkles className="w-4 h-4 text-fuchsia-400" />
              <h3 className="text-sm font-semibold text-white">
                {recMode === "ai" ? t.aiRecommends : t.similarTracks}
              </h3>
            </div>
            <button
              onClick={() => loadRecommendations(true)}
              disabled={loadingRecs}
              className="flex items-center gap-1 rounded-full border border-white/10 bg-white/5 px-2.5 py-1 text-xs text-zinc-300 hover:bg-white/10 disabled:opacity-50"
            >
              <RefreshCw className={`w-3 h-3 ${loadingRecs ? "animate-spin" : ""}`} />
              {t.refresh}
            </button>
          </div>

          {recs.length === 0 ? (
            <div className="text-xs text-zinc-500 py-3 text-center">
              {loadingRecs ? t.pickingTracks : t.recsAppearAfterFirst}
            </div>
          ) : (
            <div className="space-y-2">
              {recs.map((track) => (
                <div
                  key={track.track_id}
                  className="flex items-center gap-3 rounded-2xl border border-white/10 bg-zinc-900/60 p-2"
                >
                  {track.thumbnail_url ? (
                    <img
                      src={track.thumbnail_url}
                      alt={track.title}
                      className="h-11 w-11 rounded-xl object-cover shrink-0 bg-zinc-800"
                    />
                  ) : (
                    <div className="h-11 w-11 rounded-xl bg-zinc-800 flex items-center justify-center shrink-0">
                      <Music2 className="w-4 h-4 text-zinc-500" />
                    </div>
                  )}
                  <div className="min-w-0 flex-1">
                    <div className="text-sm font-medium text-white truncate">{track.title}</div>
                    <div className="text-xs text-zinc-400 truncate">
                      {track.artist}
                      {track.reason ? ` · ${track.reason}` : ""}
                    </div>
                  </div>
                  <button
                    onClick={() => handleAddSearchResult(track)}
                    disabled={addingId === track.track_id}
                    className="shrink-0 rounded-xl border border-white/10 bg-white/5 p-2 text-zinc-200 hover:bg-fuchsia-500 hover:border-fuchsia-500 hover:text-white transition"
                    title={t.addToQueueTitle}
                  >
                    {addingId === track.track_id ? (
                      <Loader2 className="w-4 h-4 animate-spin" />
                    ) : (
                      <Plus className="w-4 h-4" />
                    )}
                  </button>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* History Modal */}
      {historyOpen && (
        <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center bg-black/75 backdrop-blur-sm p-0 sm:p-4">
          <div className="w-full max-w-lg rounded-t-3xl sm:rounded-3xl border border-white/10 bg-zinc-900 p-5 max-h-[85vh] flex flex-col">
            <div className="flex items-center justify-between mb-4">
              <div className="flex items-center gap-2">
                <History className="w-5 h-5 text-fuchsia-400" />
                <h2 className="font-bold text-white">{t.partyHistory}</h2>
              </div>
              <div className="flex items-center gap-2">
                <a
                  href="/api/history/export?format=txt"
                  className="flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 px-2.5 py-1 text-xs text-zinc-300 hover:bg-white/10"
                >
                  <Download className="w-3.5 h-3.5" /> TXT
                </a>
                <a
                  href="/api/history/export?format=json"
                  className="flex items-center gap-1 rounded-xl border border-white/10 bg-white/5 px-2.5 py-1 text-xs text-zinc-300 hover:bg-white/10"
                >
                  <Download className="w-3.5 h-3.5" /> JSON
                </a>
                <button
                  onClick={() => setHistoryOpen(false)}
                  className="rounded-xl p-1.5 text-zinc-400 hover:bg-white/10 hover:text-white"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="overflow-y-auto space-y-2 flex-1 pr-1">
              {loadingHistory ? (
                <div className="py-10 text-center text-sm text-zinc-400">{t.loading}</div>
              ) : historyItems.length === 0 ? (
                <div className="py-10 text-center text-sm text-zinc-500">
                  {t.noPlayedTracksYet}
                </div>
              ) : (
                historyItems.map((h) => (
                  <div
                    key={h.id}
                    className="flex items-center gap-3 rounded-2xl border border-white/5 bg-zinc-950/60 p-2.5"
                  >
                    {h.thumbnail_url ? (
                      <img
                        src={h.thumbnail_url}
                        alt={h.title}
                        className="h-10 w-10 rounded-xl object-cover shrink-0"
                      />
                    ) : (
                      <div className="h-10 w-10 rounded-xl bg-zinc-800 flex items-center justify-center shrink-0">
                        <Music2 className="w-4 h-4 text-zinc-500" />
                      </div>
                    )}
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-medium text-white truncate">{h.title}</div>
                      <div className="text-xs text-zinc-400 truncate">
                        {h.artist} · {h.requested_by_name}
                      </div>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
