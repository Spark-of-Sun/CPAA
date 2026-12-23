const LABELS: Record<string, string> = {
  gmail: "Gmail", googlecalendar: "Google Calendar", googledrive: "Google Drive", googlesheets: "Google Sheets", googledocs: "Google Docs",
  googlemeet: "Google Meet", github: "GitHub", hubspot: "HubSpot", clickup: "ClickUp",
}
/** The name people know an app by. */
export const appLabel = (toolkit: string) => LABELS[toolkit.toLowerCase()] ?? toolkit.charAt(0).toUpperCase() + toolkit.slice(1)
