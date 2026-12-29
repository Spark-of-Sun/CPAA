import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Data Processing Addendum (DPA)" }

export default function DpaPage() {
  return (
    <LegalPage title="Data Processing Addendum (DPA)" updated="Standard Contractual Clauses & GDPR Compliance Framework">
      <section>
        <h2>1. Scope & Relationship of the Parties</h2>
        <p>
          This Data Processing Addendum (&quot;DPA&quot;) governs the processing of personal data in connection with the CPAA services. The Customer acts as the <strong>Data Controller</strong>, and CPAA acts as the <strong>Data Processor</strong> in accordance with GDPR Article 28 and applicable privacy frameworks.
        </p>
      </section>

      <section>
        <h2>2. Purpose of Processing</h2>
        <p>
          CPAA processes personal data solely to provide, maintain, and execute user-initiated conversational requests (including reading email action items, checking calendar availability, scheduling Google Meet sessions, and storing user preferences in isolated vector indices).
        </p>
      </section>

      <section>
        <h2>3. Technical & Organizational Measures (TOMs)</h2>
        <ul>
          <li><strong>Encryption:</strong> Chat history, notes and notification content are encrypted before storage (AES-256); HTTPS in transit.</li>
          <li><strong>Isolation:</strong> Strict tenant boundaries prohibiting cross-account data leakage (validated by 50 adversarial tests).</li>
          <li><strong>Access Control:</strong> Role-based access with multi-factor authentication for all internal operations.</li>
          <li><strong>Incident Response:</strong> Commitment to notify affected controllers within 48 hours of any verified security incident.</li>
        </ul>
      </section>

      <section>
        <h2>4. Sub-processors</h2>
        <p>
          CPAA engages third-party sub-processors only to deliver infrastructure, SMS/OTP gateways, and foundational model hosting under strict data processing agreements matching this DPA.
        </p>
      </section>
    </LegalPage>
  )
}
