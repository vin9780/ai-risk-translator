import { useEffect, useState } from "react";
import { getCurrentUser } from "aws-amplify/auth";
import { signOutAndReload } from "./AuthGate";

/** Signed-in user and Sign out, in the top bar. Only rendered when login is on. */
export default function UserMenu() {
  const [name, setName] = useState("");
  useEffect(() => {
    getCurrentUser().then((u) => setName(u.signInDetails?.loginId ?? u.username)).catch(() => {});
  }, []);
  return (
    <div className="user-menu">
      <span className="muted">{name}</span>
      <button className="ghost small" onClick={signOutAndReload}>Sign out</button>
    </div>
  );
}
