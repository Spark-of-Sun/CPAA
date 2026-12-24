"use client"

import { useCallback, useEffect, useState } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { ExternalLink } from "lucide-react"
import { toast } from "sonner"
import { api, Catalog, User, LinkingStatus } from "@/lib/api"
import { recall, remember } from "@/lib/remember"
import { whatsappUrl } from "@/lib/whatsapp"
import { AppSidebar } from "@/components/app-sidebar"
import { ErrorState, Loading } from "@/components/dashboard/page"
import { SidebarInset, SidebarProvider, SidebarTrigger } from "@/components/ui/sidebar"
import { Button } from "@/components/ui/button"
import { ThemeToggle } from "@/components/theme-toggle"
import { GuestProvider, GUEST_USER } from "@/contexts/guest-context"

export default function DashboardLayout({ children }: { children: React.ReactNode }) {
  const pathname = usePathname()
  const [user, setUser] = useState<User | null>(null)
  const [linking, setLinking] = useState<LinkingStatus | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)

  const loadLinking = useCallback(async () => {
    const res = await api.getLinkingStatus().catch(() => null)
    if (res?.ok) setLinking(await res.json())
  }, [])

  const loadUser = useCallback(async () => {
    const res = await api.getMe().catch(() => null)
    // Only "not signed in" means guest. A busy or restarting server doesn't.
    if (res?.ok) setUser(await res.json())
    else if (res?.status === 401) setUser(GUEST_USER)
    setFailed(!res?.ok && res?.status !== 401)
    setLoading(false)
  }, [])

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set when the replies arrive
    loadUser()
    loadLinking()
  }, [loadUser, loadLinking])

  // Get the integrations ready before their page is opened: they take the longest
  useEffect(() => {
    if (!user || user.isGuest || window.location.pathname === "/dashboard/integrations") return
    const timer = setTimeout(async () => {
      const get = async (key: string, request: () => Promise<Response>, pick: (body: any) => unknown) => { // eslint-disable-line @typescript-eslint/no-explicit-any
        if (recall(key)) return
        const res = await request().catch(() => null)
        const value = res?.ok ? pick(await res.json().catch(() => ({}))) : null
        if (value && !recall(key)) remember(key, value) // the page itself may have been faster
      }
      const list = (d: Catalog) => (d.total ? d : null)
      await Promise.all([get("catalog", api.getCatalog, list), get("catalog:request", () => api.searchRequestable("", ""), list),
        get("connected", api.getConnectedTools, (d) => d.tools)])
    }, 1500) // after the page being looked at
    return () => clearTimeout(timer)
  }, [user])

  // The server sends people here when the sign-in provider can't be reached
  useEffect(() => {
    if (loading || new URLSearchParams(window.location.search).get("signin") !== "unavailable") return
    toast.error("Sign-in isn’t responding right now", { description: "Please try again in a moment.", duration: 10_000 })
    window.history.replaceState(null, "", window.location.pathname)
  }, [loading])

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Loading label="Opening your dashboard" />
      </div>
    )
  }

  if (failed) {
    return (
      <div className="mx-auto flex h-screen max-w-md items-center">
        <ErrorState message="Your dashboard couldn’t be loaded." onRetry={() => { setLoading(true); loadUser(); loadLinking() }} />
      </div>
    )
  }

  const isGuest = !user || user.isGuest === true

  return (
    <GuestProvider initialUser={user} refreshLinking={loadLinking}>
      <SidebarProvider>
        <AppSidebar user={user} linking={linking} />
        <SidebarInset className="min-w-0">
          <header className="bg-background sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b px-4 sm:px-6">
            <SidebarTrigger className="-ml-2" />
            <div className="ml-auto flex items-center gap-1.5">
              <Button asChild size="sm" variant="ghost"><Link href="/help">Help</Link></Button>
              {linking?.linked && (
                <Button asChild size="sm" variant="outline">
                  <a href={whatsappUrl(linking.assistant_number)} target="_blank" rel="noreferrer">
                    Open WhatsApp <ExternalLink />
                  </a>
                </Button>
              )}
              {isGuest && <Button asChild size="sm"><a href={api.login()}>Sign in</a></Button>}
              <ThemeToggle />
            </div>
          </header>

          {isGuest && (
            <p className="bg-attention text-attention-foreground border-b px-4 py-2.5 text-sm sm:px-6">
              You&apos;re looking around as a guest. Sign in to link WhatsApp, connect integrations and save anything.
            </p>
          )}

          {pathname === "/dashboard/chats" && !isGuest
            ? <div className="h-[calc(100dvh-3.5rem)]">{children}</div> // the chat scrolls inside its own frame
            : <div key={pathname} className="anim-page mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-8 lg:py-10">{children}</div>}
        </SidebarInset>
      </SidebarProvider>
    </GuestProvider>
  )
}
