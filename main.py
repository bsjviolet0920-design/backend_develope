
# ==========================================
# 1. 필요한 라이브러리 및 기능 가져오기
# ==========================================

from fastapi import FastAPI, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel, Field

import re
import auth
from datetime import datetime, timezone
from database import (
    get_user,
    create_user,
    update_user,
    verify_id_token,
    check_nickname,
    get_places,
    get_place,
    search_places,
    get_places_by_category,
    create_stamp_history,
    update_user_stamp,
    create_qr_token,
    get_qr_token,
    redeem_qr_token,
    get_user_stamps,
    get_user_stamp
)


# ==========================================
# 2. FastAPI 앱 생성 및 인증 설정
# ==========================================

app = FastAPI()

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5000",
        "https://sinna-anseong-app.web.app",
        "https://sinna-anseong-app.firebaseapp.com",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

security = HTTPBearer()

# ==========================================
# 3. Firebase 로그인 사용자 인증
# ==========================================

# ==========================================
# 3. Firebase 로그인 사용자 인증
# ==========================================

def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(security)
):
    token = credentials.credentials

    try:
        decoded_token = verify_id_token(token)
        return decoded_token

    except Exception as e:
        print("Firebase 인증 오류:", repr(e))

        raise HTTPException(
            status_code=401,
            detail="유효하지 않은 인증 토큰입니다."
        )



# ==========================================
# 사장님 권한 확인
# ==========================================

def get_owner_user(
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    user = get_user(uid)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="사용자 정보를 찾을 수 없습니다."
        )

    if user.get("role") not in ["owner", "admin"]:
        raise HTTPException(
            status_code=403,
            detail="사장님 권한이 필요합니다."
        )

    return current_user

# ==========================================
# 4. 데이터 형식 정의
# ==========================================

# 사용자 등록 시 받을 데이터
class UserCreate(BaseModel):
    name: str
    nickname: str


# 사용자 정보 수정 시 받을 데이터
class UserUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    nickname: str | None = Field(default=None, min_length=1)



# 스탬프 적립 요청 데이터
class StampCreate(BaseModel):
    place_id: str



# QR 인증 요청 모델
class QRVerify(BaseModel):
    token: str


# SNS 로그인 요청 모델

class SocialLoginRequest(BaseModel):
    access_token: str | None = None
    code: str | None = None
    redirect_uri: str | None = None
    state: str | None = None
# ==========================================
# 5. 서버 작동 확인
# ==========================================

@app.get("/")
def home():
    return {"message": "Backend Server is Running!"}

# ==========================================
# 5. 서버 작동 확인
# ==========================================

@app.get("/")
def home():
    return {"message": "Backend Server is Running!"}


# ==========================================
# 장소 목록 조회 API
# ==========================================

@app.get("/places")
def read_places():
    places = get_places()

    return {
        "message": "장소 목록 조회 성공!",
        "count": len(places),
        "places": places
    }

# ==========================================
# 장소 검색 API
# ==========================================

@app.get("/places/search")
def read_search_places(keyword: str):
    places = search_places(keyword)

    return {
        "message": "장소 검색 성공!",
        "count": len(places),
        "places": places
    }


# ==========================================
# 카테고리별 장소 조회 API
# ==========================================

@app.get("/places/category/{category}")
def read_places_by_category(category: str):
    places = get_places_by_category(category)

    return {
        "message": "카테고리별 장소 조회 성공!",
        "count": len(places),
        "places": places
    }

# ==========================================
# 장소 상세 조회 API
# ==========================================

@app.get("/places/{place_id}")
def read_place(place_id: str):
    place = get_place(place_id)

    if place is None:
        raise HTTPException(
            status_code=404,
            detail="해당 장소를 찾을 수 없습니다."
        )

    return {
        "message": "장소 상세 조회 성공!",
        "place": place
    }


# ==========================================
# 6. 닉네임 중복 확인 API
# ==========================================

@app.get("/users/check-nickname")
def read_nickname(nickname: str):

    # 닉네임 형식 검사: 한글 또는 영문만 허용
    if not re.fullmatch(r"[가-힣a-zA-Z]+", nickname):
        raise HTTPException(
            status_code=400,
            detail="닉네임은 한글 또는 영문만 사용할 수 있습니다."
        )

    # 닉네임 중복 확인
    if check_nickname(nickname):
        return {
            "available": False,
            "message": "이미 사용 중인 닉네임입니다."
        }

    return {
        "available": True,
        "message": "사용 가능한 닉네임입니다."
    }


# ==========================================
# 7. 로그인한 사용자 본인 정보 조회
# ==========================================

@app.get("/users/me")
@app.get("/me")
def read_my_info(
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    user = get_user(uid)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="사용자 정보가 등록되어 있지 않습니다."
        )

    return {
        "uid": uid,
        "user": user
    }


