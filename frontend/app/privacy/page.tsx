import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Privacy Policy" }

export default function PrivacyPage() {
  return (
    <LegalPage title="Privacy Policy" updated="Last Updated: October 2026 • Zero-Data Retention Architecture">
      <aside className="bg-success text-success-foreground rounded-xl p-5">
        <p className="font-semibold">Core Commitment: Zero Model Training on User Data</p>
        <p className="mt-1.5">
          We never use your emails, calendar contents, notes, or WhatsApp dialogues to train public AI foundational models. Your data belongs exclusively to you.
        </p>
      </aside>

      <section>
        <h2>1. Information We Collect & Why</h2>
        <ul>
          <li><strong>Account Identifiers:</strong> Name, verified email address, and profile picture provided by Auth0.</li>
          <li><strong>WhatsApp Phone Number:</strong> Used solely to authenticate and deliver 2-way agent responses.</li>
          <li><strong>Connected Accounts:</strong> Access tokens are held by Composio, our integration provider. CPAA stores a connection ID and its status.</li>
          <li><strong>Agent Semantic Memory:</strong> Explicit preferences (e.g. &quot;I prefer 30-min meetings&quot;) saved by you into your isolated vector store.</li>
        </ul>
      </section>

      <section>
        <h2>2. Transient Processing Pipeline</h2>
        <p>
          When CPAA reads incoming Gmail threads or scans your schedule for conflicts, the data is processed in transient, volatile memory. Once action items or summaries are delivered to WhatsApp, raw email bodies are purged from execution cache.
        </p>
      </section>

      <section>
        <h2>3. User Isolation & Penetration Guarantees</h2>
        <p>
          Every user&apos;s context is partitioned with strict tenancy boundaries.
        </p>
      </section>

      <section>
        <h2>4. Your Data Rights</h2>
        <p>
          You retain the right to clear your agent memory vectors, unlink your WhatsApp number, revoke third-party OAuth access, or delete your entire account at any time through the agent dashboard.
        </p>
      </section>
    </LegalPage>
  )
}
