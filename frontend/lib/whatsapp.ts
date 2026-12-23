/** The chat with Kai. `assistant` is Kai's own number (WHATSAPP_DISPLAY_NUMBER); without it, just WhatsApp. */
export const whatsappUrl = (assistant?: string | null) => (assistant ? `https://wa.me/${assistant}` : "https://web.whatsapp.com/")
