import { useEffect, useState } from "react";
import { ArrowLeft, Disc3, Moon, Music2 } from "lucide-react";
import { fetchQrData, formatDuration } from "../api";
import { getStrings, Lang } from "../i18n";
import { AppState, QrPayload } from "../types";

interface DisplayPageProps {
  lang: Lang;
  state: AppState | null;
  onNavigate: (path: string) => void;
}

export function DisplayPage({ lang, state, onNavigate }: DisplayPageProps) {
  const t = getStrings(lang);
  const [qr, setQr] = useState<QrPayload | null>(null);

  useEffect(() => {
    fetchQrData().then(setQr).catch(() => {});
  }, []);

  const current = state?.current_track ?? null;
  const player = state?.player;
  const upNext = (state?.queue ?? []).slice(0, 4);
  const duration = player?.duration_sec || current?.duration_sec || 0;
  const position = player?.position_sec || 0;
  const progressPct = duration > 0 ? Math.min(100, Math.round((position / duration) * 100)) : 0;

  return (
    <div className="relative min-h-screen overflow-hidden bg-zinc-950 text-white flex flex-col justify-between p-6 md:p-12">
      {current?.thumbnail_url ? (
        <div
          className="pointer-events-none fixed inset-0 scale-115 opacity-45 blur-[48px] transition-all duration-1000"
          style={{
            backgroundImage: `url(${current.thumbnail_url})`,
            backgroundSize: "cover",
            backgroundPosition: "center",
          }}
        />
      ) : (
        <div className="pointer-events-none fixed inset-0 bg-[radial-gradient(circle_at_top_left,_rgba(192,38,211,0.22),_transparent_55%)]" />
      )}
      <div className="pointer-events-none fixed inset-0 bg-gradient-to-t from-zinc-950/90 via-zinc-950/65 to-zinc-950/50" />

      {/* Top bar */}
      <div className="relative z-10 flex items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="h-11 w-11 rounded-2xl bg-gradient-to-br from-fuchsia-500 to-violet-600 flex items-center justify-center shadow-lg">
            <Disc3
              className={`w-6 h-6 ${player?.is_playing && !player?.paused ? "animate-spin" : ""}`}
              style={{ animationDuration: "6s" }}
            />
          </div>
          <span className="text-2xl font-bold tracking-tight">Jukebox Party</span>
          {state?.quiet_hours_active && (
            <span className="flex items-center gap-1.5 rounded-full bg-indigo-500/20 border border-indigo-400/30 px-3 py-1 text-xs font-medium text-indigo-200">
              <Moon className="w-3.5 h-3.5" />
              {t.quietHoursBadge(state.settings.quiet_hours_volume)}
            </span>
          )}
        </div>

        <button
          onClick={() => onNavigate("/")}
          className="flex items-center gap-1.5 rounded-full border border-white/10 bg-white/5 px-4 py-2 text-xs text-zinc-300 hover:bg-white/10 transition"
        >
          <ArrowLeft className="w-3.5 h-3.5" /> {t.guestScreen}
        </button>
      </div>

      {/* Main Stage */}
      <div className="relative z-10 grid gap-8 lg:grid-cols-[1fr_auto] items-end my-auto py-8">
        <div className="space-y-8 min-w-0">
          {current ? (
            <div className="flex flex-col sm:flex-row items-start sm:items-center gap-6 md:gap-8">
              {current.thumbnail_url ? (
                <img
                  src={current.thumbnail_url}
                  alt={current.title}
                  className="h-44 w-44 md:h-56 md:w-56 rounded-3xl object-cover shadow-2xl border border-white/10 shrink-0"
                />
              ) : (
                <div className="h-44 w-44 md:h-56 md:w-56 rounded-3xl bg-zinc-800 flex items-center justify-center shrink-0">
                  <Music2 className="w-16 h-16 text-zinc-500" />
                </div>
              )}

              <div className="min-w-0 flex-1 space-y-3">
                <div className="text-sm font-semibold uppercase tracking-widest text-fuchsia-400">
                  {player?.paused ? t.paused : t.nowPlaying}
                </div>
                <h1 className="text-3xl md:text-5xl font-extrabold tracking-tight leading-tight line-clamp-2">
                  {current.title}
                </h1>
                <p className="text-xl md:text-2xl text-zinc-300 truncate">{current.artist}</p>
                <p className="text-sm text-zinc-400">
                  {t.requestedBy}{" "}
                  <span className="text-white font-medium">{current.requested_by_name}</span>
                </p>

                <div className="pt-2 space-y-2 max-w-xl">
                  <div className="h-2.5 w-full overflow-hidden rounded-full bg-white/15">
                    <div
                      className="h-full rounded-full bg-gradient-to-r from-fuchsia-500 to-violet-400 transition-all duration-500"
                      style={{ width: `${progressPct}%` }}
                    />
                  </div>
                  <div className="flex justify-between text-xs text-zinc-400 tabular-nums">
                    <span>{formatDuration(position)}</span>
                    <span>{formatDuration(duration)}</span>
                  </div>
                </div>
              </div>
            </div>
          ) : (
            <div className="py-12">
              <h1 className="text-3xl md:text-5xl font-bold text-white/90">
                {t.startFirstTrack}
              </h1>
              <p className="text-lg text-zinc-400 mt-2">{t.scanQrHint}</p>
            </div>
          )}

          {/* Up Next */}
          {upNext.length > 0 && (
            <div className="space-y-3 max-w-2xl">
              <div className="text-xs font-semibold uppercase tracking-widest text-zinc-400">
                {t.upNext}
              </div>
              <div className="grid gap-2 sm:grid-cols-2">
                {upNext.map((item, idx) => (
                  <div
                    key={item.id}
                    className="flex items-center gap-3 rounded-2xl border border-white/10 bg-white/[0.06] backdrop-blur-md p-2.5"
                  >
                    <span className="w-5 text-center text-xs font-bold text-fuchsia-400">
                      {idx + 1}
                    </span>
                    <div className="min-w-0 flex-1">
                      <div className="text-sm font-semibold truncate">{item.title}</div>
                      <div className="text-xs text-zinc-400 truncate">
                        {item.artist} · {item.requested_by_name}
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* QR Card */}
        {qr && (
          <div className="rounded-3xl bg-white text-zinc-900 p-4 shadow-2xl flex flex-col items-center justify-center shrink-0 self-end">
            <div
              className="w-64 h-64 sm:w-72 sm:h-72 lg:w-96 lg:h-96 flex items-center justify-center [&>svg]:w-full [&>svg]:h-full [&>svg]:block"
              dangerouslySetInnerHTML={{ __html: qr.guest_qr_svg }}
            />
            <div className="mt-3 text-base font-bold text-center leading-tight">
              {t.orderSong}
            </div>
            <div className="text-xs text-zinc-600 text-center break-all mt-0.5">
              {qr.guest_url}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
