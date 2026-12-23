import type { Metadata } from "next"
import { EmailForm } from "@/components/site/email-form"
import { SitePage } from "@/components/site/site-page"

export const metadata: Metadata = { title: "Request access" }

export default function RequestAccessPage() {
  return (
    <SitePage title="Request access" lead="CPAA is in a pilot. WhatsApp only lets Kai message numbers we have added to our test list, so send us yours first.">
      <div className="max-w-xl">
        <EmailForm subject="CPAA access request" submitLabel="Write the request" fields={[
          { name: "name", label: "Your name", required: true, autoComplete: "name" },
          { name: "phone", label: "WhatsApp number, with country code", type: "tel", required: true, placeholder: "+91 98765 43210", autoComplete: "tel" },
          { name: "company", label: "Company or project", autoComplete: "organization" },
          { name: "teamSize", label: "Team size", type: "select", options: ["1 to 10 people", "11 to 50 people", "51 to 200 people", "More than 200 people"] },
          { name: "useCase", label: "What would you use Kai for?", type: "textarea" },
        ]} />
      </div>
    </SitePage>
  )
}
