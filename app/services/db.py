"""PostgreSQL 접속 공통. 앱은 특권 역할로 로그인하지 않는다(fail-closed)."""
from app.config import settings

# 로그인 역할(session_user) 기준. 이 속성들은 모든 권한 검사를 건너뛴다
PRIVILEGED_ROLE_SQL = "SELECT rolsuper OR rolcreaterole OR rolbypassrls FROM pg_roles WHERE rolname = session_user"


class PrivilegedRoleError(RuntimeError):
    """DATABASE_URL 계정이 superuser, createrole, bypassrls 중 하나."""


async def reject_privileged_role(con) -> None:
    """새 연결마다 확인. 특권 역할이면 연결을 쓰지 않고 실패시킨다."""
    if await con.fetchval(PRIVILEGED_ROLE_SQL):
        raise PrivilegedRoleError(
            "DATABASE_URL 계정이 superuser, createrole, bypassrls 중 하나임. 앱 전용 역할로 접속해야 함(docs/QUICK_START.md)"
        )


async def create_pool(**kwargs):
    import asyncpg  # 선택 의존성. DATABASE_URL 미설정 환경에서는 import 자체를 피함

    return await asyncpg.create_pool(settings.DATABASE_URL, init=reject_privileged_role, **kwargs)
