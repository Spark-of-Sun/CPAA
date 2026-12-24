const API_BASE = process.env.NEXT_PUBLIC_API_URL || '/api';

async function fetchAPI(endpoint: string, options?: RequestInit) {
  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      ...options?.headers,
    },
  });
  return res;
}

export const api = {
  // Auth
  getMe: () => fetchAPI('/auth/me'),
  login: () => `${API_BASE}/auth/login`,
  logout: () => `${API_BASE}/auth/logout`,

  // Linking
  getLinkingStatus: () => fetchAPI('/linking/status'),
  generateLinkCode: () => fetchAPI('/linking/generate-code', { method: 'POST' }),
  sendOTP: (phone: string) => fetchAPI('/linking/send-otp', { method: 'POST', body: JSON.stringify({ phone_number: phone }) }),
  verifyOTP: (phone: string, code: string) => fetchAPI('/linking/verify-otp', { method: 'POST', body: JSON.stringify({ phone_number: phone, code }) }),
  unlinkWhatsApp: () => fetchAPI('/linking/unlink', { method: 'DELETE' }),

  // Tools
  getAvailableTools: () => fetchAPI('/tools/available'),
  getCatalog: () => fetchAPI('/tools/catalog?access=open&limit=1000'),
  searchRequestable: (q: string, category: string, offset = 0) =>
    fetchAPI(`/tools/catalog?${new URLSearchParams({ access: 'request', q, category, offset: String(offset), limit: '24' })}`),
  getAppRequests: () => fetchAPI('/tools/requests'),
  requestApp: (body: AppRequestInput) => fetchAPI('/tools/requests', { method: 'POST', body: JSON.stringify(body) }),
  withdrawRequest: (id: number) => fetchAPI(`/tools/requests/${id}`, { method: 'DELETE' }),
  getUpcomingTools: () => fetchAPI('/tools/upcoming'),
  getConnectedTools: () => fetchAPI('/tools/connected'),
  connectTool: (toolkit: string) => fetchAPI(`/tools/connect/${toolkit}`, { method: 'POST' }),
  disconnectTool: (toolkit: string) => fetchAPI(`/tools/disconnect/${toolkit}`, { method: 'DELETE' }),
  getToolStatus: (toolkit: string) => fetchAPI(`/tools/status/${toolkit}`),

  // Triggers
  getTriggerStatus: () => fetchAPI('/tools/triggers/status'),
  getQueuedEmails: () => fetchAPI('/tools/triggers/emails'),
  setupGmailTrigger: () => fetchAPI('/tools/triggers/gmail', { method: 'POST' }),
  clearEmailQueue: () => fetchAPI('/tools/triggers/emails', { method: 'DELETE' }),
  getTriggerSurvey: () => fetchAPI('/triggers/survey'),
  submitTriggerSurvey: (answers: Record<string, string>, toolkits: Record<string, string>) =>
    fetchAPI('/triggers/survey', { method: 'POST', body: JSON.stringify({ answers, toolkits }) }),
  getTriggerSettings: () => fetchAPI('/triggers/settings'),
  updateTriggerSettings: (patch: Partial<TriggerSettings>) =>
    fetchAPI('/triggers/settings', { method: 'PUT', body: JSON.stringify(patch) }),
  enableTriggers: (toolkit: string, toolkitAnswer?: string) =>
    fetchAPI(`/triggers/toolkits/${toolkit}/enable`, { method: 'POST', body: JSON.stringify({ toolkit_answer: toolkitAnswer ?? null }) }),
  disableTriggers: (toolkit: string) => fetchAPI(`/triggers/toolkits/${toolkit}/disable`, { method: 'POST' }),
  getTriggerActivity: () => fetchAPI('/triggers/recent'),

  // Tasks
  getTasks: (status: TaskStatus | 'all' = 'open') => fetchAPI(`/tasks?status=${status}`),
  createTask: (task: TaskInput) => fetchAPI('/tasks', { method: 'POST', body: JSON.stringify(task) }),
  updateTask: (id: string, changes: Partial<TaskInput> & { status?: TaskStatus }) =>
    fetchAPI(`/tasks/${id}`, { method: 'PATCH', body: JSON.stringify(changes) }),
  deleteTask: (id: string) => fetchAPI(`/tasks/${id}`, { method: 'DELETE' }),

  // Knowledge base
  getNotes: () => fetchAPI('/knowledge'),
  searchKnowledge: (q: string) => fetchAPI(`/knowledge/search?q=${encodeURIComponent(q)}`),
  addNote: (note: { space: NoteSpace; title: string; text: string }) => fetchAPI('/knowledge', { method: 'POST', body: JSON.stringify(note) }),
  deleteNote: (id: string) => fetchAPI(`/knowledge/${id}`, { method: 'DELETE' }),

  // Web chats
  getChats: () => fetchAPI('/chats'),
  getChat: (id: string, page?: { after?: number; before?: number }) =>
    fetchAPI(`/chats/${id}?${new URLSearchParams(Object.entries(page ?? {}).map(([k, v]) => [k, String(v)]))}`),
  sendChat: (text: string, id?: string | null) =>
    fetchAPI(id ? `/chats/${id}/messages` : '/chats', { method: 'POST', body: JSON.stringify({ text }) }),
  stopChat: (id: string) => fetchAPI(`/chats/${id}/stop`, { method: 'POST' }),
  renameChat: (id: string, title: string) => fetchAPI(`/chats/${id}`, { method: 'PATCH', body: JSON.stringify({ title }) }),
  deleteChat: (id: string) => fetchAPI(`/chats/${id}`, { method: 'DELETE' }),

  // Chat history
  getConversations: (beforeId?: number) => fetchAPI(`/users/me/conversations?limit=50${beforeId ? `&before_id=${beforeId}` : ''}`),
  deleteConversations: () => fetchAPI('/users/me/conversations', { method: 'DELETE' }),

  // Activity and health
  getAuditLog: (beforeId?: number, limit = 50) => fetchAPI(`/users/me/audit?limit=${limit}${beforeId ? `&before_id=${beforeId}` : ''}`),
  getHealth: () => fetchAPI('/health/details'),

  // User
  getProfile: () => fetchAPI('/users/me'),
  getConnections: () => fetchAPI('/users/me/connections'),

  // Memory
  getMemories: () => fetchAPI('/users/me/memories'),
  searchMemories: (query: string) => fetchAPI(`/users/me/memories/search?query=${encodeURIComponent(query)}`),
  addMemory: (content: string) => fetchAPI('/users/me/memories', { method: 'POST', body: JSON.stringify({ content }) }),
  deleteMemory: (id: string) => fetchAPI(`/users/me/memories/${id}`, { method: 'DELETE' }),
  clearMemories: () => fetchAPI('/users/me/memories', { method: 'DELETE' }),

  // Conversation
  clearSessions: () => fetchAPI('/tools/clear-sessions', { method: 'POST' }),
};

