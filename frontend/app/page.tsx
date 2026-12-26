import type { CSSProperties } from "react"
import Link from "next/link"
import { ApprovalDemo } from "@/components/site/approval-demo"
import { Points, SiteShell } from "@/components/site/site-page"
import { StartButtons } from "@/components/site/start-buttons"
import { AppWall } from "@/components/site/app-wall"
import { TriageDemo } from "@/components/site/triage-demo"
import { Reveal } from "@/components/reveal"
import { Button } from "@/components/ui/button"

const REQUESTS = [
  { ask: "Find 30 minutes with Alex tomorrow afternoon", does: "Checks the calendars, suggests free times if there is a clash, and drafts the invitation." },
  { ask: "What needs a reply today?", does: "Reads your unread email and gives you a short list, with the tasks it found." },
  { ask: "Remind me to send the invoice on Friday at 10", does: "Adds it to your tasks and messages you on WhatsApp when it’s time." },
  { ask: "What did we agree about the leave policy?", does: "Looks through your notes and recent messages, and answers from what they say." },
]

const CONTROL = [
  { title: "You approve every send", text: "Sending, inviting, sharing and deleting wait for your yes. That rule is enforced in code, not left to the AI." },
  { title: "We never see your passwords", text: "You sign in on each app’s own page. Composio, our integration provider, holds the access." },
  { title: "Stored encrypted", text: "Chat history, notes and alerts are encrypted before they are saved, and history is removed after a year." },
  { title: "A record you can check", text: "The dashboard lists what Kai has done for you. Message contents are never written to that list." },
]

const STEPS = [
  { title: "Request access", text: "We’re in a pilot, so your WhatsApp number has to be added to our list first." },
  { title: "Sign in and link your number", text: "Send “hi” to Kai’s number first, then enter the 6-digit code you receive on WhatsApp." },
  { title: "Connect your integrations", text: "Pick any of the hundreds available. You can disconnect them at any time." },
  { title: "Message Kai", text: "Write the way you’d write to a colleague. There is no app to install." },
]

const H2 = "text-3xl font-bold tracking-tight sm:text-4xl"

const step = (i: number) => ({ "--i": i }) as CSSProperties

/** The logo's message shape, drifting behind the headline */
function DriftingMessage({ className, turn, seconds }: { className: string; turn: string; seconds: number }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden="true" className={`anim-drift absolute ${className}`} style={{ "--r": turn, "--t": `${seconds}s` } as CSSProperties}>
      <path fill="currentColor" d="M27.54 7.02A14.2 14.2 0 0 0 3.1 20.6L3.3 29.6l7.1-.8a14.2 14.2 0 0 0 17.14-3.82 2.5 2.5 0 0 0-3.88-3.16 9.2 9.2 0 1 1 0-11.64 2.5 2.5 0 0 0 3.88-3.16Z" />
    </svg>
  )
}

