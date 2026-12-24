"use client"

import { CSSProperties, ReactNode, useCallback, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { api, AppRequest, Catalog, CatalogApp, Tool } from "@/lib/api"
import { recall, remember, useRemembered } from "@/lib/remember"
import { appLabel } from "@/lib/apps"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { POPULAR_APPS } from "@/lib/popular-apps"
import { useGuest } from "@/contexts/guest-context"
import { ConfirmDialog, EmptyState, ErrorState, Loading, PageHeader, RowList, Section, Segmented, Status, type Tone } from "@/components/dashboard/page"
import { RequestAppDialog } from "@/components/dashboard/request-app"
import { ToolLogo } from "@/components/tool-logo"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect } from "@/components/ui/native-select"
import { toast } from "sonner"
import { Check, Loader2, Plug, Plus, Search } from "lucide-react"

const REQUEST_STATUS: Record<AppRequest["status"], { text: string; tone: Tone }> = {
  new: { text: "Requested", tone: "neutral" },
  reviewing: { text: "Being reviewed", tone: "attention" },
  planned: { text: "Planned", tone: "attention" },
  added: { text: "Added", tone: "strong" },
  declined: { text: "Not possible", tone: "neutral" },
}
const WAIT_FOR_SIGN_IN = 3 * 60_000
const PAGE = 24

type View = "all" | "connected" | "available" | "request"
type Listed = Pick<CatalogApp, "slug" | "name" | "description" | "logo" | "categories">

const SEARCH_IN: Record<View, string> = {
  all: "Search all available and connected integrations", connected: "Search your connected integrations", available: "Search available integrations", request: "Search integrations on request",
}

const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]/g, "")

/** Name matches first, then descriptions and categories. */
function find<T extends Listed>(apps: T[], query: string, category: string) {
  const q = plain(query), words = query.toLowerCase().trim()
  const inCategory = category ? apps.filter((a) => a.categories.includes(category)) : apps
  if (!words) return inCategory
  const byName = inCategory.filter((a) => q && (plain(a.name).includes(q) || plain(a.slug).includes(q)))
  const starts = (a: T) => (plain(a.name).startsWith(q) ? 0 : 1)
  const byText = inCategory.filter((a) => !byName.includes(a) && `${a.description} ${a.categories.join(" ")}`.toLowerCase().includes(words))
  return [...byName.sort((a, b) => starts(a) - starts(b)), ...byText]
}

/** Shown when the full list can't be reached, so the page is never empty. */
const FALLBACK: Catalog = {
  apps: POPULAR_APPS.map((a) => ({ slug: a.slug, name: a.name, description: "", logo: a.logo, categories: [], tools: 0, how: "sign_in", access: "open" })),
  matches: POPULAR_APPS.length, total: 0, categories: [],
}

function Logo({ app }: { app: Pick<CatalogApp, "slug" | "logo"> }) {
  // Logos are drawn for light backgrounds
  return (
    <span className="flex size-11 shrink-0 items-center justify-center rounded-xl border bg-white transition-transform duration-300 group-hover:-rotate-3 group-hover:scale-105">
      <ToolLogo name={app.slug} logoUrl={app.logo || undefined} alt="" />
    </span>
  )
}

function AppCard({ app, index, note, children }: { app: Listed; index: number; note?: ReactNode; children: ReactNode }) {
  return (
    <li style={{ "--i": Math.min(index % PAGE, 14) } as CSSProperties}
      className="anim-row bg-card group hover:border-primary/60 flex flex-col rounded-xl border p-4 transition duration-200 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-black/10">
      <div className="flex items-center gap-3">
        <Logo app={app} />
        <div className="min-w-0">
          <p className="truncate font-semibold">{app.name}</p>
          {app.categories[0] && <p className="text-muted-foreground truncate text-sm first-letter:uppercase">{app.categories[0]}</p>}
        </div>
      </div>
      <p className="text-muted-foreground mt-3 line-clamp-2 flex-1 text-sm leading-relaxed">{app.description}</p>
      <div className="mt-4 flex min-h-8 items-center justify-between gap-3">
        <span className="text-muted-foreground text-xs">{note}</span>
        {children}
      </div>
    </li>
  )
}

