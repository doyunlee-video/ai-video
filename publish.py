"""data/models.json 을 검사한 뒤 화면용 파일로 발행한다. 문제가 있으면 기존 화면을 그대로 둔다.
사용법: python publish.py"""
import json, os, re, sys
from datetime import date
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data"
STATUS = {"new", "current", "preview", "fading", "retired"}
PROBLEMS = {"face", "consistency", "motion", "quality", "audio", "price", "limit"}
SCORES = PROBLEMS - {"limit"}  # 지표 6개
SOURCE_TYPES = {"youtube", "instagram", "web", "official"}  # 판매 사이트 글(vendor)은 받지 않는다


def check(d):
    errs = []
    need = lambda ok, msg: ok or errs.append(msg)
    try:
        date.fromisoformat(d["updatedAt"])
    except (KeyError, TypeError, ValueError):
        errs.append("updatedAt 은 YYYY-MM-DD 여야 함")
    src = d.get("sources", {})
    for k, s in src.items():
        need(re.match(r"https://", s.get("url", "")), f"출처 {k}: https 주소가 아님")
        need(s.get("title"), f"출처 {k}: 제목 없음")
        need(s.get("type") in SOURCE_TYPES, f"출처 {k}: type 오류")
        need(not s.get("promo"), f"출처 {k}: 광고·협찬은 근거로 쓸 수 없음")

    def points(where, items, minimum=1):
        need(isinstance(items, list) and len(items) >= minimum, f"{where}: 항목 부족")
        for p in items or []:
            need(p.get("t"), f"{where}: 빈 문장")
            need(p.get("s"), f"{where}: 출처 없는 문장 - {p.get('t')}")
            for k in p.get("s", []):
                need(k in src, f"{where}: 없는 출처 {k}")

    ids = [m.get("id") for m in d.get("models", [])]
    need(len(ids) >= 5, "모델이 5개 미만")
    need(len(ids) == len(set(ids)), "모델 id 중복")
    for m in d.get("models", []):
        n = m.get("name") or m.get("id")
        for f in ("id", "name", "ko", "maker", "bestFor", "released", "length", "resolution", "audio", "price"):
            need(isinstance(m.get(f), str) and m[f], f"{n}: {f} 없음")
        need(m.get("status") in STATUS, f"{n}: status 오류")
        points(f"{n} 장점", m.get("strengths"), 0)
        points(f"{n} 단점", m.get("weaknesses"))
        for p in m.get("weaknesses") or []:
            need(p.get("c") in PROBLEMS, f"{n} 단점: 문제 종류(c) 오류 - {p.get('t')}")
        scores = m.get("scores")
        need(isinstance(scores, dict), f"{n}: scores 없음 (근거가 없으면 빈 {{}})")
        for c, p in (scores or {}).items():
            need(c in SCORES, f"{n} 지표: 종류 오류 - {c}")
            need(type(p.get("v")) is int and 1 <= p["v"] <= 5, f"{n} 지표 {c}: 점수는 1~5 정수")
            points(f"{n} 지표 {c}", [p])
    points("이번 주 소식", d.get("news"))
    for n in d.get("news", []):
        need(n.get("model") in (None, *ids), f"소식: 없는 모델 {n.get('model')}")
    need(d.get("uses"), "용도별 추천 없음")
    for u in d.get("uses", []):
        need(u.get("label") and u.get("picks"), "용도: 이름 또는 추천 없음")
        for p in u.get("picks", []):
            need(p.get("model") in ids, f"용도 {u.get('label')}: 없는 모델 {p.get('model')}")
            need(p.get("why"), f"용도 {u.get('label')}: 이유 없음")
    live = {m.get("id") for m in d.get("models", []) if m.get("status") != "retired"}
    solves = d.get("solves") or {}
    need(set(solves) == PROBLEMS, "solves: 문제 종류 7개가 모두 있어야 함")
    for c, picks in solves.items():
        points(f"문제별 추천 {c}", picks)
        for p in picks:
            need(p.get("model") in live, f"문제별 추천 {c}: 없거나 종료된 모델 {p.get('model')}")
    return errs


def write(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def main():
    try:
        d = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
        errs = check(d)
    except (OSError, ValueError, AttributeError, TypeError) as e:
        errs = [f"models.json 을 읽을 수 없음: {e}"]
    if errs:
        print("발행하지 않음. 고칠 것:\n- " + "\n- ".join(errs))
        sys.exit(1)
    js = "window.RADAR=" + json.dumps(d, ensure_ascii=False) + ";\n"
    hist = DATA / "history"
    hist.mkdir(exist_ok=True)
    write(hist / f"{d['updatedAt']}.js", js)
    days = sorted((p.stem for p in hist.glob("????-??-??.js")), reverse=True)
    write(DATA / "weeks.js", "window.RADAR_WEEKS=" + json.dumps(days) + ";\n")
    write(DATA / "latest.js", js)
    print(f"발행 완료: {d['updatedAt']}, 모델 {len(d['models'])}개, 출처 {len(d['sources'])}개")


if __name__ == "__main__":
    main()
