@echo off
chcp 65001 > nul
setlocal

cd /d "%~dp0"

if not exist ".env" (
    echo [ERROR] .env 파일이 없습니다. .env.example을 참고하여 TiDB Cloud 접속 정보를 설정해 주세요.
    pause
    exit /b 1
)

echo [INFO] 필수 Python 패키지 확인 중...
python -c "import flask, pymysql, dotenv, certifi, qrcode, PIL" 2>nul
if errorlevel 1 (
    echo [INFO] 필요한 패키지를 설치합니다...
    pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] 패키지 설치에 실패했습니다.
        pause
        exit /b 1
    )
)

echo [INFO] 농산물 직거래 관리 시스템을 시작합니다: http://127.0.0.1:5000
python app.py
endlocal
