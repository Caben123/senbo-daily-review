#!/usr/bin/env python3
"""
每日 A 股复盘与 Telegram 研报自动抓取 + Gemini AI 分析脚本
纯 Python 标准库实现，零第三方依赖。
"""

import base64
import datetime
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from config import (
    AD_KEYWORDS,
    DEFAULT_GEMINI_MODEL,
    GEMINI_FALLBACK_MODELS,
    MA10_MATRIX_DAYS,
    MAX_IMAGES_FOR_AI,
    TELEGRAM_CHANNELS,
    TELEGRAM_LOOKBACK_HOURS,
    THS_INDICES,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "public" / "data"
CST = datetime.timezone(datetime.timedelta(hours=8))

DEFAULT_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    )
}


def load_dotenv() -> None:
    """极简 .env 加载器（不覆盖已有环境变量）"""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def http_get(url: str, headers: dict | None = None, timeout: int = 15) -> bytes:
    req_headers = dict(DEFAULT_HEADERS)
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post_json(url: str, payload: dict, timeout: int = 90) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "User-Agent": DEFAULT_HEADERS["User-Agent"],
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ---------------------------------------------------------------------------
# 1. 同花顺核心指数（全A、昨日成交前十、同花顺热股、最近多板）+ 10日线矩阵
# ---------------------------------------------------------------------------
WEEKDAY_CN = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def format_cn_date(yyyymmdd: str) -> str:
    dt = datetime.datetime.strptime(yyyymmdd, "%Y%m%d")
    return f"{dt.strftime('%Y-%m-%d')} {WEEKDAY_CN[dt.weekday()]}"


