export const NETWORK_ERROR = "Couldn\u2019t reach the server. Check your connection and try again."

/** The server's own explanation when it gives one. */
export async function errorText(res: Response) {
  try {
    const { detail } = await res.json()
    if (typeof detail === "string") return detail
    if (Array.isArray(detail) && typeof detail[0]?.msg === "string") return detail[0].msg as string
  } catch {
    // no readable body
  }
  return `The request failed (error ${res.status}). Try again.`
}
