import hashlib
from datetime import datetime
from uuid import UUID

import asyncpg

from app.db.base_repo import BaseRepo


class TenantRepo:
    """Auth-scope repo — not tenant-filtered (used during registration)."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create(self, name: str, plan: str = "founding_member") -> asyncpg.Record:
        return await self._pool.fetchrow(
            "INSERT INTO tenants (name, plan) VALUES ($1, $2) RETURNING *",
            name,
            plan,
        )

    async def get_by_id(self, tenant_id: UUID) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM tenants WHERE id = $1",
            tenant_id,
        )

    async def get_by_stripe_customer(self, customer_id: str) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM tenants WHERE stripe_customer_id = $1",
            customer_id,
        )

    async def get_by_razorpay_customer(self, customer_id: str) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM tenants WHERE razorpay_customer_id = $1",
            customer_id,
        )

    async def get_by_razorpay_subscription(self, subscription_id: str) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM tenants WHERE razorpay_subscription_id = $1",
            subscription_id,
        )

    async def update_subscription(
        self,
        tenant_id: UUID,
        *,
        status: str,
        plan: str | None = None,
        stripe_customer_id: str | None = None,
        stripe_subscription_id: str | None = None,
        razorpay_customer_id: str | None = None,
        razorpay_subscription_id: str | None = None,
        current_period_end: datetime | None = None,
    ) -> None:
        """
        Persist subscription state from a verified webhook event (either gateway).
        `subscription_status` is the universal source of truth; per-gateway id
        columns are written only when that gateway sends them (COALESCE keeps the
        other gateway's ids intact).
        """
        await self._pool.execute(
            """
            UPDATE tenants
            SET subscription_status             = $1,
                plan                            = COALESCE($2, plan),
                stripe_customer_id              = COALESCE($3, stripe_customer_id),
                stripe_subscription_id          = COALESCE($4, stripe_subscription_id),
                razorpay_customer_id            = COALESCE($5, razorpay_customer_id),
                razorpay_subscription_id        = COALESCE($6, razorpay_subscription_id),
                subscription_current_period_end = COALESCE($7, subscription_current_period_end)
            WHERE id = $8
            """,
            status,
            plan,
            stripe_customer_id,
            stripe_subscription_id,
            razorpay_customer_id,
            razorpay_subscription_id,
            current_period_end,
            tenant_id,
        )


class AuthUserRepo:
    """
    Auth-scope user repo — no tenant_id filter.
    Only used during register/login before tenant is established.
    """

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def create(
        self,
        tenant_id: UUID,
        email: str,
        password_hash: str | None,
        display_name: str,
        role: str = "owner",
        auth_provider: str = "password",
        email_verified: bool = False,
        phone: str | None = None,
    ) -> asyncpg.Record:
        return await self._pool.fetchrow(
            """
            INSERT INTO users
                (tenant_id, email, password_hash, display_name, role,
                 auth_provider, email_verified, phone)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8)
            RETURNING *
            """,
            tenant_id,
            email.strip().lower(),
            password_hash,
            display_name,
            role,
            auth_provider,
            email_verified,
            phone,
        )

    async def get_by_email(self, email: str) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM users WHERE lower(email) = lower($1) AND is_active = true LIMIT 1",
            email.strip(),
        )

    async def get_by_phone(self, phone: str) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM users WHERE phone = $1 AND is_active = true LIMIT 1",
            phone,
        )

    async def get_by_id(self, user_id: UUID) -> asyncpg.Record | None:
        return await self._pool.fetchrow(
            "SELECT * FROM users WHERE id = $1 AND is_active = true",
            user_id,
        )

    async def update_password(self, user_id: UUID, password_hash: str) -> None:
        await self._pool.execute(
            "UPDATE users SET password_hash = $1 WHERE id = $2",
            password_hash,
            user_id,
        )

    async def mark_email_verified(self, user_id: UUID) -> None:
        await self._pool.execute(
            "UPDATE users SET email_verified = true WHERE id = $1",
            user_id,
        )


class RefreshTokenRepo:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @staticmethod
    def hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode()).hexdigest()

    async def create(
        self,
        user_id: UUID,
        raw_token: str,
        expires_at: datetime,
    ) -> asyncpg.Record:
        token_hash = self.hash_token(raw_token)
        return await self._pool.fetchrow(
            """
            INSERT INTO refresh_tokens (user_id, token_hash, expires_at)
            VALUES ($1, $2, $3)
            RETURNING *
            """,
            user_id,
            token_hash,
            expires_at,
        )

    async def get_by_raw_token(self, raw_token: str) -> asyncpg.Record | None:
        """
        Returns a valid token record — either a live token or one still inside
        its grace period window (set during rotation to handle concurrent requests).
        """
        token_hash = self.hash_token(raw_token)
        return await self._pool.fetchrow(
            """
            SELECT rt.*, u.tenant_id, u.email, u.role, u.display_name, u.email_verified,
                   t.name AS tenant_name, t.plan
            FROM refresh_tokens rt
            JOIN users u ON u.id = rt.user_id
            JOIN tenants t ON t.id = u.tenant_id
            WHERE rt.token_hash = $1
              AND rt.expires_at > now()
              AND (rt.grace_period_until IS NULL OR rt.grace_period_until > now())
            """,
            token_hash,
        )

    async def find_reused_token_user(self, raw_token: str) -> UUID | None:
        """
        Detect refresh-token reuse: the token exists but was already rotated and
        its grace window has passed. That means TWO parties presented the same
        token — the rotation-race grace path can no longer explain it, so treat
        it as theft. Returns the owning user_id so the caller can revoke the
        whole session family; None if the token is simply unknown/expired.
        """
        row = await self._pool.fetchrow(
            """
            SELECT user_id FROM refresh_tokens
            WHERE token_hash = $1
              AND rotated_to_hash IS NOT NULL
              AND grace_period_until IS NOT NULL
              AND grace_period_until <= now()
            """,
            self.hash_token(raw_token),
        )
        return row["user_id"] if row else None

    async def delete_expired(self, older_than_days: int = 7) -> int:
        """
        Purge tokens that expired more than `older_than_days` ago (keeps the
        reuse-detection window alive for recently-rotated tokens while stopping
        unbounded table growth). Returns the number of rows deleted.
        """
        result = await self._pool.execute(
            f"""
            DELETE FROM refresh_tokens
            WHERE expires_at < now() - INTERVAL '{int(older_than_days)} days'
            """
        )
        try:
            return int(result.split()[-1])
        except (ValueError, IndexError):
            return 0

    async def rotate(
        self,
        old_raw_token: str,
        new_raw_token: str,
        grace_period_until: datetime,
    ) -> None:
        """
        Rotation with grace period: instead of deleting the old token immediately,
        mark it as rotated and keep it valid for `grace_period_until`.

        This prevents a race condition where two browser tabs send the same refresh
        token concurrently — the second request arrives within the grace window and
        resolves to the new token via `rotated_to_hash`, rather than being flagged
        as a theft attempt and logging the user out.
        """
        old_hash = self.hash_token(old_raw_token)
        new_hash = self.hash_token(new_raw_token)
        await self._pool.execute(
            """
            UPDATE refresh_tokens
            SET grace_period_until = $1,
                rotated_to_hash    = $2
            WHERE token_hash = $3
            """,
            grace_period_until,
            new_hash,
            old_hash,
        )

    async def delete_by_raw_token(self, raw_token: str) -> None:
        token_hash = self.hash_token(raw_token)
        await self._pool.execute(
            "DELETE FROM refresh_tokens WHERE token_hash = $1",
            token_hash,
        )

    async def delete_all_for_user(self, user_id: UUID) -> None:
        await self._pool.execute(
            "DELETE FROM refresh_tokens WHERE user_id = $1",
            user_id,
        )


class OtpRepo:
    """
    Auth-scope repo for passwordless login one-time codes. Stores only a
    SHA-256 hash of each code — never the code itself.
    """

    MAX_ATTEMPTS = 5

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @staticmethod
    def hash_code(code: str) -> str:
        return hashlib.sha256(code.encode()).hexdigest()

    async def create(
        self,
        identifier: str,
        channel: str,
        code: str,
        expires_at: datetime,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO login_otps (identifier, channel, code_hash, expires_at)
            VALUES ($1, $2, $3, $4)
            """,
            identifier,
            channel,
            self.hash_code(code),
            expires_at,
        )

    async def get_active(self, identifier: str) -> asyncpg.Record | None:
        """Most recent unconsumed, unexpired, not-yet-locked code for identifier."""
        return await self._pool.fetchrow(
            """
            SELECT * FROM login_otps
            WHERE identifier = $1
              AND consumed_at IS NULL
              AND expires_at > now()
              AND attempts < $2
            ORDER BY created_at DESC
            LIMIT 1
            """,
            identifier,
            self.MAX_ATTEMPTS,
        )

    async def recent_send_count(self, identifier: str, within_seconds: int) -> int:
        """How many codes were issued to this identifier recently (send throttle)."""
        row = await self._pool.fetchrow(
            f"""
            SELECT count(*) AS n FROM login_otps
            WHERE identifier = $1
              AND created_at > now() - INTERVAL '{int(within_seconds)} seconds'
            """,
            identifier,
        )
        return int(row["n"]) if row else 0

    async def increment_attempts(self, otp_id: UUID) -> None:
        await self._pool.execute(
            "UPDATE login_otps SET attempts = attempts + 1 WHERE id = $1",
            otp_id,
        )

    async def consume(self, otp_id: UUID) -> None:
        await self._pool.execute(
            "UPDATE login_otps SET consumed_at = now() WHERE id = $1",
            otp_id,
        )


class UserRepo(BaseRepo):
    """Tenant-scoped user queries."""

    async def get_by_id(self, user_id: UUID) -> asyncpg.Record | None:
        return await self.fetchrow(
            "SELECT * FROM users WHERE id = $1 AND tenant_id = $2 AND is_active = true",
            user_id,
            self.tenant_id,
        )

    async def list_users(self) -> list[asyncpg.Record]:
        return await self.fetch(
            """
            SELECT id, email, display_name, role, created_at
            FROM users WHERE tenant_id = $1 AND is_active = true
            """,
            self.tenant_id,
        )
