import os
from pathlib import Path

import httpx
import firebase_admin
from dotenv import load_dotenv

import database


# .env 파일 불러오기
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


# 환경변수
KAKAO_APP_ID = os.getenv("KAKAO_APP_ID")
KAKAO_REST_API_KEY = os.getenv("KAKAO_REST_API_KEY")
KAKAO_CLIENT_SECRET = os.getenv("KAKAO_CLIENT_SECRET")

NAVER_CLIENT_ID = os.getenv("NAVER_CLIENT_ID")
NAVER_CLIENT_SECRET = os.getenv("NAVER_CLIENT_SECRET")


# 공통 HTTP 요청 함수
async def request_json(method, url, **kwargs):
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.request(method, url, **kwargs)

        if response.is_error:
            raise ValueError(
                f"외부 인증 서버 오류 ({response.status_code}): {response.text}"
            )

        return response.json()


# -------------------------
# 카카오 로그인
# -------------------------

async def get_kakao_access_token(code=None, redirect_uri=None, access_token=None):
    # 앱에서 이미 발급받은 토큰을 전달한 경우
    if access_token:
        return access_token

    # 웹에서 인가 코드를 전달한 경우
    if not code or not redirect_uri:
        raise ValueError("카카오 로그인에 필요한 code 또는 redirect_uri가 없습니다.")

    if not KAKAO_REST_API_KEY:
        raise ValueError("KAKAO_REST_API_KEY가 설정되지 않았습니다.")

    data = {
        "grant_type": "authorization_code",
        "client_id": KAKAO_REST_API_KEY,
        "redirect_uri": redirect_uri,
        "code": code,
    }

    if KAKAO_CLIENT_SECRET:
        data["client_secret"] = KAKAO_CLIENT_SECRET

    result = await request_json(
        "POST",
        "https://kauth.kakao.com/oauth/token",
        data=data,
    )

    token = result.get("access_token")

    if not token:
        raise ValueError("카카오 액세스 토큰을 발급받지 못했습니다.")

    return token

async def verify_kakao_token(access_token):
    if not KAKAO_APP_ID:
        raise ValueError("KAKAO_APP_ID가 설정되지 않았습니다.")

    result = await request_json(
        "GET",
        "https://kapi.kakao.com/v1/user/access_token_info",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    if str(result.get("app_id")) != str(KAKAO_APP_ID):
        raise ValueError("우리 카카오 앱에서 발급된 토큰이 아닙니다.")

    return result


async def get_kakao_profile(access_token):
    # 1. 카카오 액세스 토큰 검증
    await verify_kakao_token(access_token)

    # 2. 카카오 사용자 정보 가져오기
    result = await request_json(
        "GET",
        "https://kapi.kakao.com/v2/user/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    kakao_id = result.get("id")
    account = result.get("kakao_account", {})
    profile = account.get("profile", {})

    if not kakao_id:
        raise ValueError("카카오 사용자 정보를 확인할 수 없습니다.")

    return {
        "uid": f"kakao:{kakao_id}",
        "email": account.get("email"),
        "name": profile.get("nickname") or "카카오 사용자",
        "photo_url": profile.get("profile_image_url"),
    }

# -------------------------
# 네이버 로그인
# -------------------------

async def get_naver_access_token(
    code=None,
    state=None,
    access_token=None,
):
    # 앱에서 이미 발급받은 토큰을 전달한 경우
    if access_token:
        return access_token

    # 웹에서 인가 코드를 전달한 경우
    if not code or not state:
        raise ValueError("네이버 로그인에 필요한 code 또는 state가 없습니다.")

    if not NAVER_CLIENT_ID or not NAVER_CLIENT_SECRET:
        raise ValueError("네이버 Client ID 또는 Client Secret이 설정되지 않았습니다.")

    params = {
        "grant_type": "authorization_code",
        "client_id": NAVER_CLIENT_ID,
        "client_secret": NAVER_CLIENT_SECRET,
        "code": code,
        "state": state,
    }

    result = await request_json(
        "GET",
        "https://nid.naver.com/oauth2.0/token",
        params=params,
    )

    token = result.get("access_token")

    if not token:
        raise ValueError("네이버 액세스 토큰을 발급받지 못했습니다.")

    return token


async def get_naver_profile(access_token):
    result = await request_json(
        "GET",
        "https://openapi.naver.com/v1/nid/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )

    if result.get("resultcode") != "00":
        raise ValueError("네이버 사용자 정보를 확인할 수 없습니다.")

    profile = result.get("response", {})
    naver_id = profile.get("id")

    if not naver_id:
        raise ValueError("네이버 사용자 ID가 없습니다.")

    return {
        "uid": f"naver:{naver_id}",
        "email": profile.get("email"),
        "name": profile.get("name") or profile.get("nickname") or "네이버 사용자",
        "photo_url": profile.get("profile_image"),
    }


# -------------------------
# Firebase 사용자 확인 및 생성
# -------------------------

def get_or_create_firebase_user(profile):
    firebase_auth = database.auth

    uid = profile["uid"]
    is_new = False

    try:
        user = firebase_auth.get_user(uid)

    except firebase_admin.auth.UserNotFoundError:
        user_data = {
            "uid": uid,
            "display_name": profile.get("name"),
        }

        if profile.get("email"):
            user_data["email"] = profile["email"]

        if profile.get("photo_url"):
            user_data["photo_url"] = profile["photo_url"]

        try:
            user = firebase_auth.create_user(**user_data)
            is_new = True

        except firebase_admin.auth.EmailAlreadyExistsError:
            # 다른 Firebase 계정에서 이미 사용 중인 이메일이면
            # 이메일을 연결하지 않고 별도 SNS 계정으로 생성
            user_data.pop("email", None)
            user = firebase_auth.create_user(**user_data)
            is_new = True

    custom_token = firebase_auth.create_custom_token(user.uid)

    if isinstance(custom_token, bytes):
        custom_token = custom_token.decode("utf-8")

    return {
        "firebase_token": custom_token,
        "uid": user.uid,
        "is_new": is_new,
    }