"""유튜브에서 최근 한 달 AI 영상 모델 영상을 찾아 자막까지 raw/youtube.json 에 저장한다.
사용법: python collect_youtube.py ["추가 검색어" ...]"""
import json, re, shutil, subprocess, sys, tempfile, urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
USED = set()
# (지역, 검색어). 지역마다 번갈아 뽑아 한 언어에 쏠리지 않게 한다
QUERIES = [("한국", "AI 영상 모델 비교"), ("한국", "AI 영상 신모델 출시"),
           ("영어권", "AI video model comparison"), ("영어권", "new AI video model review"),
           ("일본", "動画生成AI 比較 Seedance Kling"), ("일본", "AI動画生成 最新モデル 検証"),
           ("중화권", "AI视频模型 实测 对比 可灵 Seedance"), ("중화권", "AI影片生成 實測 比較"),
           ("스페인어권", "comparativa IA video Seedance Kling"),
           ("프랑스", "meilleure IA vidéo comparatif Seedance Kling"),
           ("포르투갈어권", "melhor IA de vídeo comparação Seedance Kling")] + [("추가", q) for q in sys.argv[1:]]
MAX_TRANSCRIPTS = 26  # 광고로 빠지는 영상이 많아 넉넉히 확인한다
MAX_PER_CHANNEL = 2
MAX_CHARS = 9000
FEATURED_CHARS = 16000
WORKERS = 10
RELEVANT = re.compile(r"video|vídeo|vidéo|動画|视频|視頻|影片|可灵|可靈|영상|비디오|kling|클링|seedance|시댄스|veo|runway|muse|magi|happywan|해피완|"
                      r"마기|뮤즈|비두|vidu|그록|grok|픽스버스|미니맥스|하이루오|제미나이|런웨이|루마|플럭스|pixverse|hailuo|minimax|\bwan\b|ltx|luma|omni|flux", re.I)
COMPARE = re.compile(r"\bvs\b|compar|review|tested|best|비교|리뷰|총정리|출시|신모델|比較|比较|对比|對比|实测|實測|検証|レビュー|mejor|melhor|meilleur", re.I)


# 광고로 보는 표시: 협찬 문구, 할인 코드, 추천(제휴) 링크. 직접 만든 강의나 프롬프트 링크는 광고로 보지 않는다
AD = re.compile(r"sponsored by|sponsor of|is sponsoring|our sponsor|today.s sponsor|thanks? .{0,40}for sponsoring|paid (promotion|partnership)|"
                r"affiliate|promo ?code|discount code|coupon|gift_?75|\d+ ?% ?(off|オフ|割引|할인|de desc|折)|partner\b|"
                r"[?&](ref|via|fpr|aff|aid|fp_sid|utm_campaign|utm_source|artlist_aid)=|higgsfield\.ai/(ab|s)/|"
                r"협찬|유료 ?광고|제휴|파트너스|할인 ?코드|프로모션 ?코드|할인 ?링크|추천인|쿠폰|제작 ?지원|"
                r"プロモーション|提供[:：]|招待コード|クーポン|アフィリエイト|#PR\b|割引|优惠码|優惠碼|折扣|赞助|贊助|業配|"
                r"cupom|parceria|patrocin|cup[oó]n|c[oó]digo de desc|code promo|partenariat|sponsoris", re.I)
NOT_SPONSORED = re.compile(r"not sponsored|협찬(이|을|은)? ?(아닙|아니|받지 않)|광고(가|는)? ?아닙|내돈내산", re.I)


def ytdlp(*args, timeout=180):
    exe = shutil.which("yt-dlp")
    if not exe:
        sys.exit("yt-dlp 를 찾을 수 없습니다.")
    try:
        r = subprocess.run([exe, "--no-update", "--ignore-errors", "--no-warnings", *args],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=timeout)
        return r.stdout, r.stderr
    except subprocess.TimeoutExpired:
        return "", "timeout"


def listing(url, limit):
    out, _ = ytdlp("--flat-playlist", "--playlist-end", str(limit), "-j", url)
    for line in out.splitlines():
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if d.get("id") and len(d["id"]) == 11:
            yield {"id": d["id"], "title": d.get("title") or "", "channel": d.get("channel"),
                   "views": d.get("view_count") or 0, "url": "https://www.youtube.com/watch?v=" + d["id"]}


def channel_videos(c):
    """channels.json 의 채널에서 아직 앱에 쓰지 않은 최신 영상 (채널 목록은 최신순)"""
    vids = [v for v in listing(f"https://www.youtube.com/channel/{c['id']}/videos", 12)
            if v["id"] not in USED and RELEVANT.search(v["title"])]
    if not c.get("featured"):
        vids.sort(key=lambda v: not COMPARE.search(v["title"]))  # 비교·리뷰 영상 먼저
    for v in vids:
        v["channel"], v["featured"], v["region"] = c["name"], bool(c.get("featured")), c["region"]
    return vids[:6 if c.get("featured") else 2 if c["region"] == "한국" else 1]


def search(q):
    # sp=EgQIBBAB : 최근 한 달 + 동영상만
    url = "https://www.youtube.com/results?search_query=" + urllib.parse.quote(q) + "&sp=EgQIBBAB"
    return listing(url, 12)


