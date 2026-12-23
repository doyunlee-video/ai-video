"""publish.py 로 만든 화면 자료와 작업 파일을 공개 웹사이트(GitHub Pages)에 올린다."""
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SITE = "https://doyunlee-video.github.io/ai-video/"
ALLOWED = re.compile(r"\.gitignore|\.nojekyll|index\.html|icon\.ico|(CLAUDE|UPDATE)\.md|(collect_youtube|publish|upload)\.py|channels\.json|data/models\.json|data/(latest|weeks)\.js|data/history/\d{4}-\d\d-\d\d\.js")
ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}


def git(*args):
    r = subprocess.run(["git", *args], cwd=HERE, env=ENV, capture_output=True, text=True, encoding="utf-8", timeout=90)
    if r.returncode:
        sys.exit(f"웹사이트에 올리지 못함 (git {args[0]}): {r.stderr.strip()[-400:]}")
    return r.stdout


git("add", "-A")
extra = [f for f in git("ls-files").splitlines() if not ALLOWED.fullmatch(f)]
if extra:
    git("reset", "-q")
    sys.exit(f"올리지 않음. 공개하면 안 되는 파일이 있음: {extra}")
if git("status", "--porcelain"):
    date = re.search(r"\d{4}-\d\d-\d\d", (HERE / "data/weeks.js").read_text(encoding="utf-8"))
    git("commit", "-q", "-m", f"자료 업데이트 {date.group() if date else ''}".strip())
git("push", "-q", "origin", "HEAD:main")
print(f"웹사이트에 올림: {SITE} (1~2분 뒤 반영)")
