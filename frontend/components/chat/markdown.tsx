import * as React from "react"

const INLINE = /(`[^`\n]+`)|\*\*([^*\n]+)\*\*|(?<![*\w])\*([^*\s][^*\n]*)\*(?![*\w])|(?<!\w)_([^_\n]+)_(?!\w)|\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>"')\]]*[^\s<>"')\].,;:!?])/g

function inline(text: string): React.ReactNode[] {
  const out: React.ReactNode[] = []
  let at = 0
  for (const m of text.matchAll(INLINE)) {
    if (m.index > at) out.push(text.slice(at, m.index))
    at = m.index + m[0].length
    const [, code, bold, star, italic, label, href, url] = m
    if (code) out.push(<code key={at} className="bg-secondary rounded px-1 py-0.5 font-mono text-[0.875em]">{code.slice(1, -1)}</code>)
    else if (bold) out.push(<strong key={at} className="font-semibold">{inline(bold)}</strong>)
    else if (star || italic) out.push(<em key={at}>{star || italic}</em>)
    else out.push(<a key={at} href={href || url} target="_blank" rel="noreferrer" className="text-primary break-all underline underline-offset-2">{label || url}</a>)
  }
  if (at < text.length) out.push(text.slice(at))
  return out
}

const BULLET = /^\s*[-*•]\s+/
const NUMBER = /^\s*(\d+)[.)]\s+/

/** The Markdown Kai uses: paragraphs, headings, lists, bold, italic, code and links. Everything else is shown as written. */
export function Markdown({ text }: { text: string }) {
  const blocks: React.ReactNode[] = []
  const lines = text.split("\n")
  for (let i = 0; i < lines.length;) {
    const key = i
    const take = (test: (line: string) => boolean) => {
      const from = i
      while (i < lines.length && test(lines[i])) i++
      return lines.slice(from, i)
    }
    if (!lines[i].trim()) { i++; continue }
    if (lines[i].startsWith("```")) {
      i++
      const code = take((l) => !l.startsWith("```")).join("\n")
      i++
      blocks.push(<pre key={key} className="bg-secondary overflow-x-auto rounded-lg p-3 font-mono text-sm">{code}</pre>)
    } else if (BULLET.test(lines[i])) {
      blocks.push(<ul key={key} className="marker:text-primary list-disc space-y-1 pl-5">{take((l) => BULLET.test(l)).map((l, n) => <li key={n}>{inline(l.replace(BULLET, ""))}</li>)}</ul>)
    } else if (NUMBER.test(lines[i])) {
      const start = Number(lines[i].match(NUMBER)![1])
      blocks.push(<ol key={key} start={start} className="list-decimal space-y-1 pl-6">{take((l) => NUMBER.test(l)).map((l, n) => <li key={n}>{inline(l.replace(NUMBER, ""))}</li>)}</ol>)
    } else if (/^#{1,6}\s/.test(lines[i])) {
      blocks.push(<p key={key} className="font-semibold">{inline(lines[i++].replace(/^#+\s+/, ""))}</p>)
    } else {
      blocks.push(<p key={key} className="whitespace-pre-line">{inline(take((l) => !!l.trim() && !l.startsWith("```") && !BULLET.test(l) && !NUMBER.test(l) && !/^#{1,6}\s/.test(l)).join("\n"))}</p>)
    }
  }
  return <div className="space-y-3">{blocks}</div>
}
