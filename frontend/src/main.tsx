import React from "react";
import ReactDOM from "react-dom/client";
import "ag-grid-community/styles/ag-grid.css";
import "ag-grid-community/styles/ag-theme-quartz.css";
import "./styles.css";
import App from "./App";
import AuthGate from "./components/AuthGate";
import { authEnabled, loadConfig } from "./auth";

// Read the login settings first (config.json on AWS), then render.
loadConfig().then(() => {
  ReactDOM.createRoot(document.getElementById("root")!).render(
    <React.StrictMode>
      {authEnabled() ? <AuthGate><App /></AuthGate> : <App />}
    </React.StrictMode>
  );
});
