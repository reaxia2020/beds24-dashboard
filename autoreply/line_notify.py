"""LINE公式アカウント経由でオーナーに通知し、FAQ回答案を承認制で送信するためのヘルパー。

LINE Messaging APIのBroadcast API(友だち全員に送信)を使う。
このBotの友だちはオーナー本人のみを想定しているため、宛先を個別管理する必要がない。
承認・却下はボタン付きテンプレートメッセージ(postbackアクション)で行い、
ボタンが押された結果はWebhook(/webhooks/line)で受け取って処理する。
"""
import datetime as dt
import os

import requests

BROADCAST_URL = "https://api.line.me/v2/bot/message/broadcast"
REPLY_URL = "https://api.line.me/v2/bot/message/reply"
LINE_API_URL = BROADCAST_URL  # 後方互換用エイリアス

# 2026-12-08: LINE通知を一時停止中(ユーザー指示)。再開する際はこのフラグをFalseに戻す。
LINE_NOTIFICATIONS_PAUSED = True


def notify_irregular(property_id, booking_id, guest_message, reason):
    """イレギュラー案件が検知されたことをLINEに通知する(トークンが無い場合は何もしない)。"""
    if LINE_NOTIFICATIONS_PAUSED:
        return
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        return

    text = (
        "🟠 要確認メッセージがあります\n"
        f"物件ID: {property_id} / 予約ID: {booking_id}\n"
        f"理由: {reason}\n"
        f"ゲストメッセージ:\n{(guest_message or '')[:300]}\n\n"
        "詳細はレビュー画面で確認してください:\n"
        "https://beds24-dashboard.onrender.com/review"
    )

    try:
        requests.post(
            BROADCAST_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"messages": [{"type": "text", "text": text}]},
            timeout=10,
        )
    except requests.RequestException:
        pass  # 通知失敗はレビュー画面自体の動作をブロックしない


def notify_missing_registry(entries):
    """宿泊者名簿が未提出の予約一覧を、ゲストにではなくオーナーにLINEで知らせる。
    ゲストへの自動催促(registry_check.main)を一時停止している間の代替手段として使う。
    トークンが無ければ何もしない。"""
    if LINE_NOTIFICATIONS_PAUSED:
        return
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        return

    if not entries:
        text = "📋 宿泊者名簿チェック\n本日時点で未提出の予約はありません。"
    else:
        entries = sorted(entries, key=lambda e: e["days_until_checkin"])
        lines = [
            "📋 宿泊者名簿 未提出の予約一覧",
            "(自動催促は停止中。ゲストへの連絡は手動でお願いします)",
            "",
        ]
        for e in entries:
            urgency = "🔴" if e["tier"] == "reminder_urgent" else "🟡"
            lines.append(
                f"{urgency} {e['property_name']} / {e['guest_name'] or '(氏名不明)'}\n"
                f"   予約#{e['booking_id']} {e['arrival']}〜{e['departure']}"
                f"(あと{e['days_until_checkin']}日)"
            )
        text = "\n".join(lines)

    try:
        requests.post(
            BROADCAST_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"messages": [{"type": "text", "text": text[:4900]}]},
            timeout=10,
        )
    except requests.RequestException:
        pass  # 通知失敗で日次バッチ全体を止めない


def _nights(arrival, departure):
    try:
        a = dt.date.fromisoformat(arrival)
        d = dt.date.fromisoformat(departure)
        return (d - a).days
    except (TypeError, ValueError):
        return None


