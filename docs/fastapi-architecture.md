# FastAPI 아키텍처 가이드

작성 기준: 2026-11-28. FastAPI 공식 문서와 현재 FastAPI · Firebase Authentication · Firestore 프로젝트를 바탕으로 작성했다. 아래 구조는 제안이며 아직 코드에 적용하지 않았다.

## 1. FastAPI에 하나의 강제 표준 구조가 있는가?

FastAPI는 특정 폴더 구조나 Controller–Service–Repository 패턴을 강제하지 않는다. 공식적으로 제공하는 주요 구성 수단은 `APIRouter`, `Depends`, Pydantic 모델, lifespan이다. 아래 계층 구조는 이 도구들을 활용한 이 프로젝트의 권장 설계다.

현재는 `main.py`에 라우트·입출력 모델·인증·업무 처리가, `database.py`에 Firebase 초기화·여러 도메인의 DB 접근·트랜잭션이 모여 있다. 작은 프로토타입에는 가능한 구조지만 사용자·장소·QR·스탬프 기능을 함께 개발할 때 책임을 나누면 변경 범위와 테스트 범위를 줄일 수 있다.

## 2. 권장 디렉터리 구조

다음은 기능이 성장할 때 사용할 목표 구조다. 비어 있는 계층이나 클래스부터 모두 만들 필요는 없다. 도메인이 작으면 모듈의 함수만으로 시작해도 된다.

```text
app/
├── __init__.py
├── main.py                  # 앱 생성, 미들웨어, 라우터 등록
├── core/
│   ├── config.py            # 환경변수와 설정 검증
│   └── errors.py            # 공통 업무 예외
├── api/
│   ├── dependencies.py      # 인증, 서비스·저장소 주입
│   └── routers/
│       ├── users.py
│       ├── places.py
│       ├── stamps.py
│       └── qr.py
├── schemas/
│   ├── users.py             # 요청·응답 Pydantic 모델
│   ├── places.py
│   ├── stamps.py
│   └── qr.py
├── services/
│   ├── users.py             # 사용자 업무 규칙
│   ├── stamps.py            # 적립·등급 규칙
│   └── qr.py                # QR 사용 처리 흐름
├── repositories/
│   ├── users.py             # 사용자 문서 읽기·쓰기
│   ├── places.py
│   └── redemption.py        # QR 사용·스탬프·내역의 원자적 갱신
└── infrastructure/
    └── firebase.py          # Firebase 앱 및 Firestore 클라이언트
tests/
├── unit/
├── api/
└── integration/
```

각 Python 패키지에 `__init__.py`를 둔다. 향후 기능이 훨씬 많아지면 `users/router.py`, `users/service.py`처럼 도메인별로 묶을 수도 있다. 현재 규모에서는 위 구조로 시작하는 것을 제안한다.

## 3. 요청 흐름과 책임

```mermaid
flowchart LR
    Client[클라이언트] --> Router[라우터]
    Auth[Depends: 사용자 인증] --> Router
    Router --> Service[서비스: 업무 규칙]
    Service --> Repository[저장소: 데이터 접근]
    Repository --> Firestore[(Firestore)]
```

| 구성 | 담당하는 일 | 두지 않을 내용 |
|---|---|---|
| Router | 요청 수신, Depends, 응답 모델, HTTP 상태 변환 | Firestore 쿼리, 복잡한 업무 규칙 |
| Schema | 입력 검증, 응답 필드·타입 정의 | DB 조회, 토큰 검증 |
| Service | 권한·업무 조건, 처리 순서, 도메인 규칙 | HTTP Request 직접 접근, SDK 초기화 |
| Repository | 쿼리, 문서 변환, 트랜잭션 | HTTPException, HTTP 응답 구성 |
| Infrastructure | SDK 클라이언트 생성·수명 관리 | 사용자별 업무 상태 |

의존성은 라우터 → 서비스 → 저장소 방향으로 유지한다. 저장소가 라우터를 import하지 않는다. 모든 함수에 클래스를 만들거나, 의미 없이 호출만 전달하는 서비스를 만들 필요는 없다.

## 4. APIRouter와 의존성 주입

`APIRouter`로 기능별 URL을 분리하고 `app.include_router()`로 조합한다. 아래는 이동 후의 개념 예시이며, import 대상 모듈을 먼저 구현해야 한다.

