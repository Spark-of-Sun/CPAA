"use client"

import { useCallback, useEffect, useState } from "react"
import Link from "next/link"
import { api, LinkingStatus } from "@/lib/api"
import { recall, useRemembered } from "@/lib/remember"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { whatsappUrl } from "@/lib/whatsapp"
import { useGuest } from "@/contexts/guest-context"
import { ConfirmDialog, ErrorState, Loading, Notice, PageHeader, Panel, RowList, Section, Status } from "@/components/dashboard/page"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { InputOTP, InputOTPGroup, InputOTPSlot } from "@/components/ui/input-otp"
import { Label } from "@/components/ui/label"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { ScrollArea } from "@/components/ui/scroll-area"
import { cn } from "@/lib/utils"
import { toast } from "sonner"
import { ChevronDown, Copy, ExternalLink, Loader2 } from "lucide-react"

interface Country {
  name: string
  code: string
  dialCode: string
}

const COUNTRIES: Country[] = [
  { name: "India", code: "IN", dialCode: "91" },
  { name: "United States", code: "US", dialCode: "1" },
  { name: "United Kingdom", code: "GB", dialCode: "44" },
  { name: "Canada", code: "CA", dialCode: "1" },
  { name: "Australia", code: "AU", dialCode: "61" },
  { name: "Germany", code: "DE", dialCode: "49" },
  { name: "France", code: "FR", dialCode: "33" },
  { name: "United Arab Emirates", code: "AE", dialCode: "971" },
  { name: "Singapore", code: "SG", dialCode: "65" },
  { name: "Saudi Arabia", code: "SA", dialCode: "966" },
  { name: "Japan", code: "JP", dialCode: "81" },
  { name: "Brazil", code: "BR", dialCode: "55" },
  { name: "Mexico", code: "MX", dialCode: "52" },
  { name: "Spain", code: "ES", dialCode: "34" },
  { name: "Italy", code: "IT", dialCode: "39" },
  { name: "Netherlands", code: "NL", dialCode: "31" },
  { name: "Switzerland", code: "CH", dialCode: "41" },
  { name: "Sweden", code: "SE", dialCode: "46" },
  { name: "Norway", code: "NO", dialCode: "47" },
  { name: "Denmark", code: "DK", dialCode: "45" },
  { name: "Ireland", code: "IE", dialCode: "353" },
  { name: "New Zealand", code: "NZ", dialCode: "64" },
  { name: "South Africa", code: "ZA", dialCode: "27" },
  { name: "Nigeria", code: "NG", dialCode: "234" },
  { name: "Kenya", code: "KE", dialCode: "254" },
  { name: "Egypt", code: "EG", dialCode: "20" },
  { name: "Turkey", code: "TR", dialCode: "90" },
  { name: "Pakistan", code: "PK", dialCode: "92" },
  { name: "Bangladesh", code: "BD", dialCode: "880" },
  { name: "Indonesia", code: "ID", dialCode: "62" },
  { name: "Malaysia", code: "MY", dialCode: "60" },
  { name: "Philippines", code: "PH", dialCode: "63" },
  { name: "Vietnam", code: "VN", dialCode: "84" },
  { name: "Thailand", code: "TH", dialCode: "66" },
  { name: "South Korea", code: "KR", dialCode: "82" },
  { name: "China", code: "CN", dialCode: "86" },
  { name: "Hong Kong", code: "HK", dialCode: "852" },
  { name: "Taiwan", code: "TW", dialCode: "886" },
  { name: "Israel", code: "IL", dialCode: "972" },
  { name: "Qatar", code: "QA", dialCode: "974" },
  { name: "Kuwait", code: "KW", dialCode: "965" },
  { name: "Oman", code: "OM", dialCode: "968" },
  { name: "Bahrain", code: "BH", dialCode: "973" },
  { name: "Argentina", code: "AR", dialCode: "54" },
  { name: "Chile", code: "CL", dialCode: "56" },
  { name: "Colombia", code: "CO", dialCode: "57" },
  { name: "Poland", code: "PL", dialCode: "48" },
  { name: "Portugal", code: "PT", dialCode: "351" },
  { name: "Belgium", code: "BE", dialCode: "32" },
  { name: "Austria", code: "AT", dialCode: "43" },
  { name: "Finland", code: "FI", dialCode: "358" },
  { name: "Greece", code: "GR", dialCode: "30" },
  { name: "Czech Republic", code: "CZ", dialCode: "420" },
  { name: "Sri Lanka", code: "LK", dialCode: "94" },
  { name: "Nepal", code: "NP", dialCode: "977" },
]