def shorten(text, n):
    return text if len(text) <= n else text[:n // 2] + " […중략…] " + text[-n // 2:]


def subtitles(vid, langs):
    with tempfile.TemporaryDirectory() as t:
        out, err = ytdlp("--skip-download", "--no-simulate", "--write-subs", "--write-auto-subs",
                         "--sub-langs", langs, "--sub-format", "json3",
                         "--print", "%(upload_date)s", "--print", "DESC=%(description)j", "-o", t + "/%(id)s.%(ext)s",
                         "https://www.youtube.com/watch?v=" + vid, timeout=60)
        date = next((l for l in out.splitlines() if re.fullmatch(r"\d{8}", l)), None)
        try:
            desc = next((json.loads(l[5:]) or "" for l in out.splitlines() if l.startswith("DESC=")), None)
        except ValueError:
            desc = None
        for f in sorted(Path(t).glob("*.json3"), key=lambda p: not re.search(r"\.(ko|en)", p.name)):
            data = json.loads(f.read_text(encoding="utf-8"))
            text = "".join(s.get("utf8", "") for e in data.get("events", []) for s in e.get("segs", []))
            text = re.sub(r"\s+", " ", text).strip()
            if text:
                return date, text, "", desc
        # 원인을 알 수 있게 ERROR 줄의 앞부분을 남긴다
        why = next((l for l in err.splitlines() if l.startswith("ERROR")), err.strip()[-200:])
        return date, "", why[:200], desc


def transcript(vid):
    """말한 언어 그대로의 자막을 먼저 받고, 없으면 올린이가 단 자막을 받는다"""
    first = subtitles(vid, "ko-orig,en-orig,ja-orig,zh.*-orig,es-orig,fr-orig,pt-orig")
    if first[1]:
        return first
    second = subtitles(vid, "ko,en,ja,zh,zh-Hans,zh-Hant,zh-TW")
    return second[0] or first[0], second[1], second[2] or first[2], second[3] if first[3] is None else first[3]


CHANNELS = json.loads((ROOT / "channels.json").read_text(encoding="utf-8"))
try:
    USED = set(re.findall(r"watch\?v=([\w-]{11})", (ROOT / "data" / "models.json").read_text(encoding="utf-8")))
except OSError:
    USED = set()
found, picked = {}, []
with ThreadPoolExecutor(WORKERS) as ex:
    searches = [ex.submit(lambda q=q: list(search(q))) for _, q in QUERIES]
    for c, vids in zip(CHANNELS, ex.map(channel_videos, CHANNELS)):
        if not vids:
            print(f"{c['name']}: 새 영상 없음 또는 조회 실패")
        for v in vids:
            found[v["id"]] = v
            picked.append(v)
    for (region, _), job in zip(QUERIES, searches):
        for v in job.result():
            if RELEVANT.search(v["title"]):
                found.setdefault(v["id"], {**v, "region": region})
# 비교·리뷰 영상을 먼저, 그 안에서는 조회수 순. 지역별로 하나씩 돌아가며 고른다
videos = sorted(found.values(), key=lambda v: (not COMPARE.search(v["title"]), -v["views"]))
per_channel = {v["channel"]: MAX_PER_CHANNEL for v in picked}
queues = {r: [v for v in videos if v["region"] == r and v not in picked and v["id"] not in USED]
          for r in dict.fromkeys(r for r, _ in QUERIES)}
limit = len(picked) + MAX_TRANSCRIPTS
while any(queues.values()) and len(picked) < limit:
    for q in queues.values():
        while q:
            v = q.pop(0)
            if per_channel.get(v["channel"], 0) < MAX_PER_CHANNEL:
                per_channel[v["channel"]] = per_channel.get(v["channel"], 0) + 1
                picked.append(v)
                break
        if len(picked) >= limit:
            break
with ThreadPoolExecutor(WORKERS) as ex:
    for v, (date, text, err, desc) in zip(picked, ex.map(lambda v: transcript(v["id"]), picked)):
        v["date"] = date
        if err:
            v["error"] = err
        hit = AD.search((desc or "") + "\n" + text)
        if desc is None:
            v["adCheck"] = "설명란 확인 못함"
        if hit:
            v["ad"] = hit.group(0)
            if NOT_SPONSORED.search(desc or ""):
                v["ad"] += " (협찬은 아니라고 밝힘)"
            elif not v.get("featured"):
                continue  # 광고 영상은 자막을 넘기지 않는다
        # 긴 자막은 앞부분과 결론이 있는 뒷부분을 남긴다
        v["transcript"] = shorten(text, FEATURED_CHARS if v.get("featured") else MAX_CHARS)
raw = ROOT / "raw"
raw.mkdir(exist_ok=True)
(raw / "youtube.json").write_text(json.dumps(
    {"collectedAt": datetime.now().isoformat(timespec="seconds"), "videos": videos},
    ensure_ascii=False, indent=1), encoding="utf-8")
print(f"영상 {len(videos)}개, 자막 {sum(bool(v.get('transcript')) for v in videos)}개, "
      f"광고로 제외 {sum('ad' in v and 'transcript' not in v for v in videos)}개, "
      f"유튜브가 막음 {sum('not a bot' in v.get('error', '') for v in videos)}개")
