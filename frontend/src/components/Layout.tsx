import {
  Activity,
  Archive,
  Boxes,
  Database,
  FolderTree,
  Globe,
  LayoutDashboard,
  LogOut,
  Mail,
  Menu,
  Moon,
  ScrollText,
  Settings,
  ShieldAlert,
  ShieldCheck,
  Sun,
  Users,
  X,
} from "lucide-react";
import { ReactNode, useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { Me } from "../lib/api";
import { cx } from "../lib/format";
import { Badge } from "./ui";

type NavItem = { to: string; label: string; icon: ReactNode; roles?: string[] };
type NavGroup = { title: string; items: NavItem[] };

const groups: NavGroup[] = [
  {
    title: "Overview",
    items: [
      { to: "/", label: "Dashboard", icon: <LayoutDashboard size={17} /> },
      { to: "/monitoring", label: "Server Monitoring", icon: <Activity size={17} /> },
      { to: "/logs", label: "System Logs", icon: <ScrollText size={17} /> },
    ],
  },
  {
    title: "Hosting",
    items: [
      { to: "/websites", label: "Websites", icon: <Globe size={17} /> },
      { to: "/domains", label: "Domains", icon: <Globe size={17} /> },
      { to: "/files", label: "File Manager", icon: <FolderTree size={17} /> },
      { to: "/databases", label: "Databases", icon: <Database size={17} /> },
      { to: "/ssl", label: "SSL Certificates", icon: <ShieldCheck size={17} /> },
      { to: "/backups", label: "Backups", icon: <Archive size={17} /> },
      { to: "/applications", label: "Applications", icon: <Boxes size={17} /> },
      { to: "/email", label: "Email", icon: <Mail size={17} /> },
    ],
  },
  {
    title: "Administration",
    items: [
      { to: "/security", label: "Security", icon: <ShieldAlert size={17} />, roles: ["admin", "operator"] },
      { to: "/users", label: "Users", icon: <Users size={17} />, roles: ["admin"] },
      { to: "/settings", label: "Settings", icon: <Settings size={17} />, roles: ["admin", "operator"] },
    ],
  },
];

const titles: Record<string, string> = {
  "/": "Dashboard",
  "/monitoring": "Server Monitoring",
  "/logs": "System Logs",
  "/websites": "Websites",
  "/domains": "Domains",
  "/files": "File Manager",
  "/databases": "Databases",
  "/ssl": "SSL Certificates",
  "/backups": "Backups",
  "/applications": "Applications",
  "/email": "Email",
  "/security": "Security Center",
  "/users": "Users",
  "/settings": "Settings",
};

function ThemeToggle() {
  const [dark, setDark] = useState(() => document.documentElement.classList.contains("dark"));
  const toggle = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    try {
      localStorage.setItem("vpspanel-theme", next ? "dark" : "light");
    } catch {
      /* storage disabled */
    }
  };
  return (
    <button
      onClick={toggle}
      className="rounded-lg p-2 text-slate-500 transition hover:bg-slate-200/70 dark:text-slate-400 dark:hover:bg-white/5"
      aria-label="Toggle color theme"
      title="Toggle light/dark theme"
    >
      {dark ? <Sun size={17} /> : <Moon size={17} />}
    </button>
  );
}

