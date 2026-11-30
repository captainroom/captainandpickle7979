#!/usr/bin/env python3
"""체험단 현황 시트 → index.html 저장본(TAM_SEED_RAW · TAM_SEED_AT) 자동 갱신

흐름
  1) 공용 구글 시트 '체험단 현황' 탭(gid=401754398)을 CSV로 내려받는다.
  2) 검증: 헤더 포함 20행 이상 · 모든 행 17열 · 머리글 확인.
  3) 개인 항목('[기타]소개팅' / 캠페인 337569) 행은 저장본에 넣지 않는다.
  4) index.html 의 TAM_SEED_RAW 배열과 TAM_SEED_AT(KST 'YYYY-MM-DD HH:MM')을 갱신한다.
     내용이 지금 저장본과 같으면 파일을 건드리지 않는다(불필요한 커밋 방지).

종료 코드
  0  갱신 완료 또는 변경 없음
  1  시트를 못 받았거나 검증에 실패(이때는 파일을 그대로 둔다)
"""
import csv
import io
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

SHEET_ID = "1sY9ijYn6q6hOWuFTCDpFpARRmkmw-v8JthVF_tVtzog"
GID = "401754398"
CSV_URL = f"https://docs.google.com/spreadsheets/d/{SHEET_ID}/export?format=csv&gid={GID}"
INDEX_PATH = "index.html"

KST = timezone(timedelta(hours=9))
EXPECT_COLS = 17
MIN_ROWS_WITH_HEADER = 20          # 머리글 1줄 + 데이터 19줄 이상
HEADER_MUST_HAVE = "캠페인명"
HIDE_NAME = "소개팅"                # '[기타]소개팅' — 캡틴 지시로 저장본에서 제외
HIDE_CAMP = "337569"               # 포포몬 캠페인 번호(링크로도 걸러냄)

AT_RE = re.compile(r"(var TAM_SEED_AT = ')[^']*(';)")
RAW_RE = re.compile(r"(var TAM_SEED_RAW = \[\n)(.*?)(\n\];)", re.S)


def log(msg):
    print(msg, flush=True)


def fail(msg):
    log("실패: " + msg)
    sys.exit(1)


def fetch_csv(url, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "captain-office-sheet-sync/1.0 (+https://captainroom.github.io/captainandpickle7979/)",
                    "Accept": "text/csv,*/*",
                },
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                status = resp.status
                data = resp.read()
            if status == 200 and data.strip():
                return data.decode("utf-8-sig")
            last = f"HTTP {status} · {len(data)}바이트"
        except (urllib.error.URLError, urllib.error.HTTPError, OSError) as e:
            last = repr(e)
        if i < tries - 1:
            time.sleep(5 * pow(2, i))
    fail(f"시트 CSV를 내려받지 못했습니다 ({last})")


def is_hidden(row):
    name = row[3] if len(row) > 3 else ""
    if HIDE_NAME in name:
        return True
    joined = " ".join(row)
    return HIDE_CAMP in joined


def load_rows(text):
    """CSV 문자열 → 검증된 17열 행 목록(머리글 제외, 개인 항목 제외)."""
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error as e:
        fail(f"CSV를 읽지 못했습니다: {e}")
    rows = [r for r in rows if any(c.strip() for c in r)]  # 빈 줄 제거
    if len(rows) < MIN_ROWS_WITH_HEADER:
        fail(f"행이 너무 적습니다: 머리글 포함 {len(rows)}행 (최소 {MIN_ROWS_WITH_HEADER}행 필요)")

    header = [c.strip() for c in rows[0]]
    if len(header) != EXPECT_COLS:
        fail(f"머리글이 {len(header)}열입니다 ({EXPECT_COLS}열이어야 함): {header}")
    if HEADER_MUST_HAVE not in header:
        fail(f"머리글에 '{HEADER_MUST_HAVE}' 칸이 없습니다: {header}")

    body = []
    skipped = 0
    for n, r in enumerate(rows[1:], start=2):
        if len(r) != EXPECT_COLS:
            fail(f"{n}번째 줄이 {len(r)}열입니다 ({EXPECT_COLS}열이어야 함): {r[:4]}")
        row = [c.strip() for c in r]
        if is_hidden(row):
            skipped += 1
            continue
        body.append(row)

    if len(body) < MIN_ROWS_WITH_HEADER - 1:
        fail(f"공개할 행이 너무 적습니다: {len(body)}행 (개인 항목 {skipped}행 제외)")
    if not any(row[3] for row in body):
        fail("캠페인명(D열)이 채워진 행이 없습니다")
    log(f"시트 {len(rows) - 1}행 확인 · 개인 항목 {skipped}행 제외 · 저장본 {len(body)}행 × {EXPECT_COLS}열")
    return body


def render_block(rows):
    """TAM_SEED_RAW 배열 본문 — index.html 의 기존 모양(두 칸 들여쓰기, ', ' 구분)과 같게."""
    return ",\n".join("  " + json.dumps(r, ensure_ascii=False) for r in rows)


def main():
    if not os.path.exists(INDEX_PATH):
        fail(f"{INDEX_PATH} 가 없습니다 (저장소 루트에서 실행해야 합니다)")

    text = fetch_csv(CSV_URL)
    rows = load_rows(text)
    block = render_block(rows)
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M")

    src = open(INDEX_PATH, encoding="utf-8").read()
    at_m = AT_RE.search(src)
    raw_m = RAW_RE.search(src)
    if not at_m or not raw_m:
        fail("index.html 에서 TAM_SEED_AT / TAM_SEED_RAW 를 찾지 못했습니다")

    cur_at = at_m.group(0)
    cur_block = raw_m.group(2)
    new_at = f"{at_m.group(1)}{now}{at_m.group(2)}"

    out = os.environ.get("GITHUB_OUTPUT")
    if block == cur_block:
        log(f"변경 없음 · 시트 {len(rows)}행이 저장본과 같습니다 (저장본 기준 {cur_at.split(chr(39))[1]})")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write("changed=false\n")
        return

    old_n = cur_block.count("\n") + 1 if cur_block.strip() else 0
    src = src[: raw_m.start(2)] + block + src[raw_m.end(2):]
    src = AT_RE.sub(new_at, src, count=1)
    with open(INDEX_PATH, "w", encoding="utf-8") as f:
        f.write(src)

    msg = f"캡틴 오피스: 체험단 현황 시트 자동 백업({len(rows)}건×{EXPECT_COLS}열) · {now} KST 기준"
    log(f"갱신 완료 · 저장본 {old_n}행 → {len(rows)}행 · {now} KST")
    if out:
        with open(out, "a", encoding="utf-8") as f:
            f.write("changed=true\n")
            f.write("message=" + msg + "\n")
            f.write("rows=" + str(len(rows)) + "\n")


if __name__ == "__main__":
    main()
