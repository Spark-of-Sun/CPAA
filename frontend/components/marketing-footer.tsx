import Link from "next/link"
import { BrandMark } from "@/components/brand"

const COLUMNS = [
  { title: "Product", links: [["Dashboard", "/dashboard"], ["Request access", "/request-access"], ["Pricing", "/pricing"], ["How Kai works", "/titan"], ["Status", "/status"]] },
  { title: "Resources", links: [["Help", "/help"], ["Docs", "/docs"], ["API reference", "/api-reference"], ["News", "/news"]] },
  { title: "Company", links: [["About", "/about"], ["Careers", "/careers"], ["Contact", "/contact"], ["GitHub", "https://github.com/Spark-of-Sun/CPAA"]] },
  { title: "Legal", links: [["Terms", "/terms"], ["Privacy", "/privacy"], ["Cookies", "/cookies"], ["Acceptable use", "/acceptable-use"], ["Data processing", "/dpa"], ["Sub-processors", "/sub-processors"], ["Security", "/security"]] },
]

export function MarketingFooter() {
  return (
    <footer className="bg-muted mt-auto border-t">
      <div className="mx-auto grid max-w-6xl gap-10 px-5 py-14 sm:px-8 lg:grid-cols-[1.4fr_3fr]">
        <div>
          <p className="flex items-center gap-2.5 text-lg font-bold tracking-tight"><BrandMark /> CPAA</p>
          <p className="text-muted-foreground mt-3 max-w-xs text-sm leading-relaxed">
            Configurable Personal AI Agent. Kai handles your email, calendar and chat apps from WhatsApp.
          </p>
          <p className="text-muted-foreground mt-6 text-sm">© {new Date().getFullYear()} CPAA</p>
        </div>
        <nav aria-label="Footer" className="grid grid-cols-2 gap-8 sm:grid-cols-4">
          {COLUMNS.map((c) => (
            <div key={c.title}>
              <p className="text-sm font-semibold">{c.title}</p>
              <ul className="mt-2 text-sm">
                {c.links.map(([label, href]) => (
                  <li key={href}><Link href={href} className="text-muted-foreground hover:text-foreground inline-block py-1.5">{label}</Link></li>
                ))}
              </ul>
            </div>
          ))}
        </nav>
      </div>
    </footer>
  )
}
