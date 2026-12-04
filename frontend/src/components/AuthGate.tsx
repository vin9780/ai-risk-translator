import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  confirmResetPassword, confirmSignIn, getCurrentUser, resetPassword, signIn, signOut,
} from "aws-amplify/auth";
import { accessRequestEmail, demoSignupEnabled, setOnExpired } from "../auth";
import { demoSignup } from "../api";
import { HOURS_LABEL, isOpenNow } from "../hours";
import MarketBackdrop from "./MarketBackdrop";

type Step = "loading" | "signIn" | "newPassword" | "forgot" | "forgotCode" | "demo" | "signedIn";

const PASSWORD_RULE = "At least 12 characters, with upper and lower case letters and a number.";

/** Turn Cognito's error names into plain sentences; never show raw exception text. */
function friendly(e: unknown): string {
  const name = (e as { name?: string })?.name ?? "";
  return ({
    NotAuthorizedException: "That email and password don't match. Check them and try again.",
    UserNotFoundException: "That email and password don't match. Check them and try again.",
    InvalidPasswordException: `That password isn't strong enough. ${PASSWORD_RULE}`,
    CodeMismatchException: "That code isn't right. Check the email and try again.",
    ExpiredCodeException: "That code has expired. Ask for a new one.",
    LimitExceededException: "Too many attempts. Wait a few minutes and try again.",
    TooManyRequestsException: "Too many attempts. Wait a few minutes and try again.",
    PasswordResetRequiredException: "You need to reset your password. Use 'Forgot password?'.",
  } as Record<string, string>)[name] ?? "Something went wrong. Try again in a moment.";
}

