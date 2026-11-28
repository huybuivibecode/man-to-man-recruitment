from __future__ import annotations

from functools import cached_property

from supabase import Client, create_client

from app.config import Settings


class SupabaseProvider:
    """Owns creation of the shared Supabase client."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @cached_property
    def client(self) -> Client:
        return create_client(
            self.settings.supabase_url,
            self.settings.supabase_service_role_key,
        )
