import type { Metadata } from "next"
import { LegalPage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Cookie Policy" }

export default function CookiesPage() {
  return (
    <LegalPage title="Cookie Policy" updated="Last Updated: October 2026">
      <section>
        <h2>1. Strictly Necessary Cookies</h2>
        <p>
          CPAA uses cookies exclusively for core platform operations: authenticating sessions via Auth0, protecting against Cross-Site Request Forgery (CSRF), and maintaining theme preferences.
        </p>
      </section>

      <section>
        <h2>2. No Third-Party Ad Trackers</h2>
        <p>
          We do not utilize third-party advertising cookies, data broker pixels, or behavioral tracking beacons. Your browsing habits remain private.
        </p>
      </section>

      <section>
        <h2>3. Managing Cookie Preferences</h2>
        <p>
          You may modify your browser settings to decline or clear cookies. Note that disabling strictly necessary cookies will prevent you from signing in to the CPAA web dashboard.
        </p>
      </section>
    </LegalPage>
  )
}
