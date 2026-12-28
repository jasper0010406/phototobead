import os
import urllib.parse
import requests

def get_access_token():
    resp = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": os.environ["GOOGLE_CLIENT_ID"],
            "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
            "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]

def fetch_ga4(token, prop_id):
    url = f"https://analyticsdata.googleapis.com/v1beta/properties/{prop_id}:runReport"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={
            "dateRanges": [{"startDate": "7daysAgo", "endDate": "yesterday"}],
            "metrics": [{"name": "activeUsers"}, {"name": "sessions"}, {"name": "screenPageViews"}],
        },
        timeout=30,
    )
    resp.raise_for_status()
    rows = resp.json().get("rows", [])
    if not rows:
        return (0, 0, 0)
    vals = [v["value"] for v in rows[0]["metricValues"]]
    return tuple(vals)

def fetch_gsc(token, site_url):
    encoded = urllib.parse.quote(site_url, safe="")
    url = f"https://www.googleapis.com/webmasters/v3/sites/{encoded}/searchAnalytics/query"
    resp = requests.post(
        url,
        headers={"Authorization": f"Bearer {token}"},
        json={"startDate": "7daysAgo", "endDate": "yesterday"},
        timeout=30,
    )
    resp.raise_for_status()
    rows = resp.json().get("rows", [])
    if not rows:
        return (0, 0)
    r = rows[0]
    return (int(r.get("clicks", 0)), int(r.get("impressions", 0)))

def send_telegram(text):
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    chat_id = os.environ["TELEGRAM_CHAT_ID"]
    resp = requests.post(
        f"https://api.telegram.org/bot{token}/sendMessage",
        json={"chat_id": chat_id, "text": text},
        timeout=30,
    )
    resp.raise_for_status()

def main():
    token = get_access_token()
    users, sessions, views = fetch_ga4(token, os.environ["GA4_PROPERTY_ID"])
    clicks, impressions = fetch_gsc(token, os.environ["GSC_SITE_URL"])
    msg = (
        "📊 phototobead 近7天流量周报\n"
        f"• GA4 活跃用户：{users} | 会话：{sessions} | 浏览量：{views}\n"
        f"• GSC 点击：{clicks} | 曝光：{impressions}"
    )
    send_telegram(msg)

if __name__ == "__main__":
    main()
