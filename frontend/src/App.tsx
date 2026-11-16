import { useCallback, useEffect, useState } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { ConfirmProvider, ToastProvider } from "./components/feedback";
import { Spinner } from "./components/ui";
import { api, Me, setCsrfToken } from "./lib/api";
import Dashboard from "./pages/Dashboard";
import Websites from "./pages/Websites";
import Domains from "./pages/Domains";
import Files from "./pages/Files";
import Databases from "./pages/Databases";
import Ssl from "./pages/Ssl";
import Backups from "./pages/Backups";
import Applications from "./pages/Applications";
import Email from "./pages/Email";
import Security from "./pages/Security";
import Users from "./pages/Users";
import Monitoring from "./pages/Monitoring";
import SettingsPage from "./pages/Settings";
import Logs from "./pages/Logs";
import Login from "./pages/Login";

export default function App() {
  const [me, setMe] = useState<Me | null | undefined>(undefined);

  const loadSession = useCallback(async () => {
    try {
      const session = await api.get<Me>("/auth/me");
      setCsrfToken(session.csrf_token);
      setMe(session);
    } catch {
      setCsrfToken(null);
      setMe(null);
    }
  }, []);

  useEffect(() => {
    void loadSession();
    const onUnauthorized = () => {
      setCsrfToken(null);
      setMe(null);
    };
    window.addEventListener("panel:unauthorized", onUnauthorized);
    return () => window.removeEventListener("panel:unauthorized", onUnauthorized);
  }, [loadSession]);

  const logout = async () => {
    try {
      await api.post("/auth/logout");
    } catch {
      /* session may already be gone */
    }
    setCsrfToken(null);
    setMe(null);
  };

  if (me === undefined) {
    return (
      <div className="grid min-h-screen place-items-center">
        <Spinner label="Connecting to VPS Panel…" />
      </div>
    );
  }

  if (me === null) {
    return (
      <ToastProvider>
        <Login onAuthenticated={setMe} />
      </ToastProvider>
    );
  }

  return (
    <ToastProvider>
      <ConfirmProvider>
        <Routes>
          <Route element={<Layout me={me} onLogout={logout} />}>
            <Route index element={<Dashboard me={me} />} />
            <Route path="websites" element={<Websites me={me} />} />
            <Route path="domains" element={<Domains />} />
            <Route path="files" element={<Files />} />
            <Route path="databases" element={<Databases />} />
            <Route path="ssl" element={<Ssl />} />
            <Route path="backups" element={<Backups />} />
            <Route path="applications" element={<Applications />} />
            <Route path="email" element={<Email />} />
            <Route path="security" element={<Security me={me} />} />
            <Route path="users" element={<Users me={me} />} />
            <Route path="monitoring" element={<Monitoring />} />
            <Route path="settings" element={<SettingsPage me={me} onSessionRefresh={loadSession} />} />
            <Route path="logs" element={<Logs me={me} />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Route>
        </Routes>
      </ConfirmProvider>
    </ToastProvider>
  );
}
