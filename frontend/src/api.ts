import {
  AdminSettings,
  AppState,
  AudioSink,
  AuthMe,
  BluetoothDevice,
  HistoryItem,
  PlayerStatus,
  QrPayload,
  SearchTrack,
  TrackItem,
} from "./types";

const DEVICE_ID_KEY = "jukebox_device_id";
const GUEST_NAME_KEY = "jukebox_guest_name";

export function getDeviceId(): string {
  let id = localStorage.getItem(DEVICE_ID_KEY);
  if (!id) {
    id =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `dev_${Math.random().toString(36).slice(2, 12)}`;
    localStorage.setItem(DEVICE_ID_KEY, id);
  }
  return id;
}

export function getSavedGuestName(): string {
  return localStorage.getItem(GUEST_NAME_KEY) || "";
}

export function saveGuestName(name: string): void {
  localStorage.setItem(GUEST_NAME_KEY, name.trim());
}

export function formatDuration(seconds: number): string {
  if (!seconds || seconds <= 0) return "0:00";
  const total = Math.floor(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  if (h > 0) {
    return `${h}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
  }
  return `${m}:${String(s).padStart(2, "0")}`;
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const isFormData = typeof FormData !== "undefined" && init?.body instanceof FormData;
  const headers: Record<string, string> = isFormData
    ? {}
    : { "Content-Type": "application/json" };

  const res = await fetch(url, {
    credentials: "same-origin",
    ...init,
    headers: {
      ...headers,
      ...(init?.headers as Record<string, string> | undefined),
    },
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.detail || `Ошибка сервера (${res.status})`);
  }
  return data as T;
}

export function fetchState(): Promise<AppState> {
  return requestJson<AppState>("/api/state");
}

export function fetchAuthMe(): Promise<AuthMe> {
  return requestJson<AuthMe>("/api/auth/me");
}

export function setupAdminPassword(password: string): Promise<{ ok: boolean }> {
  return requestJson<{ ok: boolean }>("/api/setup", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function loginAdmin(password: string): Promise<{ ok: boolean }> {
  return requestJson<{ ok: boolean }>("/api/admin/login", {
    method: "POST",
    body: JSON.stringify({ password }),
  });
}

export function logoutAdmin(): Promise<{ ok: boolean }> {
  return requestJson<{ ok: boolean }>("/api/admin/logout", {
    method: "POST",
  });
}

export function searchTracks(
  query: string,
  source: "ytmusic" | "youtube" | "soundcloud"
): Promise<{ items: SearchTrack[] }> {
  const params = new URLSearchParams({ q: query, source });
  return requestJson<{ items: SearchTrack[] }>(`/api/search?${params.toString()}`);
}

export function addTrackByUrl(
  url: string,
  guestName: string
): Promise<{ ok: boolean; upvoted?: boolean; message?: string; item: TrackItem }> {
  return requestJson("/api/queue", {
    method: "POST",
    body: JSON.stringify({
      url,
      device_id: getDeviceId(),
      guest_name: guestName.trim() || "Гость",
    }),
  });
}

export function addSearchTrack(
  track: SearchTrack,
  guestName: string
): Promise<{ ok: boolean; upvoted?: boolean; message?: string; item: TrackItem }> {
  return requestJson("/api/queue", {
    method: "POST",
    body: JSON.stringify({
      source: track.source,
      track_id: track.track_id,
      url: track.url,
      title: track.title,
      artist: track.artist,
      duration_sec: track.duration_sec,
      thumbnail_url: track.thumbnail_url,
      device_id: getDeviceId(),
      guest_name: guestName.trim() || "Гость",
    }),
  });
}

export function toggleVoteTrack(
  itemId: number
): Promise<{ ok: boolean; voted: boolean; votes_count: number }> {
  return requestJson(`/api/queue/${itemId}/vote`, {
    method: "POST",
    body: JSON.stringify({ device_id: getDeviceId() }),
  });
}

export function fetchRecommendations(
  refresh = false
): Promise<{ mode: string; items: SearchTrack[] }> {
  return requestJson(`/api/recommendations?refresh=${refresh ? "true" : "false"}`);
}

export function fetchHistory(limit = 100): Promise<{ items: HistoryItem[] }> {
  return requestJson(`/api/history?limit=${limit}`);
}

export function fetchQrData(): Promise<QrPayload> {
  return requestJson<QrPayload>("/api/qr");
}

export function guestSetVolume(volume: number): Promise<{ ok: boolean; volume: number }> {
  return requestJson("/api/player/volume", {
    method: "POST",
    body: JSON.stringify({ volume }),
  });
}

// --- Admin ---
export function adminTogglePause(): Promise<{ ok: boolean; paused: boolean }> {
  return requestJson("/api/admin/player/toggle-pause", { method: "POST" });
}

export function adminSkipTrack(): Promise<{ ok: boolean }> {
  return requestJson("/api/admin/player/skip", { method: "POST" });
}

export function adminSetVolume(volume: number): Promise<{ ok: boolean; volume: number }> {
  return requestJson("/api/admin/player/volume", {
    method: "POST",
    body: JSON.stringify({ volume }),
  });
}

export function adminMoveQueueItem(
  itemId: number,
  direction: "up" | "down"
): Promise<{ ok: boolean }> {
  return requestJson(`/api/admin/queue/${itemId}/move`, {
    method: "POST",
    body: JSON.stringify({ direction }),
  });
}

export function adminRemoveQueueItem(itemId: number): Promise<{ ok: boolean }> {
  return requestJson(`/api/admin/queue/${itemId}`, { method: "DELETE" });
}

export function adminClearQueue(): Promise<{ ok: boolean }> {
  return requestJson("/api/admin/queue/clear", { method: "POST" });
}

export function adminGetSettings(): Promise<AdminSettings> {
  return requestJson<AdminSettings>("/api/admin/settings");
}

export function adminUpdateSettings(
  patch: Record<string, unknown>
): Promise<AdminSettings> {
  return requestJson<AdminSettings>("/api/admin/settings", {
    method: "PUT",
    body: JSON.stringify(patch),
  });
}

export function adminListBluetooth(): Promise<{
  scanning: boolean;
  devices: BluetoothDevice[];
}> {
  return requestJson("/api/admin/bluetooth/devices");
}

export function adminScanBluetooth(): Promise<{
  ok: boolean;
  started: boolean;
  scanning: boolean;
}> {
  return requestJson("/api/admin/bluetooth/scan", { method: "POST" });
}

export function adminConnectBluetooth(
  mac: string
): Promise<{ ok: boolean; device: BluetoothDevice }> {
  return requestJson("/api/admin/bluetooth/connect", {
    method: "POST",
    body: JSON.stringify({ mac }),
  });
}

export function adminDisconnectBluetooth(
  mac: string
): Promise<{ ok: boolean; device: BluetoothDevice }> {
  return requestJson("/api/admin/bluetooth/disconnect", {
    method: "POST",
    body: JSON.stringify({ mac }),
  });
}

export function adminListSinks(): Promise<{ sinks: AudioSink[] }> {
  return requestJson("/api/admin/audio/sinks");
}

export function adminSetSink(sinkId: number): Promise<{ ok: boolean; sinks: AudioSink[] }> {
  return requestJson("/api/admin/audio/sink", {
    method: "POST",
    body: JSON.stringify({ sink_id: sinkId }),
  });
}

export function adminMaintenanceStatus(): Promise<{
  ytdlp_version: string;
  cookies_present: boolean;
}> {
  return requestJson("/api/admin/maintenance/status");
}

export function adminUpdateYtdlp(): Promise<{ ok: boolean; output: string }> {
  return requestJson("/api/admin/maintenance/update-ytdlp", { method: "POST" });
}

export function adminUploadCookies(
  file: File
): Promise<{ ok: boolean; cookies_present: boolean }> {
  const fd = new FormData();
  fd.append("file", file);
  return requestJson("/api/admin/maintenance/cookies", {
    method: "POST",
    body: fd,
  });
}

export function adminDeleteCookies(): Promise<{ ok: boolean; cookies_present: boolean }> {
  return requestJson("/api/admin/maintenance/cookies", { method: "DELETE" });
}

export interface AgentKeyInfo {
  enabled: boolean;
  api_key: string | null;
  mcp_url: string;
  ws_url: string;
}

export function adminGetAgentKey(): Promise<AgentKeyInfo> {
  return requestJson("/api/admin/agent-key");
}

export function adminRotateAgentKey(): Promise<AgentKeyInfo & { ok: boolean }> {
  return requestJson("/api/admin/agent-key/rotate", { method: "POST" });
}

export function adminRevokeAgentKey(): Promise<{ ok: boolean; enabled: boolean; api_key: null }> {
  return requestJson("/api/admin/agent-key", { method: "DELETE" });
}

export function createStateSocket(handlers: {
  onState: (state: AppState) => void;
  onProgress: (player: PlayerStatus) => void;
  onStatusChange: (connected: boolean) => void;
}): () => void {
  let ws: WebSocket | null = null;
  let closed = false;
  let retryTimer: number | null = null;
  let pingTimer: number | null = null;

  const connect = () => {
    if (closed) return;
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    ws = new WebSocket(`${proto}//${window.location.host}/ws`);

    ws.onopen = () => {
      handlers.onStatusChange(true);
      pingTimer = window.setInterval(() => {
        if (ws && ws.readyState === WebSocket.OPEN) {
          ws.send("ping");
        }
      }, 25000);
    };

    ws.onmessage = (event) => {
      try {
        const msg = JSON.parse(event.data);
        if (msg.type === "state_update") {
          handlers.onState(msg.data as AppState);
        } else if (msg.type === "progress") {
          handlers.onProgress(msg.data as PlayerStatus);
        }
      } catch {
        // ignore malformed frames
      }
    };

    ws.onclose = () => {
      handlers.onStatusChange(false);
      if (pingTimer !== null) {
        clearInterval(pingTimer);
        pingTimer = null;
      }
      if (!closed) {
        retryTimer = window.setTimeout(connect, 2000);
      }
    };

    ws.onerror = () => {
      ws?.close();
    };
  };

  connect();

  return () => {
    closed = true;
    if (retryTimer !== null) clearTimeout(retryTimer);
    if (pingTimer !== null) clearInterval(pingTimer);
    ws?.close();
  };
}
