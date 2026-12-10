"""
KCloud Monitor v2 설정 (.env 또는 환경변수).
"""
import logging
import re
import secrets
from typing import Literal, Optional

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)

# 예시값, 자리표시자, 흔한 단어. 비밀값에 이 패턴이 있으면 기동하지 않는다
_PLACEHOLDER = re.compile(
    r"change.?(me|this)|example|placeholder|^<.*>$|^\$\{.*\}$|^(secret|password|admin|test|dev)$", re.I
)
_GEN_KEY = "openssl rand -base64 48"
_GEN_PASSWORD = 'python -c "import secrets; print(secrets.token_urlsafe(24))"'


def _weak(name: str, value: Optional[SecretStr], min_len: int, gen: str, chars: bool = False) -> Optional[str]:
    """비밀값 검사. 문제가 있으면 변수 이름과 생성 명령만 담은 오류 문구(값은 넣지 않음).

    키는 바이트(RFC 7518 3.2), 사람이 정하는 비밀번호는 글자 수(NIST SP 800-63B-4)로 센다.
    """
    s = value.get_secret_value() if value else ""
    if not s:
        return f"{name}: 필수 (생성: {gen})"
    if (len(s) if chars else len(s.encode())) < min_len:
        return f"{name}: {min_len}{'자' if chars else '바이트'} 이상 필요 (생성: {gen})"
    if _PLACEHOLDER.search(s) or len(set(s)) < 8:
        return f"{name}: 예시값이나 반복 문자는 쓸 수 없음 (생성: {gen})"
    return None


