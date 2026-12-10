#!/bin/sh
# 데이터 디렉터리가 비어 있는 첫 기동 때만 postgres 이미지가 실행한다.
# API 가 쓸 전용 역할을 만들어 이미지 관리 계정(POSTGRES_USER, superuser)과 분리한다.
# 이미 데이터가 있는 볼륨에는 실행되지 않으므로 docs/QUICK_START.md 의 「기존 DB 를 앱 전용 역할로 바꾸기」를 따른다.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v app_user="$APP_DB_USER" -v app_password="$APP_DB_PASSWORD" <<'SQL'
CREATE ROLE :"app_user" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'app_password';
-- 앱은 기동 때 자기 테이블을 만든다(CREATE TABLE IF NOT EXISTS). public 스키마에서 만들고 소유만 하게 함
GRANT USAGE, CREATE ON SCHEMA public TO :"app_user";
SQL
