"""Import every model so Alembic autogenerate and relationship resolution see them."""
from app.database.base import Base
from app.models.api_key import ApiKey
from app.models.commerce import Invoice, Order, OrderItem, Product, RefundRequest
from app.models.conversation import Attachment, Conversation, CustomerFeedback, Message
from app.models.knowledge import DocumentChunk, KnowledgeDocument
from app.models.system import AIAgentLog, AuditLog, Notification, SystemSetting
from app.models.ticket import SupportTicket, TicketAssignment, TicketComment
from app.models.user import Customer, PasswordResetToken, RefreshToken, Role, User

__all__ = [
    "Base", "Role", "User", "Customer", "RefreshToken", "Conversation", "Message", "Attachment",
    "CustomerFeedback", "SupportTicket", "TicketComment", "TicketAssignment", "Product", "Order",
    "OrderItem", "Invoice", "RefundRequest", "KnowledgeDocument", "DocumentChunk", "AIAgentLog",
    "Notification", "AuditLog", "SystemSetting", "ApiKey", "PasswordResetToken",
]