/** A titled grid that shows its cards a page at a time. */
function AppGrid<T extends Listed>({ title, apps, card, total, onMore, loading }: {
  title: string; apps: T[]; card: (app: T, index: number) => ReactNode
  /** For lists that come from the server in parts */
  total?: number; onMore?: () => void; loading?: boolean
}) {
  const [page, setPage] = useState(PAGE)
  const count = total ?? apps.length
  const shown = onMore ? apps.length : page
  return (
    <Section title={`${title} (${count.toLocaleString()})`}>
      <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{apps.slice(0, shown).map(card)}</ul>
      {count > shown && (
        <div className="flex justify-center">
          <Button variant="outline" aria-label={`Show more ${title.toLowerCase()} integrations`} disabled={loading} onClick={onMore ?? (() => setPage(page + PAGE * 2))}>{loading && <Loader2 className="animate-spin" />} Show more ({(count - shown).toLocaleString()} left)</Button>
        </div>
      )}
    </Section>
  )
}

export default function AppsPage() {
  const { isGuest, requireAuth } = useGuest()
  const [connected, setConnected] = useRemembered<Tool[] | null>("connected", isGuest ? [] : null)
  const [failed, setFailed] = useState(false)
  const [requests, setRequests] = useRemembered<AppRequest[]>("requests", [])
  const [emailAlerts, setEmailAlerts] = useRemembered("email-alerts", false)
  const [catalog, setCatalog] = useRemembered<Catalog | null>("catalog", null)
  const [search, setSearch] = useState("")
  const [category, setCategory] = useState("")
  const [view, setView] = useState<View>("all")
  const [more, setMore] = useState<Pick<Catalog, "apps" | "matches">>(() => recall("catalog:request") ?? { apps: [], matches: 0 }) // on request
  const [loadingMore, setLoadingMore] = useState(false)
  const [moreFailed, setMoreFailed] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const signIn = useRef(0) // only the newest sign-in is waited for
  const latest = useRef(0)
  const [busy, setBusy] = useState<string | null>(null)
  const [waiting, setWaiting] = useState<string | null>(null)
  const [requesting, setRequesting] = useState<string | null>(null)
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])

  const load = useCallback(async () => {
    const [conn, trig, req] = await Promise.all([api.getConnectedTools(), api.getTriggerStatus(), api.getAppRequests()].map((p) => p.catch(() => null)))
    try {
      setFailed(!conn?.ok)
      if (conn?.ok) setConnected((await conn.json()).tools || [])
      if (trig?.ok) setEmailAlerts((await trig.json()).configured)
      if (req?.ok) setRequests((await req.json()).requests || [])
    } catch {
      setFailed(true)
    }
  }, [setConnected, setEmailAlerts, setRequests])

  useEffect(() => {
    if (!isGuest) load()
  }, [isGuest, load])

  useEffect(() => {
    api.getCatalog()
      .then(async (res) => (res.ok ? ((await res.json()) as Catalog) : null))
      .catch(() => null)
      .then((all) => setCatalog((old) => (all?.total ? all : old ?? FALLBACK)))
  }, [setCatalog])

  // The apps on request are too many to load at once, so the server searches them
  useEffect(() => {
    const turn = ++latest.current
    const timer = setTimeout(async () => {
      const res = await api.searchRequestable(search, category).catch(() => null)
      const next: Catalog = res?.ok ? await res.json() : { apps: [], matches: 0, total: 0, categories: [] }
      if (res?.ok && !search && !category) remember("catalog:request", next)
      if (turn === latest.current) {
        setMore(next)
        setMoreFailed(!res?.ok)
      }
    }, search ? 250 : 0)
    return () => clearTimeout(timer)
  }, [search, category, attempt])

  const showMore = async () => {
    const turn = latest.current
    setLoadingMore(true)
    try {
      const res = await api.searchRequestable(search, category, more.apps.length)
      if (!res.ok) toast.error(await errorText(res))
      else if (turn === latest.current) {
        const next: Catalog = await res.json()
        setMore({ apps: [...more.apps, ...next.apps], matches: next.matches })
      }
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setLoadingMore(false)
    }
  }

  const active = new Set((connected ?? []).filter((t) => t.status === "active").map((t) => t.toolkit.toLowerCase()))

  const waitForSignIn = async (app: CatalogApp) => {
    setWaiting(app.slug)
    const until = Date.now() + WAIT_FOR_SIGN_IN
    const turn = ++signIn.current
    while (mounted.current && Date.now() < until) {
      await new Promise((r) => setTimeout(r, 4000))
      if (turn !== signIn.current) return
      const res = await api.getToolStatus(app.slug).catch(() => null)
      if (res?.ok && (await res.json()).status === "active") {
        toast.success(`${app.name} connected`, { description: "Kai can use it right away." })
        await load()
        break
      }
    }
    if (mounted.current) setWaiting((w) => (w === app.slug ? null : w))
  }

  const connect = async (app: CatalogApp) => {
    if (!requireAuth(undefined, { title: `Sign in to connect ${app.name}`, action: `connect ${app.name}` })) return
    // Opened before the request, or the browser would block it as a pop-up
    const tab = app.how === "none" ? null : window.open("", "_blank", "width=600,height=720")
    setBusy(app.slug)
    try {
      const res = await api.connectTool(app.slug)
      if (!res.ok) {
        tab?.close()
        toast.error(await errorText(res))
        return
      }
      const { redirect_url, connected: ready } = await res.json()
      if (ready || !redirect_url) {
        tab?.close()
        toast.success(`${app.name} connected`)
        load()
      } else {
        if (tab) tab.location.href = redirect_url
        else window.location.href = redirect_url
        waitForSignIn(app)
      }
    } catch {
      tab?.close()
      toast.error(NETWORK_ERROR)
    } finally {
      setBusy(null)
    }
  }

  const disconnect = async (slug: string, name: string) => {
    setBusy(slug)
    try {
      const res = await api.disconnectTool(slug)
      if (res.ok) toast.success(`${name} disconnected`)
      else toast.error(await errorText(res))
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setBusy(null)
      load()
    }
  }

  const withdraw = async (r: AppRequest) => {
    try {
      const res = await api.withdrawRequest(r.id)
      if (!res.ok) return void toast.error(await errorText(res))
      setRequests((old) => old.filter((o) => o.id !== r.id))
      toast.success(`Request for ${r.name} withdrawn`)
    } catch {
      toast.error(NETWORK_ERROR)
    }
  }

  const all = catalog?.apps ?? []
  const mine: Listed[] = [...active].map((slug) => [...all, ...more.apps].find((a) => a.slug === slug) ?? { slug, name: appLabel(slug), description: "Connected to your account.", logo: "", categories: [] })
  const rest = all.filter((a) => !active.has(a.slug))
  const on = find(mine, search, category)
  const available = find(rest, search, category)
  const onRequest = more.apps.filter((a) => !active.has(a.slug))
  const views: { value: View; label: string }[] = [
    { value: "all", label: `All ${(on.length + available.length).toLocaleString()}` },
    { value: "connected", label: `Connected ${on.length}` },
    { value: "available", label: `Available ${available.length}` },
    { value: "request", label: `Request your choice ${more.matches.toLocaleString()}` },
  ]
  // Apps on request stay out of All until they are added
  const shows = (v: View) => view === v || (view === "all" && v !== "request")
  const count = (shows("connected") ? on.length : 0) + (shows("available") ? available.length : 0) + (shows("request") ? onRequest.length : 0)
  const filter = `${search}|${category}|${view}` // a new filter starts from the first page
  const query = search.trim()
  // Nothing in this tab: say where the search does have results
  const elsewhere = ([["connected", "Connected", on.length], ["available", "Available", available.length], ["request", "Request your choice", more.matches]] as [View, string, number][])
    .filter(([v, , n]) => !shows(v) && n > 0)

  const openRequests = requests.filter((r) => r.status !== "added")
  const requestFor = (app: Listed) => openRequests.find((r) => plain(r.name) === plain(app.name))

  return (
    <div className="space-y-10">
      <PageHeader
        title="Integrations"
        description="Pick any tool you use. You sign in on the app’s own page, and you can disconnect at any time. On WhatsApp, “connect Spotify” does the same."
        actions={<Button variant="outline" size="sm" onClick={() => setRequesting("")}><Plus /> Request an integration</Button>}
      />

      {failed && <ErrorState message="Your integrations couldn’t be loaded." onRetry={load} />}

      <div className="space-y-3">
        <Segmented label="Show integrations" value={view} options={views} onChange={setView} />
        <div className="flex flex-col gap-3 sm:flex-row">
          <div className="relative flex-1">
            <Search aria-hidden="true" className="text-muted-foreground pointer-events-none absolute top-1/2 left-3 size-4 -translate-y-1/2" />
            <Input type="search" aria-label={SEARCH_IN[view]} placeholder={SEARCH_IN[view]} value={search} onChange={(e) => setSearch(e.target.value)} className="pl-9" />
          </div>
          {!!catalog?.categories.length && (
            <NativeSelect aria-label="Category" value={category} onChange={(e) => setCategory(e.target.value)} className="sm:w-60">
              <option value="">All categories</option>
              {catalog.categories.map((c) => <option key={c} value={c}>{c.charAt(0).toUpperCase() + c.slice(1)}</option>)}
            </NativeSelect>
          )}
        </div>
        <p aria-live="polite" className="sr-only">{catalog ? `${count} integrations found` : ""}</p>
      </div>

      {!catalog || (connected === null && !failed) ? (
        <Loading label="Loading integrations" />
      ) : count === 0 && query && moreFailed && !elsewhere.length ? (
        <ErrorState message="Not every integration could be searched." onRetry={() => setAttempt((n) => n + 1)} />
      ) : count === 0 && (query || view !== "request") ? (
        query ? (
          <EmptyState icon={Plug} title={!elsewhere.length ? `No integration called “${query}” yet` : `“${query}” isn’t in this section`} action={
            elsewhere.length ? (
              <div className="flex flex-wrap justify-center gap-2">
                {elsewhere.map(([v, label, n]) => <Button key={v} size="sm" variant="outline" onClick={() => setView(v)}>{n.toLocaleString()} in {label}</Button>)}
              </div>
            ) : <Button size="sm" onClick={() => setRequesting(query)}>Request it</Button>
          }>
            {elsewhere.length ? "It was found here:" : "Tell us about it and we’ll look into adding it."}
          </EmptyState>
        ) : (
          <EmptyState icon={Plug} title={view === "connected" ? "No integrations connected" : "No integrations here"} action={<Button size="sm" onClick={() => { setCategory(""); setView("available") }}>See available integrations</Button>} />
        )
      ) : (
        <>
          {shows("connected") && on.length > 0 && (
            <AppGrid key={`on|${filter}`} title="Connected" apps={on} card={(app, i) => (
              <AppCard key={app.slug} app={app} index={i} note={app.slug === "gmail"
                ? <Link href="/dashboard/triggers" className="text-primary text-sm font-medium hover:underline">{emailAlerts ? "Alerts are on" : "Turn on alerts"}</Link>
                : <span className="flex items-center gap-1 text-sm"><Check aria-hidden="true" className="size-3.5" /> Ready</span>}>
                <ConfirmDialog
                  trigger={<Button variant="outline" size="sm" aria-label={`Disconnect ${app.name}`} disabled={busy === app.slug}>{busy === app.slug && <Loader2 className="animate-spin" />} Disconnect</Button>}
                  title={`Disconnect ${app.name}?`} description={`Kai can’t use ${app.name} until you connect it again.`}
                  confirmLabel={`Disconnect ${app.name}`} onConfirm={() => disconnect(app.slug, app.name)} />
              </AppCard>
            )} />
          )}
          {shows("available") && available.length > 0 && (
            <AppGrid key={`av|${filter}`} title="Available" apps={available} card={(app, i) => (
              <AppCard key={app.slug} app={app} index={i} note={app.how === "key" ? "Needs an API key" : app.how === "none" ? "No sign-in needed" : ""}>
                <Button size="sm" aria-label={`Connect ${app.name}`} disabled={busy === app.slug} onClick={() => connect(app)}>
                  {(busy === app.slug || waiting === app.slug) && <Loader2 className="animate-spin" />}
                  {waiting === app.slug ? "Waiting. Try again?" : "Connect"}
                </Button>
              </AppCard>
            )} />
          )}
        </>
      )}

      {shows("request") && !!catalog && (
        <div className="space-y-6">
          <div className="bg-field relative isolate flex flex-col gap-5 overflow-hidden rounded-2xl p-6 text-white sm:flex-row sm:items-center sm:justify-between sm:p-8">
            <div>
              <h2 className="text-xl font-bold tracking-tight">Request your choice</h2>
              <p className="mt-2 max-w-prose leading-relaxed text-white/90">Use a niche tool, or one your company built? Tell us its name and what Kai should do with it, and follow the answer here.</p>
            </div>
            <Button className="bg-highlight fill-glow text-highlight-foreground shrink-0" onClick={() => setRequesting(query)}><Plus /> Request any integration</Button>
          </div>

          {openRequests.length > 0 && (
            <Section title="Your requests">
              <RowList>
                {openRequests.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-start justify-between gap-x-4 gap-y-2 px-4 py-3 text-sm">
                    <div className="min-w-0 flex-1 basis-56">
                      <p className="font-medium">{r.name}</p>
                      {r.reason && <p className="text-muted-foreground line-clamp-2">{r.reason}</p>}
                      {r.answer && <p className="mt-1"><span className="font-medium">Our answer:</span> {r.answer}</p>}
                      <p className="text-muted-foreground mt-1 text-xs">Requested {new Date(r.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" })}{r.source === "whatsapp" && " on WhatsApp"}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Status tone={REQUEST_STATUS[r.status].tone}>{REQUEST_STATUS[r.status].text}</Status>
                      <ConfirmDialog trigger={<Button variant="ghost" size="sm" aria-label={`Withdraw request for ${r.name}`}>Withdraw</Button>}
                        title={`Withdraw your request for ${r.name}?`} description="The details you gave are deleted. You can request it again later."
                        confirmLabel="Withdraw request" onConfirm={() => withdraw(r)} />
                    </div>
                  </li>
                ))}
              </RowList>
            </Section>
          )}

          {moreFailed && <ErrorState message="Integrations on request couldn’t be searched." onRetry={() => setAttempt((n) => n + 1)} />}
          {onRequest.length > 0 && (
            <AppGrid title="Available on request" apps={onRequest} total={more.matches} onMore={showMore} loading={loadingMore} card={(app, i) => {
              const asked = requestFor(app)
              return (
                <AppCard key={app.slug} app={app} index={i}>
                  {asked ? <Status tone={REQUEST_STATUS[asked.status].tone}>{REQUEST_STATUS[asked.status].text}</Status>
                    : <Button size="sm" variant="outline" aria-label={`Request ${app.name}`} onClick={() => setRequesting(app.name)}>Request</Button>}
                </AppCard>
              )
            }} />
          )}
        </div>
      )}

      <p className="text-muted-foreground max-w-prose text-sm leading-relaxed">Access tokens are held by Composio, our integration provider. We never see your passwords.</p>

      <RequestAppDialog name={requesting} onClose={() => setRequesting(null)} onSent={(r) => setRequests((old) => [r, ...old.filter((o) => o.id !== r.id)])} />
    </div>
  )
}