export default function HomePage() {
  return (
    <SiteShell>
      <section className="bg-field relative isolate overflow-hidden text-white">
        <div className="absolute inset-0 -z-10">
          <DriftingMessage className="-top-16 left-[38%] size-72 text-white/[0.06]" turn="-10deg" seconds={17} />
          <DriftingMessage className="-bottom-24 -left-16 size-80 text-white/[0.05]" turn="8deg" seconds={21} />
<div aria-hidden="true" className="anim-sunrise sun absolute -right-24 -bottom-40 size-[26rem] sm:right-[2%] sm:-bottom-44 sm:size-[38rem]" />
        </div>
        <div className="mx-auto grid max-w-6xl items-center gap-12 px-5 py-14 sm:px-8 lg:grid-cols-[1.05fr_1fr] lg:gap-16 lg:py-24">
          <div>
            <h1 className="text-[2.75rem] leading-[1.05] font-bold tracking-[-0.03em] sm:text-6xl">
              Your email and calendar, handled on WhatsApp
            </h1>
            <p className="mt-6 max-w-lg text-lg leading-relaxed text-white/90">
              Tell Kai what you need in your own words. It checks your calendar, writes the message, and waits. Nothing is sent until you reply yes.
            </p>
            <div className="mt-8"><StartButtons onColour /></div>
          </div>
          <div className="text-foreground"><ApprovalDemo /></div>
        </div>
      </section>

      <section className="py-16 sm:py-24">
        <div className="mx-auto grid max-w-6xl items-end gap-x-16 gap-y-6 px-5 sm:px-8 lg:grid-cols-[1.2fr_1fr]">
          <h2 className={H2}>Choose from hundreds of integrations</h2>
          <p className="text-muted-foreground max-w-prose text-lg leading-relaxed">
            Search for the ones you use, sign in once, and Kai can work with them. You can also just write “connect Spotify” on WhatsApp.
          </p>
        </div>
        <div className="mt-12"><AppWall /></div>
        <div className="mx-auto mt-10 flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-3 px-5 sm:px-8">
          <Button asChild size="lg"><Link href="/dashboard/integrations">Browse all integrations</Link></Button>
          <p className="text-muted-foreground">Can’t find yours? You can request it there.</p>
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-16 sm:px-8 sm:py-24">
        <h2 className={H2}>Write it like a message</h2>
        <ul className="mt-8 space-y-4">
          {REQUESTS.map((r) => (
            <Reveal key={r.ask} as="li" className="grid items-center gap-x-10 gap-y-3 py-3 md:grid-cols-[1fr_1.1fr]">
              <p className="anim-msg bg-foreground fill-ink text-background w-fit origin-bottom-right rounded-2xl rounded-br-sm px-5 py-3 text-lg font-medium md:ml-auto">{r.ask}</p>
              <p className="anim-msg bg-attention w-fit max-w-prose origin-bottom-left rounded-2xl rounded-bl-sm px-5 py-3 leading-relaxed" style={{ "--d": "0.55s" } as CSSProperties}>{r.does}</p>
            </Reveal>
          ))}
        </ul>
      </section>

      <section className="bg-tint">
        <div className="mx-auto grid max-w-6xl items-center gap-x-16 gap-y-10 px-5 py-16 sm:px-8 sm:py-24 lg:grid-cols-[1fr_1.25fr]">
          <div>
            <h2 className={H2}>Hear about what matters</h2>
            <p className="text-muted-foreground mt-4 max-w-prose text-lg leading-relaxed">
              Kai rates new emails and messages together, every 15 minutes by default. You choose the people and phrases that skip the wait.
            </p>
          </div>
          <TriageDemo />
        </div>
      </section>

      <section className="bg-field-deep text-white">
        <div className="mx-auto grid max-w-6xl gap-x-16 gap-y-10 px-5 py-16 sm:px-8 sm:py-24 lg:grid-cols-[1fr_2fr]">
          <div>
            <h2 className={H2}>You stay in charge</h2>
            <p className="mt-5"><Link href="/security" className="font-semibold text-white underline underline-offset-4">Read about security</Link></p>
          </div>
          <Points columns items={CONTROL} className="[&_dd]:text-white/80" />
        </div>
      </section>

      <section className="mx-auto max-w-6xl px-5 py-16 sm:px-8 sm:py-24">
        <h2 className={H2}>Getting started</h2>
        <Reveal as="ol" className="relative mt-12 grid gap-x-8 gap-y-8 sm:grid-cols-2 lg:grid-cols-4">
          <li aria-hidden="true" className="anim-grow-x step-line absolute top-[1.15rem] right-[calc(25%-2.5rem)] left-4 hidden h-1 rounded-full lg:block" />
          {STEPS.map((s, i) => (
            <li key={s.title} className="relative">
              <span aria-hidden="true" style={step(i * 4)} className="anim-pop bg-foreground fill-ink text-background ring-background flex size-10 items-center justify-center rounded-full text-lg font-bold ring-8">{i + 1}</span>
              <p className="mt-5 text-lg font-semibold">{s.title}</p>
              <p className="text-muted-foreground mt-1.5 leading-relaxed">{s.text}</p>
            </li>
          ))}
        </Reveal>
        <Button asChild size="lg" className="mt-12"><Link href="/request-access">Request access</Link></Button>
      </section>
    </SiteShell>
  )
}
