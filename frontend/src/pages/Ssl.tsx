import { FormEvent, useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldCheck, ShieldOff, Upload } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, Field, Input, Modal, Select, Spinner, Table, Textarea } from "../components/ui";
import { useConfirm, useToast } from "../components/feedback";
import { api, Certificate, Website } from "../lib/api";
import { dateOnly, daysUntil, errorMessage } from "../lib/format";

type Prerequisites = {
  checks: { domain: string; status: string; detail: string; addresses: string[]; expected_ip: string | null }[];
  server_ip: string | null;
  certbot: boolean;
  linux: boolean;
  note: string;
};

export default function Ssl() {
  const [certificates, setCertificates] = useState<Certificate[]>([]);
  const [sites, setSites] = useState<Website[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [siteId, setSiteId] = useState("");
  const [email, setEmail] = useState("");
  const [checks, setChecks] = useState<Prerequisites | null>(null);
  const [issueOpen, setIssueOpen] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(async () => {
    try {
      const [certs, websiteData] = await Promise.all([api.get<Certificate[]>("/certificates"), api.get<Website[]>("/websites")]);
      setCertificates(certs);
      setSites(websiteData);
      setSiteId((current) => current || String(websiteData[0]?.id ?? ""));
      setError("");
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  async function checkPrerequisites(id: string) {
    if (!id) return;
    try {
      setChecks(await api.get<Prerequisites>(`/websites/${id}/ssl/prerequisites`));
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function issue(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.post(`/websites/${siteId}/ssl/issue`, { email: email.trim(), allow_dns_mismatch: false });
      toast("Certificate issued and HTTPS enabled");
      setIssueOpen(false);
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  async function refresh(certificate: Certificate) {
    try {
      await api.post(`/certificates/${certificate.id}/refresh`);
      toast("Certificate status refreshed");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  async function revoke(certificate: Certificate) {
    if (!(await confirm({ title: "Revoke this certificate?", message: "The certificate is revoked and HTTPS is disabled when no other active certificate covers the site.", confirmLabel: "Revoke", tone: "danger" }))) return;
    try {
      await api.post(`/certificates/${certificate.id}/revoke`);
      toast("Certificate revoked");
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="SSL Certificates"
        subtitle="Let's Encrypt issuance validates DNS and HTTP prerequisites first. Wildcard certificates require a DNS-01 provider, which is a planned module."
        actions={
          <>
            <Button variant="secondary" onClick={() => void load()}><RefreshCw size={14} /> Refresh</Button>
            <Button variant="secondary" onClick={() => setManualOpen(true)}><Upload size={14} /> Import certificate</Button>
            <Button onClick={() => { setIssueOpen(true); void checkPrerequisites(siteId); }}><ShieldCheck size={15} /> Issue certificate</Button>
          </>
        }
      />

      {error ? <Alert tone="red">{error}</Alert> : null}

      <div className="panel">
        <div className="panel-header">
          <h3 className="text-sm font-semibold text-slate-900 dark:text-white">Certificates</h3>
          <span className="text-xs text-slate-500 dark:text-slate-400">{certificates.length}</span>
        </div>
        {loading ? (
          <Spinner />
        ) : certificates.length === 0 ? (
          <div className="px-6 py-12 text-center">
            <ShieldCheck className="mx-auto mb-2 text-slate-300 dark:text-slate-600" size={26} />
            <p className="text-sm font-medium text-slate-700 dark:text-slate-200">No certificates installed</p>
            <p className="mt-1 text-sm text-slate-500 dark:text-slate-400">Point DNS at this server, then issue a Let's Encrypt certificate or import a PEM pair.</p>
          </div>
        ) : (
          <Table
            head={
              <tr>
                <th className="px-5 py-2.5 font-medium">Website</th>
                <th className="px-3 py-2.5 font-medium">Domains</th>
                <th className="px-3 py-2.5 font-medium">Provider</th>
                <th className="px-3 py-2.5 font-medium">Expires</th>
                <th className="px-3 py-2.5 font-medium">Status</th>
                <th className="px-5 py-2.5 text-right font-medium">Actions</th>
              </tr>
            }
          >
            {certificates.map((certificate) => {
              const remaining = daysUntil(certificate.expires_at);
              return (
                <tr key={certificate.id} className="hover:bg-slate-50/80 dark:hover:bg-white/[0.02]">
                  <td className="px-5 py-3 text-xs font-medium text-slate-800 dark:text-slate-200">{certificate.website ?? "—"}</td>
                  <td className="px-3 py-3 text-[11px] text-slate-500 dark:text-slate-400">{certificate.domains.join(", ")}</td>
                  <td className="px-3 py-3"><Badge tone={certificate.provider === "letsencrypt" ? "blue" : "slate"}>{certificate.provider}</Badge></td>
                  <td className="px-3 py-3">
                    <p className="text-xs text-slate-600 dark:text-slate-300">{dateOnly(certificate.expires_at)}</p>
                    {remaining !== null ? <p className="text-[10px] text-slate-400">{remaining} days</p> : null}
                  </td>
                  <td className="px-3 py-3">
                    <Badge tone={certificate.status === "active" ? "green" : certificate.status === "revoked" ? "red" : "amber"}>{certificate.status}</Badge>
                  </td>
                  <td className="px-5 py-3">
                    <div className="flex items-center justify-end gap-1">
                      <Button size="sm" variant="ghost" onClick={() => void refresh(certificate)}>Refresh</Button>
                      {certificate.status === "active" ? (
                        <button className="rounded-lg p-1.5 text-rose-500 hover:bg-rose-500/10" title="Revoke" onClick={() => void revoke(certificate)}><ShieldOff size={15} /></button>
                      ) : null}
                    </div>
                  </td>
                </tr>
              );
            })}
          </Table>
        )}
      </div>

      <Modal
        open={issueOpen}
        onClose={() => setIssueOpen(false)}
        title="Issue Let's Encrypt certificate"
        description="Certbot uses the HTTP-01 webroot challenge. Every domain must resolve to this server and port 80 must be reachable."
        size="lg"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIssueOpen(false)}>Cancel</Button>
            <Button type="submit" form="issue-form" loading={busy} disabled={!siteId || !email.includes("@")}>Issue certificate</Button>
          </>
        }
      >
        <form id="issue-form" onSubmit={issue} className="space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Website">
              <Select value={siteId} onChange={(event) => { setSiteId(event.target.value); void checkPrerequisites(event.target.value); }}>
                {sites.length === 0 ? <option value="">No websites</option> : null}
                {sites.map((site) => <option key={site.id} value={site.id}>{site.primary_domain}</option>)}
              </Select>
            </Field>
            <Field label="ACME account email">
              <Input type="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="ops@example.com" required />
            </Field>
          </div>

          {checks ? (
            <div className="space-y-2">
              <p className="label">Prerequisites</p>
              {checks.checks.map((check) => (
                <div key={check.domain} className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-white/[0.07]">
                  <span className="font-medium text-slate-800 dark:text-slate-200">{check.domain}</span>
                  <Badge tone={check.status === "ok" ? "green" : check.status === "mismatch" ? "red" : "amber"}>{check.status}</Badge>
                  <span className="text-slate-500 dark:text-slate-400">{check.detail}</span>
                </div>
              ))}
              <Alert tone={checks.certbot && checks.linux ? "blue" : "amber"}>
                {checks.certbot && checks.linux
                  ? `Certbot is available; server IP ${checks.server_ip ?? "unknown"}.`
                  : "Certbot or Linux is unavailable on this host, so issuance will be refused. Import a certificate instead."}
              </Alert>
            </div>
          ) : null}
        </form>
      </Modal>

      <ManualImport open={manualOpen} sites={sites} onClose={() => setManualOpen(false)} onDone={async () => { setManualOpen(false); await load(); }} />
    </div>
  );
}

function ManualImport({ open, sites, onClose, onDone }: { open: boolean; sites: Website[]; onClose: () => void; onDone: () => Promise<void> }) {
  const [siteId, setSiteId] = useState(String(sites[0]?.id ?? ""));
  const [certificate, setCertificate] = useState("");
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const toast = useToast();

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.post(`/websites/${siteId}/ssl/manual`, { certificate, private_key: key });
      toast("Certificate installed and HTTPS enabled");
      setCertificate("");
      setKey("");
      await onDone();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onClose={onClose} title="Import certificate" description="Paste a PEM certificate chain and matching private key. The pair is validated before installation." size="lg">
      <form onSubmit={submit} className="space-y-4">
        {error ? <Alert tone="red">{error}</Alert> : null}
        <Field label="Website">
          <Select value={siteId} onChange={(event) => setSiteId(event.target.value)}>
            {sites.map((site) => <option key={site.id} value={site.id}>{site.primary_domain}</option>)}
          </Select>
        </Field>
        <Field label="Certificate chain (PEM)">
          <Textarea rows={6} value={certificate} onChange={(event) => setCertificate(event.target.value)} className="mono" placeholder="-----BEGIN CERTIFICATE-----" required />
        </Field>
        <Field label="Private key (PEM, unencrypted)">
          <Textarea rows={6} value={key} onChange={(event) => setKey(event.target.value)} className="mono" placeholder="-----BEGIN PRIVATE KEY-----" required />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>Cancel</Button>
          <Button type="submit" loading={busy} disabled={!siteId || !certificate || !key}>Install certificate</Button>
        </div>
      </form>
    </Modal>
  );
}
