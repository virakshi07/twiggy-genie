# Twiggy Genie • first backend milestone

Use Python 3.12. The starter ZIP includes the original dataset locally. For a clean clone extract [the official dataset](https://d2ufls9ug2ki79.cloudfront.net/uploaded/1797832421911-twiggy_genie_v1.zip) beside main.py, preserving twiggy_genie_v1/. The dataset is gitignored. Arrange private staging for deployment.

## Windows PowerShell

Run from the folder containing main.py.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn main:app
```

In a second terminal run this smoke test and create a test user.

```powershell
.\.venv\Scripts\python.exe smoke.py
$body = '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
$session = Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/api/eval/token -ContentType application/json -Body $body
$session.token
```

Connect a Streamable HTTP client to http://127.0.0.1:8000/mcp with Authorization header Bearer followed by a space and the token. Keep tokens private. Try get_menu with R001, add_to_cart with D0001, then preview_order. After agreeing to the total, use the returned confirmation_id in place_order. Try using it twice. Only the first should work.

## Status

Local MCP client smoke test covers eight tools, profile restrictions, two-user isolation, invalidated previews, approval flags and replay. These are integration checks. No sample-intent agent evaluation has run. No account login, separate REST commerce routes, chat, deployment or bonuses yet. Environment variables are optional and read from the shell.

## AI usage log

21 Dec • ChatGPT/Codex generated the initial backend, smoke test and documentation using the brief and supplied JSON. Review and record your own changes and test outcomes here.
