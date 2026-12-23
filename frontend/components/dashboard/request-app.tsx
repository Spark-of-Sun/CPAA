"use client"

import { FormEvent, useState } from "react"
import { api, AppRequest, AppRequestInput } from "@/lib/api"
import { errorText, NETWORK_ERROR } from "@/lib/errors"
import { useGuest } from "@/contexts/guest-context"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import { Textarea } from "@/components/ui/textarea"
import { toast } from "sonner"
import { Loader2 } from "lucide-react"

/** Open when `name` is not null; it fills in the first field. */
export function RequestAppDialog({ name, onClose, onSent }: { name: string | null; onClose: () => void; onSent: (r: AppRequest) => void }) {
  const { requireAuth } = useGuest()
  const [sending, setSending] = useState(false)

  const submit = async (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    if (!requireAuth(undefined, { title: "Sign in to request an integration", action: "request an integration" })) return
    const form = new FormData(e.currentTarget)
    const text = (key: string) => String(form.get(key) ?? "").trim()
    setSending(true)
    try {
      const res = await api.requestApp({
        name: text("name"), reason: text("reason") || undefined, website: text("website") || undefined, docs_url: text("docs_url") || undefined,
        importance: (text("importance") || undefined) as AppRequestInput["importance"], frequency: (text("frequency") || undefined) as AppRequestInput["frequency"],
        people: Number(text("people")) || undefined,
      })
      if (!res.ok) {
        toast.error(await errorText(res))
        return
      }
      const row: AppRequest = await res.json()
      toast.success(`${row.name} requested`)
      onSent(row)
      onClose()
    } catch {
      toast.error(NETWORK_ERROR)
    } finally {
      setSending(false)
    }
  }

  return (
    <Dialog open={name !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-xl">
        <form onSubmit={submit} className="space-y-5" key={name}>
          <DialogHeader>
            <DialogTitle>Request an integration</DialogTitle>
            <DialogDescription>This can be any tool, including one your company built. You’ll see the answer on this page.</DialogDescription>
          </DialogHeader>
          <div className="space-y-1.5">
            <Label htmlFor="request-name">Integration name</Label>
            <Input id="request-name" name="name" required minLength={2} maxLength={100} defaultValue={name ?? ""} />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="request-reason">What should Kai do with it? <span className="text-muted-foreground font-normal">(optional)</span></Label>
            <Textarea id="request-reason" name="reason" rows={3} maxLength={2000} placeholder="For example: check stock levels and create purchase orders" />
          </div>
          <div className="grid gap-4 sm:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="request-importance">How important is it?</Label>
              <NativeSelect id="request-importance" name="importance" defaultValue="" className="w-full">
                <option value="">Not sure</option><option value="useful">Useful</option><option value="important">Important</option><option value="essential">Essential</option>
              </NativeSelect>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="request-frequency">How often do you use it?</Label>
              <NativeSelect id="request-frequency" name="frequency" defaultValue="" className="w-full">
                <option value="">Not sure</option><option value="daily">Daily</option><option value="weekly">Weekly</option><option value="monthly">Monthly</option><option value="rarely">Rarely</option>
              </NativeSelect>
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="request-people">People who’d use it</Label>
              <Input id="request-people" name="people" type="number" inputMode="numeric" min={1} max={100000} placeholder="1" />
            </div>
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="request-website">Website <span className="text-muted-foreground font-normal">(optional)</span></Label>
              <Input id="request-website" name="website" maxLength={300} placeholder="example.com" />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="request-docs">API documentation <span className="text-muted-foreground font-normal">(optional)</span></Label>
              <Input id="request-docs" name="docs_url" maxLength={300} placeholder="example.com/api" />
            </div>
          </div>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose}>Cancel</Button>
            <Button type="submit" disabled={sending}>{sending && <Loader2 className="animate-spin" />} Request integration</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
