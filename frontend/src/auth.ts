/** Login settings (Amazon Cognito, authorization code flow with PKCE - no client secret in the browser).
 *  Off unless VITE_AUTH_ENABLED=true, so local development works without AWS. */
import type { AuthProviderProps } from "react-oidc-context";

const env = import.meta.env;
export const AUTH_ENABLED = env.VITE_AUTH_ENABLED === "true";

export const oidcConfig: AuthProviderProps = {
  authority: env.VITE_COGNITO_AUTHORITY ?? "",
  client_id: env.VITE_COGNITO_CLIENT_ID ?? "",
  redirect_uri: window.location.origin + "/",
  response_type: "code",
  scope: "openid email profile",
  automaticSilentRenew: true,                        // refresh the token before it expires
  // After Cognito sends us back with ?code=..., remove it from the address bar.
  onSigninCallback: () => window.history.replaceState({}, document.title, window.location.pathname),
};

/** Cognito has no standard logout endpoint in its discovery document, so we build its URL. */
export const logoutUrl = () =>
  `${env.VITE_COGNITO_DOMAIN}/logout?client_id=${env.VITE_COGNITO_CLIENT_ID}` +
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
