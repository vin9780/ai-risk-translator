import React from "react";
import ReactDOM from "react-dom/client";
import "ag-grid-community/styles/ag-grid.css";
import "ag-grid-community/styles/ag-theme-quartz.css";
import "./styles.css";
import { AuthProvider } from "react-oidc-context";
import App from "./App";
import AuthGate from "./components/AuthGate";
import { AUTH_ENABLED, oidcConfig } from "./auth";

ReactDOM.createRoot(document.getElementById("root")!).render(
  <React.StrictMode>
    {AUTH_ENABLED ? (
      <AuthProvider {...oidcConfig}>
        <AuthGate><App /></AuthGate>
      </AuthProvider>
    ) : (
      <App />
    )}
  </React.StrictMode>
);
