import os
import sys
import urllib.parse
from datetime import datetime, timedelta, timezone
import requests

SITE_NAME = "phototobead"


def require_env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise RuntimeError(f"缺少环境变量: {name}")
    return val


def get_access_token(client_id: str, client_secret: str, refresh_token: str) -> str:
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": client_id,
            "client_secret": client_secret,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"刷新 Google Token 失败 [{resp.status_code}]: {resp.text}")
    data = resp.json()
    token = data.get("access_token")
    if not token:
        raise RuntimeError(f"Google Token 响应缺少 access_token: {data}")
    return token


def fetch_ga4_summary(token: str, property_id: str, start_date: str, end_date: str) -> dict:
    # 兼容误填 "properties/123456" 的情况
    prop_id = property_id.replace("properties/", "").strip()
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
    payload = {
        "dateRanges": [{"startDate": start_date, "endDate": end_date}],
        "metrics": [
            {"name": "activeUsers"},
            {"name": "sessions"},
            {"name": "screenPageViews"},
        ],
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"GA4 查询失败 [{resp.status_code}]: {resp.text}")

    rows = resp.json().get("rows", [])
    if not rows:
        return {"users": "0", "sessions": "0", "views": "0"}

    vals = [m.get("value", "0") for m in rows[0].get("metricValues", [])]
    return {
        "users": vals[0] if len(vals) > 0 else "0",
        "sessions": vals[1] if len(vals) > 1 else "0",
        "views": vals[2] if len(vals) > 2 else "0",
    }


def fetch_ga4_top_pages(token: str, property_id: str, start_date: str, end_date: str, limit: int = 3) -> list:
    prop_id = property_id.replace("properties/", "").strip()
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
    payload = {
        "dateRanges": [{"startDate": start_date, "endDate": end_date}],
        "dimensions": [{"name": "pagePath"}],
        "metrics": [{"name": "screenPageViews"}],
        "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
        "limit": limit,
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        print(f"[WARN] GA4 热门页面查询失败 [{resp.status_code}]: {resp.text}")
        return []

    result = []
    for row in resp.json().get("rows", []):
        path = row.get("dimensionValues", [{}])[0].get("value", "/")
        views = row.get("metricValues", [{}])[0].get("value", "0")
        result.append((path, views))
    return result


def fetch_gsc_summary(token: str, site_url: str, start_date: str, end_date: str) -> dict:
    encoded = urllib.parse.quote(site_url.strip(), safe="")
    url = f"https://www.googleapis.com/webmasters/v3/sites/{encoded}/searchAnalytics/query"
    payload = {
        "startDate": start_date,
        "endDate": end_date,
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"GSC 查询失败 [{resp.status_code}]: {resp.text}")

    data = resp.json()
    rows = data.get("rows", [])
    # 当 Search Console 汇总查询不带 dimensions 时，部分接口返回在 rows[0] 或顶层
    if rows:
        r = rows[0]
        clicks = int(r.get("clicks", 0))
        impressions = int(r.get("impressions", 0))
        ctr = float(r.get("ctr", 0.0)) * 100
        position = float(r.get("position", 0.0))
    else:
        clicks = 0
        impressions = 0
        ctr = 0.0
        position = 0.0

    return {
        "clicks": clicks,
        "impressions": impressions,
        "ctr": f"{ctr:.2f}%",
        "position": f"{position:.1f}",
    }


def fetch_gsc_top_queries(token: str, site_url: str, start_date: str, end_date: str, limit: int = 3) -> list:
    encoded = urllib.parse.quote(site_url.strip(), safe="")
    url = f"https://www.googleapis.com/webmasters/v3/sites/{encoded}/searchAnalytics/query"
    payload = {
        "startDate": start_date,
        "endDate": end_date,
        "dimensions": ["query"],
        "rowLimit": limit,
    }
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=30,
    )
    if not resp.ok:
        print(f"[WARN] GSC 热门词查询失败 [{resp.status_code}]: {resp.text}")
        return []

    queries = []
    for row in resp.json().get("rows", []):
        key = row.get("keys", [""])[0]
        clicks = int(row.get("clicks", 0))
        queries.append((key, clicks))
    return queries


def send_telegram(bot_token: str, chat_id: str, text: str) -> None:
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    resp = requests.post(
        url,
        json={
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": True,
        },
        timeout=30,
    )
    if not resp.ok:
        raise RuntimeError(f"Telegram 推送失败 [{resp.status_code}]: {resp.text}")


def main() -> None:
    client_id = require_env("GOOGLE_CLIENT_ID")
    client_secret = require_env("GOOGLE_CLIENT_SECRET")
    refresh_token = require_env("GOOGLE_REFRESH_TOKEN")
    ga4_property_id = require_env("GA4_PROPERTY_ID")
    gsc_site_url = require_env("GSC_SITE_URL")
    tg_bot_token = require_env("TELEGRAM_BOT_TOKEN")
    tg_chat_id = require_env("TELEGRAM_CHAT_ID")

    # 按北京时间计算近 7 天区间（不含当天，避免数据未结算）
    cst = timezone(timedelta(hours=8))
    today_cst = datetime.now(cst).date()
    end_date = (today_cst - timedelta(days=1)).isoformat()
    start_date = (today_cst - timedelta(days=7)).isoformat()

    print(f"[INFO] 正在刷新 Google Access Token ({SITE_NAME})...")
    token = get_access_token(client_id, client_secret, refresh_token)

    print(f"[INFO] 拉取 GA4 数据 ({start_date} ~ {end_date})...")
    ga4 = fetch_ga4_summary(token, ga4_property_id, start_date, end_date)
    top_pages = fetch_ga4_top_pages(token, ga4_property_id, start_date, end_date, limit=3)

    print(f"[INFO] 拉取 Search Console 数据 ({gsc_site_url})...")
    gsc = fetch_gsc_summary(token, gsc_site_url, start_date, end_date)
    top_queries = fetch_gsc_top_queries(token, gsc_site_url, start_date, end_date, limit=3)

    lines = [
        f"📊 {SITE_NAME} 每周流量报告",
        f"🗓 统计区间：{start_date} ~ {end_date}",
        "",
        "📈 GA4 概览",
        f"• 活跃用户：{ga4['users']}",
        f"• 会话数：{ga4['sessions']}",
        f"• 浏览量：{ga4['views']}",
    ]

    if top_pages:
        lines.append("• 热门页面：" + " | ".join(f"{p}({v})" for p, v in top_pages))

    lines.extend([
        "",
        "🔍 Search Console 概览",
        f"• 点击量：{gsc['clicks']}",
        f"• 展示量：{gsc['impressions']}",
        f"• 平均 CTR：{gsc['ctr']}",
        f"• 平均排名：{gsc['position']}",
    ])

    if top_queries:
        lines.append("• 热门词：" + " | ".join(f"{q}({c})" for q, c in top_queries))

    message = "\n".join(lines)
    print("[INFO] 准备推送 Telegram：\n" + message)
    send_telegram(tg_bot_token, tg_chat_id, message)
    print("[INFO] 周报推送成功！")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(1)
