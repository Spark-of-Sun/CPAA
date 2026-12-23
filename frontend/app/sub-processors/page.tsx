import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Authorized Sub-processors" }

const SUB_PROCESSORS = [
  {
    name: "Amazon Web Services (AWS)",
    role: "Cloud Compute and Bedrock Reasoning",
    location: "United States / India Region",
    dpa: "Compliant (AWS Enterprise DPA)"
  },
  {
    name: "Meta Platforms (WhatsApp Cloud API)",
    role: "Conversational 2-Way Message Delivery & Webhook Stream",
    location: "Global / United States",
    dpa: "Compliant (Meta Business Terms)"
  },
  {
    name: "Composio Inc.",
    role: "Unified Workspace Connectors (Gmail, Calendar, Slack, Meet)",
    location: "United States",
    dpa: "Compliant (Composio Enterprise DPA)"
  },
  {
    name: "Auth0 by Okta",
    role: "Enterprise Authentication & Identity Management",
    location: "United States / European Union",
    dpa: "Compliant (Okta DPA)"
  },
  {
    name: "Redis Ltd. / Upstash",
    role: "In-Memory Rate Limiting & 10-Message Sliding Window Cache",
    location: "United States",
    dpa: "Compliant (Standard Clauses)"
  },
  {
    name: "Neon Inc. (PostgreSQL)",
    role: "Serverless Managed PostgreSQL for Tenant Metadata & Audit Logs",
    location: "United States / European Union",
    dpa: "Compliant (Standard Clauses)"
  }
]

export default function SubProcessorsPage() {
  return (
    <LegalPage title="Authorized Sub-processors" updated="Last Updated: October 2026 • Official list of third-party infrastructure and service vendors">
      <section>
        <h2>List of Active Infrastructure Sub-processors</h2>
        <dl className="divide-y border-y">
          {SUB_PROCESSORS.map((sp) => (
            <div key={sp.name} className="py-5">
              <dt className="font-semibold">{sp.name}</dt>
              <dd>{sp.role}</dd>
              <dd className="text-muted-foreground mt-1 text-sm">Location: {sp.location}</dd>
              <dd className="text-muted-foreground text-sm">{sp.dpa}</dd>
            </div>
          ))}
        </dl>
      </section>
      <section>
        <h2>Sub-processor Notification Policy</h2>
        <p>
          These providers process data so that CPAA can work. Check each provider&apos;s own site for its security and compliance details.
        </p>
      </section>
    </LegalPage>
  )
}
