export interface TrackItem {
  id: number;
  source: string;
  track_id: string;
  url: string;
  title: string;
  artist: string;
  duration_sec: number;
  thumbnail_url: string;
  requested_by_device_id: string;
  requested_by_name: string;
  status: "queued" | "downloading" | "ready" | "playing";
  position: number;
  votes_count: number;
  created_at: string;
}

export interface SearchTrack {
  source: string;
  track_id: string;
  url: string;
  title: string;
  artist: string;
  duration_sec: number;
  thumbnail_url: string;
  reason?: string;
}

export interface PublicSettings {
  language: "ru" | "en";
  fair_queue: boolean;
  voting_enabled: boolean;
  auto_dj: boolean;
  guest_volume_control: boolean;
  quiet_hours_enabled: boolean;
  quiet_hours_start: string;
  quiet_hours_end: string;
  quiet_hours_volume: number;
  max_tracks_per_guest: number;
  max_duration_sec: number;
  repeat_cooldown_min: number;
  ai_enabled: boolean;
}

export interface AdminSettings extends PublicSettings {
  ai_base_url: string;
  ai_model: string;
  ai_api_key_set: boolean;
  wifi_ssid: string;
  wifi_password: string;
  wifi_security: string;
}

export interface PlayerStatus {
  connected: boolean;
  is_playing: boolean;
  paused: boolean;
  position_sec: number;
  duration_sec: number;
  volume: number;
}

export interface AppState {
  needs_setup: boolean;
  current_track: TrackItem | null;
  queue: TrackItem[];
  player: PlayerStatus;
  history_count: number;
  settings: PublicSettings;
  quiet_hours_active: boolean;
}

export interface AuthMe {
  needs_setup: boolean;
  is_admin: boolean;
}

export interface HistoryItem {
  id: number;
  source: string;
  track_id: string;
  url: string;
  title: string;
  artist: string;
  duration_sec: number;
  thumbnail_url: string;
  requested_by_name: string;
  played_at: string;
  auto_dj: boolean;
}

export interface BluetoothDevice {
  mac: string;
  name: string;
  paired: boolean;
  trusted: boolean;
  connected: boolean;
  icon: string;
}

export interface AudioSink {
  id: number;
  name: string;
  is_default: boolean;
  volume: number | null;
}

export interface QrPayload {
  guest_url: string;
  guest_qr_svg: string;
  wifi_ssid: string;
  wifi_qr_svg: string | null;
}
