"""토큰 발급과 검증 라우터

보호된 경로의 인증은 app.auth.verify_token_or_api_key 한 곳으로 모여 있음
(JWT Bearer 또는 X-API-Key).
"""
import time
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.auth import check_password, create_access_token, verify_token
from app.config import Settings
from app.deps import get_settings

router = APIRouter()

_now = time.monotonic  # 테스트에서 바꿔 끼움


class LoginLimiter:
    """클라이언트 IP별 로그인 실패 횟수 제한. 설정 RATE_LIMIT_ENABLED 와 무관하게 항상 켜짐.

    계정이 아니라 IP 단위로 잠가 공격자가 관리자 계정을 잠그는 서비스 거부를 피한다.
    한계: 프로세스 메모리 카운터라 워커, Pod 마다 따로 센다. 늘리면 Redis 나 게이트웨이 속도 제한으로 옮긴다.
    프록시 뒤라면 uvicorn --forwarded-allow-ips 로 원 IP 를 받아야 모든 사용자가 한 IP 로 함께 잠기지 않는다.
    """

    def __init__(self) -> None:
        self.fails: dict[str, tuple[float, int]] = {}  # ip -> (창 시작, 실패 수)

    def retry_after(self, ip: str, now: float, settings: Settings) -> int:
        """잠겨 있으면 남은 초, 아니면 0."""
        start, n = self.fails.get(ip, (now, 0))
        if now - start >= settings.LOGIN_FAILURE_WINDOW_SEC:
            self.fails.pop(ip, None)
            return 0
        return int(start + settings.LOGIN_FAILURE_WINDOW_SEC - now) + 1 if n >= settings.LOGIN_MAX_FAILURES else 0

    def failed(self, ip: str, now: float, settings: Settings) -> None:
        window = settings.LOGIN_FAILURE_WINDOW_SEC
        if len(self.fails) > 10_000:  # 만료된 항목 정리(메모리 상한)
            self.fails = {k: v for k, v in self.fails.items() if now - v[0] < window}
        start, n = self.fails.get(ip, (now, 0))
        self.fails[ip] = (start, n + 1) if now - start < window else (now, 1)


login_limiter = LoginLimiter()


class LoginRequest(BaseModel):
    """로그인 요청 본문."""

    username: str = Field(..., max_length=128, description="계정명")
    password: str = Field(..., max_length=256, description="비밀번호")


class LoginResponse(BaseModel):
    """로그인 응답."""

    access_token: str = Field(..., description="JWT. 이후 요청의 Authorization: Bearer 헤더에 넣는 값")
    token_type: str = Field(..., description="토큰 종류. 항상 bearer")
    expires_in: int = Field(..., description="토큰 유효 시간(초)")
    username: str = Field(..., description="발급 대상 계정명")


@router.post("/auth/login", response_model=LoginResponse, summary="로그인(JWT 발급)")
async def login(request: Request, login_data: LoginRequest, settings: Settings = Depends(get_settings)):
    """아이디와 비밀번호로 JWT 발급

    입력 예시

    * `POST /api/v2/auth/login`
    * `{"username": "admin", "password": "비밀번호"}`

    입력 옵션

    * `username`: 계정명 (필수)
    * `password`: 비밀번호 (필수)

    응답

    * `access_token`: 이후 요청의 `Authorization: Bearer` 헤더에 넣는 값
    * `token_type`: 항상 `bearer`
    * `expires_in`: 토큰 유효 시간(초)
    * `username`: 발급 대상 계정명

    오류

    * 401: 아이디 또는 비밀번호 불일치
    * 429: 같은 IP 에서 실패가 너무 많음. `Retry-After` 헤더의 초만큼 기다린 뒤 다시 시도. 그동안은 맞는 비밀번호도 거부
    """
    request.state.user = login_data.username  # 감사 로그용(시도한 계정명). 비밀번호는 남기지 않음
    ip = request.client.host if request.client else "unknown"
    now = _now()
    wait = login_limiter.retry_after(ip, now, settings)
    if wait:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="LOGIN_RATE_LIMITED",
            headers={"Retry-After": str(wait)},
        )
    if not check_password(login_data.username, login_data.password, settings):
        login_limiter.failed(ip, now, settings)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    login_limiter.fails.pop(ip, None)
    expires = timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    token = create_access_token(
        data={"sub": login_data.username}, expires_delta=expires, settings=settings
    )
    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_in=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        username=login_data.username,
    )


@router.get("/auth/verify", summary="토큰 유효성 확인")
async def verify_current_token(username: str = Depends(verify_token)):
    """요청에 담긴 토큰의 유효 여부 확인

    입력 예시

    * `GET /api/v2/auth/verify`
    * 요청 헤더에 `Authorization: Bearer <access_token>` 포함

    응답

    * `valid`: 토큰 유효 여부
    * `username`: 토큰에 담긴 계정명
    * `message`: 확인 결과 문구

    오류

    * 401: 토큰이 없거나 유효하지 않음

    참고

    * 유효할 때만 200
    """
    return {"valid": True, "username": username, "message": "Token is valid"}
