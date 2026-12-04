/** Login with Amazon Cognito, on our own page (Amplify Auth, SRP protocol: the password itself is never sent).
 *
 *  Where the settings come from:
 *   - AWS: /config.json, written next to the site by the deploy (CDK).
 *   - Local: VITE_* values from frontend/.env.local (or login off when they're missing). */
import { Amplify } from "aws-amplify";
import { fetchAuthSession } from "aws-amplify/auth";

export interface AuthConfig {
  authEnabled: boolean;
  authority: string;      // https://cognito-idp.<region>.amazonaws.com/<user pool id>
  clientId: string;
  demoSignup?: boolean;          // show "Try the demo" (instant, limited account)
  accessRequestEmail?: string;   // where "Request full access" emails go
}

const env = import.meta.env;
let config: AuthConfig = {
  authEnabled: env.VITE_AUTH_ENABLED === "true",
  authority: env.VITE_COGNITO_AUTHORITY ?? "",
  clientId: env.VITE_COGNITO_CLIENT_ID ?? "",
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
  if (config.authEnabled) {
    const userPoolId = config.authority.split("/").pop() ?? "";
    Amplify.configure({ Auth: { Cognito: { userPoolId, userPoolClientId: config.clientId } } });
  }
}

export const authEnabled = () => config.authEnabled;
export const demoSignupEnabled = () => config.authEnabled && !!config.demoSignup;
export const accessRequestEmail = () => config.accessRequestEmail ?? "";

/** The current access token (refreshed automatically when it's about to expire), or undefined when signed out. */
export async function accessToken(): Promise<string | undefined> {
  if (!config.authEnabled) return undefined;
  try {
    return (await fetchAuthSession()).tokens?.accessToken?.toString();
  } catch {
    return undefined;
  }
}

// AuthGate registers what to do when the API says the session is no longer valid.
let onExpired: () => void = () => {};
export const setOnExpired = (fn: () => void) => { onExpired = fn; };
export const sessionExpired = () => onExpired();
