# FastAPI · Firestore의 Cloud Run 연동 가이드

작성 기준: 2026-11-28. 현재 저장소의 `main.py`, `database.py`, `requirements.txt`를 기준으로 한다. 이 문서는 적용 방법을 설명하며, 아래 코드 수정·클라우드 리소스 생성·배포는 아직 수행하지 않았다.

## 1. 구성과 전제

```text
앱 / 웹 → HTTPS → Cloud Run (FastAPI) → Firestore
                   │
                   └─ Firebase ID Token 검증
```

Cloud Run은 API 실행, Firestore는 데이터 저장, Firebase Authentication은 사용자 인증을 담당한다. Cloud Run의 실행 서비스 계정은 DB 접근 권한이며, 앱 사용자의 Firebase ID Token과는 별개다.

이 가이드는 기존 Firebase와 같은 Google Cloud 프로젝트 및 기본 `(default)` Firestore DB를 사용하는 구성을 가정한다. 다른 프로젝트나 이름 있는 DB를 사용한다면 프로젝트·DB 선택과 IAM 권한을 별도로 조정한다.

준비 사항:

- 기존 Firebase 프로젝트 ID와 Firestore 위치 확인. 표시 이름 대신 프로젝트 ID를 사용한다.
- Google Cloud 결제 계정 연결. Firebase 요금제에 미치는 영향도 콘솔에서 확인한다.
- [Google Cloud CLI 설치](https://docs.cloud.google.com/sdk/docs/install).
- 초기 설정 담당자는 API 활성화, 서비스 계정 생성, IAM 변경 권한이 필요하다.
- 배포 담당자에게는 Cloud Run Source Developer, Service Usage Consumer 및 사용하는 서비스 계정에 대한 Service Account User 권한이 필요하다. 공개 접근 설정에는 Cloud Run IAM 정책 변경 권한도 필요하다. [소스 배포 권한](https://docs.cloud.google.com/run/docs/deploying-source-code)

## 2. 현재 코드에서 먼저 준비할 부분

| 현재 상태 | 배포 준비 |
|---|---|
| `main.py`의 `app = FastAPI()` | 실행 대상은 `main:app` |
| `database.py`가 키 파일을 필수로 요구 | Cloud Run에서는 ADC로 초기화하도록 변경 |
| 모듈 import 시 닉네임 검사 쿼리 실행 | 해당 테스트 실행문을 별도 테스트로 이동하여 서버 시작과 분리 |
| 루트 GET 라우트가 두 번 정의됨 | 실제 적용 시 하나로 정리 |
| Dockerfile 없음 | 아래 컨테이너 설정 추가 |

### Firebase 초기화 변경 예제

현재 `database.py`의 `BASE_DIR` 선언부터 Firebase 초기화까지를 아래 방식으로 교체하는 예시다. 기존의 키 필수 검사 코드를 그대로 남겨두면 ADC 분기로 진입하지 못한다. 기존 import와 이후 `db = firestore.client()`는 유지한다.

```python
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

try:
    firebase_admin.get_app()
except ValueError:
    key_path = os.getenv("FIREBASE_KEY_PATH")
    if key_path:
        # 기존 로컬 개발 방식 지원
        cred = credentials.Certificate(str(BASE_DIR / key_path))
    else:
        # Cloud Run에 연결된 실행 서비스 계정 사용
        cred = credentials.ApplicationDefault()
    firebase_admin.initialize_app(cred)
```

Cloud Run에는 `FIREBASE_KEY_PATH`나 키 파일을 가리키는 `GOOGLE_APPLICATION_CREDENTIALS`를 설정하지 않는다. 런타임 서비스 계정을 통한 [Application Default Credentials](https://firebase.google.com/docs/admin/setup)를 사용한다. 로컬은 기존 키 설정을 유지할 수 있다.

### Dockerfile 예제

저장소 루트에 다음 파일을 추가하는 방식이다. Python 3.12는 예시 기준이며, 고정된 의존성 전체가 설치되는지 빌드로 검증해야 한다.

```dockerfile
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY main.py database.py ./
CMD ["sh", "-c", "exec uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080}"]
```

Cloud Run이 제공하는 `PORT`에 바인딩하고 `--reload`는 사용하지 않는다. 현재 런타임 소스 두 개만 복사한다. 모듈을 추가하거나 아키텍처 문서의 구조로 옮기면 COPY 대상과 실행 경로도 함께 변경한다.

### 업로드 제외 파일

저장소 루트에 `.gcloudignore`를 명시적으로 작성한다. 다음은 현재 저장소 기준 예시다.

```gitignore
.gcloudignore
.git
.gitignore
#!include:.gitignore
.env
.env.*
.venv/
venv/
__pycache__/
*firebase-key*.json
*service-account*.json
```

키 파일 이름이 다르면 그 이름도 제외한다. Dockerfile이 복사하지 않더라도 소스 업로드에 포함될 수 있으므로, 업로드 파일 목록을 반드시 확인한다.

```bash
gcloud meta list-files-for-upload
```

## 3. 프로젝트와 서비스 계정 준비

아래 명령은 저장소 루트에서 같은 터미널 세션으로 실행한다. 예시 값을 실제 프로젝트에 맞게 바꾼다. 서울 리전은 예시이며, 기존 Firestore 위치와 가까운 Cloud Run 리전을 선택한다.

```bash
export PROJECT_ID="your-firebase-project-id"
export REGION="asia-northeast3"
export SERVICE_NAME="school-backend"
export RUNTIME_SA="cloud-run-backend@${PROJECT_ID}.iam.gserviceaccount.com"
export BUILD_SA="cloud-run-build@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud auth login
gcloud config set project "$PROJECT_ID"
gcloud services enable run.googleapis.com cloudbuild.googleapis.com \
  artifactregistry.googleapis.com firestore.googleapis.com iam.googleapis.com

gcloud iam service-accounts create cloud-run-backend \
  --display-name="Backend runtime"
gcloud iam service-accounts create cloud-run-build \
  --display-name="Backend build"

gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${RUNTIME_SA}" --role="roles/datastore.user"
gcloud projects add-iam-policy-binding "$PROJECT_ID" \
  --member="serviceAccount:${BUILD_SA}" --role="roles/run.builder"
```

서비스 계정 생성은 최초 한 번만 수행한다. 이미 존재하면 생성 단계를 건너뛴다. 실행 계정과 빌드 계정을 분리해 빌드용 권한을 API 서버에 부여하지 않는다. 배포 담당자에게 두 계정에 대한 `roles/iam.serviceAccountUser`를 부여하는 작업은 관리자에게 요청한다.

`roles/datastore.user`는 Firestore 읽기·쓰기를 위한 권한이다. Firebase Admin SDK의 DB 접근은 클라이언트용 Security Rules로 제한되지 않으므로, API의 사용자·역할·소유권 검증이 필요하다. 현재 사용자 정보 조회 등 인증이 없는 경로는 공개 배포 전에 의도한 공개 범위인지 검토한다. [Firestore 서버 접근과 IAM](https://firebase.google.com/docs/firestore/security/iam)

## 4. 최초 배포

2절의 코드와 파일 준비를 완료한 뒤 실행한다. `--source .`는 로컬 소스를 업로드하고 Cloud Build에서 Dockerfile을 빌드한다. Git 커밋만으로 자동 배포되지는 않는다.

```bash
gcloud run deploy "$SERVICE_NAME" \
  --project "$PROJECT_ID" \
  --region "$REGION" \
  --source . \
  --service-account "$RUNTIME_SA" \
  --build-service-account "projects/${PROJECT_ID}/serviceAccounts/${BUILD_SA}" \
  --allow-unauthenticated \
  --port 8080 \
  --cpu 1 \
  --memory 512Mi \
  --min-instances 0 \
  --max-instances 3
```

이 자원 값은 소규모 개발 환경의 시작 예시다. 부하와 메모리 사용량에 따라 조정한다. Artifact Registry 저장소 생성 확인이 나오면 프로젝트와 리전을 확인하고 진행한다.

`--allow-unauthenticated`는 인터넷 클라이언트가 Cloud Run에 요청을 보낼 수 있게 한다. FastAPI의 Firebase 토큰 검증은 계속 적용되며, 보호된 API는 `Authorization: Bearer <Firebase ID Token>`이 필요하다. Cloud Run IAM 인증을 강제하면 일반 Firebase ID Token만으로는 호출할 수 없다. 조직 정책상 공개 서비스가 금지된 경우 관리자와 접근 방식을 결정한다. [공개 접근 설정](https://docs.cloud.google.com/run/docs/authenticating/public)

## 5. 배포 확인과 프론트엔드 연결

```bash
export SERVICE_URL="$(gcloud run services describe "$SERVICE_NAME" \
  --project "$PROJECT_ID" --region "$REGION" --format='value(status.url)')"

curl --fail-with-body "$SERVICE_URL/"
curl --fail-with-body "$SERVICE_URL/openapi.json"
curl --fail-with-body "$SERVICE_URL/places"

gcloud run services logs read "$SERVICE_NAME" \
  --project "$PROJECT_ID" --region "$REGION" --limit 50
```

루트 API의 예상 응답은 `{"message":"Backend Server is Running!"}`다. 루트와 OpenAPI 확인만으로 DB 연결을 검증할 수 없으므로 `/places`의 조회 성공도 확인한다. 기존 DB에 접근하며 조회 요금이 발생할 수 있다.

인증 확인은 Firebase에 로그인한 테스트 사용자의 ID Token으로 수행한다. 토큰은 문서·Git·로그에 저장하지 않는다.

```bash
# FIREBASE_ID_TOKEN에 테스트 사용자의 유효한 토큰이 설정된 상태에서 실행
curl --fail-with-body "$SERVICE_URL/users/me" \
  -H "Authorization: Bearer ${FIREBASE_ID_TOKEN}"
```

등록된 사용자는 200 응답을 기대한다. 인증은 성공했지만 Firestore 사용자 문서가 없으면 현재 코드상 404다. 토큰 누락·만료 시 접근이 거절되는지도 확인한다.

프론트엔드 API 기본 주소를 `SERVICE_URL`로 설정한다. 웹 프론트엔드가 다른 origin에서 호출한다면 `CORSMiddleware`에 실제 개발·운영 origin을 허용하고 `Authorization` 헤더와 필요한 메서드를 설정한다. 현재 코드에는 CORS 설정이 없다. 모바일 네이티브 앱과 curl에는 브라우저 CORS 제한이 적용되지 않는다.

## 6. 재배포, 비용, 문제 해결

소스를 수정한 뒤 업로드 목록을 확인하고 4절 배포 명령을 다시 실행한다. 새 리비전이 생성된다. 장애 시 Cloud Run 콘솔의 리비전 화면에서 이전 정상 리비전으로 트래픽을 전환할 수 있다. DB 데이터 변경은 리비전 복구로 되돌아가지 않는다.

| 증상 | 확인할 항목 |
|---|---|
| Firebase 키 경로 오류 | 2절 초기화 변경 적용 여부, 남아 있는 키 환경변수 |
| 컨테이너 시작 실패 | `main:app`, PORT, 의존성 설치 결과와 시작 로그 |
| 빌드 권한 오류 | 지정한 빌드 계정의 `roles/run.builder`, 배포자의 계정 사용 권한 |
| Firestore 권한 오류 | 런타임 계정과 프로젝트, `roles/datastore.user` |
| Firebase 토큰 검증 실패 | 토큰 만료, Firebase 프로젝트 일치 여부 |
| 첫 요청만 느림 | 최소 인스턴스 0일 때의 콜드 스타트 |
| curl은 성공하지만 웹만 실패 | CORS origin·헤더·메서드 설정 |

최소 인스턴스 0은 유휴 실행 비용을 줄인다. 최대 인스턴스 설정은 확장 제한이지 총요금 상한이 아니다. Firestore, Cloud Build, Artifact Registry와 네트워크 비용도 확인하고 결제 예산 알림을 설정한다. 예산 알림 자체가 지출을 자동 중지하지는 않는다. [Cloud Run 요금](https://cloud.google.com/run/pricing)

## 참고 문서

- [Google 공식 FastAPI 배포 가이드](https://docs.cloud.google.com/run/docs/quickstarts/build-and-deploy/deploy-python-fastapi-service)
- [사용자 지정 빌드 서비스 계정](https://docs.cloud.google.com/run/docs/configuring/services/build-service-account)
- [Cloud Run 실행 서비스 계정](https://docs.cloud.google.com/run/docs/securing/service-identity)
- [이 프로젝트의 FastAPI 아키텍처 가이드](fastapi-architecture.md)
