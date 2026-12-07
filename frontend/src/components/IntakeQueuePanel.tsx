import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Inbox, Loader2, RefreshCw } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/useAuth";
import type { IntakeConfig } from "@/lib/types";

const errText = (e: unknown) =>
  e instanceof ApiError ? String((e.body as { detail?: string })?.detail ?? e.message) : String(e);

// Admin-only: how the desk picks up newsletter sign-ups, story tips and unsubscribes that visitors
// submit on the public website. The desk calls Cloudflare outbound, so it needs no public address.
export default function IntakeQueuePanel() {
  const { isAdmin } = useAuth();
  const { data, refetch } = useQuery({
    queryKey: ["intake-config"],
    queryFn: () => apiGet<IntakeConfig>("/intake/config"),
    enabled: isAdmin,
    refetchInterval: 60_000,
  });
  const [enabled, setEnabled] = useState(false);
  const [accountId, setAccountId] = useState("");
  const [databaseId, setDatabaseId] = useState("");
  const [token, setToken] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    if (!data) return;
    setEnabled(data.enabled);
    setAccountId(data.account_id);
    setDatabaseId(data.database_id);
  }, [data]);

  if (!isAdmin || !data) return null;

  const run = async (name: string, fn: () => Promise<void>) => {
    setBusy(name);
    try {
      await fn();
    } catch (e) {
      toast.error(errText(e));
    } finally {
      setBusy("");
    }
  };

  const save = () =>
    run("save", async () => {
      const body: Record<string, unknown> = { enabled, account_id: accountId, database_id: databaseId };
      if (token.trim()) body.api_token = token.trim();
      await apiPost("/intake/config", body);
      setToken("");
      await refetch();
      toast.success("Sign-up queue settings saved");
    });
  const test = () =>
    run("test", async () => {
      const r = await apiPost<{ ok: boolean; message: string }>("/intake/test");
      r.ok ? toast.success(r.message) : toast.error(r.message);
    });
  const poll = () =>
    run("poll", async () => {
      const r = await apiPost<{ imported: number; ignored: number; waiting: number }>("/intake/poll");
      await refetch();
      toast.success(`Imported ${r.imported}${r.ignored ? `, ignored ${r.ignored}` : ""}${r.waiting ? ` (${r.waiting} still waiting)` : ""}`);
    });

  return (
    <section className="mt-8 rounded-md border border-border bg-card p-5" data-testid="intake-panel">
      <h3 className="flex items-center gap-2 font-heading text-lg font-bold">
        <Inbox className="size-4 text-primary" /> Website sign-ups and story tips
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">
        Newsletter sign-ups, story tips and unsubscribe requests from the public website wait in a Cloudflare D1
        queue. The desk checks it about once a minute and imports them, so this server never has to be reachable
        from the internet. Requests are kept safely if the desk is offline. Create the API token under Cloudflare →
        My Profile → API Tokens, with <strong>Account · D1 · Edit</strong> permission.
      </p>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Account ID</span>
          <Input
            value={accountId}
            onChange={(e) => setAccountId(e.target.value)}
            placeholder={data.account_id_effective || "Cloudflare account ID"}
            data-testid="intake-account"
          />
          {!data.account_id && data.account_id_effective && (
            <span className="block text-xs text-muted-foreground">Blank = the account from your R2 endpoint.</span>
          )}
        </label>
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">D1 database ID</span>
          <Input value={databaseId} onChange={(e) => setDatabaseId(e.target.value)} placeholder="UUID from the D1 database page" data-testid="intake-database" />
        </label>
        <label className="block space-y-1 sm:col-span-2">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">API token</span>
          <Input
            type="password"
            value={token}
            onChange={(e) => setToken(e.target.value)}
            placeholder={data.api_token_set ? "•••••••• (saved; leave blank to keep)" : "Paste the token"}
            autoComplete="new-password"
            data-testid="intake-token"
          />
        </label>
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} data-testid="intake-enabled" />
        Check the queue every minute
      </label>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={save} disabled={!!busy} data-testid="intake-save">
          {busy === "save" && <Loader2 className="size-4 animate-spin" />} Save
        </Button>
        <Button variant="outline" onClick={test} disabled={!!busy || !data.ready} data-testid="intake-test">
          {busy === "test" && <Loader2 className="size-4 animate-spin" />} Test connection
        </Button>
        <Button variant="outline" onClick={poll} disabled={!!busy || !data.ready} data-testid="intake-poll">
          {busy === "poll" ? <Loader2 className="size-4 animate-spin" /> : <RefreshCw className="size-4" />} Check now
        </Button>
      </div>
      {data.last && (
        <p className={`mt-3 text-sm ${data.last.ok ? "text-muted-foreground" : "text-destructive"}`} data-testid="intake-last">
          Last check: {new Date(data.last.at).toLocaleString()} ·{" "}
          {data.last.ok
            ? `${data.last.imported ?? 0} imported${data.last.ignored ? `, ${data.last.ignored} ignored` : ""}${data.last.waiting ? `, ${data.last.waiting} waiting` : ""}`
            : data.last.error}
        </p>
      )}
    </section>
  );
}
