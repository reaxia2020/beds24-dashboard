"""宿泊者名簿(Googleフォーム回答)の1行が、実際に提出完了と言えるかどうかを判定する。

単に「チェックイン日・チェックアウト日が一致する行がある」だけでは、
人数分の氏名が埋まっていない・外国籍なのにパスポート画像が無い、といった
記入漏れを見逃してしまう。ここでは列名(ヘッダー文字列)を手がかりに、
どの物件のシートでも共通して使えるチェックを行う。

判定に迷う・情報が読み取れない場合は、必ず「不完全」側に倒す
(宿泊者名簿なしで鍵情報を渡してしまうより、念のため催促を続ける方が安全なため)。

列の特定は常に列名(ヘッダー文字列)で行い、列の位置には依存しない。テンプレートを
複製してフォームを作る際、質問を後から追加すると同じ見出しの列がシート上に重複して
残ることがある(Kiryo Tama Riversideで実際に発生した: チェックイン日などの質問が
フォーム本体から丸ごと欠落しており、追加し直した際に元の空欄の列はそのまま残り、
新しい列がシートの右端に追加された)。そのため同じ見出しの列が複数見つかった場合は、
実際に値が入っている方を優先する。
"""
import datetime as dt

NAME_HEADER_SUBSTR = "氏名/Name"
CHECKIN_DATE_HEADER_SUBSTR = "チェックイン日/Check-in date"
CHECKOUT_DATE_HEADER_SUBSTR = "チェックアウト日/Check-out date"
GUEST_COUNT_HEADER_SUBSTR = "宿泊人数/Number of Guests"
NATIONALITY_HEADER_SUBSTR = "国籍別人数/Number of People by Nationality"
JAPAN_NATIONALITY_SUBSTR = "[日本/Japan]"
PASSPORT_HEADER_SUBSTR = "パスポート画像をアップロード"


def _col_indices(header, substr):
    return [i for i, h in enumerate(header) if substr in h]


def _cell(row, idx):
    return row[idx].strip() if idx is not None and idx < len(row) else ""


def _first_nonempty_cell(row, idxs):
    """同じ見出しの列が複数ある場合、実際に値が入っている列を優先する。
    どれも空なら最初の列(空文字)を返す。"""
    for idx in idxs:
        val = _cell(row, idx)
        if val:
            return val
    return _cell(row, idxs[0]) if idxs else ""


def _to_int(text):
    text = (text or "").strip()
    return int(text) if text.isdigit() else None


def _parse_sheet_date(raw):
    """シート上の日付表記(2025/11/29 など)をISO形式(YYYY-MM-DD)に正規化する。"""
    raw = (raw or "").strip()
    for fmt in ("%Y/%m/%d", "%Y-%m-%d"):
        try:
            return dt.datetime.strptime(raw, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def registry_checkin_checkout(header, row):
    """この行のチェックイン日・チェックアウト日を列名で探し、ISO形式で返す。
    戻り値: (checkin_iso, checkout_iso)。どちらも見つからなければNone。"""
    checkin_cols = _col_indices(header, CHECKIN_DATE_HEADER_SUBSTR)
    checkout_cols = _col_indices(header, CHECKOUT_DATE_HEADER_SUBSTR)
    checkin_raw = _first_nonempty_cell(row, checkin_cols) if checkin_cols else ""
    checkout_raw = _first_nonempty_cell(row, checkout_cols) if checkout_cols else ""
    return _parse_sheet_date(checkin_raw), _parse_sheet_date(checkout_raw)


def _non_japan_total(header, row):
    """国籍別人数のうち日本以外の合計人数を返す。同じ国名の列が複数ある場合は
    値が入っている方を優先する。戻り値: (non_japan_total, any_nationality_filled)"""
    nationality_cols = _col_indices(header, NATIONALITY_HEADER_SUBSTR)
    if not nationality_cols:
        return 0, False

    cols_by_label = {}
    for idx in nationality_cols:
        cols_by_label.setdefault(header[idx], []).append(idx)

    any_filled = False
    total = 0
    for label, idxs in cols_by_label.items():
        val = _to_int(_first_nonempty_cell(row, idxs))
        if val is not None:
            any_filled = True
        if val and JAPAN_NATIONALITY_SUBSTR not in label:
            total += val
    return total, any_filled


def check_row_complete(header, row, min_guest_count=1):
    """宿泊者名簿の1行が完結しているかを判定する。

    header: シートのヘッダー行(row_values(1))
    row: 判定対象の1行(get_all_values()の1要素)
    min_guest_count: Beds24予約側の実際の宿泊人数(numAdult+numChild)。
                      フォーム記載の人数がこれを下回っていないかも確認する。

    戻り値: (is_complete: bool, reason: str)
    """
    name_cols = _col_indices(header, NAME_HEADER_SUBSTR)
    filled_names = sum(1 for idx in name_cols if _cell(row, idx))
    if filled_names == 0:
        return False, "氏名が1件も入力されていません"

    guest_count_cols = _col_indices(header, GUEST_COUNT_HEADER_SUBSTR)
    declared_count = (
        _to_int(_first_nonempty_cell(row, guest_count_cols)) if guest_count_cols else None
    )
    if declared_count is None:
        return False, "宿泊人数が未入力です"

    required_count = max(declared_count, min_guest_count, 1)
    if filled_names < required_count:
        return False, f"人数分の氏名が不足しています(必要{required_count}名・入力{filled_names}名)"

    # 国籍別人数のうち日本以外が1人でもいれば、パスポート画像が必須。
    # ただしこの欄自体が空欄(未記入)の場合は「日本人しかいない」と決めつけず、
    # 安全側に倒して要確認(不完全)とする。
    non_japan_total, any_nationality_filled = _non_japan_total(header, row)
    if not any_nationality_filled:
        return False, "国籍別人数が未記入のため、外国籍の有無を確認できません"

    if non_japan_total > 0:
        passport_cols = _col_indices(header, PASSPORT_HEADER_SUBSTR)
        passport_value = _first_nonempty_cell(row, passport_cols) if passport_cols else ""
        if not passport_value:
            return False, f"外国籍の宿泊者が{non_japan_total}名いますが、パスポート画像が未添付です"
        passport_file_count = len([f for f in passport_value.split(",") if f.strip()])
        if passport_file_count < non_japan_total:
            return False, (
                f"外国籍の宿泊者が{non_japan_total}名いますが、"
                f"パスポート画像が{passport_file_count}枚しかありません"
            )

    return True, None


def passport_check_inputs(header, row):
    """check_row_completeが完全と判定した行から、パスポート画像のAI検証(passport_verify)に
    渡すための入力を取り出す。戻り値: (non_japan_total, passport_value, guest_names)"""
    name_cols = _col_indices(header, NAME_HEADER_SUBSTR)
    guest_names = [_cell(row, idx) for idx in name_cols if _cell(row, idx)]

    non_japan_total, _ = _non_japan_total(header, row)

    passport_cols = _col_indices(header, PASSPORT_HEADER_SUBSTR)
    passport_value = _first_nonempty_cell(row, passport_cols) if passport_cols else ""

    return non_japan_total, passport_value, guest_names
