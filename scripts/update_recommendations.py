#!/usr/bin/env python3
"""Fetch public RSS headlines and publish source-linked recommendations."""
import json
import os
import re
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "recommendations.json"
UA = "MyLifeManager-RSS/1.0 (+https://github.com/)"
FEEDS = [
    ("news", "NHKニュース", "https://www.nhk.or.jp/rss/news/cat0.xml"),
    ("news", "NHK政治", "https://www.nhk.or.jp/rss/news/cat4.xml"),
]
SEARCHES = [
    ("news", "日本の重要ニュース", "日本 国内 重要ニュース 政策 選挙 国会"),
    ("disaster", "災害・防災", "日本 地震 災害 防災 避難 注意喚起"),
    ("child3", "3歳の育児", "3歳 育児 遊び 声かけ 生活習慣 ライフハック"),
    ("baby", "0〜1歳の育児", "0歳 赤ちゃん 育児 遊び 発達 安全 ライフハック"),
    ("parenting", "育児の時短アイデア", "育児 家事 時短 子育て アイデア"),
]

def google_news_url(query):
    params = urllib.parse.urlencode({"q": query, "hl": "ja", "gl": "JP", "ceid": "JP:ja"})
    return "https://news.google.com/rss/search?" + params

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=25) as response:
        return response.read()

def text_of(parent, path):
    el = parent.find(path)
    return (el.text or "").strip() if el is not None else ""

def parse_date(value):
    if not value:
        return ""
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat(timespec="minutes")
    except Exception:
        return value

def reason_for(category):
    return {
        "news": "国内の動きを把握するためのニュース候補。最新状況はリンク先で確認してね。",
        "disaster": "防災・災害に関する情報候補。避難判断は自治体・気象庁などの最新公式情報を優先してね。",
        "child3": "3歳ごろの遊び・声かけ・生活習慣に関するアイデア候補。家庭に合うものだけ取り入れてね。",
        "baby": "0〜1歳の育児・発達・安全に関する情報候補。健康上の判断は公的機関や医療専門職に確認してね。",
        "parenting": "毎日の育児や家事を少し楽にする工夫の候補。",
    }.get(category, "参考情報候補。")

def parse_feed(category, label, url):
    root = ET.fromstring(fetch(url))
    items = []
    for item in root.findall(".//item"):
        title = text_of(item, "title")
        link = text_of(item, "link")
        pub = text_of(item, "pubDate")
        source_el = item.find("source")
        source = (source_el.text or "").strip() if source_el is not None else label
        source_url = source_el.attrib.get("url", "") if source_el is not None else ""
        if not title or not link or not link.startswith("http"):
            continue
        items.append({
            "category": category,
            "title": re.sub(r"\s+", " ", title),
            "publisher": source or label,
            "publisherUrl": source_url,
            "publishedAt": parse_date(pub),
            "url": link,
            "reason": reason_for(category),
        })
    return items

def main():
    collected = []
    errors = []
    for category, label, url in FEEDS:
        try:
            collected.extend(parse_feed(category, label, url))
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}")
    now_jst = datetime.now(ZoneInfo("Asia/Tokyo"))
    manual_run = os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch"
    for category, label, query in SEARCHES:
        if not manual_run and category in ("child3", "baby", "parenting") and not (now_jst.hour == 9 and now_jst.weekday() in (0, 2, 4)):
            continue
        try:
            collected.extend(parse_feed(category, label, google_news_url(query)))
        except Exception as exc:
            errors.append(f"{label}: {type(exc).__name__}")
    seen, unique = set(), []
    for item in sorted(collected, key=lambda x: x.get("publishedAt", ""), reverse=True):
        key = re.sub(r"[^一-龯ぁ-んァ-ンa-zA-Z0-9]", "", item["title"]).lower()
        if key not in seen:
            seen.add(key)
            unique.append(item)
    public_interest_terms = ("選挙", "国会", "首相", "内閣", "法案", "政策", "予算", "税", "物価", "年金", "社会保障", "制度", "地震", "津波", "台風", "豪雨", "大雨", "災害", "避難", "警報", "事故", "感染", "医療", "教育", "大規模", "全国")
    unique = [x for x in unique if x["category"] != "news" or any(term in x["title"] for term in public_interest_terms)]
    limits = {"news": 12, "disaster": 8, "child3": 10, "baby": 10, "parenting": 8}
    selected = []
    counts = {key: 0 for key in limits}
    for item in unique:
        cat = item["category"]
        if cat in limits and counts[cat] < limits[cat]:
            selected.append(item)
            counts[cat] += 1
    payload = {
        "updatedAt": datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "timezone": "Asia/Tokyo",
        "sourceNote": "RSSの見出し・配信元・掲載日・リンクのみを表示。記事本文は転載していません。",
        "items": selected,
        "fetchWarnings": errors,
    }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Wrote {len(selected)} items to {OUT}; warnings={len(errors)}")

if __name__ == "__main__":
    main()