def fetch_ths_indices() -> tuple[list[dict], dict]:
    results = []
    # code -> {yyyymmdd: {close, ma10, above_ma10, diff_pct}}
    per_index_daily: dict[str, dict[str, dict]] = {}
    all_dates: set[str] = set()

    for idx_pos, item in enumerate(THS_INDICES):
        if idx_pos > 0:
            time.sleep(0.3)
        code = item["code"]
        url = f"https://d.10jqka.com.cn/v6/line/bk_{code}/01/last.js"
        last_err = None
        payload = None
        for attempt in range(3):
            try:
                raw = http_get(url, headers={"Referer": "http://q.10jqka.com.cn/"}).decode(
                    "utf-8", errors="ignore"
                )
                m = re.search(r"\((\{.*\})\)\s*;?\s*$", raw, re.S)
                if not m:
                    raise ValueError("JSONP 解析失败")
                payload = json.loads(m.group(1))
                break
            except Exception as exc:
                last_err = exc
                time.sleep(0.8 * (attempt + 1))

        if not payload:
            print(f"[警告] 获取同花顺指数 {code} 失败: {last_err}", file=sys.stderr)
            results.append(
                {
                    "code": code,
                    "name": item["name"],
                    "short": item.get("short", item["name"]),
                    "desc": item["desc"],
                    "error": str(last_err),
                }
            )
            continue

        rows = [r for r in payload.get("data", "").split(";") if r.strip()]
        parsed = []
        for row in rows[-(MA10_MATRIX_DAYS + 15) :]:
            parts = row.split(",")
            if len(parts) < 7 or not parts[4].strip():
                continue
            try:
                close_v = float(parts[4])
                open_v = float(parts[1]) if parts[1].strip() else close_v
                high_v = float(parts[2]) if parts[2].strip() else close_v
                low_v = float(parts[3]) if parts[3].strip() else close_v
                vol_v = float(parts[5]) if parts[5].strip() else 0.0
                amt_v = float(parts[6]) if parts[6].strip() else 0.0
            except ValueError:
                continue
            parsed.append(
                {
                    "date": parts[0],
                    "open": open_v,
                    "high": high_v,
                    "low": low_v,
                    "close": close_v,
                    "volume": vol_v,
                    "amount": amt_v,
                }
            )

        if not parsed:
            results.append(
                {
                    "code": code,
                    "name": item["name"],
                    "short": item.get("short", item["name"]),
                    "desc": item["desc"],
                    "error": "K线数据为空",
                }
            )
            continue

        daily_map: dict[str, dict] = {}
        for i in range(len(parsed)):
            if i < 9:
                continue
            ma10 = sum(p["close"] for p in parsed[i - 9 : i + 1]) / 10.0
            close_v = parsed[i]["close"]
            diff_pct = round((close_v - ma10) / ma10 * 100, 2) if ma10 else 0.0
            d_str = parsed[i]["date"]
            daily_map[d_str] = {
                "close": round(close_v, 2),
                "ma10": round(ma10, 2),
                "above_ma10": close_v >= ma10,
                "diff_pct": diff_pct,
            }
            all_dates.add(d_str)

        per_index_daily[code] = daily_map

        latest = parsed[-1]
        latest_ma = daily_map.get(latest["date"], {})
        prev_close = parsed[-2]["close"] if len(parsed) >= 2 else latest["open"]
        change_pct = (
            round((latest["close"] - prev_close) / prev_close * 100, 2)
            if prev_close
            else 0.0
        )
        above = latest_ma.get("above_ma10")
        ma10_val = latest_ma.get("ma10")
        results.append(
            {
                "code": code,
                "name": item["name"],
                "short": item.get("short", item["name"]),
                "desc": item["desc"],
                "trade_date": latest["date"],
                "close": round(latest["close"], 2),
                "change_pct": change_pct,
                "ma10": ma10_val,
                "above_ma10": above,
                "ma10_diff_pct": latest_ma.get("diff_pct"),
                "amount_yi": round(latest["amount"] / 1e8, 1),
                "sparkline": [round(p["close"], 2) for p in parsed[-20:]],
            }
        )
        flag_str = "站上10日线" if above else "跌破10日线"
        print(
            f"[同花顺指数] {item['name']}({code}): {latest['close']:.2f} ({change_pct:+.2f}%) | MA10={ma10_val} ({flag_str})"
        )

    # 组装最近 MA10_MATRIX_DAYS 个交易日的 10 日线状态矩阵（按日期从旧到新，与参考图一致）
    sorted_dates = sorted(all_dates)[-MA10_MATRIX_DAYS:]
    matrix_rows = []
    for d_str in sorted_dates:
        cells = {}
        for item in THS_INDICES:
            code = item["code"]
            cells[code] = per_index_daily.get(code, {}).get(d_str)
        matrix_rows.append(
            {
                "date": d_str,
                "label": format_cn_date(d_str),
                "cells": cells,
            }
        )

    ma10_matrix = {
        "columns": [
            {"code": item["code"], "name": item.get("short", item["name"])}
            for item in THS_INDICES
        ],
        "rows": matrix_rows,
    }
    return results, ma10_matrix


# ---------------------------------------------------------------------------
# 2. 同花顺热股榜
# ---------------------------------------------------------------------------
def fetch_ths_hot_stocks(limit: int = 20) -> list[dict]:
    url = (
        "https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock"
        "?stock_type=a&type=hour&list_type=normal"
    )
    try:
        raw = http_get(url, headers={"Referer": "https://eq.10jqka.com.cn/"}).decode(
            "utf-8", errors="ignore"
        )
        payload = json.loads(raw)
        stock_list = payload.get("data", {}).get("stock_list", [])
        results = []
        for idx, s in enumerate(stock_list[:limit], start=1):
            rate_val = s.get("rate")
            try:
                hot_score = round(float(rate_val) / 10000, 1) if rate_val else 0.0
            except (TypeError, ValueError):
                hot_score = 0.0
            results.append(
                {
                    "rank": idx,
                    "code": str(s.get("code", "")),
                    "name": s.get("name", ""),
                    "change_pct": round(float(s.get("rise_and_fall") or 0.0), 2),
                    "hot_score_wan": hot_score,
                    "tags": s.get("tag", {}).get("concept_tag", []) if isinstance(s.get("tag"), dict) else [],
                    "analyse": (s.get("analyse") or "").strip(),
                }
            )
        print(f"[同花顺热股] 获取成功，共 {len(results)} 只")
        return results
    except Exception as exc:
        print(f"[警告] 获取同花顺热股失败: {exc}", file=sys.stderr)
        return []


