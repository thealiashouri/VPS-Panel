import React from "react";
import ReactDOM from "react-dom/client";
import { BrowserRouter } from "react-router-dom";
import App from "./App";
import "./index.css";

try {
  if (localStorage.getItem("vpspanel-theme") === "light") {
    document.documentElement.classList.remove("dark");
  }
} catch {
  /* storage can be unavailable in hardened browsers */
}

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    <BrowserRouter>
      <App />
    </BrowserRouter>
  </React.StrictMode>,
);
