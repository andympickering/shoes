"use client";

import { useState } from "react";
import { supabase } from "@/lib/supabase-browser";

export function SignOut() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function signOut() {
    if (!supabase) {
      setError("Authentication is not configured.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const { error: signOutError } = await supabase.auth.signOut();
      if (signOutError) throw signOutError;
      window.location.replace("/login");
    } catch (signOutError) {
      setError(signOutError instanceof Error ? signOutError.message : "Could not sign out.");
      setBusy(false);
    }
  }

  return (
    <div>
      <button type="button" disabled={busy} onClick={signOut}
        className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold dark:border-slate-600">
        {busy ? "Signing out..." : "Sign out"}
      </button>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
    </div>
  );
}