# ---------------------------------------------------------------------------
# 3. A 股成交额前 20（当日成交额前 20，同时供次日追踪昨日成交前 20 表现）
# ---------------------------------------------------------------------------
def fetch_top_turnover(limit: int = 20) -> dict:
    url = (
        "https://push2.eastmoney.com/api/qt/clist/get"
        f"?pn=1&pz={limit}&po=1&np=1&fltt=2&invt=2&fid=f6"
        "&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
        "&fields=f12,f14,f2,f3,f6,f8,f100"
    )
    try:
        raw = http_get(url).decode("utf-8", errors="ignore")
        payload = json.loads(raw)
        diff = payload.get("data", {}).get("diff", []) or []
        stocks = []
        for idx, item in enumerate(diff[:limit], start=1):
            chg = float(item.get("f3") or 0.0)
            amt = float(item.get("f6") or 0.0)
            stocks.append(
                {
                    "rank": idx,
                    "code": str(item.get("f12", "")),
                    "name": item.get("f14", ""),
                    "price": round(float(item.get("f2") or 0.0), 2),
                    "change_pct": round(chg, 2),
                    "amount_yi": round(amt / 1e8, 2),
                    "turnover_pct": round(float(item.get("f8") or 0.0), 2),
                    "industry": item.get("f100") or "",
                }
            )
        avg_chg = round(sum(s["change_pct"] for s in stocks) / len(stocks), 2) if stocks else 0.0
        up_count = sum(1 for s in stocks if s["change_pct"] > 0)
        down_count = sum(1 for s in stocks if s["change_pct"] < 0)
        total_yi = round(sum(s["amount_yi"] for s in stocks), 1)
        print(
            f"[成交额前20] 获取成功，总成交 {total_yi} 亿，均值 {avg_chg:+.2f}% (涨{up_count}/跌{down_count})"
        )
        return {
            "summary": {
                "avg_change_pct": avg_chg,
                "up_count": up_count,
                "down_count": down_count,
                "total_amount_yi": total_yi,
            },
            "stocks": stocks,
        }
    except Exception as exc:
        print(f"[警告] 获取成交额前 20 失败: {exc}", file=sys.stderr)
        return {"summary": {}, "stocks": []}


# ---------------------------------------------------------------------------
# 4. Telegram 公开频道抓取 + 第一层规则去广
# ---------------------------------------------------------------------------
def is_rule_ad(text: str) -> tuple[bool, str]:
    """第一层：硬规则广告过滤"""
    lower = text.lower()
    for kw in AD_KEYWORDS:
        if kw.lower() in lower:
            return True, f"命中广告词:{kw}"
    # 常见 TG 推广机器人链接
    if re.search(r"t\.me/[a-zA-Z0-9_]+bot\?start=", lower):
        return True, "命中TG推广机器人链接"
    # 多个课程合集拼贴（常见盗版课/引流贴）
    if len(re.findall(r"202\d{5}", text)) >= 4 and ("复盘" in text or "课程" in text or "梳理课" in text):
        return True, "命中多课程合集引流贴"
    return False, ""


def clean_tg_html(raw_html: str) -> str:
    txt = re.sub(r"<br\s*/?>", "\n", raw_html, flags=re.I)
    txt = re.sub(r"<[^>]+>", "", txt)
    txt = html.unescape(txt)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in txt.splitlines()]
    return "\n".join(ln for ln in lines if ln).strip()


