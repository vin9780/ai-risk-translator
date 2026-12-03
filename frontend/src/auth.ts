/** Login settings (Amazon Cognito, authorization code flow with PKCE - no client secret in the browser).
 *
 *  Where the settings come from:
 *   - AWS: /config.json, written next to the site by the deploy (CDK), so one deploy creates Cognito AND
 *     tells the site about it - no rebuild with new values.
 *   - Local: VITE_* values from frontend/.env.local (or login off when they're missing). */
import type { AuthProviderProps } from "react-oidc-context";

export interface AuthConfig {
  authEnabled: boolean;
  authority: string;      // https://cognito-idp.<region>.amazonaws.com/<user pool id>
  clientId: string;
  domain: string;         // https://<prefix>.auth.<region>.amazoncognito.com
}

const env = import.meta.env;
let config: AuthConfig = {
  authEnabled: env.VITE_AUTH_ENABLED === "true",
  authority: env.VITE_COGNITO_AUTHORITY ?? "",
  clientId: env.VITE_COGNITO_CLIENT_ID ?? "",
  domain: env.VITE_COGNITO_DOMAIN ?? "",
};

/** Called once before the app renders. A missing or non-JSON /config.json (local dev) keeps the VITE_ values. */
export async function loadConfig(): Promise<void> {
  try {
    const res = await fetch("/config.json", { cache: "no-store" });
    if (res.ok && (res.headers.get("content-type") ?? "").includes("json")) {
      config = { ...config, ...(await res.json()) };
    }
  } catch {
    /* keep build-time values */
  }
}

export const authEnabled = () => config.authEnabled;

export const oidcConfig = (): AuthProviderProps => ({
  authority: config.authority,
  client_id: config.clientId,
  redirect_uri: window.location.origin + "/",
  response_type: "code",
  scope: "openid email profile",
  automaticSilentRenew: true,                        // refresh the token before it expires
  // After Cognito sends us back with ?code=..., remove it from the address bar.
  onSigninCallback: () => window.history.replaceState({}, document.title, window.location.pathname),
});

/** Cognito has no standard logout endpoint in its discovery document, so we build its URL. */
export const logoutUrl = () =>
  `${config.domain}/logout?client_id=${config.clientId}` +
  `&logout_uri=${encodeURIComponent(window.location.origin + "/")}`;

// api.ts asks for the current token here, so it doesn't need React hooks.
let tokenGetter: () => string | undefined = () => undefined;
let onExpired: () => void = () => {};
export const setAuthHooks = (get: () => string | undefined, expired: () => void) => {
  tokenGetter = get;
  onExpired = expired;
};
export const accessToken = () => tokenGetter();
/** A 401 sends the user to sign in again - but at most once every 30 s, so a server that rejects every
 *  token (wrong client ID in .env, say) shows an error instead of redirecting forever. */
export const sessionExpired = () => {
  const last = Number(sessionStorage.getItem("auth_redirect_at") ?? 0);
  if (Date.now() - last < 30_000) return;
  sessionStorage.setItem("auth_redirect_at", String(Date.now()));
  onExpired();
};
