import { MailWarning, ServerCog } from "lucide-react";
import PageHeader from "../components/PageHeader";
import { Alert, Badge } from "../components/ui";

export default function Email() {
  return (
    <div className="space-y-4">
      <PageHeader
        title="Email"
        subtitle="Mail server management is designed as an optional module and is not enabled in this release."
        actions={<Badge tone="amber">not available</Badge>}
      />
      <Alert tone="amber" title="This module is intentionally unavailable">
        VPS Panel does not configure Postfix, Dovecot, mailboxes, aliases, DKIM, SPF or DMARC yet. The panel does not expose
        controls that would have no effect, and it never opens a public mail server without explicit consent and DNS checks.
      </Alert>

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="panel p-5">
          <div className="flex items-center gap-2 text-slate-800 dark:text-slate-200">
            <ServerCog size={18} /> Planned module scope
          </div>
          <ul className="mt-3 space-y-2 text-sm text-slate-600 dark:text-slate-300">
            {[
              "Mailbox and alias creation backed by Dovecot and Postfix.",
              "Per-domain DKIM key generation with DNS record instructions.",
              "SPF and DMARC guidance, including alignment checks.",
              "Mail queue and delivery log viewer with retry controls.",
              "Explicit consent gates and reverse-DNS/PTR validation before enabling SMTP.",
              "Port 25 egress checks and deliverability documentation.",
            ].map((item) => (
              <li key={item} className="flex gap-2">
                <span className="mt-1.5 h-1 w-1 shrink-0 rounded-full bg-slate-400" />
                <span>{item}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="panel p-5">
          <div className="flex items-center gap-2 text-slate-800 dark:text-slate-200">
            <MailWarning size={18} /> Operational requirements
          </div>
          <p className="mt-2 text-sm leading-relaxed text-slate-600 dark:text-slate-300">
            Running a mail server requires a stable IP with matching PTR records, port 25 egress, correct SPF/DKIM/DMARC,
            and active abuse handling. Many providers block port 25 by default. Use a transactional email provider until
            those prerequisites are verified.
          </p>
          <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
            This limitation is documented so operators do not deploy a partially configured MTA.
          </p>
        </div>
      </div>
    </div>
  );
}