export default function WhatsAppPage() {
  const { isGuest, requireAuth, refreshLinking } = useGuest()
  const [status, setStatus] = useRemembered<LinkingStatus | null>("linking", null)
  const [selectedCountry, setSelectedCountry] = useState<Country>(COUNTRIES[0])
  const [localPhone, setLocalPhone] = useState("")
  const [countryOpen, setCountryOpen] = useState(false)
  const [countrySearch, setCountrySearch] = useState("")
  const [fullPhone, setFullPhone] = useState("")
  const [otp, setOtp] = useState("")
  const [step, setStep] = useState<"phone" | "otp">("phone")
  const [loading, setLoading] = useState(false)
  const [pageLoading, setPageLoading] = useState(() => !recall("linking"))
  const [resendCooldown, setResendCooldown] = useState(0)
  const [linkCode, setLinkCode] = useState("")
  const [failed, setFailed] = useState(false)

  const loadStatus = useCallback(async () => {
    try {
      const res = await api.getLinkingStatus()
      setFailed(!res.ok)
      if (res.ok) setStatus(await res.json())
    } catch {
      setFailed(true)
    } finally {
      setPageLoading(false)
    }
  }, [setStatus])

  useEffect(() => {
    if (isGuest) setPageLoading(false)
    else loadStatus()
  }, [isGuest, loadStatus])

  // Keep the sidebar and header in step
  const linked = status?.linked
  useEffect(() => {
    if (linked !== undefined) refreshLinking()
  }, [linked, refreshLinking])

  useEffect(() => {
    let timer: NodeJS.Timeout
    if (resendCooldown > 0) {
      timer = setTimeout(() => setResendCooldown(resendCooldown - 1), 1000)
    }
    return () => clearTimeout(timer)
  }, [resendCooldown])

  // While a code is on screen, watch for the user sending it from WhatsApp
  useEffect(() => {
    if (!linkCode) return
    const started = Date.now()
    const timer = setInterval(async () => {
      if (Date.now() - started > 10 * 60 * 1000) {
        setLinkCode("")
        toast.info("That code expired. Get a new one to try again.")
        return
      }
      try {
        const res = await api.getLinkingStatus()
        const s: LinkingStatus | null = res.ok ? await res.json() : null
        if (s?.linked) {
          setLinkCode("")
          setStatus(s)
          toast.success("WhatsApp linked")
        }
      } catch {
        // try again on the next round
      }
    }, 5000)
    return () => clearInterval(timer)
  }, [linkCode, setStatus])

  const getLinkCode = async () => {
    if (isGuest) {
      requireAuth(undefined, { title: "Sign in to link WhatsApp", action: "get a linking code" })
      return
    }
    setLoading(true)
    try {
      const res = await api.generateLinkCode()
      const data = await res.json()
      if (res.ok) setLinkCode(data.code)
      else toast.error(data.detail || "A code couldn’t be created. Try again.")
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setLoading(false)
    }
  }

  const computeFullPhone = () => {
    const typed = localPhone.trim()
    const digits = typed.replace(/[^0-9]/g, "")
    if (!digits) return ""
    // +44… or 0044… is already a full number, whichever country is selected
    if (typed.startsWith("+")) return digits
    if (digits.startsWith("00")) return digits.slice(2)
    // The leading 0 is only dialled inside the country, except in Italy where it belongs to the number
    return `${selectedCountry.dialCode}${selectedCountry.code === "IT" ? digits : digits.replace(/^0/, "")}`
  }

  const sendOTP = async () => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to link WhatsApp",
        action: "link your WhatsApp number",
      })
      return
    }

    const cleanPhone = computeFullPhone()
    if (!cleanPhone || cleanPhone.length < 8) {
      toast.error("Enter a valid phone number")
      return
    }

    setLoading(true)
    try {
      const res = await api.sendOTP(cleanPhone)
      if (res.ok) {
        setFullPhone(cleanPhone)
        setStep("otp")
        setResendCooldown(30)
        toast.success("Code sent", {
          description: `Check your WhatsApp messages at +${cleanPhone}`
        })
      } else {
        const data = await res.json()
        toast.error(data.detail || "The code couldn’t be sent. Try again.")
      }
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setLoading(false)
    }
  }

  const verifyOTP = async () => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to link WhatsApp",
        action: "link your number",
      })
      return
    }

    if (otp.length !== 6) {
      toast.error("Enter all 6 digits of the code")
      return
    }

    setLoading(true)
    try {
      const res = await api.verifyOTP(fullPhone, otp)
      if (res.ok) {
        toast.success("WhatsApp linked", {
          description: "You can now message Kai."
        })
        setStep("phone")
        setLocalPhone("")
        setFullPhone("")
        setOtp("")
        loadStatus()
      } else {
        const data = await res.json()
        toast.error(data.detail || "That code isn’t right. Check it and try again.")
      }
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setLoading(false)
    }
  }

  const unlink = async () => {
    if (isGuest) {
      requireAuth(undefined, {
        title: "Sign in to continue",
        action: "manage WhatsApp account settings",
      })
      return
    }

    setLoading(true)
    try {
      const res = await api.unlinkWhatsApp()
      if (res.ok) {
        toast.success("WhatsApp unlinked")
        loadStatus()
      } else {
        toast.error(await errorText(res))
      }
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setLoading(false)
    }
  }

  const copyToClipboard = (text: string) => {
    navigator.clipboard.writeText(text)
    toast.success("Copied")
  }

  const filteredCountries = COUNTRIES.filter((c) => {
    const q = countrySearch.toLowerCase().trim()
    if (!q) return true
    return (
      c.name.toLowerCase().includes(q) ||
      c.dialCode.includes(q) ||
      c.code.toLowerCase().includes(q)
    )
  })

  const quickCommands = [
    { title: "Plan the day", cmd: "What is my agenda today and any urgent emails?" },
    { title: "Book a meeting", cmd: "Schedule 30 mins with alex@example.com tomorrow afternoon" },
    { title: "Catch up on email", cmd: "Summarize top 3 unread emails with action items" },
    { title: "Save a preference", cmd: "Remember that I prefer meeting notes sent via email" },
  ]

  if (pageLoading) return <Loading label="Checking WhatsApp" />

  const header = (
    <PageHeader title="WhatsApp" description="Link the number you want to talk to Kai from. Alerts and reminders arrive there too."
      actions={status?.linked && <Status tone="success">Linked</Status>} />
  )

  if (failed) {
    return (
      <div className="max-w-3xl space-y-8">
        {header}
        <ErrorState message="Your WhatsApp link couldn’t be checked." onRetry={loadStatus} />
      </div>
    )
  }

  if (status?.linked) {
    return (
      <div className="max-w-3xl space-y-10">
        {header}
        <Panel className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <p className="text-xl font-semibold tabular-nums">{status.phone_number}</p>
            {status.linked_at && (
              <p className="text-muted-foreground mt-0.5 text-sm">
                Linked on {new Date(status.linked_at).toLocaleDateString(undefined, { dateStyle: "long" })}
              </p>
            )}
          </div>
          <div className="flex gap-2">
            <Button asChild>
              <a href={whatsappUrl(status.assistant_number)} target="_blank" rel="noreferrer">Open WhatsApp <ExternalLink /></a>
            </Button>
            <ConfirmDialog
              trigger={<Button variant="outline" disabled={loading}>{loading && <Loader2 className="animate-spin" />} Unlink</Button>}
              title="Unlink this number?" description="Alerts stop, and you can’t chat with Kai on WhatsApp until you link a number again."
              confirmLabel="Unlink number" onConfirm={unlink} />
          </div>
        </Panel>

        <Section title="Things to try" description="Copy one and send it to Kai.">
          <RowList>
            {quickCommands.map((q) => (
              <li key={q.title} className="flex items-center justify-between gap-4 p-4">
                <div className="min-w-0">
                  <p className="font-medium">{q.title}</p>
                  <p className="text-muted-foreground text-sm break-words">{q.cmd}</p>
                </div>
                <Button variant="ghost" size="icon-sm" aria-label={`Copy: ${q.title}`} onClick={() => copyToClipboard(q.cmd)}><Copy /></Button>
              </li>
            ))}
          </RowList>
        </Section>
        <p className="text-muted-foreground text-sm">Messages travel through Meta’s official WhatsApp Business Cloud API.</p>
      </div>
    )
  }

  if (step === "otp") {
    return (
      <div className="max-w-3xl space-y-8">
        {header}
        <Panel className="space-y-6 sm:p-7">
          <div className="space-y-1.5">
            <Label htmlFor="otp" className="text-base font-semibold">Enter your code</Label>
            <p className="text-muted-foreground text-sm">
              We sent 6 digits to <span className="text-foreground font-medium">+{fullPhone}</span> on WhatsApp. The code lasts 10 minutes.
            </p>
            <p className="text-muted-foreground text-sm">No code? Send “hi” to Kai on WhatsApp from this number, then choose Send again.</p>
          </div>
          <InputOTP id="otp" maxLength={6} value={otp} onChange={setOtp} onComplete={verifyOTP}>
            <InputOTPGroup className="gap-2">
              {[0, 1, 2, 3, 4, 5].map((i) => (
                <InputOTPSlot key={i} index={i} className="size-11 rounded-md border text-lg font-semibold first:rounded-md last:rounded-md" />
              ))}
            </InputOTPGroup>
          </InputOTP>
          <div className="flex flex-wrap items-center gap-2">
            <Button onClick={verifyOTP} disabled={loading || otp.length !== 6}>
              {loading && <Loader2 className="animate-spin" />} Link number
            </Button>
            <Button variant="outline" disabled={loading} onClick={() => { setStep("phone"); setOtp("") }}>Change number</Button>
            <Button variant="ghost" onClick={sendOTP} disabled={loading || resendCooldown > 0}>
              {resendCooldown > 0 ? `Send again in ${resendCooldown}s` : "Send again"}
            </Button>
          </div>
        </Panel>
      </div>
    )
  }

  return (
    <div className="max-w-3xl space-y-8">
      {header}

      <Notice title="Ask for access first" action={<Button asChild variant="outline" size="sm"><Link href="/request-access">Request access</Link></Button>}>
        During the pilot, WhatsApp only delivers codes to numbers we have added to our test list.
      </Notice>

      <Notice title="First time? Send “hi” to Kai first" action={status?.assistant_number && (
        <Button asChild variant="outline" size="sm">
          <a href={`${whatsappUrl(status.assistant_number)}?text=hi`} target="_blank" rel="noreferrer">Send hi <ExternalLink /></a>
        </Button>
      )}>
        On WhatsApp, send “hi” to the Kai number you received from the developers{status?.assistant_number && <> (<span className="tabular-nums">+{status.assistant_number}</span>)</>}.
        Kai won’t reply yet. Then come back here and choose Send code. WhatsApp blocks the code if you haven’t messaged Kai in the last 24 hours.
      </Notice>

      <Panel className="space-y-5 sm:p-7">
        <div className="space-y-1.5">
          <Label htmlFor="phone" className="text-base font-semibold">Your WhatsApp number</Label>
          <p className="text-muted-foreground text-sm">We send a code there to check the number is yours.</p>
        </div>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Popover open={countryOpen} onOpenChange={setCountryOpen}>
            <PopoverTrigger asChild>
              <Button type="button" variant="outline" className="justify-between sm:w-36"
                aria-label={`Country code: ${selectedCountry.name}, +${selectedCountry.dialCode}`}>
                <span className="flex items-center gap-2">
                  {selectedCountry.code} +{selectedCountry.dialCode}
                </span>
                <ChevronDown className="opacity-60" />
              </Button>
            </PopoverTrigger>
            <PopoverContent align="start" className="w-80 p-2">
              <Input aria-label="Search countries" placeholder="Search by country or code" value={countrySearch} autoFocus
                onChange={(e) => setCountrySearch(e.target.value)} />
              <ScrollArea className="mt-2 h-64">
                {filteredCountries.map((c) => (
                  <button key={c.code} type="button"
                    onClick={() => { setSelectedCountry(c); setCountryOpen(false); setCountrySearch("") }}
                    className={cn("hover:bg-accent flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm focus-visible:-outline-offset-2",
                      selectedCountry.code === c.code && "bg-secondary font-semibold")}>
                    <span aria-hidden="true" className="text-muted-foreground w-6 text-xs">{c.code}</span>
                    <span className="min-w-0 flex-1 truncate">{c.name}</span>
                    <span className="text-muted-foreground tabular-nums">+{c.dialCode}</span>
                  </button>
                ))}
                {filteredCountries.length === 0 && <p className="text-muted-foreground py-6 text-center text-sm">No country found</p>}
              </ScrollArea>
            </PopoverContent>
          </Popover>
          <Input id="phone" type="tel" autoComplete="tel-national" placeholder="98765 43210" value={localPhone} className="flex-1"
            onChange={(e) => setLocalPhone(e.target.value)} onKeyDown={(e) => e.key === "Enter" && sendOTP()} />
          <Button onClick={sendOTP} disabled={loading || !localPhone.trim()}>
            {loading && <Loader2 className="animate-spin" />} Send code
          </Button>
        </div>
        {localPhone.trim() && <p className="text-muted-foreground text-sm">We’ll use <span className="text-foreground font-medium tabular-nums">+{computeFullPhone()}</span></p>}
        <Button type="button" variant="link" className="h-auto p-0 text-left whitespace-normal" disabled={loading || computeFullPhone().length < 8}
          onClick={() => { setFullPhone(computeFullPhone()); setStep("otp") }}>
          I have a code (sent after messaging “otp” on WhatsApp)
        </Button>
      </Panel>

      <Panel className="space-y-4 sm:p-7">
        <div>
          <h2 className="font-semibold">Or link from WhatsApp</h2>
          <p className="text-muted-foreground mt-1 text-sm">
            {linkCode
              ? "Send this code to Kai within 10 minutes, from the number you want to link. This page updates by itself."
              : "Get a 6-digit code here, then send it to Kai from the number you want to link."}
          </p>
        </div>
        {linkCode ? (
          <div className="flex flex-wrap items-center gap-4">
            <span className="text-3xl font-semibold tracking-[0.2em] tabular-nums">{linkCode}</span>
            <Button variant="outline" size="sm" onClick={() => copyToClipboard(linkCode)}><Copy /> Copy code</Button>
          </div>
        ) : (
          <Button variant="outline" onClick={getLinkCode} disabled={loading}>Get a code</Button>
        )}
      </Panel>

      <p className="text-muted-foreground max-w-prose text-sm leading-relaxed">
        Your number is used only to check it’s you and to deliver what you ask for.
      </p>
    </div>
  )
}
