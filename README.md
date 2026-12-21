# FindBack

작성 일자 : 2026.12.21

### 기술 스택

|구분|기술 및 버전|
|---|---|
|Backend|Python 3.12, Django 5.2.20|
|REST API|Django REST Framework 3.16.1|
|Authentication|Simple JWT 5.5.1|
|Database|PostgreSQL 17.12|
|Frontend|Vue 3.5.48, Vite 8.4.4|
|State Management|Pinia 4.1.1|
|HTTP Client|Axios 1.22.0|
|Infrastructure|Docker, Docker Compose|
|Version Control|Git, GitHub|

<br>

### 프로젝트 구조

```
findback/
├── backend/
│   ├── config/
│   ├── manage.py
│   └── requirements.txt
├── frontend/
│   ├── src/
│   ├── package.json
│   ├── package-lock.json
│   └── .env.example
├── docs/
├── .env.example
├── .gitignore
├── compose.yaml
└── README.md
```

<br>

### 개발 환경 구성

### 1. 저장소 Clone

```bash
git clone https://github.com/ttangta/findback.git
cd findback
git switch dev 
```

### 2. 백엔드 환경변수 설정

```bash
cp .env.example .env
```
.env 파일에 개인별 데이터베이스 비밀번호와 Django Secret Key를 설정합니다.

Secret Key 생성

```bash
python -c "import secrets; print(secrets.token_urlsafe(50))"
```
macOS에서는 필요에 따라 python3 명령어를 사용합니다.

<br>

### 3. PostgreSQL 실행

Docker Desktop 실행 후 프로젝트 루트에서 다음 명령어를 실행합니다.

```bash
docker compose up -d
docker compose ps
```

<br>

### 4. 백엔드 실행

```bash
cd backend
python -m venv venv
```

Windows (Git Bash):

```bash
source venv/Scripts/activate
```

macOS:

```bash
source venv/bin/activate
```

패키지 설치 및 실행

```bash
python -m pip install -r requirements.txt
python manage.py check
python manage.py runserver
```
※ 초기 프로젝트 구성 단계에서는 Custom User 모델 정의가 완료되기 전까지 Migrations을 실행하지 않습니다.

<br>

### 5. 프론트엔드 실행

별도의 터미널에서 프로젝트 루트를 기준으로 실행

```bash
cd frontend
cp .env.example .env
npm ci
npm run dev
```

<br>

### 서버 접속 정보

|서비스|주소|
|---|---|
|Backend|http://localhost:8000|
|Frontend|http://localhost:5173|
|PostgreSQL|localhost:5432|
|REST API Base URL|/findback/v1/|

<br

### Git 브랜치 전략

- main : 안정화 및 배포 브랜치
- dev : 개발 통합 브랜치
- feature/* : 기능 개발
- fix/* : 오류 수정
- chore/* : 개발 환경 및 설정 관리
- docs/* : 문서 관리

main과 dev는 직접 Push를 제한하며, Pull Request 및 최소 1명의 리뷰어 승인을 통해 병합한다.

<br>

### 주의사항

- .env, venv/, node_modules/, dist/ 는 Git에서 관리하지 않습니다.
- 의존성 파일인 requirements.txt, package-lock.json은 Git에서 관리합니다
- 실제 비밀번호와 Secret Key는 저장소에 업로드하지 않습니다.
