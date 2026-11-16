export type Role = "admin" | "operator" | "user" | "viewer";

export interface User {
  id: number;
  username: string;
  email: string;
  role: Role;
  is_active: boolean;
  totp_enabled: boolean;
  last_login_at: string | null;
  created_at: string | null;
  websites?: number;
}

export interface Capabilities {
  platform: string;
  linux: boolean;
  root: boolean;
  nginx: boolean;
  certbot: boolean;
  systemd: boolean;
  composer: boolean;
  php: string | null;
  privileged_ready: boolean;
  notes: string[];
}

export interface PanelInfo {
  name: string;
  version: string;
  environment: string;
  capabilities: Capabilities;
}

export interface Me {
  user: User;
  csrf_token: string | null;
  panel: PanelInfo;
  auth_method: string;
  scopes: string[];
}

export interface Domain {
  id: number;
  website_id: number;
  name: string;
  kind: string;
  redirect_www: boolean;
  force_https: boolean;
  dns_status: string;
  dns_detail: string;
  last_checked_at: string | null;
  website?: string;
}

export interface CertificateSummary {
  id: number;
  provider: string;
  expires_at: string | null;
  status: string;
}

export interface Website {
  id: number;
  name: string;
  slug: string;
  primary_domain: string;
  document_root: string;
  owner_id: number | null;
  owner: string | null;
  runtime: "static" | "php" | "node" | "python";
  app_kind: string | null;
  php_version: string | null;
  app_port: number | null;
  status: "active" | "suspended";
  system_user: string | null;
  env_vars: Record<string, string>;
  nginx_extra: string;
  ssl_enabled: boolean;
  certificate: CertificateSummary | null;
  domains: Domain[];
  created_at: string | null;
}

export interface DatabaseRecord {
  id: number;
  name: string;
  engine: string;
  db_user: string;
  host: string;
  website_id: number | null;
  website: string | null;
  status: string;
  created_at: string | null;
}

export interface Certificate {
  id: number;
  website_id: number;
  website: string | null;
  domains: string[];
  provider: string;
  status: string;
  cert_path: string | null;
  key_path: string | null;
  issued_at: string | null;
  expires_at: string | null;
  last_error: string;
  created_at: string | null;
}

export interface Backup {
  id: number;
  kind: "site" | "database" | "panel";
  target_id: number | null;
  label: string;
  status: string;
  size_bytes: number;
  sha256: string | null;
  encrypted: boolean;
  remote: string;
  verified_at: string | null;
  error: string;
  created_at: string | null;
  downloadable: boolean;
}

export interface AuditEntry {
  id: number;
  username: string;
  action: string;
  target: string;
  detail: string;
  ip_address: string | null;
  success: boolean;
  created_at: string | null;
}

export interface SystemEvent {
  id: number;
  level: string;
  source: string;
  message: string;
  created_at: string | null;
}

export interface ServiceState {
  unit: string;
  available: boolean;
  reason?: string;
  active?: string;
  enabled?: string;
  running?: boolean;
}

export interface MetricSample {
  timestamp: string;
  cpu: number;
  memory: number;
  memory_used: number;
  memory_total: number;
  disk: number;
  disk_used: number;
  disk_total: number;
  swap: number;
  net_rx: number;
  net_tx: number;
  load1: number;
  load5: number;
  load15: number;
}

export interface Overview {
  hostname: string;
  os: { name: string; id: string; version: string };
  kernel: string;
  architecture: string;
  python: string;
  cpu: { percent: number; cores: number; physical: number | null; frequency_mhz: number | null; load: number[] };
  memory: { percent: number; used: number; total: number; swap_percent: number };
  disk: { percent: number; used: number; total: number; partitions: DiskPartition[] };
  network: { rx_rate: number; tx_rate: number; bytes_recv: number; bytes_sent: number };
  uptime_seconds: number;
  boot_time: string;
  public_ip: string | null;
  processes: number;
  platform_supported: boolean;
}

export interface DiskPartition {
  device: string;
  mountpoint: string;
  fstype: string;
  total: number;
  used: number;
  percent: number;
}

