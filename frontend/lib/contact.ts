export const CONTACT_EMAIL = "contact@ganpatikrsah.site"

/** There is no form endpoint, so forms hand a ready-written message to the visitor's own email app. */
export const mailto = (subject: string, body: string) =>
  `mailto:${CONTACT_EMAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`
