"use client"

import { api } from "@/lib/api"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"

interface GuestAuthModalProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  title?: string
  description?: string
  action?: string
}

export function GuestAuthModal({ open, onOpenChange, title = "Sign in to continue", description, action }: GuestAuthModalProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="leading-relaxed">
            {description ?? `You\u2019re looking around as a guest. Sign in or create an account to ${action ?? "do this"}.`}
          </DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="outline" onClick={() => onOpenChange(false)}>Keep looking around</Button>
          <Button asChild><a href={api.login()}>Sign in</a></Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