export default function Layout({ me, onLogout }: { me: Me; onLogout: () => void }) {
  const [mobileOpen, setMobileOpen] = useState(false);
  const location = useLocation();
  const title = titles[location.pathname] ?? "VPS Panel";

  useEffect(() => setMobileOpen(false), [location.pathname]);

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2.5 px-5 py-5">
        <div className="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-brand-700 text-white shadow-lg shadow-brand-900/30">
          <ShieldCheck size={19} />
        </div>
        <div className="min-w-0">
          <p className="truncate text-sm font-semibold text-slate-900 dark:text-white">{me.panel.name}</p>
          <p className="text-[11px] text-slate-500 dark:text-slate-400">v{me.panel.version} · {me.panel.environment}</p>
        </div>
      </div>
      <nav className="flex-1 space-y-5 overflow-y-auto px-3 pb-4">
        {groups.map((group) => {
          const items = group.items.filter((item) => !item.roles || item.roles.includes(me.user.role));
          if (!items.length) return null;
          return (
            <div key={group.title}>
              <p className="px-3 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-slate-400 dark:text-slate-500">
                {group.title}
              </p>
              <div className="space-y-0.5">
                {items.map((item) => (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.to === "/"}
                    className={({ isActive }) =>
                      cx(
                        "flex items-center gap-2.5 rounded-lg px-3 py-2 text-[13px] font-medium transition",
                        isActive
                          ? "bg-brand-600/10 text-brand-700 dark:bg-brand-500/15 dark:text-brand-200"
                          : "text-slate-600 hover:bg-slate-200/60 dark:text-slate-400 dark:hover:bg-white/5 dark:hover:text-slate-200",
                      )
                    }
                  >
                    {item.icon}
                    <span className="truncate">{item.label}</span>
                    {item.to === "/email" ? <Badge tone="slate" className="ml-auto">soon</Badge> : null}
                  </NavLink>
                ))}
              </div>
            </div>
          );
        })}
      </nav>
      <div className="border-t border-slate-200 px-4 py-4 dark:border-white/[0.07]">
        <div className="flex items-center gap-2.5">
          <div className="grid h-8 w-8 place-items-center rounded-full bg-slate-200 text-xs font-semibold uppercase text-slate-600 dark:bg-white/10 dark:text-slate-300">
            {me.user.username.slice(0, 2)}
          </div>
          <div className="min-w-0 flex-1">
            <p className="truncate text-xs font-medium text-slate-800 dark:text-slate-200">{me.user.username}</p>
            <p className="text-[11px] capitalize text-slate-500 dark:text-slate-400">{me.user.role}</p>
          </div>
          <button onClick={onLogout} className="rounded-lg p-2 text-slate-500 hover:bg-slate-200/70 dark:hover:bg-white/5" aria-label="Sign out" title="Sign out">
            <LogOut size={16} />
          </button>
        </div>
      </div>
    </div>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[256px_1fr]">
      <aside className="hidden border-r border-slate-200 bg-white/70 backdrop-blur dark:border-white/[0.06] dark:bg-[#0a101d]/80 lg:block">
        <div className="sticky top-0 h-screen">{sidebar}</div>
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-slate-950/60" onClick={() => setMobileOpen(false)} />
          <div className="absolute inset-y-0 left-0 w-72 border-r border-slate-200 bg-white dark:border-white/10 dark:bg-[#0a101d]">
            <button className="absolute right-3 top-3 rounded-lg p-1.5 text-slate-500 hover:bg-slate-100 dark:hover:bg-white/5" onClick={() => setMobileOpen(false)} aria-label="Close navigation">
              <X size={18} />
            </button>
            {sidebar}
          </div>
        </div>
      ) : null}

      <div className="flex min-h-screen min-w-0 flex-col">
        <header className="sticky top-0 z-30 flex items-center gap-3 border-b border-slate-200 bg-slate-100/80 px-4 py-3 backdrop-blur dark:border-white/[0.06] dark:bg-[#080d19]/80 sm:px-6">
          <button className="rounded-lg p-1.5 text-slate-500 hover:bg-slate-200/70 lg:hidden dark:hover:bg-white/5" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
            <Menu size={19} />
          </button>
          <h1 className="text-sm font-semibold text-slate-800 dark:text-slate-100">{title}</h1>
          <div className="ml-auto flex items-center gap-2">
            {me.user.totp_enabled ? <Badge tone="green">MFA on</Badge> : <Badge tone="amber">MFA off</Badge>}
            {me.auth_method === "api_token" ? <Badge tone="violet">API token</Badge> : null}
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto w-full max-w-[1400px] flex-1 px-4 py-5 sm:px-6 lg:px-8">
          <Outlet />
        </main>
        <footer className="mx-auto flex w-full max-w-[1400px] flex-wrap items-center justify-between gap-2 px-4 pb-6 text-[11px] text-slate-500 dark:text-slate-500 sm:px-6 lg:px-8">
          <span>{me.panel.name} {me.panel.version} · {me.panel.environment}</span>
          <span>{me.panel.capabilities.platform} · {me.panel.capabilities.privileged_ready ? "privileged operations enabled" : "privileged operations disabled"}</span>
        </footer>
      </div>
    </div>
  );
}
