import argparse
import csv
import json
import math
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "docs" / "소상공인시장진흥공단_상가(상권)정보_안성시_202609.csv"
PREVIEW_PATH = ROOT / "tools" / "places_preview.json"
PICK_PREVIEW_PATH = ROOT / "tools" / "places_pick_preview.json"
SOURCE = "소상공인시장진흥공단 상가(상권)정보 2026-09"

CAFE_SMALL = {"카페", "빵/도넛", "아이스크림/빙수"}  # 디저트도 카페로
FOOD_EXCLUDE_MID = {"주점", "구내식당·뷔페"}  # 술집·구내식당은 제외

# 앱의 카테고리 라벨 (lib/data/models.dart Category.label) · 취향 태그 (tasteOptions)
APP = {
    "cafe": {"category": "카페", "tags": ["카페"]},
    "food": {"category": "식당", "tags": ["맛집"]},
}


def classify(row: dict) -> str | None:
    if row["상권업종대분류명"] != "음식":
        return None
    if row["상권업종소분류명"] in CAFE_SMALL:
        return "cafe"
    if row["상권업종중분류명"].strip() in FOOD_EXCLUDE_MID:
        return None
    return "food"


def to_place(row: dict, kind: str) -> tuple[str, dict]:
    name = row["상호명"].strip()
    branch = row["지점명"].strip()
    if branch and branch not in name:
        name = f"{name} {branch}"
    floor = row["층정보"].strip()
    address = row["도로명주소"].strip() or row["지번주소"].strip()
    if floor:
        address = f"{address} {floor}층"
    doc_id = f"sbiz-{row['상가업소번호']}"
    return doc_id, {
        "name": name,
        "category": APP[kind]["category"],
        "tags": APP[kind]["tags"],
        "description": row["상권업종소분류명"],  # 예: 백반/한정식, 카페
        "address": address,
        "district": row["행정동명"],  # 예: 공도읍
        "latitude": float(row["위도"]),
        "longitude": float(row["경도"]),
        "is_active": True,
        "is_partner": False,
        "source": SOURCE,
        "source_id": row["상가업소번호"],
    }


def load(kinds: set[str], areas: set[str] | None, limit: int | None) -> list[tuple[str, dict]]:
    out = []
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        for row in csv.DictReader(f):
            kind = classify(row)
            if kind not in kinds:
                continue
            if areas and row["행정동명"] not in areas:
                continue
            if not row["위도"] or not row["경도"]:
                continue
            out.append(to_place(row, kind))
            if limit and len(out) >= limit:
                break
    return out


# ───────── 1차 선별 (--pick) ─────────

PICK_EXCLUDE_SMALL = {"떡/한과", "구내식당", "뷔페"}  # 여행 식당·카페로 보기 어려운 업종
PICK_EXCLUDE_NAME = ("구내식당", "급식", "식자재", "푸드뱅크", "도매", "케이터링", "공장")
ANSEONG_BOX = (36.85, 37.20, 127.05, 127.60)  # 위도·경도 범위 (안성시를 넉넉히 감싸는 상자)
MIN_PER_AREA = {"food": 3, "cafe": 1}


def _norm(s: str) -> str:
    s = re.sub(r"\(주\)|주식회사|\(유\)", "", s)
    return re.sub(r"[\s·.,()\[\]-]", "", s).lower()


def _valid(row: dict) -> bool:
    name = row["상호명"].strip()
    address = row["도로명주소"].strip() or row["지번주소"].strip()
    if len(_norm(name)) < 2 or not address:
        return False
    try:
        lat, lon = float(row["위도"]), float(row["경도"])
    except ValueError:
        return False
    la0, la1, lo0, lo1 = ANSEONG_BOX
    if not (la0 <= lat <= la1 and lo0 <= lon <= lo1):
        return False
    if row["상권업종소분류명"] in PICK_EXCLUDE_SMALL:
        return False
    return not any(w in name for w in PICK_EXCLUDE_NAME)


