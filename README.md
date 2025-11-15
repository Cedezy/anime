# pc_blog

Minimal Flask blog app scaffolded for quick local use.

Run locally (PowerShell):

```powershell
cd 'C:\Users\ACER\OneDrive\Desktop\mbkt\pc_blog'
python -m venv .venv; .\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

The app starts on `http://127.0.0.1:5000/` by default.

Files of interest:
- `app.py` : main Flask app (uses `blog.db` SQLite file created automatically)
- `templates/` : HTML templates (Bootstrap)
- `static/` : CSS and images
