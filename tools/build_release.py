"""배포판 만들기: exe 빌드 → 폴더 정리 → zip

    python tools/build_release.py            (빌드.bat 이 호출)
    python tools/build_release.py --no-build (이미 빌드된 dist/CartChecker 로 폴더·zip만)

결과: dist/장바구니대조_v<버전>/   CartChecker.exe · _internal · 사용설명서.html · 처음 읽어 주세요.txt · 브라우저 연결(확장)/
      dist/장바구니대조_v<버전>.zip  → 받은 사람은 '모두 압축 풀기' 후 CartChecker.exe 실행
      dist/CartChecker_v<버전>.zip   → 같은 내용(영문 이름) — GitHub Release·자동 업데이트용
      dist/SHA256SUMS.txt            → 자동 업데이트가 받은 파일을 확인하는 값
"""
import base64, hashlib, re, shutil, subprocess, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
VERSION = re.search(r'^VERSION = "([^"]+)"', (ROOT / "app.py").read_text(encoding="utf-8"), re.M).group(1)
NAME = f"장바구니대조_v{VERSION}"

README = f"""장바구니 대조 v{VERSION} — 처음 읽어 주세요
==========================================

1. 이 폴더가 zip 안에 있다면 먼저 압축을 푸세요.
   (zip 파일 오른쪽 클릭 → 모두 압축 풀기)

2. CartChecker.exe 를 더블클릭하세요.
   · 파란 'Windows의 PC 보호' 창 → [추가 정보] → [실행]
   · "바탕화면에 바로가기를 만들까요?" → [예]

3. 자세한 사용법: 사용설명서.html (더블클릭하면 브라우저로 열려요)

4. 매일 로그인하지 않으려면(권장): 평소 쓰는 엣지·크롬에 '브라우저 연결(확장)' 폴더를 한 번 설치하세요.
   프로그램 ⋯ 메뉴 → [평소 브라우저 연결 설치 방법] 에 순서가 있어요.

5. 오류가 나면: 프로그램 오른쪽 위 [문제 신고] → 만들어진 파일을 메일로 보내 주세요.

※ 새 버전이 나오면 프로그램을 켤 때 알려 주고, [예]를 누르면 알아서 바뀌어요.

※ _internal 폴더는 지우거나 옮기지 마세요.
"""


def build():
    args = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--windowed", "--name", "CartChecker",
            "--icon", "assets/icon.ico", "--add-data", "assets;assets", "--add-data", "extension;extension",
            "--exclude-module", "tkinter", "--exclude-module", "tests", "app.py"]
    for d in ("build", DIST / "CartChecker"):
        shutil.rmtree(ROOT / d, ignore_errors=True)
    subprocess.run(args, cwd=ROOT, check=True)


def manual_html() -> str:
    """사용설명서.html 의 img/*.png 를 파일 안에 넣어 한 파일로"""
    src = ROOT / "docs" / "사용설명서.html"
    html = src.read_text(encoding="utf-8")

    def inline(m):
        p = src.parent / m.group(1)
        return f'src="data:image/png;base64,{base64.b64encode(p.read_bytes()).decode()}"' if p.exists() else m.group(0)
    return re.sub(r'src="(img/[^"]+\.png)"', inline, html)


def package():
    built = DIST / "CartChecker"
    if not (built / "CartChecker.exe").exists():
        sys.exit("dist/CartChecker/CartChecker.exe 가 없어요. 먼저 빌드하세요.")
    out = DIST / NAME
    shutil.rmtree(out, ignore_errors=True)
    shutil.copytree(built, out)
    (out / "사용설명서.html").write_text(manual_html(), encoding="utf-8")
    (out / "처음 읽어 주세요.txt").write_text(README.replace("\n", "\r\n"), encoding="utf-8-sig")
    shutil.copytree(ROOT / "extension", out / "브라우저 연결(확장)")       # 사용자가 엣지·크롬에 설치할 폴더(exe 옆)
    z = DIST / f"{NAME}.zip"
    z.unlink(missing_ok=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(out.rglob("*")):
            zf.write(p, Path(NAME) / p.relative_to(out))
    rel = DIST / f"CartChecker_v{VERSION}.zip"
    shutil.copyfile(z, rel)
    digest = hashlib.sha256(rel.read_bytes()).hexdigest()
    (DIST / "SHA256SUMS.txt").write_text(f"{digest}  {rel.name}\n", encoding="ascii")
    print(f"[완료] {z}  ({z.stat().st_size / 2**20:.0f}MB)  sha256 {digest}")
    return out, z


if __name__ == "__main__":
    if "--no-build" not in sys.argv:
        build()
    package()
