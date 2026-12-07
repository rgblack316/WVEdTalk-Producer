import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { toast } from "sonner";
import { Globe, Loader2, Upload } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiGet, apiPost, ApiError } from "@/lib/api";
import { useAuth } from "@/lib/useAuth";
import type { SiteStoreConfig } from "@/lib/types";

const errText = (e: unknown) =>
  e instanceof ApiError ? String((e.body as { detail?: string })?.detail ?? e.message) : String(e);

// Admin-only: where the desk puts the sanitized daily briefings for the public website to read.
// Uses the same storage connection and keys as Backups; only the bucket differs.
export default function SitePublishPanel() {
  const { isAdmin } = useAuth();
  const { data, refetch } = useQuery({
    queryKey: ["site-store-config"],
    queryFn: () => apiGet<SiteStoreConfig>("/site-store/config"),
    enabled: isAdmin,
  });
  const [enabled, setEnabled] = useState(false);
  const [bucket, setBucket] = useState("");
  const [prefix, setPrefix] = useState("briefings");
  const [endpoint, setEndpoint] = useState("");
  const [accessKey, setAccessKey] = useState("");
  const [secret, setSecret] = useState("");
  const [busy, setBusy] = useState("");

  useEffect(() => {
    if (!data) return;
    setEnabled(data.enabled);
    setBucket(data.bucket);
    setPrefix(data.prefix);
    setEndpoint(data.endpoint_url);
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
      const body: Record<string, unknown> = { enabled, bucket, prefix, endpoint_url: endpoint };
      if (accessKey.trim()) body.access_key_id = accessKey.trim();
      if (secret.trim()) body.secret_access_key = secret.trim();
      await apiPost("/site-store/config", body);
      setAccessKey("");
      setSecret("");
      await refetch();
      toast.success("Website storage settings saved");
    });
  const test = () =>
    run("test", async () => {
      const r = await apiPost<{ ok: boolean; message: string }>("/site-store/test");
      r.ok ? toast.success(r.message) : toast.error(r.message);
    });
  const publish = () =>
    run("publish", async () => {
      const r = await apiPost<{ count: number }>("/site-store/publish");
      await refetch();
      toast.success(`Uploaded ${r.count} briefing${r.count === 1 ? "" : "s"} for the website`);
    });

  return (
    <section className="mt-8 rounded-md border border-border bg-card p-5" data-testid="site-store-panel">
      <h3 className="flex items-center gap-2 font-heading text-lg font-bold">
        <Globe className="size-4 text-primary" /> Website briefing storage
      </h3>
      <p className="mt-1 text-sm text-muted-foreground">
        After each run the desk uploads the public briefings (stories, sources and trends only) to a{" "}
        <strong>private</strong> bucket, and the website build reads them from there, so the public site never
        needs to reach this server. Use a bucket that is separate from your backups and is not public.
        Enter this bucket's own connection below, or leave the endpoint and keys blank to reuse the ones saved
        under Backups.
      </p>
      {data.using_backup_keys && (
        <p className="mt-3 rounded-sm border border-border bg-muted/40 p-2 text-sm" data-testid="site-store-using-backup">
          Currently using the endpoint and keys saved under Backups. Enter keys below to use separate ones.
        </p>
      )}
      {!data.credentials_ready && (
        <p className="mt-3 rounded-sm border border-amber-500/40 bg-amber-500/10 p-2 text-sm">
          Enter the endpoint and an access key + secret below, then save.
        </p>
      )}
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Bucket</span>
          <Input value={bucket} onChange={(e) => setBucket(e.target.value)} placeholder="wvedtalk-briefings" data-testid="site-store-bucket" />
        </label>
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Folder (optional)</span>
          <Input value={prefix} onChange={(e) => setPrefix(e.target.value)} placeholder="briefings" data-testid="site-store-prefix" />
          <span className="block text-xs text-muted-foreground">
            Written to <code>{prefix ? `${prefix.replace(/^\/+|\/+$/g, "")}/` : ""}briefings.json</code>
          </span>
        </label>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <label className="block space-y-1 sm:col-span-2">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Endpoint</span>
          <Input
            value={endpoint}
            onChange={(e) => setEndpoint(e.target.value)}
            placeholder="https://<ACCOUNT_ID>.r2.cloudflarestorage.com"
            data-testid="site-store-endpoint"
          />
          <span className="block text-xs text-muted-foreground">
            Cloudflare R2: your account's S3 endpoint (Cloudflare dashboard → R2 → API). Blank = use Backups'.
          </span>
        </label>
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Access key ID</span>
          <Input
            value={accessKey}
            onChange={(e) => setAccessKey(e.target.value)}
            placeholder={data.access_key_id_mask || "Paste the key ID"}
            autoComplete="off"
            data-testid="site-store-access-key"
          />
        </label>
        <label className="block space-y-1">
          <span className="text-xs tracking-wide text-muted-foreground uppercase">Secret access key</span>
          <Input
            type="password"
            value={secret}
            onChange={(e) => setSecret(e.target.value)}
            placeholder={data.secret_access_key_set ? "•••••••• (saved; leave blank to keep)" : "Paste the secret"}
            autoComplete="new-password"
            data-testid="site-store-secret"
          />
        </label>
      </div>
      <label className="mt-3 flex items-center gap-2 text-sm">
        <input type="checkbox" checked={enabled} onChange={(e) => setEnabled(e.target.checked)} data-testid="site-store-enabled" />
        Upload the briefings after every run (and before rebuilding the website)
      </label>
      <div className="mt-4 flex flex-wrap gap-2">
        <Button onClick={save} disabled={!!busy} data-testid="site-store-save">
          {busy === "save" && <Loader2 className="size-4 animate-spin" />} Save
        </Button>
        <Button variant="outline" onClick={test} disabled={!!busy || !data.configured} data-testid="site-store-test">
          {busy === "test" && <Loader2 className="size-4 animate-spin" />} Test connection
        </Button>
        <Button variant="outline" onClick={publish} disabled={!!busy || !data.configured} data-testid="site-store-publish">
          {busy === "publish" ? <Loader2 className="size-4 animate-spin" /> : <Upload className="size-4" />} Upload all briefings now
        </Button>
      </div>
      {data.last && (
        <p className={`mt-3 text-sm ${data.last.ok ? "text-muted-foreground" : "text-destructive"}`} data-testid="site-store-last">
          Last upload: {new Date(data.last.at).toLocaleString()} ·{" "}
          {data.last.ok ? `${data.last.count} briefing${data.last.count === 1 ? "" : "s"}` : data.last.error}
        </p>
      )}
    </section>
  );
}
