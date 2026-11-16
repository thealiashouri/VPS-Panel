import { FormEvent, useCallback, useEffect, useState } from "react";
import { KeyRound, Lock, ShieldAlert, ShieldCheck, ShieldOff } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Input, Modal, Spinner } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Me, SecurityOverview } from "../lib/api";
import { dateTime, errorMessage, relative } from "../lib/format";

type SessionRow = { id: number; ip_address: string | null; user_agent: string | null; created_at: string | null; last_seen_at: string | null; expires_at: string | null; current: boolean };

export default function Security({ me }: { me: Me }) {
  const [overview, setOverview] = useState<SecurityOverview | null>(null);
  const [sessions, setSessions] = useState<SessionRow[]>([]);
  const [error, setError] = useState("");
  const [totpOpen, setTotpOpen] = useState(false);
  const [disableOpen, setDisableOpen] = useState(false);
  const [enabled, setEnabled] = useState(me.user.totp_enabled);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      const [data, sessionData] = await Promise.all([
        api.get<SecurityOverview>("/security/overview"),
        api.get<SessionRow[]>("/auth/sessions"),
      ]);
      setOverview(data);
      setSessions(sessionData);
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function revoke(session: SessionRow) {
    if (!(await confirm({ title: "Revoke this session?", message: "The browser using this session will be signed out immediately.", confirmLabel: "Revoke session", tone: "danger" }))) return;
    try {
      await api.del(`/auth/sessions/${session.id}`);
      toast("Session revoked");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Security Center"
        subtitle="Authentication posture, brute-force protection, firewall and SSH findings, plus per-account MFA and sessions."
        actions={<Badge tone={enabled ? "green" : "amber"}>{enabled ? "MFA enabled" : "MFA not enabled"}</Badge>}
      />
      {error ? <Alert tone="red">{error}</Alert> : null}
      {!overview ? (
        <Spinner />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-5">
            {[
              ["Failed logins (24h)", String(overview.failed_logins_24h)],
              ["Locked accounts", String(overview.locked_accounts)],
              ["MFA users", `${overview.mfa_enabled_users}/${overview.total_users}`],
              ["Active sessions", String(overview.active_sessions)],
              ["Panel privileged", overview.capabilities.privileged_ready ? "enabled" : "disabled"],
            ].map(([label, value]) => (
              <div key={label} className="panel p-4">
                <p className="text-[11px] uppercase tracking-wide text-slate-500 dark:text-slate-400">{label}</p>
                <p className="mt-1 text-lg font-semibold text-slate-900 dark:text-white">{value}</p>
              </div>
            ))}
          </div>

          <div className="grid gap-4 lg:grid-cols-3">
            <div className="panel p-5">
              <div className="flex items-center gap-2">
                <Lock size={16} className="text-slate-500" />
                <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Multi-factor authentication</h3>
              </div>
              <p className="mt-2 text-xs leading-relaxed text-slate-500 dark:text-slate-400">
                TOTP codes are verified with a ±30 second window. The shared secret is encrypted at rest with the panel key.
              </p>
              <div className="mt-3 flex gap-2">
                {enabled ? (
                  <Button variant="secondary" onClick={() => setDisableOpen(true)}><ShieldOff size={14} /> Disable MFA</Button>
                ) : (
                  <Button onClick={() => setTotpOpen(true)}><KeyRound size={14} /> Enable MFA</Button>
                )}
              </div>
            </div>

            <div className="panel p-5">
              <div className="flex items-center gap-2">
                <ShieldAlert size={16} className="text-slate-500" />
                <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Fail2ban</h3>
                <Badge tone={overview.fail2ban.available ? "green" : "slate"}>{overview.fail2ban.available ? "installed" : "unavailable"}</Badge>
              </div>
              <p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
                {overview.fail2ban.status ?? overview.fail2ban.reason ?? "No status available."}
              </p>
            </div>

            <div className="panel p-5">
              <div className="flex items-center gap-2">
                <ShieldCheck size={16} className="text-slate-500" />
                <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Firewall · {overview.firewall.tool ?? "none"}</h3>
                <Badge tone={overview.firewall.available ? "green" : "amber"}>{overview.firewall.available ? "active" : "not detected"}</Badge>
              </div>
              <p className="mt-2 line-clamp-6 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">
                {overview.firewall.status ?? overview.firewall.reason ?? "No firewall frontend detected."}
              </p>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="panel">
              <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Recommendations</h3></div>
              <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                {overview.recommendations.length === 0 ? (
                  <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">No outstanding recommendations.</p>
                ) : (
                  overview.recommendations.map((item) => (
                    <div key={item.title + item.detail} className="px-5 py-3">
                      <div className="flex items-center gap-2">
                        <Badge tone={item.severity === "high" ? "red" : item.severity === "medium" ? "amber" : "slate"}>{item.severity}</Badge>
                        <p className="text-xs font-medium text-slate-800 dark:text-slate-200">{item.title}</p>
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400">{item.detail}</p>
                    </div>
                  ))
                )}
              </div>
            </div>

            <div className="panel">
              <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">SSH configuration</h3></div>
              <div className="p-4">
                {overview.ssh.available ? (
                  <>
                    <CodeBlock>{Object.entries(overview.ssh.settings ?? {}).map(([key, value]) => `${key} ${value}`).join("\n") || "No explicit directives found."}</CodeBlock>
                    {overview.ssh.warnings?.length ? (
                      <ul className="mt-3 space-y-1 text-[11px] text-amber-700 dark:text-amber-300">
                        {overview.ssh.warnings.map((warning) => <li key={warning}>• {warning}</li>)}
                      </ul>
                    ) : null}
                  </>
                ) : (
                  <p className="text-sm text-slate-500 dark:text-slate-400">{overview.ssh.reason ?? "SSH configuration is only readable on Linux."}</p>
                )}
              </div>
            </div>
          </div>

          <div className="grid gap-4 lg:grid-cols-2">
            <div className="panel">
              <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Your sessions</h3></div>
              <div className="divide-y divide-slate-100 dark:divide-white/[0.05]">
                {sessions.map((session) => (
                  <div key={session.id} className="flex items-start justify-between gap-3 px-5 py-3">
                    <div className="min-w-0">
                      <p className="truncate text-xs font-medium text-slate-800 dark:text-slate-200">
                        {session.ip_address ?? "unknown IP"} {session.current ? <Badge tone="green">current</Badge> : null}
                      </p>
                      <p className="truncate text-[10px] text-slate-500 dark:text-slate-400">{session.user_agent ?? "unknown client"}</p>
                      <p className="text-[10px] text-slate-400">seen {relative(session.last_seen_at)} · expires {dateTime(session.expires_at)}</p>
                    </div>
                    {!session.current ? (
                      <Button size="sm" variant="ghost" onClick={() => void revoke(session)}>Revoke</Button>
                    ) : null}
                  </div>
                ))}
              </div>
            </div>

            <div className="panel">
              <div className="panel-header"><h3 className="text-sm font-semibold text-slate-900 dark:text-white">Panel hardening</h3></div>
              <div className="space-y-2 p-4">
                {Object.entries(overview.panel_hardening).map(([key, value]) => (
                  <div key={key} className="flex items-start gap-2 text-[11px]">
                    <ShieldCheck size={13} className="mt-0.5 shrink-0 text-emerald-500" />
                    <div>
                      <p className="font-medium capitalize text-slate-700 dark:text-slate-200">{key.replace(/_/g, " ")}</p>
                      <p className="text-slate-500 dark:text-slate-400">{value}</p>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}

      <MfaSetupModal
        open={totpOpen}
        onClose={() => setTotpOpen(false)}
        onEnabled={async () => { setTotpOpen(false); setEnabled(true); toast("MFA enabled"); await load(); }}
      />
      <MfaDisableModal
        open={disableOpen}
        onClose={() => setDisableOpen(false)}
        onDisabled={async () => { setDisableOpen(false); setEnabled(false); toast("MFA disabled"); await load(); }}
      />
    </div>
  );
}

function MfaSetupModal({ open, onClose, onEnabled }: { open: boolean; onClose: () => void; onEnabled: () => Promise<void> }) {
  const [secret, setSecret] = useState("");
  const [uri, setUri] = useState("");
  const [code, setCode] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) {
      setSecret("");
      setUri("");
      setCode("");
      setPassword("");
      setError("");
      return;
    }
    api.post<{ secret: string; otpauth_uri: string }>("/auth/totp/setup")
      .then((data) => { setSecret(data.secret); setUri(data.otpauth_uri); })
      .catch((err) => setError(errorMessage(err)));
  }, [open]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/auth/totp/enable", { code: code.trim(), password });
      await onEnabled();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Enable TOTP" description="Add the account to an authenticator app, then confirm a code to activate MFA." size="md">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <div>
          <p className="label">Enrollment secret</p>
          <CodeBlock>{secret || "Generating…"}</CodeBlock>
        </div>
        <div>
          <p className="label">otpauth URI</p>
          <CodeBlock>{uri || "Generating…"}</CodeBlock>
        </div>
        <Field label="Authenticator code">
          <Input value={code} onChange={(event) => setCode(event.target.value.replace(/[^0-9]/g, "").slice(0, 6))} inputMode="numeric" className="tracking-[0.3em]" placeholder="000000" required />
        </Field>
        <Field label="Confirm your password">
          <Input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required autoComplete="current-password" />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy} disabled={!secret || code.length < 6 || !password}>Enable MFA</Button>
        </div>
      </form>
    </Modal>
  );
}

function MfaDisableModal({ open, onClose, onDisabled }: { open: boolean; onClose: () => void; onDisabled: () => Promise<void> }) {
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post("/auth/totp/disable", { password });
      setPassword("");
      await onDisabled();
    } catch (err) {
      setError(errorMessage(err));
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Disable TOTP" description="Confirm your password to remove the second factor." size="sm">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <Field label="Password">
          <Input type="password" value={password} onChange={(event) => setPassword(event.target.value)} required autoComplete="current-password" />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button variant="danger" type="submit" loading={busy}>Disable MFA</Button>
        </div>
      </form>
    </Modal>
  );
}
