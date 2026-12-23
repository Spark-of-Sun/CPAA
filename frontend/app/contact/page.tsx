import type { Metadata } from "next"
import { EmailForm } from "@/components/site/email-form"
import { SitePage } from "@/components/site/site-page"
import { CONTACT_EMAIL } from "@/lib/contact"

export const metadata: Metadata = { title: "Contact" }

export default function ContactPage() {
  return (
    <SitePage title="Contact" lead="Questions, feedback, or trouble getting started? Write to us.">
      <div className="grid gap-12 lg:grid-cols-[2fr_1fr] lg:gap-20">
        <EmailForm subject="CPAA" submitLabel="Write the email" fields={[
          { name: "name", label: "Your name", required: true, autoComplete: "name" },
          { name: "topic", label: "Topic", type: "select", options: ["General support", "Feature request or feedback", "Pilot partnership", "Deployment for a company", "Cloud infrastructure and credits"] },
          { name: "message", label: "Message", type: "textarea", required: true },
        ]} />
        <dl className="space-y-6">
          <div>
            <dt className="font-semibold">Email</dt>
            <dd className="mt-1"><a href={`mailto:${CONTACT_EMAIL}`} className="text-primary break-all underline underline-offset-4">{CONTACT_EMAIL}</a></dd>
          </div>
          <div>
            <dt className="font-semibold">Hours</dt>
            <dd className="text-muted-foreground mt-1">Monday to Friday, 9 AM to 6 PM IST</dd>
          </div>
        </dl>
      </div>
    </SitePage>
  )
}
