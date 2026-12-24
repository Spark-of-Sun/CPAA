"use client"

import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState } from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { MessageCircleMore, PanelLeft, Plus } from "lucide-react"
import { toast } from "sonner"
import { api, ChatMessage, LinkingStatus, WebChat, WebChatPage } from "@/lib/api"
import { recall, remember, useRemembered } from "@/lib/remember"
import { useGuest } from "@/contexts/guest-context"
import { useGreeting } from "@/hooks/use-greeting"
import { BrandMark } from "@/components/brand"
import { ChatList } from "@/components/chat/chat-list"
import { Composer } from "@/components/chat/composer"
import { Message } from "@/components/chat/message"
import { EmptyState, ErrorState, Loading, Notice, PageHeader } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetTitle, SheetTrigger } from "@/components/ui/sheet"

const POLL = 2000
const EXAMPLES = ["What’s on my calendar tomorrow?", "Summarise my unread emails", "Remind me to submit the report on Friday at 5 pm", "What can you do for me?"]

type Open = { id: string; messages: ChatMessage[]; more: boolean; replying: boolean; awaiting: boolean }

const failure = async (res: Response | null) => {
  const detail = await res?.json().then((b) => b.detail).catch(() => null)
  return typeof detail === "string" ? detail : "Check your connection, then try again."
}

export default function ChatsPage() {
  const { isGuest } = useGuest()
  if (isGuest) {
    return (
      <div className="max-w-3xl space-y-8">
        <PageHeader title="Chats" description="Talk to Kai here on the website. These chats don’t appear in WhatsApp." />
        <EmptyState icon={MessageCircleMore} title="Sign in to chat with Kai" action={<Button asChild><a href={api.login()}>Sign in</a></Button>}>
          You also need a verified WhatsApp number.
        </EmptyState>
      </div>
    )
  }
  return <Suspense fallback={<Loading label="Opening your chats" />}><Chats /></Suspense>
}