/** Nothing in the app renders until the user has signed in. */
export default function AuthGate({ children }: { children: ReactNode }) {
  const [step, setStep] = useState<Step>("loading");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [code, setCode] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setOnExpired(() => { setStep("signIn"); setNotice("Your session has expired. Sign in again."); });
    getCurrentUser().then(() => setStep("signedIn")).catch(() => setStep("signIn"));
  }, []);

  const go = (next: Step) => { setError(null); setNotice(null); setStep(next); };

  async function run(fn: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await fn(); } catch (e) { setError(friendly(e)); } finally { setBusy(false); }
  }

  const onSignIn = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const { isSignedIn, nextStep } = await signIn({ username: email.trim(), password });
    if (isSignedIn) return setStep("signedIn");
    if (nextStep.signInStep === "CONFIRM_SIGN_IN_WITH_NEW_PASSWORD_REQUIRED") { setPassword(""); return go("newPassword"); }
    if (nextStep.signInStep === "RESET_PASSWORD") return go("forgot");
    throw new Error("unsupported step");
  }); };

  const onNewPassword = (e: FormEvent) => { e.preventDefault(); run(async () => {
    const { isSignedIn } = await confirmSignIn({ challengeResponse: newPassword });
    if (isSignedIn) setStep("signedIn");
  }); };

  const onForgot = (e: FormEvent) => { e.preventDefault(); run(async () => {
    await resetPassword({ username: email.trim() });
    go("forgotCode"); setNotice("If that email has an account, we've sent it a code.");
  }); };

  const onDemo = (e: FormEvent) => { e.preventDefault(); setBusy(true); setError(null);
    demoSignup(email.trim())
      .then((msg) => { setPassword(""); go("signIn"); setNotice(`${msg} Then sign in below with that email and password.`); })
      .catch((err: Error) => setError(err.message))
      .finally(() => setBusy(false));
  };

  const requestEmail = accessRequestEmail();
  const requestLink = requestEmail && `mailto:${requestEmail}?subject=${encodeURIComponent("Access request: Traders Dashboard")}`
    + `&body=${encodeURIComponent("Hi Vineel,\n\nI'd like full access to the Traders Dashboard.\n\nName:\nCompany / role:\nWhy:\n")}`;

  const onForgotCode = (e: FormEvent) => { e.preventDefault(); run(async () => {
    await confirmResetPassword({ username: email.trim(), confirmationCode: code.trim(), newPassword });
    setCode(""); setNewPassword(""); go("signIn"); setNotice("Password changed. Sign in with your new password.");
  }); };

  if (step === "signedIn") return <>{children}</>;
  if (step === "loading") return <div className="welcome"><p className="muted signing">Loading…</p></div>;

  const open = isOpenNow();
  return (
    <div className="welcome">
      <MarketBackdrop />
      <section className="welcome-card" aria-label="Sign in">
        <div className="welcome-mark" aria-hidden>✦</div>
        <h1>Traders Dashboard</h1>

        {step === "signIn" && (
          <form className="auth-form" onSubmit={onSignIn}>
            <label>Email<input type="email" autoComplete="username" required value={email}
              onChange={(e) => setEmail(e.target.value)} /></label>
            <label>Password<input type="password" autoComplete="current-password" required value={password}
              onChange={(e) => setPassword(e.target.value)} /></label>
            {notice && <p className="auth-notice">{notice}</p>}
            {error && <p className="error">{error}</p>}
            <button className="primary welcome-signin" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
            <button type="button" className="link-btn auth-link" onClick={() => go("forgot")}>Forgot password?</button>
            {demoSignupEnabled() && (
              <div className="auth-alt">
                <span>No account?</span>
                <button type="button" className="link-btn" onClick={() => go("demo")}>Try the demo</button>
                {requestLink && <><span aria-hidden>·</span><a className="link-btn" href={requestLink}>Request full access</a></>}
              </div>
            )}
          </form>
        )}

        {step === "demo" && (
          <form className="auth-form" onSubmit={onDemo}>
            <p className="muted">Get instant access with your email. We'll send you a temporary password.</p>
            <label>Email<input type="email" autoComplete="email" required value={email}
              onChange={(e) => setEmail(e.target.value)} /></label>
            <ul className="auth-hint demo-terms">
              <li>10 questions a day, for 7 days</li>
              <li>All data is synthetic</li>
            </ul>
            {error && <p className="error">{error}</p>}
            <button className="primary welcome-signin" disabled={busy}>{busy ? "Sending…" : "Send my password"}</button>
            <button type="button" className="link-btn auth-link" onClick={() => go("signIn")}>Back to sign in</button>
          </form>
        )}

        {step === "newPassword" && (
          <form className="auth-form" onSubmit={onNewPassword}>
            <p className="muted">Welcome. Choose your own password to finish signing in.</p>
            <label>New password<input type="password" autoComplete="new-password" required value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)} /></label>
            <p className="auth-hint">{PASSWORD_RULE}</p>
            {error && <p className="error">{error}</p>}
            <button className="primary welcome-signin" disabled={busy}>{busy ? "Saving…" : "Set password"}</button>
          </form>
        )}

        {step === "forgot" && (
          <form className="auth-form" onSubmit={onForgot}>
            <p className="muted">Enter your email and we'll send you a code to reset your password.</p>
            <label>Email<input type="email" autoComplete="username" required value={email}
              onChange={(e) => setEmail(e.target.value)} /></label>
            {error && <p className="error">{error}</p>}
            <button className="primary welcome-signin" disabled={busy}>{busy ? "Sending…" : "Send code"}</button>
            <button type="button" className="link-btn auth-link" onClick={() => go("signIn")}>Back to sign in</button>
          </form>
        )}

        {step === "forgotCode" && (
          <form className="auth-form" onSubmit={onForgotCode}>
            {notice && <p className="auth-notice">{notice}</p>}
            <label>Code from the email<input inputMode="numeric" autoComplete="one-time-code" required value={code}
              onChange={(e) => setCode(e.target.value)} /></label>
            <label>New password<input type="password" autoComplete="new-password" required value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)} /></label>
            <p className="auth-hint">{PASSWORD_RULE}</p>
            {error && <p className="error">{error}</p>}
            <button className="primary welcome-signin" disabled={busy}>{busy ? "Saving…" : "Change password"}</button>
            <button type="button" className="link-btn auth-link" onClick={() => go("signIn")}>Back to sign in</button>
          </form>
        )}

        <div className={`welcome-hours ${open ? "open" : "closed"}`}>
          <span className="dot" />
          <div><b>{open ? "Open now" : "Closed now"}</b><span>{HOURS_LABEL}</span></div>
        </div>
        <p className="welcome-fine">{demoSignupEnabled()
          ? "Full access is by invitation. All data is synthetic."
          : "Invite-only. Need access? Ask the person who shared this link. All data is synthetic."}</p>
      </section>
    </div>
  );
}

/** Used by the top bar's Sign out button. */
export async function signOutAndReload() {
  await signOut();
  window.location.reload();
}