def get_prev_trading_close_utc(now_cst: datetime.datetime) -> datetime.datetime:
    """
    计算上一个交易日收盘时间（15:00 CST）对应的 UTC 时间：
    - 周一 -> 上周五 15:00 CST（完整覆盖周末研报）
    - 周二~周五 -> 昨日 15:00 CST
    - 周六/周日 -> 本周五 15:00 CST
    """
    wd = now_cst.weekday()  # 0=周一 ... 6=周日
    if wd == 0:
        delta_days = 3
    elif wd in (1, 2, 3, 4):
        delta_days = 1
    elif wd == 5:
        delta_days = 1
    else:
        delta_days = 2
    prev_day = (now_cst - datetime.timedelta(days=delta_days)).date()
    prev_close_cst = datetime.datetime(
        prev_day.year, prev_day.month, prev_day.day, 15, 0, 0, tzinfo=CST
    )
    return prev_close_cst.astimezone(datetime.timezone.utc)


def fetch_telegram_channels() -> dict:
    now_cst = datetime.datetime.now(CST)
    cutoff = get_prev_trading_close_utc(now_cst)
    print(f"[Telegram] 抓取时间窗口起点：{cutoff.astimezone(CST).strftime('%Y-%m-%d %H:%M CST')}（上一交易日收盘后至今）")

    all_messages = []
    rule_filtered_count = 0
    channel_stats = []

    for ch in TELEGRAM_CHANNELS:
        ch_id = ch["id"]
        ch_name = ch["name"]
        url = f"https://t.me/s/{ch_id}"
        kept = 0
        filtered = 0
        try:
            page = http_get(url, timeout=15).decode("utf-8", errors="ignore")
            blocks = page.split("tgme_widget_message_wrap")[1:]
            for blk in blocks:
                post_m = re.search(r'data-post="([^"]+)"', blk)
                dt_m = re.search(r'datetime="([^"]+)"', blk)
                if not post_m or not dt_m:
                    continue
                post_id = post_m.group(1)
                dt_str = dt_m.group(1)
                try:
                    msg_dt = datetime.datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
                except ValueError:
                    continue
                if msg_dt < cutoff:
                    continue

                txt_m = re.search(
                    r'<div class="tgme_widget_message_text[^"]*"[^>]*>(.*?)</div>',
                    blk,
                    re.S,
                )
                text = clean_tg_html(txt_m.group(1)) if txt_m else ""

                # 提取所有图片 URL（支持单图与多图相册）
                imgs = re.findall(
                    r"tgme_widget_message_photo_wrap[^>]*style=\"[^\"]*background-image:url\((?:&#39;|')([^'&]+)(?:&#39;|')\)",
                    blk,
                )
                # 去重保序
                image_urls = list(dict.fromkeys(imgs))

                if not text and not image_urls:
                    continue

                is_ad, reason = is_rule_ad(text)
                if is_ad:
                    filtered += 1
                    rule_filtered_count += 1
                    continue

                kept += 1
                all_messages.append(
                    {
                        "id": post_id,
                        "channel_id": ch_id,
                        "channel_name": ch_name,
                        "url": f"https://t.me/{post_id}",
                        "published_at": msg_dt.astimezone(CST).strftime("%Y-%m-%d %H:%M"),
                        "timestamp": int(msg_dt.timestamp()),
                        "text": text,
                        "images": image_urls,
                    }
                )
            print(f"[Telegram] {ch_name}(@{ch_id}): 保留 {kept} 条，规则筛除广告 {filtered} 条")
        except Exception as exc:
            print(f"[警告] 抓取 Telegram 频道 {ch_id} 失败: {exc}", file=sys.stderr)
        channel_stats.append(
            {
                "id": ch_id,
                "name": ch_name,
                "kept": kept,
                "rule_filtered": filtered,
            }
        )

    all_messages.sort(key=lambda x: x["timestamp"], reverse=True)
    return {
        "channels": channel_stats,
        "rule_filtered_count": rule_filtered_count,
        "messages": all_messages,
    }


