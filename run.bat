@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 장바구니 대조 실행: 빌드된 exe가 있으면 exe, 없으면 개발용 파이썬 환경으로 실행
if exist "dist\장바구니대조\CartChecker.exe" ( start "" "dist\장바구니대조\CartChecker.exe" & exit /b 0 )
if exist ".venv\Scripts\pythonw.exe" ( start "" ".venv\Scripts\pythonw.exe" app.py & exit /b 0 )
echo ============================================
echo   장바구니 대조 - 처음 실행 준비 (한 번만, 1~3분)
echo   인터넷 연결이 필요해요.
echo ============================================
set PY=
where py >nul 2>nul && set PY=py -3
if not defined PY ( where python >nul 2>nul && set PY=python )
if not defined PY ( echo [안내] 이 PC에 파이썬이 없어요. python.org 에서 Python 3.12 를 설치한 뒤 다시 실행하세요. & pause & exit /b 1 )
%PY% -m venv .venv || goto :err
".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
".venv\Scripts\python.exe" -m pip install -r requirements-run.txt || goto :err
echo [완료] 프로그램을 엽니다.
start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0
:err
echo [실패] 위 오류 메시지를 확인하세요.
pause
exit /b 1
