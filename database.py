
# ==========================================
# database.py
# Firebase Firestore 연결 및 데이터베이스 관리
# ==========================================

import os
from pathlib import Path

import firebase_admin
from firebase_admin import credentials, firestore, auth
from dotenv import load_dotenv
import secrets
from datetime import datetime, timedelta, timezone


# ==========================================
# 1. 프로젝트 기본 경로 및 환경변수 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

load_dotenv(BASE_DIR / ".env")

# Firebase 비공개 키 경로
key_path = os.getenv("FIREBASE_KEY_PATH")

if not key_path:
    raise ValueError(
        "Firebase 키 경로가 .env에 설정되지 않았습니다."
    )

KEY_PATH = BASE_DIR / key_path

if not KEY_PATH.is_file():
    raise FileNotFoundError(
        f"Firebase 키 파일을 찾을 수 없습니다: {KEY_PATH}"
    )


# ==========================================
# 2. Firebase 초기화
# ==========================================

try:
    firebase_admin.get_app()

except ValueError:
    cred = credentials.Certificate(str(KEY_PATH))
    firebase_admin.initialize_app(cred)


# ==========================================
# 3. Firestore 데이터베이스 연결
# ==========================================

db = firestore.client()


# ==========================================
# 4. 컬렉션 참조
# ==========================================

users_collection = db.collection("users")
places_collection = db.collection("places")
stamps_collection = db.collection("stamps")
user_stamps_collection = db.collection("user_stamps")
stamp_history_collection = db.collection("stamp_history")
qr_tokens_collection = db.collection("qr_tokens")
reviews_collection = db.collection("reviews")
inquiries_collection = db.collection("inquiries")
festivals_collection = db.collection("festivals")


# ==========================================
# 5. 사용자 데이터 저장
# ==========================================

def create_user(user_id, name, nickname, email):
    user_data = {
        "name": name,
        "nickname": nickname,
        "email": email,
        "role": "user",
        "stamp_count": 0
    }

    users_collection.document(user_id).set(user_data)

    return user_data


# ==========================================
# 6. 사용자 데이터 조회
# ==========================================

def get_user(user_id):

    user_doc = users_collection.document(user_id).get()

    if user_doc.exists:
        return user_doc.to_dict()

    return None


# ==========================================
# 7. 사용자 정보 수정
# ==========================================

def update_user(user_id, update_data):

    user_doc = users_collection.document(user_id)

    # 사용자 존재 여부 확인
    if not user_doc.get().exists:
        return None

    # 전달받은 데이터 수정
    user_doc.update(update_data)

    # 수정된 데이터 반환
    return user_doc.get().to_dict()


# ==========================================
# 8. Firebase ID Token 검증
# ==========================================

def verify_id_token(id_token):

    decoded_token = auth.verify_id_token(id_token)

    return decoded_token
# ==========================================
# 9. 닉네임 중복 확인
# ==========================================

def check_nickname(nickname, exclude_user_id=None):
    nickname_query = (
        users_collection
        .where("nickname", "==", nickname)
        .stream()
    )

    for user in nickname_query:
        if user.id != exclude_user_id:
            return True

    return False


print("===== 닉네임 중복 검사 테스트 =====")

result = check_nickname(
    "테스트회원두번째",
    exclude_user_id="EINnTcTSzlM0kPb3JHgKi1fSdO43"
)

print("중복 검사 결과:", result)

# ==========================================
# 장소 목록 조회
# ==========================================

def get_places():
    places_query = (
        places_collection
        .where("is_active", "==", True)
        .stream()
    )

    places = []

    for place in places_query:
        place_data = place.to_dict()
        place_data["place_id"] = place.id
        places.append(place_data)

    return places

# ==========================================
# 장소 상세 조회
# ==========================================

def get_place(place_id):
    place_doc = places_collection.document(place_id).get()

    if place_doc.exists:
        place_data = place_doc.to_dict()
        place_data["place_id"] = place_doc.id
        return place_data

    return None
# ==========================================
# 장소 검색
# ==========================================

def search_places(keyword):
    all_places = get_places()

    results = []

    keyword = keyword.lower()

    for place in all_places:
        name = place.get("name", "").lower()
        address = place.get("address", "").lower()
        description = place.get("description", "").lower()

        if (
            keyword in name
            or keyword in address
            or keyword in description
        ):
            results.append(place)

    return results

# ==========================================
# 카테고리별 장소 조회
# ==========================================

def get_places_by_category(category):
    all_places = get_places()

    results = []

    for place in all_places:
        if place.get("category") == category:
            results.append(place)

    return results

# ==========================================
# 스탬프 방문 기록 저장
# ==========================================

def create_stamp_history(user_id, place_id):
    history_data = {
        "user_id": user_id,
        "place_id": place_id,
        "created_at": firestore.SERVER_TIMESTAMP
    }

    _, history_ref = stamp_history_collection.add(history_data)

    return history_ref.id


