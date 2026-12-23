"use client"

import { CSSProperties, useEffect, useRef, useState } from "react"
import { Send } from "lucide-react"
import { cn } from "@/lib/utils"

type Answer = "yes" | "no" | null
const at = (seconds: number) => ({ "--d": `${seconds}s` }) as CSSProperties

function Bubble({ from, children, className, style }: { from: "you" | "kai"; children: React.ReactNode; className?: string; style?: CSSProperties }) {
  return (
    <div style={style} className={cn("anim-msg w-fit max-w-[88%] rounded-2xl px-4 py-2.5 text-[0.9375rem] leading-snug",
      from === "you" ? "bg-bubble ml-auto origin-bottom-right rounded-br-sm" : "bg-card origin-bottom-left rounded-bl-sm", className)}>
      <span className="sr-only">{from === "you" ? "You: " : "Kai: "}</span>
      {children}
    </div>
  )
}

function Tick() {
  return (
    <svg viewBox="0 0 20 20" aria-hidden="true" className="size-4">
      <path d="m4 10.5 4 4L16.5 6" pathLength={1} strokeDasharray={1} fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"
        style={{ animation: "draw 0.35s 0.15s ease-out both" }} />
    </svg>
  )
}

/** The product's one rule, played out and then handed over: nothing is sent until you say yes. */
export function ApprovalDemo() {
  const [answer, setAnswer] = useState<Answer>(null)
  const [replayed, setReplayed] = useState(false)
  const restart = useRef<HTMLButtonElement>(null)
  const yes = useRef<HTMLButtonElement>(null)

  // The pressed button disappears, so keep keyboard focus in the conversation
  useEffect(() => {
    if (answer) restart.current?.focus({ preventScroll: true })
    else if (replayed) yes.current?.focus({ preventScroll: true })
  }, [answer, replayed])

  return (
    <section aria-label="Example conversation with Kai" className="bg-field-deep rounded-3xl p-4 shadow-2xl shadow-black/30 sm:p-7">
      <div className="space-y-3">
        <Bubble from="you" style={at(0.3)}>Tell Priya the review moved to Thursday at 3</Bubble>

        <div className="relative">
          {/* Kai is typing, just before the card arrives */}
          <div aria-hidden="true" className="bg-card absolute top-0 left-0 flex gap-1.5 rounded-2xl rounded-bl-sm px-4 py-3.5 opacity-0"
            style={{ animation: "typing-window 1.3s 0.95s linear both" }}>
            {[0, 1, 2].map((i) => <span key={i} className="bg-primary size-2 rounded-full" style={{ animation: `typing-dot 1s ${i * 0.15}s infinite` }} />)}
          </div>

          <div style={at(2.2)} className={cn("anim-msg bg-card relative max-w-[92%] origin-bottom-left overflow-hidden rounded-2xl rounded-bl-sm border-2 transition-colors duration-300",
            answer ? "border-card" : "border-attention-border")}>
            <p className={cn("flex items-center gap-1.5 px-4 py-2 text-sm font-semibold transition-colors duration-300",
              answer === "yes" ? "bg-foreground fill-ink text-background" : answer === "no" ? "bg-secondary text-muted-foreground" : "bg-highlight fill-glow text-highlight-foreground")}>
              {answer === "yes" ? <><Tick /> Sent</> : answer === "no" ? "Not sent" : <><span aria-hidden="true" className="bg-highlight-foreground size-2 animate-pulse rounded-full" /> Waiting for your yes</>}
            </p>
            <div className={cn("space-y-2.5 px-4 py-3.5 text-[0.9375rem] leading-snug transition-opacity duration-300", answer === "no" && "opacity-50")}>
              <p><span className="text-muted-foreground">To</span> priya@example.com</p>
              <p><span className="text-muted-foreground">Subject</span> Review moved to Thursday, 3 PM</p>
              <p className="border-t pt-2.5">Hi Priya, the review has moved to Thursday at 3 PM. Does that still work for you?</p>
            </div>
          </div>
          {answer === "yes" && (
            <Send aria-hidden="true" className="fill-highlight text-highlight-foreground absolute top-1/2 left-1/2 size-12" style={{ animation: "fly 0.95s ease-in both" }} />
          )}
        </div>

        <div aria-live="polite" className="min-h-[6.5rem] space-y-3">
          {answer ? (
            <>
              <Bubble from="you">{answer}</Bubble>
              <Bubble from="kai" style={at(0.45)}>{answer === "yes" ? "Sent!" : "Cancelled. Nothing was sent."}</Bubble>
            </>
          ) : (
            <Bubble from="kai" style={at(replayed ? 0 : 2.8)}>Reply <strong>yes</strong> to go ahead, or <strong>no</strong> to cancel.</Bubble>
          )}
        </div>
      </div>

      <div className="mt-2 flex items-center gap-2 border-t border-white/20 pt-4">
        {answer ? (
          <button ref={restart} type="button" onClick={() => { setReplayed(true); setAnswer(null) }}
            className="h-10 rounded-lg border border-white/40 px-4 text-sm font-semibold text-white transition active:scale-95 hover:bg-white/10 focus-visible:outline-white">
            Try the other answer
          </button>
        ) : (
          <>
            <span className="mr-auto text-sm text-white/85">Your reply</span>
            <button type="button" onClick={() => setAnswer("no")}
              className="h-10 rounded-lg border border-white/40 px-5 text-sm font-semibold text-white transition active:scale-95 hover:bg-white/10 focus-visible:outline-white">No</button>
            <button ref={yes} type="button" onClick={() => setAnswer("yes")} style={{ animation: "nudge 1.8s 3.6s ease-out 4" }}
              className="bg-highlight fill-glow text-highlight-foreground h-10 rounded-lg px-6 text-sm font-semibold transition active:scale-95 hover:brightness-105 focus-visible:outline-white">Yes</button>
          </>
        )}
      </div>
    </section>
  )
}
