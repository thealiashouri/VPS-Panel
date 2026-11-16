import { FormEvent, useState } from "react";
import { KeyRound, LockKeyhole, ShieldCheck, UserRound } from "lucide-react";
import { api, Me, setCsrfToken } from "../lib/api";
import { errorMessage } from "../lib/format";
import { Alert, Button, Field, Input } from "../components/ui";

export default function Login({ onAuthenticated }: { onAuthenticated: (me: Me) => void }) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setError("");
    setLoading(true);
    try {
      const me = await api.post<Me>("/auth/login", {
        username: username.trim(),
        password,
        totp_code: totp.trim() || null,
      });
      setCsrfToken(me.csrf_token);
      onAuthenticated(me);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="grid min-h-screen lg:grid-cols-[1.1fr_1fr]">
      <div className="relative hidden flex-col justify-between overflow-hidden bg-[#070c17] p-10 text-white lg:flex">
        <div className="absolute inset-0 bg-[radial-gradient(700px_400px_at_20%_10%,rgba(70,97,242,0.35),transparent_65%)]" />
        <div className="absolute inset-0 bg-[radial-gradient(600px_300px_at_90%_90%,rgba(16,185,129,0.18),transparent_60%)]" />
        <div className="relative">
          <div className="flex items-center gap-3">
            <div className="grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-700 shadow-xl shadow-brand-900/40">
              <ShieldCheck size={22} />
            </div>
            <div>
              <p className="text-lg font-semibold">VPS Panel</p>
              <p className="text-xs text-slate-400">Self-hosted hosting control panel</p>
            </div>
          </div>
        </div>
        <div className="relative max-w-lg space-y-6">
          <h1 className="text-4xl font-semibold leading-tight tracking-tight">
            Run your server like a platform, not a terminal.
          </h1>
          <p className="text-sm leading-relaxed text-slate-300">
            Websites, domains, TLS, databases, backups and monitoring in one auditable control plane.
            Built with an allowlisted privileged-operation layer, MFA and encrypted, verified backups.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            {[
              ["Isolated sites", "Per-site system users and PHP-FPM pools"],
              ["Verified backups", "AES-256-GCM with integrity checks"],
              ["Let's Encrypt", "DNS prerequisites checked before issuance"],
              ["Audit trail", "Every administrative action recorded"],
            ].map(([title, text]) => (
              <div key={title} className="rounded-xl border border-white/10 bg-white/[0.03] p-3">
                <p className="text-xs font-semibold text-white">{title}</p>
                <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{text}</p>
              </div>
            ))}
          </div>
        </div>
        <p className="relative text-[11px] text-slate-500">Linux · FastAPI · React · Nginx · systemd</p>
      </div>

      <div className="flex items-center justify-center px-5 py-12">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <div className="mb-4 grid h-11 w-11 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-brand-700 text-white">
              <ShieldCheck size={22} />
            </div>
            <h1 className="text-xl font-semibold text-slate-900 dark:text-white">VPS Panel</h1>
          </div>
          <h2 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">Sign in</h2>
          <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">
            Use your panel credentials. Administrators can enforce TOTP after signing in.
          </p>
          <form onSubmit={submit} className="mt-7 space-y-4">
            {error ? <Alert tone="red">{error}</Alert> : null}
            <Field label="Username or email">
              <div className="relative">
                <UserRound size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <Input
                  value={username}
                  onChange={(event) => setUsername(event.target.value)}
                  autoComplete="username"
                  required
                  autoFocus
                  className="pl-9"
                  placeholder="admin"
                />
              </div>
            </Field>
            <Field label="Password">
              <div className="relative">
                <LockKeyhole size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <Input
                  type="password"
                  value={password}
                  onChange={(event) => setPassword(event.target.value)}
                  autoComplete="current-password"
                  required
                  className="pl-9"
                  placeholder="••••••••••••"
                />
              </div>
            </Field>
            <Field label="Authenticator code" hint="Required only when multi-factor authentication is enabled.">
              <div className="relative">
                <KeyRound size={16} className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                <Input
                  value={totp}
                  onChange={(event) => setTotp(event.target.value.replace(/[^0-9]/g, "").slice(0, 6))}
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  className="pl-9 tracking-[0.3em]"
                  placeholder="000000"
                  maxLength={6}
                />
              </div>
            </Field>
            <Button type="submit" loading={loading} className="w-full">Sign in</Button>
          </form>
          <p className="mt-6 text-center text-[11px] leading-relaxed text-slate-400">
            Initial credentials are created by the installer and stored in
            <span className="mono"> /root/vpspanel-credentials.txt</span>.
          </p>
        </div>
      </div>
    </div>
  );
}
