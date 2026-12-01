@echo off
chcp 65001 > nul
cd /d "%~dp0"
echo ============================================
echo   장바구니 대조 - 실행 파일 만들기 (한 번만)
echo   * 인터넷이 되는 PC에서 실행하세요.
echo ============================================
set PY=python
where py >nul 2>nul && set PY=py -3
if not exist .venv ( %PY% -m venv .venv || goto :err )
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip >nul
pip install -r requirements.txt || goto :err
rem exe 빌드 → dist\장바구니대조_v버전 폴더(설명서 포함) → 같은 이름의 zip
python tools\build_release.py || goto :err
echo.
echo [완료] dist 폴더의 장바구니대조_v*.zip 을 배포하세요. (받은 사람: 압축 풀고 CartChecker.exe 실행)
explorer dist
pause
exit /b 0
:err
echo [실패] 위 오류 메시지를 확인하세요.
pause
exit /b 1
