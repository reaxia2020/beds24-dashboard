"""宿泊者名簿の未提出者を、ゲスト本人にではなくオーナーにLINEで知らせる日次バッチ。

registry_check.main()はゲストに直接催促メッセージを自動送信するが、フォームの
構造不備(列の重複など)で正しく記入済みのゲストにまで誤って催促が飛ぶ実害が
あったため、システムが安定するまでゲストへの自動送信は停止する。
その間はこちらを代わりに使い、未提出者の一覧をオーナーのLINEに知らせるだけに留め、
ゲストへの連絡は人間が内容を確認してから手動で行う。

使い方: python -m autoreply.registry_notify
"""
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).parent.parent))
from beds24_client import Beds24Client  # noqa: E402

from .google_sheets import get_sheet_client
from .line_notify import notify_missing_registry
from .registry_check import find_unsubmitted


def main():
    client = Beds24Client()
    gc = get_sheet_client()
    entries = find_unsubmitted(client, gc)
    notify_missing_registry(entries)
    print(f"done. unsubmitted: {len(entries)} (guest-facing messages NOT sent)")
    return len(entries)


if __name__ == "__main__":
    main()
