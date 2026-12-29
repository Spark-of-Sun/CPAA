"""SQLAlchemy database models"""
from sqlalchemy import Column, String, DateTime, Boolean, JSON, ForeignKey, Text, Integer, Index, UniqueConstraint, CheckConstraint, func
from sqlalchemy.orm import relationship
from src.clock import utcnow
from src.database import Base


class User(Base):
    """User account - linked to Auth0"""
    __tablename__ = "users"
    
    id = Column(String(255), primary_key=True)  # Auth0 user ID (sub)
    email = Column(String(255), unique=True, nullable=True)
    name = Column(String(255), nullable=True)
    picture = Column(Text, nullable=True)
    
    # WhatsApp linking
    whatsapp_number = Column(String(20), unique=True, nullable=True)
    whatsapp_linked_at = Column(DateTime, nullable=True)
    
    # Preferences
    preferences = Column(JSON, default=dict)
    
    # Timestamps
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)
    last_active_at = Column(DateTime, nullable=True)
    
    # Status
    is_active = Column(Boolean, default=True)
    
    # Relationships
    connections = relationship("ToolConnection", back_populates="user", cascade="all, delete-orphan")
    sessions = relationship("AgentSession", back_populates="user", cascade="all, delete-orphan")


class ToolConnection(Base):
    """User's connected tool/platform via Composio"""
    __tablename__ = "tool_connections"
    __table_args__ = (Index("ix_tool_connections_user_toolkit", "user_id", "toolkit"),)
    
    id = Column(String(255), primary_key=True)  # Composio connection ID
    user_id = Column(String(255), ForeignKey("users.id"), nullable=False)
    
    toolkit = Column(String(100), nullable=False)  # gmail, github, slack, etc.
    auth_config_id = Column(String(255), nullable=True)
    
    # Status
    status = Column(String(50), default="active")  # active, expired, pending
    scopes = Column(JSON, default=list)
    
    # Timestamps
    connected_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    
    # Relationship
    user = relationship("User", back_populates="connections")


class AgentSession(Base):
    """Agent conversation session metadata"""
    __tablename__ = "agent_sessions"
    __table_args__ = (Index("ix_agent_sessions_user_id", "user_id"),)
    
    id = Column(String(255), primary_key=True)  # Session ID
    user_id = Column(String(255), ForeignKey("users.id"), nullable=False)
    
    # Session info
    session_type = Column(String(50), default="whatsapp")  # whatsapp, web
    mcp_config_id = Column(String(255), nullable=True)
    
    # Stats
    message_count = Column(Integer, default=0)
    
    # Timestamps
    created_at = Column(DateTime, default=utcnow)
    last_activity_at = Column(DateTime, default=utcnow)
    
    # Relationship
    user = relationship("User", back_populates="sessions")


class WhatsAppLinkingOTP(Base):
    """OTP codes for WhatsApp linking"""
    __tablename__ = "whatsapp_linking_otps"
    
    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(10), unique=True, nullable=False)
    
    # Flow type
    flow = Column(String(50), nullable=False)  # web_initiated, whatsapp_initiated
    
    # For web_initiated: Auth0 user requesting link
    auth0_user_id = Column(String(255), nullable=True)
    
    # For whatsapp_initiated: Phone number requesting link
    phone_number = Column(String(20), nullable=True)
    
    # Status
    used = Column(Boolean, default=False)
    used_at = Column(DateTime, nullable=True)
    
    # Timestamps
    created_at = Column(DateTime, default=utcnow)
    expires_at = Column(DateTime, nullable=False)


class MCPConfig(Base):
    """User's MCP server configuration"""
    __tablename__ = "mcp_configs"
    __table_args__ = (Index("ix_mcp_configs_user_id", "user_id"),)
    
    id = Column(String(255), primary_key=True)  # Composio MCP config ID
    user_id = Column(String(255), ForeignKey("users.id"), nullable=False)
    
    name = Column(String(255), nullable=False)
    toolkits = Column(JSON, default=list)  # List of toolkit configs
    allowed_tools = Column(JSON, default=list)
    
    # Timestamps
    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class UserTriggerSettings(Base):
    """Per-user trigger settings and plan tier (see src/services/triggers/settings.py).

    Kept out of users.preferences because that column is user-writable through
    PUT /users/me/preferences, and tier must only be set by an admin.
    """
    __tablename__ = "user_trigger_settings"

    user_id = Column(String(255), primary_key=True)  # Auth0 user ID (no FK: rows may predate the users row)
    tier = Column(String(20), nullable=False, default="free")  # free | pro
    settings = Column(JSON, nullable=False, default=dict)

    created_at = Column(DateTime, default=utcnow)
    updated_at = Column(DateTime, default=utcnow, onupdate=utcnow)