# ---------------------------------------------------------------------------
# 5. Gemini API 多模态识图 + 二次广告过滤 + 研报精炼
# ---------------------------------------------------------------------------
def call_gemini_json(api_key: str, model: str, parts: list[dict], retries: int = 1) -> tuple[dict | None, str]:
    candidates_models = list(dict.fromkeys([model, *GEMINI_FALLBACK_MODELS]))
    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.2,
            "responseMimeType": "application/json",
        },
    }
    for m in candidates_models:
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{urllib.parse.quote(m)}:generateContent?key={urllib.parse.quote(api_key)}"
        )
        for attempt in range(retries + 1):
            try:
                resp = http_post_json(endpoint, payload, timeout=90)
                candidates = resp.get("candidates") or []
                if not candidates:
                    break
                text = candidates[0]["content"]["parts"][0]["text"]
                return json.loads(text), m
            except urllib.error.HTTPError as err:
                body = err.read().decode("utf-8", errors="ignore")
                if err.code == 429 and attempt < retries:
                    wait_sec = 10 * (attempt + 1)
                    print(f"[Gemini] {m} 触发限速 (429)，等待 {wait_sec}s 后重试...")
                    time.sleep(wait_sec)
                    continue
                if err.code in (404, 429, 503):
                    print(f"[Gemini] {m} 返回 HTTP {err.code}，自动切换备用模型...")
                    break
                print(f"[警告] Gemini API ({m}) HTTP {err.code}: {body[:200]}", file=sys.stderr)
                break
            except Exception as exc:
                print(f"[警告] Gemini API ({m}) 调用失败: {exc}", file=sys.stderr)
                break
    return None, model


