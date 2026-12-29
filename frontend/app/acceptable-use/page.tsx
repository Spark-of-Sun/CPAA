import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Acceptable Use Policy" }

export default function AcceptableUsePage() {
  return (
    <LegalPage title="Acceptable Use Policy" updated="Last Updated: October 2026">
      <section>
        <h2>1. Permitted Personal & Team Use</h2>
        <p>
          CPAA is intended for personal productivity, schedule coordination, meeting management, and internal team action-item tracking across authorized accounts.
        </p>
      </section>

      <section>
        <h2>2. Prohibited Activities</h2>
        <ul>
          <li><strong>Spam & Unsolicited Outreach:</strong> Using CPAA or WhatsApp webhooks to transmit unsolicited marketing, mass phishing, or bulk emails.</li>
          <li><strong>Adversarial Injection:</strong> Crafting deliberate prompt-injection or payload jailbreaks intended to bypass tenant isolation boundaries.</li>
          <li><strong>Service Abuse:</strong> Circumventing rate limits (100 req/min/user) through automated bot farms or distributed proxies.</li>
          <li><strong>Harmful Content:</strong> Generating or processing content that promotes hate speech, malware, or illegal surveillance.</li>
        </ul>
      </section>

      <section>
        <h2>3. Enforcement & Termination</h2>
        <p>
          We reserve the right to immediately suspend or terminate WhatsApp links and revoke API access for any account found in violation of this Acceptable Use Policy.
        </p>
      </section>
    </LegalPage>
  )
}