# ==========================================
# 사용자별 스탬프 현황 저장 및 업데이트
# ==========================================
def update_user_stamp(user_id, place_id):
    stamp_ref = user_stamps_collection.document(f"{user_id}_{place_id}")
    stamp_doc = stamp_ref.get()

    if stamp_doc.exists:
        stamp_data = stamp_doc.to_dict()
        visit_count = stamp_data.get("visit_count", 0) + 1
    else:
        visit_count = 1

    if visit_count >= 10:
        stamp_level = "legend"
    elif visit_count >= 5:
        stamp_level = "gold"
    elif visit_count >= 3:
        stamp_level = "silver"
    else:
        stamp_level = "bronze"

    stamp_data = {
        "user_id": user_id,
        "place_id": place_id,
        "visit_count": visit_count,
        "stamp_level": stamp_level,
        "last_visited_at": firestore.SERVER_TIMESTAMP
    }

    if not stamp_doc.exists:
        stamp_data["first_visited_at"] = firestore.SERVER_TIMESTAMP

    stamp_ref.set(stamp_data, merge=True)

    # API 응답용 데이터
    return {
        "user_id": user_id,
        "place_id": place_id,
        "visit_count": visit_count,
        "stamp_level": stamp_level
    }




# ==========================================
# QR 인증 및 스탬프 적립 통합 트랜잭션
# ==========================================
@firestore.transactional
def _redeem_qr_transaction(
    transaction,
    token,
    place_id
):
    # QR 인증 코드 문서 조회
    token_ref = qr_tokens_collection.document(token)
    token_doc = token_ref.get(transaction=transaction)

    if not token_doc.exists:
        return {"error": "invalid"}

    token_data = token_doc.to_dict()

    # 이미 사용된 QR인지 확인
    if token_data.get("is_used", False):
        return {"error": "used"}

    # 만료 시간 확인
    expires_at = token_data["expires_at"]

    if datetime.now(timezone.utc) > expires_at:
        return {"error": "expired"}

    # QR을 발급받은 손님 UID
    user_id = token_data["user_id"]

    # 사용자 스탬프 문서 조회
    stamp_ref = user_stamps_collection.document(
        f"{user_id}_{place_id}"
    )
    stamp_doc = stamp_ref.get(transaction=transaction)

    # 기존 방문 횟수 확인
    if stamp_doc.exists:
        stamp_data = stamp_doc.to_dict()
        visit_count = stamp_data.get("visit_count", 0) + 1
    else:
        visit_count = 1

    # 스탬프 등급 결정
    if visit_count >= 10:
        stamp_level = "legend"
    elif visit_count >= 5:
        stamp_level = "gold"
    elif visit_count >= 3:
        stamp_level = "silver"
    else:
        stamp_level = "bronze"

    # 적립 내역 문서 생성
    history_ref = stamp_history_collection.document()

    # QR 사용 처리
    transaction.update(token_ref, {
        "is_used": True,
        "used_at": firestore.SERVER_TIMESTAMP
    })

    # 사용자 스탬프 업데이트
    stamp_update = {
        "user_id": user_id,
        "place_id": place_id,
        "visit_count": visit_count,
        "stamp_level": stamp_level,
        "last_visited_at": firestore.SERVER_TIMESTAMP
    }

    if not stamp_doc.exists:
        stamp_update["first_visited_at"] = (
            firestore.SERVER_TIMESTAMP
        )

    transaction.set(
        stamp_ref,
        stamp_update,
        merge=True
    )

    # 스탬프 적립 내역 저장
    transaction.set(history_ref, {
        "user_id": user_id,
        "place_id": place_id,
        "created_at": firestore.SERVER_TIMESTAMP
    })

    return {
        "user_id": user_id,
        "place_id": place_id,
        "visit_count": visit_count,
        "stamp_level": stamp_level
    }


# ==========================================
# QR 인증 및 스탬프 적립 실행
# ==========================================
def redeem_qr_token(token, place_id):
    transaction = db.transaction()

    return _redeem_qr_transaction(
        transaction,
        token,
        place_id
    )


# ==========================================
# 사용자별 전체 스탬프 조회
# ==========================================
def get_user_stamps(user_id):
    stamps = []

    docs = user_stamps_collection.where(
        "user_id", "==", user_id
    ).stream()

    for doc in docs:
        stamp_data = doc.to_dict()

        stamp_data["stamp_id"] = doc.id

        stamps.append(stamp_data)

    return stamps


# ==========================================
# 특정 장소의 사용자 스탬프 조회
# ==========================================
def get_user_stamp(user_id, place_id):
    stamp_ref = user_stamps_collection.document(
        f"{user_id}_{place_id}"
    )

    stamp_doc = stamp_ref.get()

    if not stamp_doc.exists:
        return None

    stamp_data = stamp_doc.to_dict()
    stamp_data["stamp_id"] = stamp_doc.id

    return stamp_data

# ==========================================
# QR 인증 코드 생성
# ==========================================
def create_qr_token(user_id):
    # 무작위 인증 코드 생성
    token = secrets.token_urlsafe(32)

    # 현재 시간과 만료 시간 설정 (2분)
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=2)

    # Firestore에 저장할 데이터
    token_data = {
        "user_id": user_id,
        "created_at": firestore.SERVER_TIMESTAMP,
        "expires_at": expires_at,
        "is_used": False
    }

    # 인증 코드를 문서 ID로 사용하여 저장
    qr_tokens_collection.document(token).set(token_data)

    return {
        "token": token,
        "expires_at": expires_at.isoformat()
    }

# ==========================================
# QR 인증 코드 조회
# ==========================================
def get_qr_token(token):
    # 인증 코드에 해당하는 Firestore 문서 조회
    token_ref = qr_tokens_collection.document(token)
    token_doc = token_ref.get()

    # 문서가 존재하지 않으면 None 반환
    if not token_doc.exists:
        return None

    # 문서 데이터 가져오기
    token_data = token_doc.to_dict()

    return token_data