def analyze_with_gemini(
    tg_data: dict, api_key: str, model: str, existing_data: dict | None = None
) -> dict:
    messages = tg_data["messages"]
    if not messages:
        return {
            "status": "empty",
            "model": model,
            "daily_brief": "上一交易日收盘后至今暂无可分析的 Telegram 频道消息。",
            "themes": [],
            "image_insights": [],
            "ai_filtered_ad_ids": [],
            "message_summaries": {},
        }

    # 读取当日已分析过的图片缓存，避免盘中每小时更新时重复消耗免费层额度
    cached_insights: dict[str, dict] = {}
    cached_ad_ids: set[str] = set()
    if existing_data:
        prev_ai = existing_data.get("telegram", {}).get("ai_report", {})
        for ins in prev_ai.get("image_insights") or []:
            if ins.get("message_id"):
                cached_insights[ins["message_id"]] = ins
        for ad_id in prev_ai.get("ai_filtered_ad_ids") or []:
            cached_ad_ids.add(ad_id)

    # 第一阶段：处理带图片的消息（多模态识图 + 图片广告识别，优先复用当日缓存）
    image_insights = []
    ai_filtered_ad_ids: set[str] = set()
    img_processed = 0
    active_model = model

    for msg in messages:
        if not msg["images"]:
            continue
        if msg["id"] in cached_ad_ids:
            ai_filtered_ad_ids.add(msg["id"])
            continue
        if msg["id"] in cached_insights:
            image_insights.append(cached_insights[msg["id"]])
            continue
        if img_processed >= MAX_IMAGES_FOR_AI:
            continue
        parts = []
        loaded_imgs = 0
        for img_url in msg["images"][:3]:
            if img_processed >= MAX_IMAGES_FOR_AI:
                break
            try:
                img_bytes = http_get(img_url, timeout=15)
                b64 = base64.b64encode(img_bytes).decode("ascii")
                parts.append(
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": b64,
                        }
                    }
                )
                loaded_imgs += 1
                img_processed += 1
            except Exception as exc:
                print(f"[警告] 下载图片失败 {img_url[:60]}: {exc}", file=sys.stderr)

        if not loaded_imgs:
            continue

        prompt = (
            "你是一位专业的A股投研复盘助手。请仔细阅读这张/这组来自Telegram财经频道的图片及其附带文字。\n"
            f"来源频道：{msg['channel_name']} | 时间：{msg['published_at']}\n"
            f"附带文字：{msg['text'][:800] if msg['text'] else '（无附带文字）'}\n\n"
            "请严格输出如下 JSON 格式（不要输出任何额外说明）：\n"
            "{\n"
            '  "is_ad": false,  // 如果是广告、二维码引流、卖课、群推广、无关水图，设为 true\n'
            '  "title": "一句话概括图片核心主题（15字以内）",\n'
            '  "category": "涨停梯队/板块数据/研报图表/宏观策略/个股逻辑/其他",\n'
            '  "key_points": ["提炼图片中的关键数据、涨停梯队、核心逻辑（2-4条，每条简明扼要）"],\n'
            '  "tickers": ["图中明确提到的核心板块或个股名称，最多6个"]\n'
            "}"
        )
        parts.insert(0, {"text": prompt})
        print(f"[Gemini 识图] 分析 {msg['id']} ({loaded_imgs} 张图)...")
        res, active_model = call_gemini_json(api_key, active_model, parts)
        if res:
            if res.get("is_ad"):
                ai_filtered_ad_ids.add(msg["id"])
                print(f"  -> AI 判定为广告，已筛除: {msg['id']}")
            else:
                image_insights.append(
                    {
                        "message_id": msg["id"],
                        "channel_name": msg["channel_name"],
                        "published_at": msg["published_at"],
                        "url": msg["url"],
                        "images": msg["images"],
                        "title": res.get("title") or "图片要点",
                        "category": res.get("category") or "复盘图表",
                        "key_points": res.get("key_points") or [],
                        "tickers": res.get("tickers") or [],
                    }
                )
        time.sleep(1.5)  # 温和节流，适配免费层 RPM

    # 第二阶段：对所有消息（文本 + 图片要点）做二次广告筛除 & 每日主线提炼
    compact_items = []
    for msg in messages:
        if msg["id"] in ai_filtered_ad_ids:
            continue
        compact_items.append(
            {
                "id": msg["id"],
                "channel": msg["channel_name"],
                "time": msg["published_at"],
                "has_image": bool(msg["images"]),
                "text": msg["text"][:600],
            }
        )

    summary_prompt = (
        "你是一位专业的A股投研复盘助手。下面是从3个Telegram财经频道抓取的最新消息列表（已做初步过滤）。\n"
        "请完成三件事：\n"
        "1. 再次严格筛除任何残留的广告、卖课、引流、加群、无意义水贴，把它们的 id 放入 ad_ids。\n"
        "2. 基于剩余有价值的研报与盘面消息，提炼今日核心复盘总览（daily_brief）和 3~6 条市场核心主线/题材逻辑（themes）。\n"
        "3. 为每条非广告消息生成一句简明摘要（25字以内）和分类标签（如：风口研报、电报解读、连板复盘、宏观策略、行业纪要）。\n\n"
        "严格输出如下 JSON：\n"
        "{\n"
        '  "ad_ids": ["被判定为广告的消息id"],\n'
        '  "daily_brief": "100字以内的今日市场与研报核心总览",\n'
        '  "themes": [\n'
        '    {"name": "主线/板块名称", "logic": "核心驱动与逻辑（50字以内）", "tickers": ["相关个股或细分方向"]}\n'
        "  ],\n"
        '  "message_summaries": {\n'
        '    "消息id": {"tag": "分类标签", "summary": "25字以内核心要点"}\n'
        "  }\n"
        "}\n\n"
        "消息列表 JSON：\n"
        + json.dumps(compact_items[:45], ensure_ascii=False)
    )

    print(f"[Gemini 汇总] 正在对 {len(compact_items[:45])} 条消息进行去广与主线提炼...")
    summary_res, active_model = call_gemini_json(api_key, active_model, [{"text": summary_prompt}])

    if summary_res:
        for ad_id in summary_res.get("ad_ids") or []:
            ai_filtered_ad_ids.add(ad_id)
        return {
            "status": "ok",
            "model": active_model,
            "daily_brief": summary_res.get("daily_brief") or "",
            "themes": summary_res.get("themes") or [],
            "image_insights": image_insights,
            "ai_filtered_ad_ids": sorted(ai_filtered_ad_ids),
            "message_summaries": summary_res.get("message_summaries") or {},
        }

    return {
        "status": "partial",
        "model": active_model,
        "daily_brief": "Gemini 文本汇总调用失败，以下展示图片解读与规则过滤后的原始内容。",
        "themes": [],
        "image_insights": image_insights,
        "ai_filtered_ad_ids": sorted(ai_filtered_ad_ids),
        "message_summaries": {},
    }