# ==========================================
# 8. 사용자 정보 조회
# ==========================================

@app.get("/users/{user_id}")
def read_user(user_id: str):

    user = get_user(user_id)

    if user is None:
        raise HTTPException(
            status_code=404,
            detail="사용자를 찾을 수 없습니다."
        )

    return user


# ==========================================
# 9. 사용자 등록
# ==========================================

@app.post("/users")
def register_user(
    user: UserCreate,
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]
    email = current_user.get("email")

    # 이미 가입한 사용자인지 확인
    if get_user(uid) is not None:
        raise HTTPException(
            status_code=409,
            detail="이미 등록된 사용자입니다."
        )

    # 닉네임 형식 확인
    if not re.fullmatch(r"[가-힣a-zA-Z]+", user.nickname):
        raise HTTPException(
            status_code=400,
            detail="닉네임은 한글 또는 영문만 사용할 수 있습니다."
        )

    # 닉네임 중복 확인
    if check_nickname(user.nickname):
        raise HTTPException(
            status_code=409,
            detail="이미 사용 중인 닉네임입니다."
        )

    # 사용자 등록
    new_user = create_user(
        user_id=uid,
        name=user.name,
        nickname=user.nickname,
        email=email
    )

    return {
        "message": "사용자 등록 성공!",
        "user": new_user
    }

# ==========================================
# 10. 로그인한 사용자 본인 정보 수정
# ==========================================