class ActionItem(Base):
    """A task: added in chat, on the dashboard, or extracted from an email/message.

    All times are naive UTC. user_id has no FK (same reason as UserTriggerSettings).
    """
    __tablename__ = "action_items"
    __table_args__ = (
        UniqueConstraint("user_id", "source", "source_ref", name="uq_action_items_source"),  # one task per source item
        Index("ix_action_items_user_status_due", "user_id", "status", "due_at"),
        Index("ix_action_items_status_remind", "status", "remind_at"),
    )

    id = Column(String(32), primary_key=True)
    user_id = Column(String(255), nullable=False)

    title = Column(String(300), nullable=False)
    details = Column(Text, nullable=True)
    assignee = Column(String(120), nullable=True)
    priority = Column(String(10), nullable=False, default="medium")  # low | medium | high
    status = Column(String(10), nullable=False, default="open")      # open | done | dismissed

    due_at = Column(DateTime, nullable=True)
    due_has_time = Column(Boolean, nullable=False, default=False)    # False: due_at is the end of that day
    remind_at = Column(DateTime, nullable=True)
    reminded_at = Column(DateTime, nullable=True)

    source = Column(String(50), nullable=False, default="chat")      # chat | dashboard | gmail | slack | ...
    source_ref = Column(String(100), nullable=True)                  # trigger item id
    source_url = Column(Text, nullable=True)

    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow, onupdate=utcnow)
    completed_at = Column(DateTime, nullable=True)


class AuditLog(Base):
    """Who did what, when, and whether it worked. Never holds message bodies or secrets."""
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_user_created", "user_id", "created_at"),
        Index("ix_audit_logs_created", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(255), nullable=False)
    action = Column(String(100), nullable=False)   # login, tool.connect, agent.GMAIL_SEND_EMAIL, ...
    target = Column(String(255), nullable=True)
    outcome = Column(String(20), nullable=False)   # success | failed | held | cancelled
    created_at = Column(DateTime, nullable=False, default=utcnow)