def _allocate(avail: dict[str, int], total: int, floor: int) -> dict[str, int]:
    """지역별 개수: 제곱근 비율 + 최소 개수, 가게 수를 넘지 않게, 남는 건 큰 나머지 순으로."""
    if avail:
        floor = min(floor, total // len(avail))  # 최소 개수 합이 총 개수를 넘지 않게
    alloc = {a: min(floor, n) for a, n in avail.items()}
    left = total - sum(alloc.values())
    while left > 0:
        room = {a: avail[a] - alloc[a] for a in avail if avail[a] > alloc[a]}
        if not room:
            break
        w = {a: math.sqrt(avail[a]) for a in room}
        wsum = sum(w.values())
        share = {a: left * w[a] / wsum for a in room}
        add = {a: min(room[a], int(share[a])) for a in room}
        if sum(add.values()) == 0:  # 남은 몇 개: 나머지가 큰 지역부터 1개씩
            for a in sorted(room, key=lambda a: share[a] - int(share[a]), reverse=True)[:left]:
                add[a] = 1
        for a, k in add.items():
            alloc[a] += k
        left = total - sum(alloc.values())
    return alloc


def _pick_in_area(cands: list[dict], k: int, rnd: random.Random) -> list[dict]:
    """업종이 섞이게 k곳: 업종 묶음을 (남은 수의 제곱근) 가중치로 번갈아 뽑아요."""
    groups: dict[str, list[dict]] = {}
    for r in cands:
        groups.setdefault(r["상권업종소분류명"], []).append(r)
    for g in groups.values():
        rnd.shuffle(g)
    out = []
    while len(out) < k and groups:
        keys = sorted(groups)
        g = rnd.choices(keys, weights=[math.sqrt(len(groups[x])) for x in keys])[0]
        out.append(groups[g].pop())
        if not groups[g]:
            del groups[g]
    return out


def pick(targets: dict[str, int], seed: int) -> tuple[list[tuple[str, dict]], dict]:
    rnd = random.Random(seed)
    seen_addr: set[tuple[str, str]] = set()
    seen_brand: set[tuple[str, str, str]] = set()
    pool: dict[str, dict[str, list[dict]]] = {k: {} for k in targets}
    dropped = {"업종·상호·주소·좌표": 0, "중복(상호+주소)": 0, "같은 지역 같은 상호": 0}
    with open(CSV_PATH, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    rnd.shuffle(rows)  # CSV 순서에 기대지 않게
    for row in rows:
        kind = classify(row)
        if kind not in targets:
            continue
        if not _valid(row):
            dropped["업종·상호·주소·좌표"] += 1
            continue
        name = _norm(row["상호명"])
        addr = _norm(row["도로명주소"] or row["지번주소"])
        if (name, addr) in seen_addr:
            dropped["중복(상호+주소)"] += 1
            continue
        seen_addr.add((name, addr))
        area = row["행정동명"]
        if (kind, area, name) in seen_brand:
            dropped["같은 지역 같은 상호"] += 1
            continue
        seen_brand.add((kind, area, name))
        pool[kind].setdefault(area, []).append(row)

    places, table = [], {}
    for kind, total in targets.items():
        avail = {a: len(v) for a, v in pool[kind].items()}
        alloc = _allocate(avail, total, MIN_PER_AREA.get(kind, 0))
        for area in sorted(alloc):
            chosen = _pick_in_area(pool[kind][area], alloc[area], rnd)
            places += [to_place(r, kind) for r in chosen]
            cat = APP[kind]["category"]
            t = table.setdefault(area, {"후보": {}})
            t[cat] = len(chosen)
            t["후보"][cat] = avail[area]
    sub: dict[str, int] = {}
    for _, p in places:
        sub[p["description"]] = sub.get(p["description"], 0) + 1
    summary = {
        "합계": len(places),
        "카테고리별": {
            APP[k]["category"]: sum(1 for _, p in places if p["category"] == APP[k]["category"])
            for k in targets
        },
        "지역별": table,
        "업종별": dict(sorted(sub.items(), key=lambda x: -x[1])),
        "제외": dropped,
        "seed": seed,
    }
    return places, summary


def print_summary(s: dict) -> None:
    cats = list(s["카테고리별"])
    print(f"1차 선별: {s['합계']}곳 {s['카테고리별']}  (seed {s['seed']})")
    print("지역".ljust(8) + "".join(c.rjust(6) for c in cats) + "   (후보 수)")
    order = sorted(s["지역별"].items(), key=lambda x: -sum(x[1].get(c, 0) for c in cats))
    for area, v in order:
        print(area.ljust(8) + "".join(str(v.get(c, 0)).rjust(8) for c in cats)
              + "   (" + ", ".join(f"{c} {v['후보'].get(c, 0)}" for c in cats) + ")")
    print("제외:", s["제외"])
    top = list(s["업종별"].items())[:10]
    print("업종 상위:", ", ".join(f"{k} {n}" for k, n in top))


def upload(places: list[tuple[str, dict]], cred_path: str | None, project: str) -> None:
    import firebase_admin
    from firebase_admin import credentials, firestore

    cred = credentials.Certificate(cred_path) if cred_path else credentials.ApplicationDefault()
    firebase_admin.initialize_app(cred, {"projectId": project})
    db = firestore.client()
    col = db.collection("places")
    batch, n = db.batch(), 0
    for doc_id, data in places:
        batch.set(col.document(doc_id), data, merge=True)
        n += 1
        if n % 400 == 0:  # Firestore 배치는 최대 500건
            batch.commit()
            batch = db.batch()
            print(f"  {n}/{len(places)} 저장")
    batch.commit()
    print(f"완료: {n}곳을 Firestore places에 저장했어요 (프로젝트 {project})")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="안성시 상가 CSV → Firestore places (카페·식당)")
    ap.add_argument("--only", default="cafe,food", help="cafe,food 중 쉼표로")
    ap.add_argument("--area", help="행정동 이름 (쉼표로 여러 개)")
    ap.add_argument("--limit", type=int, help="앞에서 N곳만")
    ap.add_argument("--upload", action="store_true", help="실제로 Firestore에 저장")
    ap.add_argument("--cred", help="서비스 계정 키 json 경로 (없으면 GOOGLE_APPLICATION_CREDENTIALS)")
    ap.add_argument("--project", default="sinna-anseong-app")
    ap.add_argument("--pick", action="store_true", help="1차 선별 (지역 균형 · 중복 제외)")
    ap.add_argument("--food", type=int, default=70, help="--pick 식당 개수")
    ap.add_argument("--cafe", type=int, default=30, help="--pick 카페·디저트 개수")
    ap.add_argument("--seed", type=int, default=2026, help="--pick 같은 값이면 같은 결과")
    a = ap.parse_args()

    if a.pick:
        targets = {k: v for k, v in {"food": a.food, "cafe": a.cafe}.items() if v > 0}
        places, summary = pick(targets, a.seed)
        print_summary(summary)
        if not a.upload:
            PICK_PREVIEW_PATH.write_text(
                json.dumps({"summary": summary, "places": [{"id": i, **p} for i, p in places]},
                           ensure_ascii=False, indent=1),
                encoding="utf-8",
            )
            print(f"미리보기만 만들었어요 → {PICK_PREVIEW_PATH.relative_to(ROOT)} (Firestore에는 안 씀)")
            print("실제로 넣으려면: --pick --upload --cred 서비스계정키.json")
            return
        upload(places, a.cred, a.project)
        return

    kinds = {k.strip() for k in a.only.split(",") if k.strip()}
    areas = {x.strip() for x in a.area.split(",")} if a.area else None
    places = load(kinds, areas, a.limit)

    counts: dict[str, int] = {}
    for _, p in places:
        counts[p["category"]] = counts.get(p["category"], 0) + 1
    print(f"대상: {len(places)}곳 {counts}")

    if not a.upload:
        PREVIEW_PATH.write_text(
            json.dumps([{"id": i, **p} for i, p in places], ensure_ascii=False, indent=1),
            encoding="utf-8",
        )
        print(f"미리보기만 만들었어요 → {PREVIEW_PATH.relative_to(ROOT)} (Firestore에는 안 씀)")
        print("실제로 넣으려면: --upload --cred 서비스계정키.json")
        return
    upload(places, a.cred, a.project)


if __name__ == "__main__":
    main()