```python
# app/main.py
from fastapi import FastAPI
from app.api.routers import users, places, stamps, qr

app = FastAPI()
app.include_router(users.router)
app.include_router(places.router)
app.include_router(stamps.router)
app.include_router(qr.router)
```

사용자 라우터의 예:

```python
from typing import Annotated
from fastapi import APIRouter, Depends
from app.api.dependencies import get_current_user, get_user_service
from app.schemas.users import UserProfileResponse
from app.services.users import UserService

router = APIRouter(prefix="/users", tags=["users"])

@router.get("/me", response_model=UserProfileResponse)
def read_me(
    current_user: Annotated[dict, Depends(get_current_user)],
    service: Annotated[UserService, Depends(get_user_service)],
):
    return service.get_profile(current_user["uid"])
```

`get_user_service`는 저장소와 서비스 객체를 구성해 반환하는 의존성 함수다. 테스트에서는 `app.dependency_overrides`로 교체할 수 있다. 라우터 전체에 적용하는 인증은 router dependencies에 둘 수 있지만, 인증 결과 UID가 필요한 함수는 매개변수로 주입받는다. [공식 라우터 구성](https://fastapi.tiangolo.com/tutorial/bigger-applications/)

현재 `/me` 별칭, `/users/me` 및 기존 응답 형태를 유지하면서 이동한다. `/users/me` 같은 고정 경로는 `/users/{user_id}` 같은 동적 경로보다 먼저 등록한다. `/api/v1` 도입은 URL 변경이므로 프론트엔드와 별도 합의 후 진행한다.

## 5. 요청·응답 스키마와 오류 처리

요청과 응답 모델을 구분한다. 예를 들어 사용자 생성 요청에는 이름·닉네임만 받고, UID는 검증된 토큰에서 얻는다. 역할이나 스탬프 수처럼 서버가 결정하는 필드는 입력 모델에서 제외한다. 문서의 모든 필드를 그대로 반환하기보다 응답 모델에 공개할 필드를 명시한다.

Service는 `UserNotFound`, `QrExpired`, `PermissionDenied` 같은 업무 예외를 표현하고, 라우터 또는 중앙 예외 핸들러가 HTTP로 변환하도록 설계한다. Repository는 조회 결과나 저장소 오류를 전달한다.

| 상황 | 권장 HTTP 상태 |
|---|---|
| 입력 형식 오류 | 422 |
| 인증 정보 없음·유효하지 않음 | 401 |
| 인증됐지만 권한 없음 | 403 |
| 대상 없음 | 404 |
| 이미 사용한 QR 등 상태 충돌 | 409 |
| 예상하지 못한 서버 오류 | 500, 내부 상세는 서버 로그에만 기록 |

이 표는 목표 규칙이다. 기존 상태 코드와 응답 계약을 먼저 확인하고, 리팩터링과 동작 변경을 구분한다. [응답 모델](https://fastapi.tiangolo.com/tutorial/response-model/), [예외 처리](https://fastapi.tiangolo.com/tutorial/handling-errors/)

## 6. Firestore와 Firebase에 맞는 설계

### 인증과 인가

Firebase ID Token 검증은 사용자의 신원을 확인한다. 소유자·관리자 역할, 사용자 자신의 문서인지, 담당 장소의 QR을 처리하는지는 별도 인가다. 공통 역할 검사는 Depends로, 데이터의 소유권과 업무 조건은 서비스에서 검증한다.

Admin SDK는 Firestore Security Rules 대신 서버 IAM 권한으로 접근하므로 API가 권한 경계를 지켜야 한다. 현재 인증 없이 사용자 정보를 읽는 경로의 공개 범위도 검토 대상이다. 이는 문서 작성 중 관찰한 점이며 전체 보안 검토 결과는 아니다. [Firestore IAM](https://firebase.google.com/docs/firestore/security/iam)

### 트랜잭션과 동시 요청

현재 `_redeem_qr_transaction`의 QR 소비·스탬프 갱신·방문 내역 기록은 하나의 트랜잭션으로 유지한다. 계층을 분리하면서 각각 독립 쓰기로 나누면 QR 중복 사용과 적립 불일치가 발생할 수 있다.

서비스는 적립 규칙과 인가를 담당하고, 저장소는 원자적 데이터 변경을 담당한다. QR 사용 여부·만료 등 경쟁 상황에 영향을 받는 조건은 트랜잭션 안에서 다시 확인한다. 재시도될 수 있는 콜백 안에서는 이메일 발송 같은 외부 부수 효과를 실행하지 않는다. 단위 테스트 외에 중복 요청 통합 테스트를 둔다. [Firestore 트랜잭션](https://firebase.google.com/docs/firestore/manage-data/transactions)

### 초기화와 실행 수명

Firebase 앱과 클라이언트는 프로세스별로 재사용한다. 요청마다 새로 초기화하지 않는다. 목표 구조에서는 FastAPI lifespan에서 생성하고 앱 상태나 의존성을 통해 공급하면 테스트에서 대체하기 쉽다. import 시점에 실제 DB 조회·테스트 출력이 발생하지 않도록 한다. 현재 닉네임 검사 실행문은 서버 초기화에서 분리할 대상이다. [lifespan](https://fastapi.tiangolo.com/advanced/events/)

사용자 상태와 중복 처리 여부를 프로세스 전역 dict나 메모리 잠금만으로 관리하지 않는다. Cloud Run의 여러 인스턴스는 메모리를 공유하지 않는다.

## 7. def와 async def 선택

현재 `firestore.client()`를 통한 호출은 동기 방식이다. 이 방식을 유지한다면 DB를 사용하는 라우터와 의존성은 일반 `def`로 시작하는 것이 단순하다. FastAPI는 일반 `def` 라우터와 의존성을 스레드 풀에서 실행한다.

`async def` 안에서 동기 Firestore 함수를 직접 호출하면 이벤트 루프를 막을 수 있다. 임의의 일반 함수 호출까지 FastAPI가 자동으로 스레드 풀에 보내주지는 않는다. 비동기로 전환할 때는 비동기 Firestore 클라이언트와 호출 체인을 함께 바꾸거나 명시적으로 스레드 실행을 사용한다. Firebase 토큰 검증 등 다른 동기 호출도 함께 점검한다. [공식 동시성 설명](https://fastapi.tiangolo.com/async/)

## 8. 테스트와 단계적 적용

| 테스트 범위 | 확인할 내용 |
|---|---|
| 단위 | 가짜 저장소로 닉네임·권한·적립 규칙 검증 |
| API | TestClient와 의존성 교체로 요청 검증, 인증 실패, 상태 코드, 응답 필드 검증 |
| 통합 | Firestore Emulator 또는 격리된 테스트 프로젝트로 쿼리·트랜잭션 동시성 검증 |
| 배포 확인 | Cloud Run URL의 기본 응답, DB 조회, 인증 API 확인 |

테스트는 운영 데이터에 쓰지 않도록 분리한다. lifespan을 사용하는 API 테스트는 `with TestClient(app) as client:` 형태로 시작·종료를 실행한다. [FastAPI 테스트](https://fastapi.tiangolo.com/tutorial/testing/), [의존성 교체](https://fastapi.tiangolo.com/advanced/testing-dependencies/)

적용을 진행한다면 다음 순서를 권장한다. 이 목록은 작업 승인이나 완료 표시가 아니다.

1. 현재 URL·상태 코드·응답 계약을 기록하고 핵심 인증 및 QR 동작 테스트를 확보한다.
2. 요청·응답 모델과 APIRouter를 분리하면서 외부 API를 유지한다.
3. Firebase 초기화와 인증 의존성을 분리하고 import 시 DB 테스트 실행을 없앤다.
4. 사용자·장소별 저장소와 업무 서비스를 필요한 범위에서 분리한다.
5. QR·스탬프 원자성을 유지하면서 저장소 경계를 정리하고 동시성 테스트를 수행한다.
6. 실행 경로를 `app.main:app`으로 바꾸고 Dockerfile의 소스 복사 범위도 갱신한다.

배포 준비는 [Cloud Run 연동 가이드](cloud-run-guide.md)를 참고한다. 해당 가이드의 `main:app`은 현재 구조 기준이며, 이 구조를 적용한 뒤에는 실행 경로를 함께 변경해야 한다.
