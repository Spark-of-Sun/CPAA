"""SQLAlchemy database models"""
from datetime import datetime
from sqlalchemy import Column, String, DateTime, Boolean, JSON, ForeignKey, Text, Integer, Index, UniqueConstraint
from sqlalchemy.orm import relationship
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
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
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
    connected_at = Column(DateTime, default=datetime.utcnow)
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
    created_at = Column(DateTime, default=datetime.utcnow)
    last_activity_at = Column(DateTime, default=datetime.utcnow)
    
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
    created_at = Column(DateTime, default=datetime.utcnow)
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
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class UserTriggerSettings(Base):
    """Per-user trigger settings and plan tier (see src/services/triggers/settings.py).

    Kept out of users.preferences because that column is user-writable through
    PUT /users/me/preferences, and tier must only be set by an admin.
    """
    __tablename__ = "user_trigger_settings"

    user_id = Column(String(255), primary_key=True)  # Auth0 user ID (no FK: rows may predate the users row)
    tier = Column(String(20), nullable=False, default="free")  # free | pro
    settings = Column(JSON, nullable=False, default=dict)

    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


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

    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
    updated_at = Column(DateTime, nullable=False, default=datetime.utcnow, onupdate=datetime.utcnow)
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
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


class ConversationMessage(Base):
    """One chat message. content is encrypted (triggers/crypto.py seal)."""
    __tablename__ = "conversation_messages"
    __table_args__ = (Index("ix_conversation_messages_user_id", "user_id", "id"),)

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(String(255), nullable=False)
    role = Column(String(20), nullable=False)  # user | assistant
    content = Column(Text, nullable=False)
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)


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
    created_at = Column(DateTime, nullable=False, default=datetime.utcnow)