def notify_new_booking(property_name, room_label, booking):
    """新規予約が入った直後にオーナーへ即時LINE通知する。
    2026-12-12のユーザー指示により、全体停止(LINE_NOTIFICATIONS_PAUSED)とは独立して常時有効にする。
    トークンが無ければ何もしない。"""
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        return

    arrival = booking.get("arrival")
    departure = booking.get("departure")
    nights = _nights(arrival, departure)
    guest_name = f'{booking.get("firstName") or ""} {booking.get("lastName") or ""}'.strip()
    guests = (booking.get("numAdult") or 0) + (booking.get("numChild") or 0)
    price = booking.get("price")
    channel = booking.get("referer") or booking.get("channel") or "不明"

    text = (
        "🆕 新規予約が入りました\n"
        f"{property_name}" + (f" / {room_label}" if room_label else "") + "\n"
        f"{guest_name or '(氏名未設定)'} 様\n"
        f"{arrival}〜{departure}" + (f"({nights}泊)" if nights else "") + f" {guests}名\n"
        + (f"金額: ¥{price:,}\n" if isinstance(price, (int, float)) else "")
        + f"経由: {channel}\n"
        f"予約ID: {booking.get('id')}"
    )

    try:
        requests.post(
            BROADCAST_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"messages": [{"type": "text", "text": text[:4900]}]},
            timeout=10,
        )
    except requests.RequestException:
        pass  # 通知失敗でWebhook処理全体を止めない


def notify_booking_cancelled(property_name, room_label, booking):
    """予約がキャンセルされた直後にオーナーへ即時LINE通知する。
    2026-12-12のユーザー指示により、全体停止(LINE_NOTIFICATIONS_PAUSED)とは独立して常時有効にする。
    トークンが無ければ何もしない。"""
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        return

    arrival = booking.get("arrival")
    departure = booking.get("departure")
    guest_name = f'{booking.get("firstName") or ""} {booking.get("lastName") or ""}'.strip()
    channel = booking.get("referer") or booking.get("channel") or "不明"

    text = (
        "❌ 予約がキャンセルされました\n"
        f"{property_name}" + (f" / {room_label}" if room_label else "") + "\n"
        f"{guest_name or '(氏名未設定)'} 様\n"
        f"{arrival}〜{departure}\n"
        f"経由: {channel}\n"
        f"予約ID: {booking.get('id')}"
    )

    try:
        requests.post(
            BROADCAST_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"messages": [{"type": "text", "text": text[:4900]}]},
            timeout=10,
        )
    except requests.RequestException:
        pass  # 通知失敗でWebhook処理全体を止めない


def _truncate(text, limit):
    text = text or ""
    return text if len(text) <= limit else text[: limit - 1] + "…"


def send_approval_request(beds24_message_id, property_id, booking_id, guest_message, draft_reply):
    """FAQ回答案をLINEに送り、ボタンで承認/却下できるようにする(トークンが無ければ何もしない)。
    2026-12-12のユーザー指示により、全体停止(LINE_NOTIFICATIONS_PAUSED)とは独立して常時有効にする。"""
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token:
        return

    body_text = (
        f"物件:{property_id} / 予約:{booking_id}\n"
        f"Q: {_truncate(guest_message, 60)}\n"
        f"A案: {_truncate(draft_reply, 60)}"
    )
    message = {
        "type": "template",
        "altText": f"[{beds24_message_id}] 承認待ちのFAQ回答案があります",
        "template": {
            "type": "buttons",
            "title": f"要承認 #{beds24_message_id}"[:40],
            "text": _truncate(body_text, 160),
            "actions": [
                {
                    "type": "postback",
                    "label": "承認して送信",
                    "data": f"action=approve&id={beds24_message_id}",
                    "displayText": f"#{beds24_message_id} を承認します",
                },
                {
                    "type": "postback",
                    "label": "却下(送らない)",
                    "data": f"action=reject&id={beds24_message_id}",
                    "displayText": f"#{beds24_message_id} を却下します",
                },
            ],
        },
    }

    try:
        requests.post(
            BROADCAST_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"messages": [message]},
            timeout=10,
        )
    except requests.RequestException:
        pass


def reply_text(reply_token, text):
    """postbackイベントへの応答として、承認/却下の結果をLINEに返信する(Reply APIは無料枠対象外)。"""
    if LINE_NOTIFICATIONS_PAUSED:
        return
    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN", "").strip()
    if not token or not reply_token:
        return
    try:
        requests.post(
            REPLY_URL,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
            },
            json={"replyToken": reply_token, "messages": [{"type": "text", "text": text}]},
            timeout=10,
        )
    except requests.RequestException:
        pass
