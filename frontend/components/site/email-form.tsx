"use client"

import { FormEvent, useState } from "react"
import { CONTACT_EMAIL, mailto } from "@/lib/contact"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { NativeSelect } from "@/components/ui/native-select"
import { Textarea } from "@/components/ui/textarea"

export type EmailField = {
  name: string
  label: string
  type?: "text" | "email" | "tel" | "textarea" | "select"
  options?: string[]
  required?: boolean
  placeholder?: string
  autoComplete?: string
}

/** Turns the answers into a message in the visitor's email app. Nothing is sent from this page. */
export function EmailForm({ fields, subject, submitLabel }: { fields: EmailField[]; subject: string; submitLabel: string }) {
  const [link, setLink] = useState("")

  const submit = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const body = fields
      .map((f) => ({ f, value: String(form.get(f.name) ?? "").trim() }))
      .filter(({ value }) => value)
      .map(({ f, value }) => (f.type === "textarea" ? `${f.label}:\n${value}` : `${f.label}: ${value}`))
      .join("\n")
    const topic = String(form.get("topic") ?? "")
    const url = mailto(topic ? `${subject}: ${topic}` : subject, body)
    setLink(url)
    window.location.href = url
  }

  return (
    <form onSubmit={submit} className="space-y-5">
      {fields.map((f) => (
        <div key={f.name} className="space-y-1.5">
          <Label htmlFor={f.name}>{f.label}{!f.required && f.type !== "select" && <span className="text-muted-foreground font-normal">(optional)</span>}</Label>
          {f.type === "textarea" ? (
            <Textarea id={f.name} name={f.name} required={f.required} rows={5} maxLength={1500} placeholder={f.placeholder} />
          ) : f.type === "select" ? (
            <NativeSelect id={f.name} name={f.name} className="block">{f.options?.map((o) => <option key={o}>{o}</option>)}</NativeSelect>
          ) : (
            <Input id={f.name} name={f.name} type={f.type ?? "text"} required={f.required} maxLength={200} placeholder={f.placeholder} autoComplete={f.autoComplete} />
          )}
        </div>
      ))}
      <Button type="submit" size="lg">{submitLabel}</Button>
      <p aria-live="polite" className="text-muted-foreground text-sm leading-relaxed">
        {link ? (
          <>Your email app should have opened with the message ready. Press send there to finish. Nothing opened? <a href={link} className="text-foreground underline underline-offset-2">Try again</a> or write to {CONTACT_EMAIL}.</>
        ) : (
          <>This opens your email app with the message filled in, so you can check it before you send it.</>
        )}
      </p>
    </form>
  )
}
