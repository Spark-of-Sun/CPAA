import type { Metadata } from "next"
import { CodeBlock, SitePage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "API reference" }

const json = (v: unknown) => JSON.stringify(v, null, 2)
const ENDPOINTS = [
  { method: "POST", path: "/linking/send-otp", text: "Sends a 6-digit code to a WhatsApp number. The code lasts 10 minutes.",
    req: json({ phone_number: "919876543210" }), res: json({ status: "sent", message: "OTP sent to your WhatsApp" }) },
  { method: "POST", path: "/linking/verify-otp", text: "Checks the code and links the number to the signed-in user.",
    req: json({ phone_number: "919876543210", code: "123456" }), res: json({ success: true }) },
  { method: "GET", path: "/tools/connected", text: "Lists the integrations the user has connected.",
    res: json({ tools: [{ toolkit: "gmail", status: "active" }] }) },
  { method: "POST", path: "/tools/triggers/gmail", text: "Turns on alerts for new emails. The user has to set their priorities first.",
    res: json({ status: "active", trigger_id: "…" }) },
  { method: "POST", path: "/users/me/memories", text: "Saves a fact or preference for Kai to remember.",
    req: json({ content: "I prefer 30-minute meetings in the morning." }), res: json({ status: "stored", result: {} }) },
]

export default function ApiReferencePage() {
  return (
    <SitePage title="API reference" lead="The dashboard uses these endpoints. They need a signed-in browser session, and each user can make 100 requests a minute.">
      <p>Paths start with <code className="bg-muted rounded border px-1.5 py-0.5 font-mono text-sm">/api</code> on the site you signed in to.</p>
      {ENDPOINTS.map((e) => (
        <section key={e.path} className="grid gap-x-12 gap-y-5 border-t pt-10 lg:grid-cols-2">
          <div>
            <h2 className="font-mono text-base font-semibold break-all"><span className="text-primary">{e.method}</span> {e.path}</h2>
            <p className="text-muted-foreground mt-2 leading-relaxed">{e.text}</p>
          </div>
          <div className="min-w-0 space-y-4">
            {e.req && <CodeBlock label="Request">{e.req}</CodeBlock>}
            <CodeBlock label="Response">{e.res}</CodeBlock>
          </div>
        </section>
      ))}
    </SitePage>
  )
}