# ---------------------------------------------------------------------------
# 6. 主流程：汇总输出 JSON 并更新日期索引
# ---------------------------------------------------------------------------
def main() -> None:
    load_dotenv()
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    now_cst = datetime.datetime.now(CST)
    today_str = now_cst.strftime("%Y-%m-%d")
    daily_file = DATA_DIR / f"{today_str}.json"
    existing_data = None
    if daily_file.exists():
        try:
            existing_data = json.loads(daily_file.read_text(encoding="utf-8"))
        except Exception:
            existing_data = None

    print(f"=== 开始抓取每日复盘数据 ({today_str} {now_cst.strftime('%H:%M:%S')} CST) ===")
    ths_indices, ma10_matrix = fetch_ths_indices()
    ths_hot_stocks = fetch_ths_hot_stocks(limit=20)
    top_turnover = fetch_top_turnover(limit=20)
    tg_data = fetch_telegram_channels()

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip() or DEFAULT_GEMINI_MODEL

    if api_key:
        ai_report = analyze_with_gemini(tg_data, api_key, model, existing_data=existing_data)
    else:
        print("[提示] 未检测到 GEMINI_API_KEY，跳过 AI 识图与研报汇总（仍保留规则过滤后的原始内容）。")
        ai_report = {
            "status": "skipped_no_key",
            "model": model,
            "daily_brief": "尚未配置 GEMINI_API_KEY。配置后将自动启用 Gemini 免费层识图、二次去广与主线提炼。",
            "themes": [],
            "image_insights": [],
            "ai_filtered_ad_ids": [],
            "message_summaries": {},
        }

    # 应用 AI 二次去广结果，并合并摘要标签
    ad_id_set = set(ai_report.get("ai_filtered_ad_ids") or [])
    summaries = ai_report.get("message_summaries") or {}
    clean_messages = []
    for msg in tg_data["messages"]:
        if msg["id"] in ad_id_set:
            continue
        meta = summaries.get(msg["id"], {})
        msg["ai_tag"] = meta.get("tag", "")
        msg["ai_summary"] = meta.get("summary", "")
        clean_messages.append(msg)

    output = {
        "date": today_str,
        "generated_at": now_cst.strftime("%Y-%m-%d %H:%M:%S CST"),
        "market": {
            "ths_indices": ths_indices,
            "ma10_matrix": ma10_matrix,
            "ths_hot_stocks": ths_hot_stocks,
            "top_turnover": top_turnover,
        },
        "telegram": {
            "channels": tg_data["channels"],
            "stats": {
                "kept_messages": len(clean_messages),
                "rule_filtered_ads": tg_data["rule_filtered_count"],
                "ai_filtered_ads": len(ad_id_set),
                "total_images": sum(len(m["images"]) for m in clean_messages),
            },
            "ai_report": {
                "status": ai_report["status"],
                "model": ai_report["model"],
                "daily_brief": ai_report["daily_brief"],
                "themes": ai_report["themes"],
                "image_insights": ai_report["image_insights"],
                "ai_filtered_ad_ids": ai_report.get("ai_filtered_ad_ids", []),
            },
            "messages": clean_messages,
        },
    }

    daily_file.write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[完成] 已写入 {daily_file}")

    # 更新历史日期索引
    dates = sorted(
        [
            p.stem
            for p in DATA_DIR.glob("????-??-??.json")
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", p.stem)
        ],
        reverse=True,
    )
    index_file = DATA_DIR / "index.json"
    index_file.write_text(
        json.dumps(
            {
                "updated_at": output["generated_at"],
                "latest": dates[0] if dates else today_str,
                "dates": dates,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"[完成] 已更新索引 {index_file}（共 {len(dates)} 天记录）")


if __name__ == "__main__":
    main()
