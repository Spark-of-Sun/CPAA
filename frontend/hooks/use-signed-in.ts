"use client"

import { useEffect, useState } from "react"
import { api } from "@/lib/api"

/** True once the server confirms a session. Public pages use it to offer the dashboard instead of sign-in. */
export function useSignedIn() {
  const [signedIn, setSignedIn] = useState(false)
  useEffect(() => {
    let active = true
    api.getMe().then((res) => active && setSignedIn(res.ok)).catch(() => {})
    return () => {
      active = false
    }
  }, [])
  return signedIn
}
