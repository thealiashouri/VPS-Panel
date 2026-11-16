import { useCallback, useEffect, useState } from "react";
import { Boxes, Download, ShieldCheck } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge, Button, CodeBlock, Field, Modal, Select, Spinner } from "../components/ui";
import { useToast } from "../components/feedback";
import { api, Website } from "../lib/api";
import { errorMessage } from "../lib/format";

type Application = { id: string; name: string; description: string; available: boolean; requires?: string; reason?: string | null };
type InstallResult = Record<string, unknown> & { message?: string; database?: string; database_user?: string; database_password?: string; setup_url?: string };

export default function Applications() {
  const [catalog, setCatalog] = useState<Application[]>([]);
  const [sites, setSites] = useState<Website[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [app, setApp] = useState<Application | null>(null);
  const [siteId, setSiteId] = useState("");
  const [consent, setConsent] = useState(false);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<InstallResult | null>(null);
  const toast = useToast();

  const load = useCallback(async () => {
    try {
      const [apps, websiteData] = await Promise.all([api.get<Application[]>("/apps"), api.get<Website[]>("/websites")]);
      setCatalog(apps);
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

  async function install() {
    if (!app || !siteId) return;
    setBusy(true);
    try {
      const response = await api.post<InstallResult>(`/websites/${siteId}/apps/install`, {
        app: app.id,
        allow_third_party: consent,
      });
      setResult(response);
      setApp(null);
      setConsent(false);
      toast(`${app.name} installed`);
      await load();
    } catch (err) {
      toast(errorMessage(err), "error");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Applications"
        subtitle="Install reviewed application scaffolds into a website. WordPress packages are checksum-verified; Composer-based installs require explicit consent."
      />
      {error ? <Alert tone="red">{error}</Alert> : null}
      {!loading && sites.length === 0 ? (
        <Alert tone="amber" title="Create a website first">Applications install into an existing website document root.</Alert>
      ) : null}

      {loading ? (
        <Spinner />
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {catalog.map((application) => (
            <div key={application.id} className="panel flex flex-col p-5">
              <div className="flex items-start justify-between gap-2">
                <div className="grid h-9 w-9 place-items-center rounded-lg bg-brand-500/10 text-brand-600 dark:text-brand-300">
                  <Boxes size={18} />
                </div>
                <Badge tone={application.available ? "green" : "slate"}>{application.available ? "available" : "unavailable"}</Badge>
              </div>
              <h3 className="mt-3 text-sm font-semibold text-slate-900 dark:text-white">{application.name}</h3>
              <p className="mt-1 flex-1 text-xs leading-relaxed text-slate-500 dark:text-slate-400">{application.description}</p>
              {application.requires ? <p className="mt-2 text-[11px] text-slate-500 dark:text-slate-400">Requires: {application.requires}</p> : null}
              {!application.available && application.reason ? <p className="mt-1 text-[11px] text-amber-600 dark:text-amber-300">{application.reason}</p> : null}
              <Button
                className="mt-4"
                variant="secondary"
                disabled={!application.available || !sites.length}
                onClick={() => { setApp(application); setConsent(false); }}
              >
                Install
              </Button>
            </div>
          ))}
        </div>
      )}

      <div className="panel p-5">
        <h3 className="text-sm font-semibold text-slate-900 dark:text-white">What the installer does</h3>
        <div className="mt-3 grid gap-3 text-[11px] leading-relaxed text-slate-500 dark:text-slate-400 sm:grid-cols-3">
          <div className="rounded-lg border border-slate-200 p-3 dark:border-white/[0.07]">
            <p className="flex items-center gap-1.5 font-medium text-slate-700 dark:text-slate-200"><ShieldCheck size={13} /> Integrity</p>
            WordPress archives are compared with the publisher's checksum before extraction; unsafe archive members are rejected.
          </div>
          <div className="rounded-lg border border-slate-200 p-3 dark:border-white/[0.07]">
            <p className="flex items-center gap-1.5 font-medium text-slate-700 dark:text-slate-200"><Download size={13} /> Credentials</p>
            A dedicated database and user are generated. Credentials are shown once after installation.
          </div>
          <div className="rounded-lg border border-slate-200 p-3 dark:border-white/[0.07]">
            <p className="flex items-center gap-1.5 font-medium text-slate-700 dark:text-slate-200"><Boxes size={13} /> Permissions</p>
            Files are written as the panel process; the site runs as its isolated system user through Nginx and PHP-FPM.
          </div>
        </div>
      </div>

      <Modal
        open={Boolean(app)}
        onClose={() => setApp(null)}
        title={app ? `Install ${app.name}` : "Install"}
        description="Choose the target website. The document root must be empty (scaffold files are allowed)."
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setApp(null)}>Cancel</Button>
            <Button loading={busy} disabled={!siteId || (app?.id === "laravel" && !consent)} onClick={() => void install()}>
              Install application
            </Button>
          </>
        }
      >
        <div className="space-y-3">
          <Field label="Website">
            <Select value={siteId} onChange={(event) => setSiteId(event.target.value)}>
              {sites.map((site) => (
                <option key={site.id} value={site.id}>{site.primary_domain} · {site.runtime}</option>
              ))}
            </Select>
          </Field>
          {app?.id === "laravel" ? (
            <label className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/5 p-3 text-xs text-amber-800 dark:text-amber-200">
              <input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)} className="mt-0.5 h-4 w-4 accent-amber-500" />
              <span>I understand this runs Composer and downloads third-party packages that VPS Panel cannot verify.</span>
            </label>
          ) : null}
          {app?.id === "wordpress" ? (
            <Alert tone="blue">WordPress requires PHP and MySQL. The panel verifies the release checksum, writes wp-config.php with generated salts, and creates a database.</Alert>
          ) : null}
          {app && !app.available ? <Alert tone="amber">{app.reason ?? "Required dependencies are missing on this host."}</Alert> : null}
        </div>
      </Modal>

      <Modal
        open={Boolean(result)}
        onClose={() => setResult(null)}
        title="Installation result"
        description={String(result?.message ?? "")}
        size="md"
        footer={<Button onClick={() => setResult(null)}>Close</Button>}
      >
        {result ? (
          <div className="space-y-3">
            {result.database ? (
              <div className="space-y-2">
                <p className="label">Database</p>
                <CodeBlock>{`Database: ${result.database}\nUser: ${result.database_user}\nPassword: ${result.database_password}`}</CodeBlock>
                <Alert tone="amber">Copy these credentials now; the password is only shown in this response.</Alert>
              </div>
            ) : null}
            {result.setup_url ? <Alert tone="blue">Continue setup at {String(result.setup_url)}</Alert> : null}
            <div>
              <p className="label">Details</p>
              <CodeBlock>{JSON.stringify(result, null, 2)}</CodeBlock>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
