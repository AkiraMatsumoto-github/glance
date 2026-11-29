"""外の API（Google・Bing・Cloudflare）を呼ぶときの共通の決まり。"""

TIMEOUT_SECONDS = 60  # 1回の呼び出しを待つ長さ
ERROR_MESSAGE_MAX = 300  # API が返したエラーの文を、例外（取得ログ）に入れる長さ
