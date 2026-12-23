import Link from 'next/link';
import { MarketingNavbar } from '@/components/marketing-navbar';
import { MarketingFooter } from '@/components/marketing-footer';
import { Badge } from '@/components/ui/badge';
import { Calendar, ArrowRight, Sparkles, Newspaper } from 'lucide-react';

export default function NewsPage() {
  const articles = [
    {
      title: "CPAA Publishes Productivity Evaluation Results: 45 Minutes Saved Daily",
      date: "October 24, 2026",
      category: "Product Evaluation",
      summary: "CPAA brings email, calendar and chat into one WhatsApp conversation, so there are fewer apps to check.",
      slug: "pilot-results"
    },
    {
      title: "Introducing CPAA Titan: Next-Gen Autonomous Reasoning on WhatsApp",
      date: "October 20, 2026",
      category: "Product Release",
      summary: "Kai now has a 10-message working memory, searchable chat history, cached tool results, and clash checks before it books anything in Google Calendar.",
      slug: "cpaa-titan"
    },
    {
      title: "Finding Tasks in Email with Composio & AWS Bedrock",
      date: "October 12, 2026",
      category: "Engineering Deep Dive",
      summary: "How our hybrid memory engine extracts deadlines, owners, and urgency from messy, unstructured email threads.",
      slug: "extraction-accuracy"
    },
    {
      title: "CPAA Public Beta Launch: Personal AI Agent on WhatsApp",
      date: "September 28, 2026",
      category: "Project Milestone",
      summary: "Announcing the public beta release of CPAA, enabling seamless task orchestration across Gmail, Calendar, and Slack directly through WhatsApp with sub-2s response latency.",
      slug: "beta-launch"
    }
  ];

  return (
    <div className="min-h-screen flex flex-col bg-background text-foreground bg-grid-pattern relative">
      <MarketingNavbar />

      <main className="flex-1 py-16 md:py-24 max-w-5xl mx-auto px-4 sm:px-6 lg:px-8 space-y-12">
        <div className="max-w-2xl">
          <Badge variant="outline" className="mb-3 px-3 py-1 border-primary/30 text-primary">
            News & Project Updates
          </Badge>
          <h1 className="text-3xl sm:text-5xl font-extrabold tracking-tight">
            Latest From CPAA
          </h1>
          <p className="mt-3 text-muted-foreground text-sm sm:text-base">
            Announcements, benchmarks, and technical deep dives from the project.
          </p>
        </div>

        <div className="grid gap-6">
          {articles.map((article) => (
            <div key={article.slug} className="glass-card rounded-2xl p-6 sm:p-8 border border-border space-y-3 group">
              <div className="flex items-center gap-3 text-xs text-muted-foreground">
                <Badge variant="secondary" className="text-[10px] bg-primary/10 text-primary">
                  {article.category}
                </Badge>
                <span>•</span>
                <span className="flex items-center gap-1">
                  <Calendar className="size-3" />
                  {article.date}
                </span>
              </div>

              <h2 className="text-xl sm:text-2xl font-bold text-foreground group-hover:text-primary transition-colors">
                {article.title}
              </h2>

              <p className="text-xs sm:text-sm text-muted-foreground leading-relaxed">
                {article.summary}
              </p>

              <div className="pt-2">
                <span className="text-xs font-semibold text-primary inline-flex items-center gap-1 group-hover:underline">
                  Read Announcement <ArrowRight className="size-3.5" />
                </span>
              </div>
            </div>
          ))}
        </div>
      </main>

      <MarketingFooter />
    </div>
  );
}
