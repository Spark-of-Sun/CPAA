"use client"

import { useState } from "react"
import { Check, Copy } from "lucide-react"
import { ChatMessage } from "@/lib/api"
import { BrandMark } from "@/components/brand"
import { Markdown } from "@/components/chat/markdown"
import { Button } from "@/components/ui/button"

const ASK = "Please confirm:\n\n" // written by the server in front of what is waiting for a yes

export function Message({ message, waiting, onAnswer }: { message: ChatMessage; waiting: boolean; onAnswer: (answer: "yes" | "no") => void }) {
  if (message.role === "user") {
    return (
      <li className="flex justify-end">
        <div className="bg-bubble max-w-[85%] rounded-2xl rounded-br-sm px-4 py-2.5 break-words whitespace-pre-wrap sm:max-w-[75%]">
          <span className="sr-only">You: </span>{message.content}
        </div>
      </li>
    )
  }
  const at = message.content.indexOf(ASK)
  const talk = at < 0 ? message.content : message.content.slice(0, at)
  return (
    <li className="group flex gap-3">
      <BrandMark className="mt-0.5 size-6" />
      <div className="min-w-0 flex-1 leading-relaxed break-words">
        <span className="sr-only">Kai: </span>
        {talk.trim() && <Markdown text={talk} />}
        {at >= 0 && <Approval details={message.content.slice(at + ASK.length)} waiting={waiting} onAnswer={onAnswer} />}
        <CopyButton text={message.content} />
      </div>
    </li>
  )
}

/** Shown as plain text, exactly as it would be sent. */
function Approval({ details, waiting, onAnswer }: { details: string; waiting: boolean; onAnswer: (answer: "yes" | "no") => void }) {
  return (
    <div className="border-attention-border bg-card mt-3 overflow-hidden rounded-xl border first:mt-0">
      <p className="bg-attention text-attention-foreground px-4 py-2 text-sm font-semibold">{waiting ? "Kai needs your approval" : "Approval request"}</p>
      <div className="px-4 py-3 text-[0.9375rem] whitespace-pre-wrap">
        {details.split("\n").map((line, n) => {
          const title = line.match(/^\*([^*]+)\*$/)
          return <span key={n}>{n > 0 && "\n"}{title ? <strong className="font-semibold">{title[1]}</strong> : line}</span>
        })}
      </div>
      {waiting && (
        <div className="flex flex-wrap gap-2 border-t px-4 py-3">
          <Button size="sm" onClick={() => onAnswer("yes")}>Yes, go ahead</Button>
          <Button size="sm" variant="outline" onClick={() => onAnswer("no")}>No, cancel</Button>
        </div>
      )}
    </div>
  )
}

function CopyButton({ text }: { text: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch { /* the browser refused; the text can still be selected */ }
  }
  return (
    <button type="button" onClick={copy} aria-label={copied ? "Copied" : "Copy reply"}
      className="text-muted-foreground hover:text-foreground mt-1 -ml-1.5 rounded p-1.5 transition-opacity focus-visible:opacity-100 sm:opacity-0 sm:group-hover:opacity-100">
      {copied ? <Check className="size-4" /> : <Copy className="size-4" />}
    </button>
  )
}
