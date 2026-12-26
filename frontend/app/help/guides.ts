export interface GuideStep {
  title: string
  text: string
  /** Something to send to, or receive from, Kai */
  example?: string
  note?: string
  link?: { href: string; label: string }
}
export interface Guide {
  id: string
  title: string
  summary: string
  steps: GuideStep[]
}

export const GUIDES: Guide[] = [
  {
    id: "whatsapp-linking",
    title: "Link WhatsApp",
    summary: "Add your number, and what to do if the code doesn’t arrive.",
    steps: [
      { title: "Ask for access", text: "During the pilot, WhatsApp only delivers codes to numbers on our test list. Send us yours first.", link: { href: "/request-access", label: "Request access" } },
      { title: "Open the WhatsApp page", text: "Sign in, then choose WhatsApp in the dashboard menu.", link: { href: "/dashboard/whatsapp", label: "Open WhatsApp settings" } },
      { title: "Enter your number", text: "Pick your country and type your number without the leading zero. For India (+91), enter 9876543210." },
      { title: "Type in the code", text: "First time? Send “hi” to the Kai number you received from the developers, from your own WhatsApp. Kai won’t reply yet. Then choose Send code. Kai sends 6 digits to your WhatsApp. The code lasts 10 minutes.", note: "Never share this code with anyone." },
      { title: "Say hello", text: "Once the number is linked, send Kai a message to start." },
      { title: "If no code arrives", text: "Check that your phone is online and that the chat isn’t archived or muted. Wait 30 seconds, then choose Send again. You can also get a code on the same page and send it to Kai from WhatsApp instead." },
    ],
  },
  {
    id: "integrations",
    title: "Connect your integrations",
    summary: "Choose from hundreds of integrations, or request one that’s missing.",
    steps: [
      { title: "Open Integrations", text: "Choose Integrations in the dashboard menu.", link: { href: "/dashboard/integrations", label: "Open Integrations" } },
      { title: "Find your integration", text: "Search by name or by what it does, or pick a category." },
      { title: "Connect it", text: "Choose Connect. A window opens where you sign in on the app’s own page and approve access. Some ask for an API key instead.", note: "If no window opens, allow pop-ups for this site." },
      { title: "Or connect it from WhatsApp", text: "Name the integration and Kai replies with a sign-in link.", example: "Connect Spotify" },
      { title: "Check that it worked", text: "It appears under Connected once you’ve signed in. Then ask Kai something that needs it.", example: "Do I have any clashing meetings tomorrow?" },
      { title: "Request a missing integration", text: "Choose Request your choice and name any tool, even a niche one or one your company built. The answer appears on the same page." },
      { title: "If access stops working", text: "Changing your password can end the connection. Disconnect the integration, then connect it again." },
    ],
  },
  {
    id: "memory-context",
    title: "Manage what Kai remembers",
    summary: "Teach Kai your preferences, and remove what’s out of date.",
    steps: [
      { title: "Two kinds of memory", text: "Kai keeps the last 10 messages of a conversation in view. Facts and preferences are saved for longer." },
      { title: "Teach Kai in chat", text: "Tell Kai to remember something, in your own words.", example: "Remember that I prefer 30-minute meetings and never book before 10 AM." },
      { title: "See what is saved", text: "The Memory page lists everything Kai has saved about you.", link: { href: "/dashboard/memory", label: "Open Memory" } },
      { title: "Remove something", text: "Delete it on the Memory page, or tell Kai to forget it.", example: "Forget my rule about morning meetings." },
      { title: "Start a new conversation", text: "Send /reset on WhatsApp. Your saved memories and tasks are kept.", example: "/reset" },
    ],
  },
  {
    id: "gmail-radar",
    title: "Set up email alerts",
    summary: "Choose which emails are worth interrupting you for.",
    steps: [
      { title: "How alerts work", text: "New emails are collected and rated together, every 15 minutes by default. Urgent ones reach you on WhatsApp. The rest wait for your next chat or the daily summary." },
      { title: "Connect Gmail", text: "Alerts need Gmail to be connected first.", link: { href: "/dashboard/integrations", label: "Open Integrations" } },
      { title: "Turn alerts on", text: "On the Alerts page, switch Gmail on. You answer a few questions about what matters to you first.", link: { href: "/dashboard/triggers", label: "Open Alerts" } },
      { title: "Add exceptions", text: "Add senders or phrases that should always get a certain priority. These skip the wait." },
      { title: "Replying", text: "Kai can draft a reply, and shows it to you first. Nothing is sent until you reply yes." },
    ],
  },
  {
    id: "privacy-security",
    title: "Remove access or delete your data",
    summary: "Disconnect integrations, clear memory, unlink your number or close your account.",
    steps: [
      { title: "Disconnect an integration", text: "On the Integrations page, choose Disconnect on its card.", link: { href: "/dashboard/integrations", label: "Open Integrations" } },
      { title: "Delete memories", text: "On the Memory page, choose Delete all.", link: { href: "/dashboard/memory", label: "Open Memory" } },
      { title: "Delete your WhatsApp chat history", text: "On the WhatsApp chat history page, choose Delete history.", link: { href: "/dashboard/history", label: "Open WhatsApp chat history" } },
      { title: "Unlink your number", text: "On the WhatsApp page, choose Unlink, or send “unlink” to Kai.", link: { href: "/dashboard/whatsapp", label: "Open WhatsApp settings" } },
      { title: "Delete your account", text: "Email contact@ganpatikrsah.site from the address you signed up with." },
    ],
  },
]
