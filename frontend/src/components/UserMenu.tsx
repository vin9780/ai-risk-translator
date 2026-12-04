import { useEffect, useState } from "react";
import { getCurrentUser } from "aws-amplify/auth";
import { getMe, type DemoStatus } from "../api";
import { signOutAndReload } from "./AuthGate";

/** Signed-in user and Sign out, in the top bar. Only rendered when login is on.
 *  Demo users also see what they have left today and when their access ends. */
export default function UserMenu() {
  const [name, setName] = useState("");
  const [demo, setDemo] = useState<DemoStatus | null>(null);
  useEffect(() => {
    getCurrentUser().then((u) => setName(u.signInDetails?.loginId ?? u.username)).catch(() => {});
    getMe().then((m) => setDemo(m.demo)).catch(() => {});
  }, []);
  return (
    <div className="user-menu">
      {demo && (
        <span className="demo-badge" title="Demo access: limited questions per day">
          Demo · {demo.left_today} of {demo.daily_limit} questions left today
          {demo.expires && ` · until ${new Date(demo.expires + "T12:00").toLocaleDateString(undefined, { month: "short", day: "numeric" })}`}
        </span>
      )}
      <span className="muted">{name}</span>
      <button className="ghost small" onClick={signOutAndReload}>Sign out</button>
    </div>
  );
}
