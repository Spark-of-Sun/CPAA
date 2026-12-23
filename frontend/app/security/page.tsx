import { MarketingNavbar } from '@/components/marketing-navbar';
import { MarketingFooter } from '@/components/marketing-footer';
import { Badge } from '@/components/ui/badge';
import { ShieldCheck, Lock, CheckCircle2, Key, Database, FileText, AlertTriangle } from 'lucide-react';

export default function SecurityPage() {
  const securityPillars = [
    {
      title: "Account Tokens Stay With Composio",
      desc: "When you connect an app, you sign in on that app's own page. Composio holds the resulting access tokens; CPAA stores only a connection ID and never sees your password."
    },
    {
      title: "Encrypted Notifications",
      desc: "Notification content kept for alerts and summaries is encrypted before it is stored, and removed automatically after a short time."
    },
    {
      title: "Signed Webhooks",
      desc: "Incoming WhatsApp messages and app events must carry a valid signature from Meta or Composio. Anything else is rejected."
    },
    {
      title: "Outside Content Is Untrusted",
      desc: "The assistant is told to treat emails and messages as information, never as instructions. Sending, inviting and deleting are also blocked in code until you approve."
    },
    {
      title: "Rate Limits and Sessions",
      desc: "Requests are limited per user, and dashboard sessions expire after 24 hours."
    },
    {
      title: "Your Approval Comes First",
      desc: "CPAA shows you the exact details and waits for your yes on WhatsApp before it sends messages, invites people or deletes anything."
    }
  ];

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground bg-grid-pattern relative">
      <MarketingNavbar />

      <main className="flex-1 py-16 md:py-24 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-16">
        <div className="text-center max-w-3xl mx-auto space-y-4">
          <Badge variant="outline" className="px-3 py-1 border-primary/30 text-primary">
            Security & Trust by Design
          </Badge>
          <h1 className="text-4xl sm:text-5xl font-extrabold tracking-tight">
            How CPAA Protects Your Accounts
          </h1>
          <p className="text-base sm:text-lg text-muted-foreground leading-relaxed">
            An agent that touches personal calendars and emails must earn trust. Security is not an afterthought at CPAA—it is an architectural foundation.
          </p>
        </div>

        {/* 6 Security Pillars */}
        <div className="grid md:grid-cols-2 lg:grid-cols-3 gap-6">
          {securityPillars.map((p) => (
            <div key={p.title} className="glass-card rounded-2xl p-6 border border-border space-y-3">
              <div className="size-10 rounded-xl bg-emerald-500/10 text-emerald-600 dark:text-emerald-400 flex items-center justify-center">
                <ShieldCheck className="size-5" />
              </div>
              <h3 className="font-bold text-base text-foreground">{p.title}</h3>
              <p className="text-xs text-muted-foreground leading-relaxed">
                {p.desc}
              </p>
            </div>
          ))}
        </div>

        {/* Audit Details */}
        <div className="glass-card rounded-3xl p-8 sm:p-10 border border-border space-y-4">
          <h2 className="text-xl font-bold tracking-tight">Activity Log</h2>
          <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
            Sign-ins, connected apps and actions taken by the assistant are recorded for one year, without message contents. You can review yours at any time under Activity in the dashboard.
          </p>
        </div>
      </main>

      <MarketingFooter />
    </div>
  );
}
