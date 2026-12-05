from .chat import router as chat_router
from .health import router as health_router
from .messenger import router as messenger_router
from .consultant import router as consultant_router
from .test_users import router as test_users_router
from .facebook_webhook import router as facebook_webhook_router
from .email import router as email_router
from .knowledge import router as knowledge_router
from .auth import router as auth_router
from .candidate_chat import router as candidate_chat_router
from .recruitment import router as recruitment_router

__all__ = ["auth_router", "candidate_chat_router", "chat_router", "consultant_router", "email_router", "facebook_webhook_router", "health_router", "knowledge_router", "messenger_router", "recruitment_router", "test_users_router"]