class ConversationMessage(Base):
    """One chat message. content is encrypted (triggers/crypto.py seal)."""
    __tablename__ = "conversation_messages"
    __table_args__ = (Index("ix_conversation_messages_user_id", "user_id", "id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class WebChat(Base):
    """One chat on the website. title is encrypted."""
    __tablename__ = "web_chats"
    __table_args__ = (Index("ix_web_chats_user_id", "user_id", "updated_at"),)

    id = Column(String(32), primary_key=True)
    user_id = Column(String(255), nullable=False)
    title = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)
    updated_at = Column(DateTime, nullable=False, default=utcnow)
    replying_since = Column(DateTime, nullable=True)  # set while Kai works on a reply


class WebChatMessage(Base):
    """One message in a web chat. content is encrypted."""
    __tablename__ = "web_chat_messages"
    __table_args__ = (Index("ix_web_chat_messages_chat_id", "chat_id", "id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    chat_id = Column(String(32), ForeignKey("web_chats.id", ondelete="CASCADE"), nullable=False)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=utcnow)


class KnowledgeItem(Base):
    """A searchable piece of the knowledge base (src/services/knowledge.py). data is encrypted."""
    __tablename__ = "knowledge_items"
    __table_args__ = (
        UniqueConstraint("user_id", "doc_id", "part", name="uq_knowledge_items_part"),
        Index("ix_knowledge_items_user_space", "user_id", "space", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(255), nullable=False)
    space = Column(String(20), nullable=False)   # company | project | activity
    doc_id = Column(String(32), nullable=False)  # note id, or trigger item id
    part = Column(Integer, nullable=False, default=0)
    data = Column(Text, nullable=False)
    model = Column(String(100), nullable=True)   # which model made the embedding
    embedding = Column(JSON(none_as_null=True), nullable=True)
    created_at = Column(DateTime, nullable=False, default=utcnow)


# ── requested integrations (schema `integrations`, see src/services/integration_requests.py) ──
# Triggers and the `demand` view are in alembic/versions/005_integration_requests.py

def _one_of(column: str, name: str, *values: str) -> CheckConstraint:
    return CheckConstraint(f"{column} IN ({', '.join(repr(v) for v in values)})", name=name)


class RequestedTool(Base):
    """A tool users asked for, stored once. Status "added" lets everyone connect it."""
    __tablename__ = "tools"
    __table_args__ = (UniqueConstraint("name_key", name="uq_tools_name_key"), UniqueConstraint("slug", name="uq_tools_slug"),
                      Index("ix_tools_status", "status"),
                      _one_of("status", "ck_tools_status", "new", "reviewing", "planned", "added", "declined"),
                      _one_of("how", "ck_tools_how", "sign_in", "key", "none", "setup"),
                      CheckConstraint("name_key <> ''", name="ck_tools_name_key"),
                      {"schema": "integrations", "comment": "Every requested tool once. Status 'added' lets all users connect it."})

    id = Column(Integer, primary_key=True, autoincrement=True)
    name = Column(String(100), nullable=False, comment="Name as first requested, or as listed by Composio")
    name_key = Column(String(100), nullable=False, comment="Letters and digits of the name in lower case, so spellings match")
    slug = Column(String(100), nullable=True, comment="Composio app; empty for tools Composio doesn't list")
    category = Column(String(100), nullable=True)
    how = Column(String(20), nullable=True, comment="How it connects: sign_in, key, none, setup")
    status = Column(String(20), nullable=False, server_default="new")  # new | reviewing | planned | added | declined
    answer = Column(Text, nullable=True, comment="Shown to everyone who asked")
    internal_notes = Column(Text, nullable=True, comment="Never shown to users")
    decided_by = Column(String(255), nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True, comment="Last status change; set by the database")
    added_at = Column(DateTime(timezone=True), nullable=True, comment="First opened to everyone; set by the database")
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class IntegrationRequest(Base):
    """One user's request for a tool"""
    __tablename__ = "requests"
    __table_args__ = (UniqueConstraint("tool_id", "user_id", name="uq_requests_tool_user"),
                      Index("ix_requests_user", "user_id", "created_at"),
                      _one_of("importance", "ck_requests_importance", "useful", "important", "essential"),
                      _one_of("frequency", "ck_requests_frequency", "daily", "weekly", "monthly", "rarely"),
                      _one_of("source", "ck_requests_source", "dashboard", "whatsapp"),
                      CheckConstraint("people BETWEEN 1 AND 100000", name="ck_requests_people"),
                      {"schema": "integrations", "comment": "One row per user and tool, with what that user told us. Deleted with the user."})

    id = Column(Integer, primary_key=True, autoincrement=True)
    tool_id = Column(Integer, ForeignKey("integrations.tools.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(String(255), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    reason = Column(Text, nullable=True, comment="What Kai should do with it")
    website = Column(String(310), nullable=True)
    docs_url = Column(String(310), nullable=True, comment="API documentation")
    importance = Column(String(20), nullable=False, server_default="useful")  # useful | important | essential
    frequency = Column(String(20), nullable=True, comment="How often they use the tool")  # daily | weekly | monthly | rarely
    people = Column(Integer, nullable=False, server_default="1", comment="How many people would use it")
    source = Column(String(20), nullable=False, server_default="dashboard")  # dashboard | whatsapp
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class ToolStatusHistory(Base):
    """Every status change of a requested tool. Written by a database trigger."""
    __tablename__ = "status_history"
    __table_args__ = (Index("ix_status_history_tool", "tool_id", "id"),
                      {"schema": "integrations", "comment": "Every status change, written by a trigger, so edits made in the Neon console are recorded too."})

    id = Column(Integer, primary_key=True, autoincrement=True)
    tool_id = Column(Integer, ForeignKey("integrations.tools.id", ondelete="CASCADE"), nullable=False)
    old_status = Column(String(20), nullable=True, comment="Empty for the first entry")
    new_status = Column(String(20), nullable=False)
    answer = Column(Text, nullable=True)
    changed_by = Column(String(255), nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())