export type User = { user_id: string; email: string; name: string; picture?: string; isGuest?: boolean };
export type LinkingStatus = { linked: boolean; phone_number?: string; linked_at?: string; assistant_number?: string | null };
export type Tool = { toolkit: string; status: string };
export type AvailableTool = { name: string; label: string; logo?: string };
export type CatalogApp = {
  slug: string; name: string; description: string; logo: string; categories: string[]; tools: number;
  how: 'sign_in' | 'key' | 'none' | 'setup'; access: 'open' | 'request';
};
export type Catalog = { apps: CatalogApp[]; matches: number; total: number; categories: string[] };
export type AppRequestInput = {
  name: string; reason?: string; website?: string; docs_url?: string;
  importance?: 'useful' | 'important' | 'essential'; frequency?: 'daily' | 'weekly' | 'monthly' | 'rarely'; people?: number;
};
export type AppRequest = {
  id: number; name: string; slug: string | null; category: string | null;
  status: 'new' | 'reviewing' | 'planned' | 'added' | 'declined'; answer: string | null; decided_at: string | null;
  reason: string | null; website: string | null; docs_url: string | null;
  importance: AppRequestInput['importance']; frequency: AppRequestInput['frequency'] | null; people: number;
  source: 'dashboard' | 'whatsapp'; created_at: string;
};
export type Memory = { id: string; memory?: string; text?: string; created_at?: string };

export type TaskStatus = 'open' | 'done' | 'dismissed';
export type TaskPriority = 'low' | 'medium' | 'high';
export type TaskInput = { title: string; due?: string; priority?: TaskPriority; details?: string };
export type Task = {
  id: string; title: string; details: string | null; assignee: string | null;
  priority: TaskPriority; status: TaskStatus;
  due_at: string | null; due_day?: string | null; due_has_time: boolean; remind_at: string | null;
  source: string; source_url: string | null; created_at: string; completed_at: string | null;
};
export type NoteSpace = 'company' | 'project';
export type Note = { id: string; space: NoteSpace; title: string; text: string; created_at: string };
export type KnowledgeHit = { space: NoteSpace | 'activity'; title: string; text: string; date: string; actor?: string; app?: string; url?: string };
export type ChatMessage = { id: number; role: 'user' | 'assistant'; content: string; created_at: string };
export type WebChat = { id: string; title: string; updated_at: string };
export type WebChatPage = WebChat & { messages: ChatMessage[]; more: boolean; replying: boolean; awaiting_approval: boolean };
export type AuditEntry = { id: number; action: string; target: string | null; outcome: string; created_at: string };
export type Health = { status: 'ok' | 'degraded'; components: Record<'api' | 'database' | 'redis', 'up' | 'down'> };

export type TriggerChoice = 'ignore' | 'low' | 'medium' | 'high';
export type TriggerException = { value: string; priority: TriggerChoice; toolkit?: string | null };
export type TriggerSettings = {
  survey: { answers: Record<string, TriggerChoice>; toolkits: Record<string, TriggerChoice>; completed_at: string | null };
  exceptions: { emails: TriggerException[]; phrases: TriggerException[] };
  rules_text: string;
  toolkits: Record<string, { enabled: boolean; trigger_ids: string[] }>;
  summary_time: string;
  timezone: string;
  quiet_hours: { start: string; end: string }[];
  storage: { item: { count: number; minutes: number }; chat: { count: number; minutes: number } };
  batch: { size: number; minutes: number };
  slack_channels: string[];
};
export type TriggerItem = {
  id: string; toolkit: string; trigger: string; ts: number; actor: string; title: string; text: string; url: string;
  priority?: 'insignificant' | 'low' | 'medium' | 'high'; reason?: string;
};
