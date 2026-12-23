import type { Metadata } from "next"
import { SitePage, SplitSection } from "@/components/site/site-page"
import { Button } from "@/components/ui/button"
import { mailto } from "@/lib/contact"

export const metadata: Metadata = { title: "Careers" }

const ROLES = [
  { title: "Founding Full-Stack AI Engineer", where: "Bengaluru, India, hybrid or remote", text: "Build agent workflows with Next.js, FastAPI and Composio." },
  { title: "Agent Reasoning and Prompt Architect", where: "Remote or hybrid", text: "Improve conversation memory, task extraction and how clashes are resolved." },
  { title: "Cloud Infrastructure and Security Engineer", where: "Remote", text: "Keep the service reliable, improve monitoring, and strengthen rate limits." },
  { title: "Developer Relations and Solutions Architect", where: "Hybrid or remote", text: "Onboard pilot teams, write developer docs, and create open-source Composio connectors." },
]

export default function CareersPage() {
  return (
    <SitePage title="Careers" lead="Help us build an assistant people can trust with their inbox.">
      <SplitSection title="Open roles" lead="All roles are full-time.">
        <ul className="divide-y [&>*:first-child]:pt-0">
          {ROLES.map((r) => (
            <li key={r.title} className="flex flex-col gap-4 py-6 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <p className="text-lg font-semibold">{r.title}</p>
                <p className="mt-0.5">{r.where}</p>
                <p className="text-muted-foreground mt-1.5 max-w-prose leading-relaxed">{r.text}</p>
              </div>
              <Button asChild variant="outline" className="self-start sm:self-auto">
                <a href={mailto(`Application: ${r.title}`, "Hi,\n\nI’d like to apply for this role.\n\n")} aria-label={`Apply by email for ${r.title}`}>Apply by email</a>
              </Button>
            </li>
          ))}
        </ul>
      </SplitSection>
    </SitePage>
  )
}
