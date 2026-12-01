import type { ReactNode } from "react";
import { useAuth } from "react-oidc-context";
import { setAuthHooks } from "../auth";

/** Nothing in the app renders until the user has signed in with Cognito. */
export default function AuthGate({ children }: { children: ReactNode }) {
  const auth = useAuth();

  // Set during render, not in an effect: child pages fetch data in their own effects, which run first.
  setAuthHooks(() => auth.user?.access_token, () => auth.signinRedirect());

  if (auth.isLoading || auth.activeNavigator) return <div className="login"><p className="muted">Signing you in…</p></div>;

  if (!auth.isAuthenticated) {
    return (
      <div className="login">
        <div className="login-card">
          <h1>Traders Dashboard</h1>
          <p className="muted">Risk and PnL for the desk, explained in plain English. Invite-only.</p>
          {auth.error && <p className="error">Sign-in failed: {auth.error.message}</p>}
          <button className="primary" onClick={() => auth.signinRedirect()}>Sign in</button>
          <p className="muted small">All data in this app is synthetic.</p>
        </div>
      </div>
    );
  }
  return <>{children}</>;
}
