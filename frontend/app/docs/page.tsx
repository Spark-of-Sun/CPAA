import type { Metadata } from "next"
import Link from "next/link"
import { CodeBlock, SitePage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Docs" }

const TOC = [["quickstart", "Quickstart"], ["commands", "WhatsApp commands"], ["architecture", "Architecture"], ["composio", "Integrations"], ["webhooks", "Alerts"], ["memory-engine", "Memory"], ["security", "Security"], ["rate-limits", "Rate limits"]]
const STEPS = [
  ["Sign in", "Use the Sign in button on any page. Accounts are handled by Auth0."],
  ["Link WhatsApp", "The first time, send “hi” on WhatsApp to the Kai number you received from the developers. Then enter your number in the dashboard, choose Send code and type the 6-digit code you receive. During the pilot your number must be on our list first."],
  ["Connect an integration", "Open Integrations and connect Gmail or Google Calendar. You sign in on the app’s own page."],
  ["Send Kai a message", "Try “What are my meetings today?” or “Summarize urgent emails”."],
]
const COMMANDS = [["help", "Shows what Kai can do"], ["/reset", "Starts a new conversation. Memories and tasks are kept."], ["otp or link", "Links the number you’re writing from"], ["unlink", "Removes the link to your account"]]
const LAYERS = [
  ["Interface", "WhatsApp (Meta Cloud API) and the Next.js dashboard", "Chat, settings, tasks and history"],
  ["Gateway", "Cloudflare Tunnel, nginx and a rate limiter", "HTTPS, routing and limits"],
  ["Application", "FastAPI and Python", "Signature checks, verified numbers, approvals, tasks and alerts"],
  ["Integration", "Composio (MCP)", "One interface to Gmail, Calendar, Meet, Slack and hundreds of other integrations"],
  ["Language model", "AWS Bedrock; Gemini, Claude and OpenAI also supported", "Understanding, planning, ranking and writing"],
  ["Data", "PostgreSQL, Redis and Mem0", "Users, tasks, history and knowledge; queues; personal facts"],
]
const H2 = "text-2xl font-bold tracking-tight"
const P = "text-muted-foreground mt-3 max-w-prose leading-relaxed"

export default function DocsPage() {
  return (
    <SitePage title="Docs" lead="How to set up CPAA, and how it works underneath.">
      <div className="grid gap-12 lg:grid-cols-[12rem_minmax(0,1fr)] lg:gap-16">
        <nav aria-label="On this page" className="lg:sticky lg:top-24 lg:self-start">
          <p className="font-semibold">On this page</p>
          <ul className="mt-2">
            {TOC.map(([id, label]) => <li key={id}><a href={`#${id}`} className="text-muted-foreground hover:text-foreground inline-block py-1">{label}</a></li>)}
          </ul>
          <Link href="/api-reference" className="text-primary mt-4 inline-block font-semibold underline underline-offset-4">API reference</Link>
        </nav>
        <div className="min-w-0 space-y-14">
          <section id="quickstart">
            <h2 className={H2}>Quickstart</h2>
            <ol className="mt-6 space-y-6">
              {STEPS.map(([title, text], i) => (
                <li key={title} id={i === 1 ? "whatsapp-linking" : undefined} className="flex gap-4">
                  <span aria-hidden="true" className="bg-secondary flex size-7 shrink-0 items-center justify-center rounded-full text-sm font-semibold">{i + 1}</span>
                  <div><p className="font-semibold">{title}</p><p className="text-muted-foreground mt-1 max-w-prose leading-relaxed">{text}</p></div>
                </li>
              ))}
            </ol>
          </section>
          <section id="commands">
            <h2 className={H2}>WhatsApp commands</h2>
            <dl className="mt-5 divide-y border-y">
              {COMMANDS.map(([c, text]) => (
                <div key={c} className="grid gap-1 py-3 sm:grid-cols-[9rem_1fr]"><dt className="font-semibold">{c}</dt><dd className="text-muted-foreground">{text}</dd></div>
              ))}
            </dl>
          </section>
          <section id="architecture">
            <h2 className={H2}>Architecture</h2>
            <p className={P}>Six layers, each with one job, so one can change without breaking the others.</p>
            <ol className="mt-5 divide-y border-y">
              {LAYERS.map(([name, tech, job]) => (
                <li key={name} className="grid gap-1 py-4 sm:grid-cols-[9rem_1fr]">
                  <p className="font-semibold">{name}</p>
                  <div><p>{tech}</p><p className="text-muted-foreground">{job}</p></div>
                </li>
              ))}
            </ol>
            <div className="mt-6"><CodeBlock label="How a message travels">{"WhatsApp > nginx > FastAPI (signature, verified number, limit)\n  > Kai > your integrations > reply"}</CodeBlock></div>
          </section>
          <section id="composio">
            <h2 className={H2}>Integrations</h2>
            <p className={P}>Composio handles sign-in and access tokens for every integration. CPAA stores a connection ID and its status, and never sees passwords.</p>
          </section>
          <section id="webhooks">
            <h2 className={H2}>Alerts</h2>
            <p className={P}>New emails and messages are collected and rated together, every 15 minutes by default. High priority is sent on WhatsApp, medium waits for your next chat, and low goes in the daily summary. Senders and phrases you choose skip the wait.</p>
          </section>
          <section id="memory-engine">
            <h2 className={H2}>Memory</h2>
            <p className={P}>Kai keeps the last 10 messages in view. Personal facts and preferences are saved for longer, chat history is searchable, and your company and project notes are searched by meaning. You can view and delete all of it in the dashboard.</p>
          </section>
          <section id="security">
            <h2 className={H2}>Security</h2>
            <p className={P}>Webhooks must be signed, history and notes are encrypted before storage, and risky actions wait for approval. <Link href="/security" className="text-foreground underline underline-offset-2">Read more about security</Link></p>
          </section>
          <section id="rate-limits">
            <h2 className={H2}>Rate limits</h2>
            <p className={P}>Each user can make 100 requests a minute.</p>
          </section>
        </div>
      </div>
    </SitePage>
  )
}
