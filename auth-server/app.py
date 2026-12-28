import os
import secrets
import requests
from flask import Flask, request, redirect, jsonify, render_template_string
from flask_cors import CORS

app = Flask(__name__)
CORS(app, supports_credentials=True)

CLIENT_ID = os.environ.get("OAUTH_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("OAUTH_CLIENT_SECRET", "")

# Адреса, где работает админка. Токен GitHub отдаём только им.
ALLOWED_ORIGINS = [
    "https://gestalt.bartosh.org",
    "https://test.bartosh.org",
    "http://localhost:1313",  # hugo server
]

STATE_COOKIE = "oauth_state"

# Шаблон HTML, который передаёт токен обратно в админку Decap CMS и закрывает всплывающее окно
POST_MESSAGE_TEMPLATE = """
<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>Authorizing...</title>
</head>
<body>
  <p>Авторизация успешна. Закрываем окно...</p>
  <script>
    (function() {
      const allowedOrigins = {{ allowed_origins | tojson }};
      function recieveMessage(e) {
        if (!allowedOrigins.includes(e.origin)) return;
        window.opener.postMessage(
          'authorization:github:success:{{ token_data | tojson }}',
          e.origin
        );
      }
      window.addEventListener("message", recieveMessage, false);
      window.opener.postMessage("authorizing:github", "*");
    })();
  </script>
</body>
</html>
"""

@app.route("/api/auth", methods=["GET"])
def auth():
    """1. Старт авторизации: отправляем пользователя на GitHub."""
    state = secrets.token_urlsafe(32)
    github_auth_url = (
        f"https://github.com/login/oauth/authorize"
        f"?client_id={CLIENT_ID}&scope=repo,user&state={state}"
    )
    resp = redirect(github_auth_url)
    # Запоминаем state в браузере, чтобы сверить его в callback
    resp.set_cookie(
        STATE_COOKIE, state, max_age=600, secure=True, httponly=True, samesite="Lax"
    )
    return resp


@app.route("/api/auth/callback", methods=["GET"])
def callback():
    """2. Callback: GitHub возвращает пользователя сюда с параметром code."""
    code = request.args.get("code")
    if not code:
        return "Missing code parameter from GitHub", 400

    # Вход должен быть начат в этом же браузере
    state = request.args.get("state", "")
    expected_state = request.cookies.get(STATE_COOKIE, "")
    if not expected_state or not secrets.compare_digest(
        state.encode(), expected_state.encode()
    ):
        return "Invalid state parameter, please try to log in again", 400

    # Обмениваем code на access_token
    resp = requests.post(
        "https://github.com/login/oauth/access_token",
        data={
            "client_id": CLIENT_ID,
            "client_secret": CLIENT_SECRET,
            "code": code,
        },
        headers={"Accept": "application/json"},
    )

    if resp.status_code != 200:
        return f"Failed to get access token: {resp.text}", 500

    token_data = resp.json()
    access_token = token_data.get("access_token")

    if not access_token:
        return f"No access_token in response: {token_data}", 500

    # Возвращаем HTML, который передаст токен в Decap CMS через postMessage
    payload = {
        "token": access_token,
        "provider": "github"
    }
    return render_template_string(
        POST_MESSAGE_TEMPLATE, token_data=payload, allowed_origins=ALLOWED_ORIGINS
    )


@app.route("/", methods=["GET"])
def health():
    """Health check."""
    return jsonify({"status": "ok", "client_id_configured": bool(CLIENT_ID)})


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    app.run(host="0.0.0.0", port=port, debug=True)