@app.patch("/users/me")
def edit_my_info(
    update_data: UserUpdate,
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    # 수정할 데이터 가져오기
    data = update_data.model_dump(exclude_unset=True)

    # 수정할 정보가 없는 경우
    if not data:
        raise HTTPException(
            status_code=400,
            detail="수정할 정보가 없습니다."
        )

    # 닉네임 수정 요청이 있는 경우
    if "nickname" in data:

        # 닉네임 형식 검사
        if not re.fullmatch(r"[가-힣a-zA-Z]+", data["nickname"]):
            raise HTTPException(
                status_code=400,
                detail="닉네임은 한글 또는 영문만 사용할 수 있습니다."
            )

        # 현재 사용자 정보 가져오기
        current_user_data = get_user(uid)

        if current_user_data is None:
            raise HTTPException(
                status_code=404,
                detail="사용자 정보가 등록되어 있지 않습니다."
            )

        # 기존 닉네임과 다른 경우에만 중복 검사
        if current_user_data.get("nickname") != data["nickname"]:

            # 닉네임 중복 검사
            is_duplicate = check_nickname(
                data["nickname"],
                exclude_user_id=uid
            )

            # 테스트용 출력
            print("===== 닉네임 중복 검사 =====")
            print("현재 로그인 UID:", uid)
            print("요청 닉네임:", data["nickname"])
            print("중복 검사 결과:", is_duplicate)

            # 중복된 닉네임이면 수정 거부
            if is_duplicate:
                raise HTTPException(
                    status_code=409,
                    detail="이미 사용 중인 닉네임입니다."
                )

    # 사용자 정보 업데이트
    updated_user = update_user(uid, data)

    if updated_user is None:
        raise HTTPException(
            status_code=404,
            detail="사용자 정보가 등록되어 있지 않습니다."
        )

    return {
        "message": "사용자 정보 수정 성공!",
        "user": updated_user
    }

# ==========================================
# 11. 기존 사용자 수정 API (본인만 수정 가능)
# ==========================================

@app.patch("/users/{user_id}")
def edit_user(
    user_id: str,
    update_data: UserUpdate,
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    if user_id != uid:
        raise HTTPException(
            status_code=403,
            detail="본인의 정보만 수정할 수 있습니다."
        )

    data = update_data.model_dump(exclude_unset=True)

    if not data:
        raise HTTPException(
            status_code=400,
            detail="수정할 정보가 없습니다."
        )

    updated_user = update_user(uid, data)

    if updated_user is None:
        raise HTTPException(
            status_code=404,
            detail="사용자를 찾을 수 없습니다."
        )

    return {
        "message": "사용자 정보 수정 성공!",
        "user": updated_user
    }

# ==========================================
# 스탬프 적립 API
# ==========================================
@app.post("/stamps")
def create_stamp(
    stamp_data: StampCreate,
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]
    place_id = stamp_data.place_id

    # 장소 존재 여부 확인
    place = get_place(place_id)

    if place is None:
        raise HTTPException(
            status_code=404,
            detail="존재하지 않는 장소입니다."
        )

    # 비활성화된 장소인지 확인
    if not place.get("is_active", False):
        raise HTTPException(
            status_code=400,
            detail="현재 스탬프 적립이 불가능한 장소입니다."
        )

    # 방문 기록 저장
    history_id = create_stamp_history(uid, place_id)

    # 사용자별 스탬프 현황 업데이트
    stamp = update_user_stamp(uid, place_id)

    return {
        "message": "스탬프 적립 성공!",
        "history_id": history_id,
        "stamp": stamp
    }
# ==========================================
# QR 인증 코드 발급
# ==========================================
@app.post("/qr/create")
def issue_qr_token(
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    # QR 인증 코드 생성
    qr_data = create_qr_token(uid)

    return {
        "message": "QR 인증 코드 발급 성공!",
        "token": qr_data["token"],
        "expires_at": qr_data["expires_at"]
    }



# ==========================================
# QR 인증 및 스탬프 자동 적립
# ==========================================
@app.post("/qr/verify")
def verify_qr_code(
    qr_data: QRVerify,
    current_user: dict = Depends(get_owner_user)
):
    # 사장님 정보 조회
    owner = get_user(current_user["uid"])

    if owner is None:
        raise HTTPException(
            status_code=404,
            detail="사장님 정보를 찾을 수 없습니다."
        )

    # 사장님이 관리하는 장소 ID 확인
    place_id = owner.get("place_id")

    if not place_id:
        raise HTTPException(
            status_code=400,
            detail="사장님 계정에 장소가 연결되어 있지 않습니다."
        )

    # QR 인증 및 스탬프 적립 실행
    result = redeem_qr_token(
        qr_data.token,
        place_id
    )

    # QR 검증 결과에 따른 오류 처리
    if result.get("error") == "invalid":
        raise HTTPException(
            status_code=404,
            detail="유효하지 않은 QR 코드입니다."
        )

    if result.get("error") == "used":
        raise HTTPException(
            status_code=400,
            detail="이미 사용된 QR 코드입니다."
        )

    if result.get("error") == "expired":
        raise HTTPException(
            status_code=400,
            detail="만료된 QR 코드입니다."
        )

    # 적립 성공
    return {
        "message": "QR 인증 및 스탬프 적립 성공!",
        "user_id": result["user_id"],
        "place_id": result["place_id"],
        "visit_count": result["visit_count"],
        "stamp_level": result["stamp_level"]
    }

# ==========================================
# 내 스탬프 도감 조회 API
# ==========================================
@app.get("/stamps/me")
def read_my_stamps(
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    stamps = get_user_stamps(uid)

    return {
        "message": "내 스탬프 조회 성공!",
        "total_count": len(stamps),
        "stamps": stamps
    }


# ==========================================
# 특정 장소 스탬프 상세 조회 API
# ==========================================
@app.get("/stamps/detail/{place_id}")
def read_stamp_detail(
    place_id: str,
    current_user: dict = Depends(get_current_user)
):
    uid = current_user["uid"]

    stamp = get_user_stamp(uid, place_id)

    if stamp is None:
        raise HTTPException(
            status_code=404,
            detail="해당 장소의 스탬프 기록이 없습니다."
        )

    return {
        "message": "스탬프 상세 조회 성공!",
        "stamp": stamp
    }


# ==========================================
# 사장님 권한 테스트 API
# ==========================================
@app.get("/owner/check")
def check_owner_permission(
    current_user: dict = Depends(get_owner_user)
):
    return {
        "message": "사장님 권한 확인 성공!",
        "uid": current_user["uid"],
        "role": "owner"
    }

# =========================
# SNS 로그인 API
# =========================

@app.post("/auth/kakao")
async def kakao_login(data: SocialLoginRequest):

    try:
        # 1. 카카오 액세스 토큰 발급 또는 전달받은 토큰 사용
        access_token = await auth.get_kakao_access_token(
            code=data.code,
            redirect_uri=data.redirect_uri,
            access_token=data.access_token
        )

        # 2. 카카오 사용자 정보 조회
        profile = await auth.get_kakao_profile(access_token)

        # 3. Firebase 사용자 확인 및 생성
        result = auth.get_or_create_firebase_user(profile)

        return result

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    except Exception as e:
        print("카카오 로그인 오류:", str(e))
        raise HTTPException(
            status_code=500,
            detail="카카오 로그인 처리 중 오류가 발생했습니다."
        )


@app.post("/auth/naver")
async def naver_login(data: SocialLoginRequest):

    try:
        # 1. 네이버 액세스 토큰 발급 또는 전달받은 토큰 사용
        access_token = await auth.get_naver_access_token(
            code=data.code,
            state=data.state,
            access_token=data.access_token
        )

        # 2. 네이버 사용자 정보 조회
        profile = await auth.get_naver_profile(access_token)

        # 3. Firebase 사용자 확인 및 생성
        result = auth.get_or_create_firebase_user(profile)

        return result

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    except Exception as e:
        print("네이버 로그인 오류:", str(e))
        raise HTTPException(
            status_code=500,
            detail="네이버 로그인 처리 중 오류가 발생했습니다."
        )