export interface DashboardData {
  server: Overview;
  metrics: MetricSample | null;
  counts: {
    websites: number;
    suspended_websites: number;
    domains: number;
    databases: number;
    certificates: number;
    certificates_expiring: number;
    verified_backups: number;
  };
  backup: { last_verified_at: string | null; label: string | null; schedule: string; retention: string };
  services: ServiceState[];
  recent_events: SystemEvent[];
  recent_activity: AuditEntry[];
  capabilities: Capabilities;
}

export interface FileEntry {
  name: string;
  path: string;
  is_dir: boolean;
  is_link: boolean;
  size: number;
  modified: string;
  permissions: string;
}

export interface FileListing {
  path: string;
  parent: string | null;
  entries: FileEntry[];
  usage: { bytes: number; files: number; disk_total: number; disk_free: number };
}

export interface Token {
  id: number;
  name: string;
  prefix: string;
  scopes: string[];
  created_at: string | null;
  expires_at: string | null;
  last_used_at: string | null;
  revoked: boolean;
}

export interface SecurityOverview {
  failed_logins_24h: number;
  locked_accounts: number;
  mfa_enabled_users: number;
  total_users: number;
  active_sessions: number;
  fail2ban: { available: boolean; installed?: boolean; status?: string; running?: boolean; reason?: string };
  firewall: { available: boolean; tool?: string; status?: string; reason?: string };
  ssh: { available: boolean; settings?: Record<string, string>; warnings?: string[]; reason?: string };
  capabilities: Capabilities;
  recommendations: { severity: string; title: string; detail: string }[];
  panel_hardening: Record<string, string>;
}

let csrfToken: string | null = null;

export function setCsrfToken(value: string | null) {
  csrfToken = value;
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
    this.name = "ApiError";
  }
}

type RequestOptions = { method?: string; body?: unknown; formData?: FormData; signal?: AbortSignal };

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const method = (options.method ?? "GET").toUpperCase();
  const headers = new Headers();
  let body: BodyInit | undefined;
  if (options.formData) {
    body = options.formData;
  } else if (options.body !== undefined) {
    headers.set("Content-Type", "application/json");
    body = JSON.stringify(options.body);
  }
  if (!["GET", "HEAD"].includes(method) && csrfToken) {
    headers.set("X-CSRF-Token", csrfToken);
  }
  const response = await fetch(`/api${path}`, {
    method,
    headers,
    body,
    credentials: "same-origin",
    signal: options.signal,
  });
  if (!response.ok) {
    let detail = response.statusText || `HTTP ${response.status}`;
    try {
      const payload = await response.json();
      if (typeof payload.detail === "string") detail = payload.detail;
      else if (Array.isArray(payload.detail)) {
        detail = payload.detail
          .map((item: { loc?: string[]; msg?: string }) => `${(item.loc ?? []).slice(1).join(".")}: ${item.msg ?? ""}`)
          .join("; ");
      } else if (payload.detail) detail = JSON.stringify(payload.detail);
    } catch {
      /* response had no JSON body */
    }
    if (response.status === 401 && !path.startsWith("/auth/login") && !path.startsWith("/auth/me")) {
      window.dispatchEvent(new CustomEvent("panel:unauthorized"));
    }
    throw new ApiError(response.status, detail);
  }
  if (response.status === 204) return undefined as T;
  const text = await response.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

export const api = {
  get: <T,>(path: string) => request<T>(path),
  post: <T,>(path: string, body?: unknown) => request<T>(path, { method: "POST", body }),
  put: <T,>(path: string, body?: unknown) => request<T>(path, { method: "PUT", body }),
  patch: <T,>(path: string, body?: unknown) => request<T>(path, { method: "PATCH", body }),
  del: <T,>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T,>(path: string, formData: FormData) => request<T>(path, { method: "POST", formData }),
  download: async (path: string, filename: string) => {
    const response = await fetch(`/api${path}`, { credentials: "same-origin" });
    if (!response.ok) throw new ApiError(response.status, "Download failed");
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  },
};
