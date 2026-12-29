"use client"

import * as React from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"
import { Bell, BookOpen, Brain, ChevronsUpDown, History, Home, ListTodo, LogOut, MessageCircle, MessageCircleMore, MessagesSquare, Plug } from "lucide-react"

import { api, User, LinkingStatus } from "@/lib/api"
import { BrandMark } from "@/components/brand"
import { Button } from "@/components/ui/button"
import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarRail, useSidebar,
} from "@/components/ui/sidebar"
import { Avatar, AvatarFallback, AvatarImage } from "@/components/ui/avatar"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"

export const NAV = [
  { items: [
    { title: "Overview", url: "/dashboard", icon: Home },
    { title: "Chats", url: "/dashboard/chats", icon: MessageCircleMore },
    { title: "Tasks", url: "/dashboard/tasks", icon: ListTodo },
    { title: "WhatsApp chat history", url: "/dashboard/history", icon: MessagesSquare },
  ] },
  { label: "What Kai knows", items: [
    { title: "Memory", url: "/dashboard/memory", icon: Brain },
    { title: "Knowledge", url: "/dashboard/knowledge", icon: BookOpen },
  ] },
  { label: "Setup", items: [
    { title: "WhatsApp", url: "/dashboard/whatsapp", icon: MessageCircle },
    { title: "Integrations", url: "/dashboard/integrations", icon: Plug },
    { title: "Alerts", url: "/dashboard/triggers", icon: Bell },
  ] },
  { label: "Record", items: [{ title: "Activity", url: "/dashboard/activity", icon: History }] },
]

export function AppSidebar({ user, linking, ...props }: React.ComponentProps<typeof Sidebar> & {
  user?: User | null
  linking?: LinkingStatus | null
}) {
  const pathname = usePathname()
  const { setOpenMobile } = useSidebar()

  return (
    <Sidebar collapsible="icon" {...props}>
      <SidebarHeader className="border-sidebar-border h-14 justify-center border-b">
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton asChild tooltip="CPAA home page">
              <Link href="/">
                <BrandMark className="-ml-1 size-6!" />
                <span className="text-base font-bold tracking-tight">CPAA</span>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>

      <SidebarContent className="gap-0 py-2">
        <nav aria-label="Dashboard">
          {NAV.map((group, i) => (
            <SidebarGroup key={i} className="py-1.5">
              {group.label && <SidebarGroupLabel>{group.label}</SidebarGroupLabel>}
              <SidebarGroupContent>
                <SidebarMenu>
                  {group.items.map((item) => {
                    const active = pathname === item.url
                    return (
                      <SidebarMenuItem key={item.url}>
                        <SidebarMenuButton asChild isActive={active} tooltip={item.title}
                          className="relative h-9 transition-colors before:absolute before:inset-y-2 before:left-0 before:w-[3px] before:origin-center before:scale-y-0 before:rounded-full before:bg-sidebar-primary before:transition-transform before:duration-300 data-[active=true]:font-semibold data-[active=true]:before:scale-y-100 data-[active=true]:[&>svg]:text-sidebar-primary">
                          <Link href={item.url} aria-current={active ? "page" : undefined} onClick={() => setOpenMobile(false)}>
                            <item.icon />
                            <span>{item.title}</span>
                            {item.title === "WhatsApp" && !user?.isGuest && linking?.linked === false && (
                              <span className="text-sidebar-primary ml-auto text-xs font-semibold">Not linked</span>
                            )}
                          </Link>
                        </SidebarMenuButton>
                      </SidebarMenuItem>
                    )
                  })}
                </SidebarMenu>
              </SidebarGroupContent>
            </SidebarGroup>
          ))}
        </nav>
      </SidebarContent>

      <SidebarFooter className="border-sidebar-border border-t">
        {user?.isGuest ? (
          <div className="space-y-3 p-2 group-data-[collapsible=icon]:hidden">
            <p className="text-sidebar-foreground/80 text-sm">You&apos;re looking around as a guest.</p>
            <Button asChild size="sm" variant="highlight" className="w-full"><a href={api.login()}>Sign in</a></Button>
          </div>
        ) : (
          <SidebarMenu>
            <SidebarMenuItem>
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <SidebarMenuButton size="lg" aria-label="Account menu">
                    <Avatar className="size-8">
                      <AvatarImage src={user?.picture} alt="" />
                      <AvatarFallback className="bg-highlight text-highlight-foreground text-xs font-semibold">{user?.name?.charAt(0) || "U"}</AvatarFallback>
                    </Avatar>
                    <span className="grid flex-1 text-left leading-tight">
                      <span className="truncate text-sm font-semibold">{user?.name || "Your account"}</span>
                      <span className="text-sidebar-foreground/75 truncate text-xs">{user?.email}</span>
                    </span>
                    <ChevronsUpDown className="text-sidebar-foreground/75" />
                  </SidebarMenuButton>
                </DropdownMenuTrigger>
                <DropdownMenuContent side="top" align="start" className="w-56">
                  <DropdownMenuItem asChild><Link href="/dashboard/whatsapp" onClick={() => setOpenMobile(false)}><MessageCircle /> WhatsApp settings</Link></DropdownMenuItem>
                  <DropdownMenuItem asChild><Link href="/dashboard/integrations" onClick={() => setOpenMobile(false)}><Plug /> Manage integrations</Link></DropdownMenuItem>
                  <DropdownMenuItem asChild><a href={api.logout()}><LogOut /> Sign out</a></DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </SidebarMenuItem>
          </SidebarMenu>
        )}
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
