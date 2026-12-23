import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Terms of Service" }

export default function TermsPage() {
  return (
    <LegalPage title="Terms of Service" updated="Last Updated: October 2026">
      <section>
        <h2>1. Agreement to Terms</h2>
        <p>
          By accessing or using the Configurable Personal AI Agent (&quot;CPAA&quot;), including our WhatsApp conversational interface, web dashboard, and API endpoints, you agree to be bound by these Terms of Service. If you do not agree, do not use the service.
        </p>
      </section>

      <section>
        <h2>2. Service Description</h2>
        <p>
          CPAA provides an autonomous conversational productivity layer designed to connect to your third-party productivity accounts (such as Gmail, Google Calendar, Google Docs, and Slack) via Composio tool integrations and Meta WhatsApp Cloud APIs.
        </p>
      </section>

      <section>
        <h2>3. User Authentication & WhatsApp Security</h2>
        <p>
          You are responsible for maintaining control of the WhatsApp phone number linked to your CPAA account. Any actions triggered via your verified WhatsApp number are treated as authorized by you. We mandate explicit user confirmation before executing external high-stakes actions, including sending emails or scheduling meetings.
        </p>
      </section>

      <section>
        <h2>4. Third-Party Integrations & OAuth Tokens</h2>
        <p>
          When connecting workspace accounts, you grant CPAA authorization to read and act within the scopes requested. Access tokens are held by Composio, our integration provider; CPAA stores only a connection ID. You may revoke these permissions at any time via the integrations dashboard.
        </p>
      </section>

      <section>
        <h2>5. Intellectual Property & Attribution</h2>
        <p>
          CPAA is engineered and maintained by the CPAA Engineering Team (Ganpati Kumar Sah, Gulam Moinuddin, Jahnavi GS, and Dhanya J). All rights reserved.
        </p>
      </section>
    </LegalPage>
  )
}