class Settings(BaseSettings):
    # hide_input_in_errors: 검증 오류 메시지에 다른 비밀값(OPENSTACK_PASSWORD 등)이 찍히지 않게 함
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", hide_input_in_errors=True
    )

    # 비우거나 dev 가 아닌 값이면 운영으로 본다(fail-closed). dev 일 때만 API 문서와 임시 서명키 허용
    APP_ENV: str = Field("prod", description="실행 환경. dev 일 때만 개발 모드")

    # ── 인증 (API Gateway 도입 전 단일 계정 + API Key). 기본값 없음, 약하면 기동 실패 ──
    API_AUTH_USERNAME: Optional[str] = Field(None, description="API 계정명 (필수)")
    API_AUTH_PASSWORD: Optional[SecretStr] = Field(None, description="API 비밀번호 (필수, 15자 이상)")
    JWT_SECRET_KEY: Optional[SecretStr] = Field(
        None, description="JWT 서명키 (필수, 32바이트 이상. APP_ENV=dev 에서 비우면 재시작마다 바뀌는 임시 키)"
    )
    # HMAC 계열만. 공개키 알고리즘으로 바꿔 서명키를 공개키처럼 쓰는 혼동을 막음
    JWT_ALGORITHM: Literal["HS256", "HS384", "HS512"] = Field("HS256", description="JWT 서명 알고리즘 (HS256 | HS384 | HS512)")
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = Field(60, description="JWT expiration (minutes)")
    API_KEY: Optional[SecretStr] = Field(
        None, description="X-API-Key 병행 인증 키 (32바이트 이상). 미설정 시 JWT만 허용"
    )
    METRICS_TOKEN: Optional[SecretStr] = Field(
        None, description="/api/v2/system/metrics 수집용 Bearer 토큰 (32바이트 이상). 미설정 시 인증 없이 공개"
    )

    # ── 운영 ──────────────────────────────────────────────────────────────
    CORS_ALLOW_ORIGINS: str = Field(
        "", description="브라우저에서 호출할 화면의 오리진(콤마 구분). 비우면 교차 출처 호출 불가. * 이면 쿠키, 인증 정보 없이만 허용"
    )
    RATE_LIMIT_ENABLED: bool = Field(False, description="레이트리밋 활성화")
    RATE_LIMIT_PER_MINUTE: int = Field(120, ge=1, description="클라이언트당 분당 요청 수")
    # 로그인 실패 제한은 RATE_LIMIT_ENABLED 와 무관하게 항상 켜짐
    LOGIN_MAX_FAILURES: int = Field(10, ge=1, description="같은 IP 의 로그인 실패 허용 횟수. 넘으면 창이 끝날 때까지 429")
    LOGIN_FAILURE_WINDOW_SEC: int = Field(900, ge=60, description="로그인 실패를 세는 창(초)")
    LOG_LEVEL: str = Field("INFO", description="로그 레벨")

    # ── v2 데이터소스 ─────────────────────────────────────────────────────
    PROMETHEUS_URL: Optional[str] = Field("http://localhost:9090", description="Prometheus HTTP API URL",)
    LOKI_URL: Optional[str] = Field(None, description="Loki HTTP API URL")
    LOG_ALLOWED_CLUSTERS: str = Field(
        "", description="로그 조회를 허용할 클러스터(콤마 구분). 비우면 메트릭에서 발견한 클러스터. "
                        "로그 API 는 모든 조회에 이 범위의 cluster 조건을 서버가 붙인다"
    )
    DATABASE_URL: Optional[str] = Field(
        None, description="PostgreSQL — 알람 저장소(정책/채널/활성 알람/이력), resource-map 원장(예정)"
    )
    # ── 수집 관리 ─────────────────────────────────────────────────────────
    COLLECTION_MANAGED_TARGETS: str = Field(
        "", description="API 로 수집 주기와 필터를 바꿔도 되는 수집 대상 ID(콤마 구분). 비우면 전부 잠금"
    )
    COLLECTION_CONFIRM_TIMEOUT_MIN: int = Field(
        10, ge=1, description="수집 정책 적용 후 이 시간(분) 안에 확정하지 않으면 자동으로 되돌림"
    )
    K8S_API_URL: Optional[str] = Field(
        None, description="관리 클러스터 Kubernetes API 주소 (예: https://host:6443). Pod 안에서 돌면 생략 가능"
    )
    K8S_TOKEN: Optional[SecretStr] = Field(None, description="수집 설정 3종만 고칠 수 있는 서비스 계정 토큰")
    K8S_CA_FILE: Optional[str] = Field(None, description="Kubernetes API 인증서 검증용 CA 파일 경로")
    K8S_VERIFY_TLS: bool = Field(True, description="K8S_CA_FILE 이 없을 때 TLS 인증서 검증 여부")
    # ── 알람 ──────────────────────────────────────────────────────────────
    ALERT_EVAL_INTERVAL_SEC: int = Field(30, ge=5, description="알람 정책 평가 주기(초)")
    ALERT_REPEAT_INTERVAL_MIN: int = Field(240, ge=1, description="firing 유지 중 재알림 간격(분)")
    ALERT_TARGET_GONE_MIN: int = Field(
        60, ge=5, description="평가 결과에서 이 시간(분) 넘게 안 보인 대상의 알람은 대상 소멸로 보고 해제"
    )
    # 0~1 비율로 내보내는 exporter 면 100. 리허설 부하에서 furiosa-smi·rbln-stat 의 % 와 대조해 정함
    NPU_UTIL_SCALE_FURIOSA: float = Field(1.0, gt=0, description="Furiosa 사용률 원시값에 곱할 배율")
    NPU_UTIL_SCALE_REBELLIONS: float = Field(1.0, gt=0, description="Rebellions 사용률 원시값에 곱할 배율")
    ALERT_WEBHOOK_ALLOWED_HOSTS: str = Field(
        "", description="웹훅 허용 호스트(콤마 구분, 정확히 일치). 설정하면 이 호스트만 허용(내부 주소, http 포함). "
                        "비우면 https 이면서 공인 IP 로 해석되는 호스트만 허용"
    )
    SMTP_HOST: Optional[str] = Field(None, description="알람 메일 SMTP 호스트")
    SMTP_PORT: int = Field(587, description="SMTP 포트")
    SMTP_USER: Optional[str] = Field(None, description="SMTP 계정")
    SMTP_PASSWORD: Optional[str] = Field(None, description="SMTP 비밀번호")
    SMTP_FROM: Optional[str] = Field(None, description="알람 메일 발신 주소")
    OPENSTACK_AUTH_URL: Optional[str] = Field(
        None, description="Keystone auth URL (예: http://host:5000/v3)"
    )
    OPENSTACK_USERNAME: Optional[str] = Field(None, description="OpenStack 계정(admin/system-reader 필요)")
    OPENSTACK_PASSWORD: Optional[str] = Field(None, description="OpenStack 비밀번호")
    OPENSTACK_PROJECT_NAME: Optional[str] = Field(None, description="OpenStack 프로젝트")
    OPENSTACK_USER_DOMAIN: str = Field("Default", description="Keystone 사용자 도메인")
    OPENSTACK_PROJECT_DOMAIN: str = Field("Default", description="Keystone 프로젝트 도메인")
    OPENSTACK_NOVA_URL: Optional[str] = Field(None, description="Nova compute API URL 오버라이드")
    OPENSTACK_MAGNUM_URL: Optional[str] = Field(None, description="Magnum(container-infra) API URL 오버라이드")
    OPENSTACK_CYBORG_URL: Optional[str] = Field(
        None, description="Cyborg(accelerator) API URL 오버라이드 (예: http://host:6666/accelerator/v2)"
    )

    @property
    def is_dev(self) -> bool:
        return self.APP_ENV.strip().lower() == "dev"

    @model_validator(mode="after")
    def _check_secrets(self) -> "Settings":
        if self.is_dev and not (self.JWT_SECRET_KEY and self.JWT_SECRET_KEY.get_secret_value()):
            self.JWT_SECRET_KEY = SecretStr(secrets.token_urlsafe(48))
            logger.warning("APP_ENV=dev: JWT_SECRET_KEY 미설정이라 임시 키 생성. 재시작하면 기존 토큰 무효")
        errors = [
            "API_AUTH_USERNAME: 필수" if not (self.API_AUTH_USERNAME or "").strip() else None,
            _weak("API_AUTH_PASSWORD", self.API_AUTH_PASSWORD, 15, _GEN_PASSWORD, chars=True),
            _weak("JWT_SECRET_KEY", self.JWT_SECRET_KEY, 32, _GEN_KEY),
            _weak("API_KEY", self.API_KEY, 32, _GEN_KEY) if self.API_KEY else None,
            _weak("METRICS_TOKEN", self.METRICS_TOKEN, 32, _GEN_KEY) if self.METRICS_TOKEN else None,
        ]
        if any(errors):
            raise ValueError("; ".join(e for e in errors if e))
        return self


settings = Settings()


def npu_util(query: str, vendor: str) -> str:
    """NPU 사용률 쿼리에 배율을 붙인다. 배율 1 이면 그대로."""
    scale = {"furiosa": settings.NPU_UTIL_SCALE_FURIOSA, "rebellions": settings.NPU_UTIL_SCALE_REBELLIONS}.get(vendor, 1.0)
    return query if scale == 1.0 else f"({query}) * {scale:g}"
