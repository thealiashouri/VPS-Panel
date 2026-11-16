import { FormEvent, useCallback, useEffect, useState } from "react";
import { BookOpen, Copy, KeyRound, RefreshCw, Trash2 } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Input, Spinner } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Me, Token } from "../lib/api";
import { dateTime, errorMessage } from "../lib/format";

type PanelSettings = {
  name: string;
  version: string;
  environment: string;
  public_url: string;
  session_hours: number;
  data_dir: string;
  database: string;
  backup_schedule: string;
  backup_retention: string;
  remote_storage: { type?: string };
  capabilities: Me["panel"]["capabilities"];
  limits: { upload_mb: number; editor_kb: number };
};

export default function Settings({ me, onSessionRefresh }: { me: Me; onSessionRefresh: () => Promise<void> }) {
  const [settings, setSettings] = useState<PanelSettings | null>(null);
  const [tokens, setTokens] = useState<Token[]>([]);
  const [publicUrl, setPublicUrl] = useState("");
  const [sessionHours, setSessionHours] = useState("12");
  const [tokenName, setTokenName] = useState("");
  const [scope, setScope] = useState<"read" | "write">("read");
  const [expires, setExpires] = useState("90");
  const [newToken, setNewToken] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();
  const confirm = useConfirm();
  const canAdmin = me.user.role === "admin";

  const load = useCallback(async () => {
    try {
      const [data, tokenData] = await Promise.all([api.get<PanelSettings>("/settings"), api.get<Token[]>("/tokens")]);
      setSettings(data);
      setTokens(tokenData);
      setPublicUrl(data.public_url);
      setSessionHours(String(data.session_hours));
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function save(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.put("/settings", { public_url: publicUrl, session_hours: Number(sessionHours) });
      toast("Panel settings saved");
      await load();
      await onSessionRefresh();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function createToken(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const response = await api.post<{ token: string }>("/tokens", {
        name: tokenName,
        scopes: scope === "write" ? ["read", "write"] : ["read"],
        expires_in_days: expires ? Number(expires) : null,
      });
      setNewToken(response.token);
      setTokenName("");
      toast("API token created — copy it now");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function revoke(token: Token) {
    if (!(await confirm({ title: `Revoke ${token.name}?`, message: "Requests using this token will immediately receive 401.", confirmLabel: "Revoke token", tone: "danger" }))) return;
    try {
      await api.del(`/tokens/${token.id}`);
      toast("Token revoked");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  if (!settings) {
    return error ? <Alert tone="red">{error}</Alert> : <Spinner />;
  }

  return (
    <div className="space-y-4">
      <PageHeader title="Settings" subtitle="Panel-level configuration, API access and environment capabilities." actions={<Badge tone="blue">{settings.version} · {settings.environment}</Badge>} />
      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="panel p-5">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Panel</h3>
          <form onSubmit={save} className="mt-4 space-y-4">
            <Field label="Public panel URL" hint="Used in documentation and e-mail links; Nginx serves the panel at this hostname.">
              <Input value={publicUrl} onChange={(event) => setPublicUrl(event.target.value)} placeholder="https://panel.example.com" disabled={!canAdmin} />
            </Field>
            <Field label="Session lifetime (hours)" hint="Changes apply to new sessions.">
              <Input type="number" min={1} max={168} value={sessionHours} onChange={(event) => setSessionHours(event.target.value)} disabled={!canAdmin} />
            </Field>
            <div className="grid gap-2 rounded-lg border border-slate-200 p-3 text-[11px] text-slate-500 dark:border-white/[0.07] dark:text-slate-400 sm:grid-cols-2">
              <p>Data directory: <span className="mono">{settings.data_dir}</span></p>
              <p>Panel database: {settings.database}</p>
              <p>Backup schedule: {settings.backup_schedule} · retain {settings.backup_retention}</p>
              <p>Remote storage: {settings.remote_storage.type ?? "local"}</p>
              <p>Upload limit: {settings.limits.upload_mb} MB</p>
              <p>Editor limit: {settings.limits.editor_kb} KB</p>
            </div>
            {canAdmin ? <Button type="submit" loading={busy}>Save settings</Button> : <Alert tone="amber">Only administrators may change panel settings.</Alert>}
          </form>
        </div>

        <div className="panel p-5">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Environment</h3>
          <div className="mt-3 space-y-1.5 text-[11px]">
            {Object.entries(settings.capabilities).filter(([key]) => key !== "notes").map(([key, value]) => (
              <div key={key} className="flex items-center justify-between gap-2 border-b border-slate-100 py-1.5 last:border-0 dark:border-white/[0.05]">
                <span className="capitalize text-slate-500 dark:text-slate-400">{key.replace(/_/g, " ")}</span>
                <span className="text-slate-800 dark:text-slate-200">
                  {typeof value === "boolean" ? <Badge tone={value ? "green" : "slate"}>{value ? "yes" : "no"}</Badge> : String(value ?? "—")}
                </span>
              </div>
            ))}
          </div>
          {settings.capabilities.notes.length ? (
            <Alert tone="amber">{settings.capabilities.notes.join(" ")}</Alert>
          ) : null}
          <div className="mt-4 flex flex-wrap gap-2">
            <a href="/api/docs" target="_blank" rel="noreferrer">
              <Button variant="secondary"><BookOpen size={14} /> OpenAPI docs</Button>
            </a>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Reload</Button>
          </div>
        </div>
      </div>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="panel p-5">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">API tokens</h3>
          <p className="mt-1 text-xs text-slate-500 dark:text-slate-400">Bearer tokens are hashed at rest, scoped and optionally expiring. Write tokens can perform any action your role allows.</p>
          <form onSubmit={createToken} className="mt-4 space-y-3">
            <div className="grid gap-3 sm:grid-cols-2">
              <Field label="Token name"><Input value={tokenName} onChange={(event) => setTokenName(event.target.value)} placeholder="deploy-bot" required /></Field>
              <Field label="Scope">
                <select className="input" value={scope} onChange={(event) => setScope(event.target.value as "read" | "write")}>
                  <option value="read">read</option>
                  <option value="write">read + write</option>
                </select>
              </Field>
            </div>
            <Field label="Expires in days" hint="Empty means no expiry."><Input type="number" min={1} value={expires} onChange={(event) => setExpires(event.target.value)} /></Field>
            <Button type="submit" loading={busy}><KeyRound size={14} /> Create token</Button>
          </form>

          {newToken ? (
            <div className="mt-4 space-y-2">
              <Alert tone="amber">Copy this token now. It cannot be retrieved again.</Alert>
              <CodeBlock>{newToken}</CodeBlock>
              <Button variant="secondary" size="sm" onClick={() => { void navigator.clipboard.writeText(newToken); toast("Token copied"); }}>
                <Copy size={13} /> Copy
              </Button>
            </div>
          ) : null}

          <div className="mt-4 divide-y divide-slate-100 dark:divide-white/[0.05]">
            {tokens.length === 0 ? <p className="py-3 text-xs text-slate-500 dark:text-slate-400">No API tokens yet.</p> : null}
            {tokens.map((token) => (
              <div key={token.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <p className="truncate text-xs font-medium text-slate-800 dark:text-slate-200">{token.name} {token.revoked ? <Badge tone="red">revoked</Badge> : null}</p>
                  <p className="mono text-[10px] text-slate-500 dark:text-slate-400">{token.prefix}… · {token.scopes.join("+")} · expires {token.expires_at ? dateTime(token.expires_at) : "never"}</p>
                </div>
                {!token.revoked ? (
                  <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" onClick={() => void revoke(token)} title="Revoke"><Trash2 size={14} /></button>
                ) : null}
              </div>
            ))}
          </div>
        </div>

        <div className="panel p-5">
          <div className="flex items-center gap-2"><BookOpen size={16} className="text-slate-500" /><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Documentation</h3></div>
          <div className="mt-3 space-y-2 text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            <p>Repository documentation covers installation, upgrades, security, backup/restore and troubleshooting.</p>
            <ul className="space-y-1.5">
              {["README.md — overview and quick start", "INSTALLATION.md — one-command install and requirements", "UPGRADE.md — release upgrades and rollback", "SECURITY.md — threat model and hardening", "BACKUP-RESTORE.md — disaster recovery", "TROUBLESHOOTING.md — failure recovery"].map((item) => (
                <li key={item} className="flex gap-2"><span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-400" />{item}</li>
              ))}
            </ul>
            <p className="text-[11px] text-slate-500 dark:text-slate-400">The REST API is documented interactively at <span className="mono">/api/docs</span>.</p>
          </div>
        </div>
      </div>
    </div>
  );
}
