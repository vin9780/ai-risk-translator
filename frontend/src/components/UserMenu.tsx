import { useAuth } from "react-oidc-context";
import { logoutUrl } from "../auth";

/** Signed-in user and Sign out, in the top bar. Only rendered when login is on. */
export default function UserMenu() {
  const auth = useAuth();
  const name = auth.user?.profile.email ?? auth.user?.profile["cognito:username"] ?? "Signed in";
  const signOut = async () => {
    await auth.removeUser();                  // forget tokens in this browser
    window.location.href = logoutUrl();       // end the Cognito session too
  };
  return (
    <div className="user-menu">
      <span className="muted">{String(name)}</span>
      <button className="ghost small" onClick={signOut}>Sign out</button>
    </div>
  );
}