function Chats() {
  const router = useRouter()
  const id = useSearchParams().get("c")
  const greeting = useGreeting()
  const { user } = useGuest()

  const [chats, setChats] = useRemembered<WebChat[]>("chats", [])
  const [open, setOpen] = useState<Open | null>(null)
  const [failed, setFailed] = useState(false)
  const [drafts, setDrafts] = useState<Record<string, string>>({}) // unsent text stays with its chat
  const [sending, setSending] = useState<{ chat: string | null; text: string; became?: string } | null>(null)
  const [verified, setVerified] = useState<boolean | null>(() => recall<LinkingStatus>("linking")?.linked ?? null) // null: not known yet; the server checks every message
  const [listOpen, setListOpen] = useState(false)
  const [stopping, setStopping] = useState<string | null>(null)

  const scroller = useRef<HTMLDivElement>(null)
  const atEnd = useRef(true)
  const currentId = useRef(id)
  useEffect(() => { currentId.current = id }, [id])
  const shown = open?.id === id ? open : null
  const draft = drafts[id ?? ""] ?? ""
  const pendingText = sending && sending.chat === id ? sending.text : null

  // A new chat's first message stays on screen until the address has changed to that chat
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- waits for the router
    if (sending?.became && sending.became === id) setSending(null)
  }, [sending, id])
  const busy = !!sending || !!shown?.replying || (!!id && !shown)

  const go = useCallback((next: string | null) => {
    setListOpen(false)
    setFailed(false)
    atEnd.current = true
    router.push(next ? `/dashboard/chats?c=${next}` : "/dashboard/chats", { scroll: false })
  }, [router])

  const loadList = useCallback(async () => {
    const res = await api.getChats().catch(() => null)
    if (res?.ok) setChats((await res.json()).chats)
    else toast.error("Your chats couldn’t be listed.", { description: await failure(res) })
  }, [setChats])

  useEffect(() => { loadList() }, [loadList])

  useEffect(() => {
    api.getLinkingStatus().then(async (res) => { 
      if (!res.ok) return
      const linking: LinkingStatus = await res.json()
      remember("linking", linking)
      setVerified(linking.linked)
    }).catch(() => {})
  }, [])

  const load = useCallback(async (chat: string) => {
    const res = await api.getChat(chat).catch(() => null)
    if (res?.status === 404) {
      toast.error("This chat doesn’t exist any more.")
      return router.replace("/dashboard/chats")
    }
    if (!res?.ok) return setFailed(true)
    const page: WebChatPage = await res.json()
    setFailed(false)
    setOpen({ id: page.id, messages: page.messages, more: page.more, replying: page.replying, awaiting: page.awaiting_approval })
  }, [router])

  const needsLoad = !!id && open?.id !== id
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- the state is set when the reply arrives
    if (needsLoad) load(id)
  }, [needsLoad, id, load])

  // Ask for the reply until it is there. It is also saved if this page is closed meanwhile.
  const waitingFor = shown?.replying ? shown.id : null
  const lastId = shown?.messages.at(-1)?.id ?? 0
  useEffect(() => {
    if (!waitingFor) return
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    const check = async () => {
      const res = await api.getChat(waitingFor, { after: lastId }).catch(() => null)
      if (stop) return
      if (res?.status === 404) return load(waitingFor)
      if (res?.ok) {
        const page: WebChatPage = await res.json()
        if (stop) return
        if (!page.replying) {
          setOpen((o) => o?.id === page.id ? {
            ...o, replying: false, awaiting: page.awaiting_approval,
            messages: [...o.messages, ...page.messages.filter((m) => m.id > (o.messages.at(-1)?.id ?? 0))],
          } : o)
          if (!page.messages.length) toast.error("Kai didn’t finish that reply.", { description: "Please send your message again." })
          return loadList()
        }
      }
      timer = setTimeout(check, POLL)
    }
    timer = setTimeout(check, POLL / 2)
    return () => { stop = true; clearTimeout(timer) }
  }, [waitingFor, lastId, load, loadList])

  // Follow new messages, unless the reader has scrolled up
  useLayoutEffect(() => {
    const el = scroller.current
    if (el && atEnd.current) el.scrollTop = el.scrollHeight
  }, [shown, pendingText])

  const send = async (text: string, fromDraft = false) => {
    text = text.trim()
    if (!text || busy) return
    const chat = id
    atEnd.current = true
    setSending({ chat, text })
    if (fromDraft) setDrafts((d) => ({ ...d, [chat ?? ""]: "" }))
    const res = await api.sendChat(text, chat).catch(() => null)
    if (res?.ok) {
      const { message, ...info }: WebChat & { message: ChatMessage } = await res.json()
      const same = chat && open?.id === chat
      setOpen((o) => currentId.current !== chat ? o : { // they opened another chat meanwhile
        id: info.id, more: same ? !!o?.more : false, replying: true, awaiting: false, messages: [...(same && o ? o.messages : []), message],
      })
      setChats((all) => [info, ...all.filter((c) => c.id !== info.id)])
      if (!chat && !currentId.current) {
        setSending({ chat, text, became: info.id })
        return router.replace(`/dashboard/chats?c=${info.id}`, { scroll: false })
      }
    } else {
      setDrafts((d) => ({ ...d, [chat ?? ""]: d[chat ?? ""] || (fromDraft ? text : "") })) // nothing typed is lost
      toast.error("Your message wasn’t sent.", { description: await failure(res) })
      if (res?.status === 409 && chat) load(chat)
      if (res?.status === 403) setVerified(false)
    }
    setSending(null)
  }

  const stop = async (chat: string) => {
    setStopping(chat)
    const res = await api.stopChat(chat).catch(() => null)
    if (!res?.ok) toast.error("Kai couldn’t be stopped.", { description: await failure(res) })
    else {
      const page: WebChatPage = await res.json()
      setOpen((o) => o?.id === page.id ? {
        ...o, replying: page.replying, awaiting: page.awaiting_approval,
        messages: [...o.messages, ...page.messages.filter((m) => m.id > (o.messages.at(-1)?.id ?? 0))],
      } : o)
    }
    setStopping((s) => (s === chat ? null : s))
  }

  const showOlder = async () => {
    if (!shown) return
    const res = await api.getChat(shown.id, { before: shown.messages[0].id }).catch(() => null)
    if (!res?.ok) return void toast.error("Older messages couldn’t be loaded.", { description: await failure(res) })
    const page: WebChatPage = await res.json()
    const el = scroller.current
    const fromEnd = el ? el.scrollHeight - el.scrollTop : 0
    atEnd.current = false
    setOpen((o) => o?.id === page.id ? { ...o, more: page.more, messages: [...page.messages, ...o.messages] } : o)
    requestAnimationFrame(() => { if (el) el.scrollTop = el.scrollHeight - fromEnd }) // stay where they were reading
  }

  const rename = async (chat: string, title: string) => {
    const before = chats
    setChats((all) => all.map((c) => c.id === chat ? { ...c, title } : c))
    const res = await api.renameChat(chat, title).catch(() => null)
    if (!res?.ok) {
      setChats(before)
      toast.error("The chat wasn’t renamed.", { description: await failure(res) })
    }
  }

  const remove = async (chat: string) => {
    const res = await api.deleteChat(chat).catch(() => null)
    if (!res?.ok && res?.status !== 404) return void toast.error("The chat wasn’t deleted.", { description: await failure(res) })
    setChats((all) => all.filter((c) => c.id !== chat))
    toast.success("Chat deleted")
    if (chat === id) {
      setListOpen(false)
      router.replace("/dashboard/chats")
    }
  }

  const list = <ChatList chats={chats} current={id} onOpen={go} onNew={() => go(null)} onRename={rename} onDelete={remove} />
  const title = chats.find((c) => c.id === id)?.title ?? (id ? "" : "New chat")
  const empty = !id && !pendingText
  const composer = verified === false ? (
    <Notice title="Verify your WhatsApp number to chat" action={<Button asChild size="sm"><Link href="/dashboard/whatsapp">Verify number</Link></Button>}>
      Kai only answers people with a verified number. Your chats here still won’t appear in WhatsApp.
    </Notice>
  ) : <Composer value={draft} onChange={(v) => setDrafts((d) => ({ ...d, [id ?? ""]: v }))} onSend={() => send(draft, true)} busy={busy} focusKey={id}
    onStop={shown?.replying ? () => stop(shown.id) : undefined} stopping={!!shown && stopping === shown.id} />

  return (
    <div className="flex h-full">
      <aside className="bg-muted hidden w-64 shrink-0 border-r lg:block">{list}</aside>

      <section className="flex min-w-0 flex-1 flex-col">
        <div className="flex h-12 shrink-0 items-center gap-1 border-b px-2 lg:hidden">
          <Sheet open={listOpen} onOpenChange={setListOpen}>
            <SheetTrigger asChild><Button variant="ghost" size="icon" aria-label="Show your chats"><PanelLeft /></Button></SheetTrigger>
            <SheetContent side="left" className="w-72 gap-0 p-0 pt-10">
              <SheetTitle className="sr-only">Your chats</SheetTitle>
              <SheetDescription className="sr-only">Open an earlier chat or start a new one</SheetDescription>
              {list}
            </SheetContent>
          </Sheet>
          <p className="min-w-0 flex-1 truncate text-center text-sm font-semibold">{title}</p>
          <Button variant="ghost" size="icon" aria-label="New chat" onClick={() => go(null)}><Plus /></Button>
        </div>

        {empty ? (
          <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4">
            <div className="m-auto w-full max-w-2xl py-8">
              <BrandMark className="anim-pop mx-auto size-12" />
              <h1 className="mt-4 text-center text-2xl font-bold tracking-tight sm:text-3xl">{greeting}{user?.name ? `, ${user.name.split(" ")[0]}` : ""}</h1>
              <p className="text-muted-foreground mt-2 mb-6 text-center">What can Kai do for you?</p>
              {composer}
              {verified !== false && <ul className="mt-4 flex flex-wrap justify-center gap-2">
                {EXAMPLES.map((text) => (
                  <li key={text}><Button variant="outline" size="sm" className="h-auto rounded-full py-1.5 font-medium whitespace-normal" onClick={() => send(text)}>{text}</Button></li>
                ))}
              </ul>}
            </div>
          </div>
        ) : (
          <>
            <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto px-4"
              onScroll={(e) => { const el = e.currentTarget; atEnd.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80 }}>
              <h1 className="sr-only">{title || "Chat"}</h1>
              <div className="mx-auto w-full max-w-3xl py-6">
                {!shown && !pendingText && (failed ? <ErrorState message="This chat couldn’t be loaded." onRetry={() => { setFailed(false); load(id!) }} /> : <Loading label="Opening the chat" />)}
                {shown?.more && <div className="mb-6 text-center"><Button variant="outline" size="sm" onClick={showOlder}>Show older messages</Button></div>}
                <ol role="log" aria-label="Messages" className="space-y-6">
                  {shown?.messages.map((m, n) => (
                    <Message key={m.id} message={m} onAnswer={send}
                      waiting={shown.awaiting && verified !== false && !sending && !shown.replying && n === shown.messages.length - 1} />
                  ))}
                  {pendingText && <Message message={{ id: 0, role: "user", content: pendingText, created_at: "" }} waiting={false} onAnswer={send} />}
                  {(pendingText || shown?.replying) && (
                    <li className="flex items-center gap-3">
                      <BrandMark className="size-6" />
                      <span className="text-muted-foreground flex items-center gap-2 text-sm">
                        {shown && stopping === shown.id ? "Stopping" : "Kai is thinking"}
                        <span aria-hidden="true" className="flex gap-1">
                          {[0, 1, 2].map((i) => <span key={i} className="bg-primary size-1.5 rounded-full" style={{ animation: `typing-dot 1s ${i * 0.15}s infinite` }} />)}
                        </span>
                      </span>
                    </li>
                  )}
                </ol>
              </div>
            </div>
            <div className="shrink-0 px-4 pt-1 pb-4"><div className="mx-auto w-full max-w-3xl">{composer}</div></div>
          </>
        )}
      </section>
    </div>
  )
}
