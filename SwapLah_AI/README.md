# SwapLah AI

Run from this directory using Python 3.13 and PowerShell. Use only the .env in this app directory.

## Setup

```powershell
py -m venv ..\.venv
..\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\.venv\Scripts\python.exe seed_dev.py
```

The optional seed creates five illustrated items and three demo users in a fresh SQLite database. Only use it locally. Log in as 250001a@mymail.nyp.edu.sg with Password123. Try searching for “calculator under $20”. Budget filters support under, below and less than, exclude swap-only listings and use a strict upper bound. This search uses local rules.

## Live smart listings

Create .env if missing and supply DAYTONA_API_KEY and one inference provider key.

For Nosana, set NOSANA_API_KEY and run the following from the app directory with your virtual environment active.

```powershell
python -c "from dotenv import load_dotenv; load_dotenv('.env'); import os, openai; client=openai.OpenAI(api_key=os.environ['NOSANA_API_KEY'],base_url=os.getenv('NOSANA_BASE_URL') or 'https://inference.nosana.com/v1'); print([(m.id,getattr(m,'description','')) for m in client.models.list().data])"
```

Set NOSANA_VISION_MODEL to a served model ID that supports image_url with base64 images. Verify with a known photo. Model availability changes. A Nosana key takes precedence and the app never retries with a different provider. If only text models are available, photo drafting requires a separate vision service.

For Qwen, set QWEN_API_KEY. Configure QWEN_BASE_URL and QWEN_VISION_MODEL for a vision-capable model available to your account. Set separate random signing keys for persistent sessions. Leave LOCAL_DEMO unset. Start with the following commands.

```powershell
$env:LOCAL_DEMO='0'
..\.venv\Scripts\python.exe run.py
```

Open http://127.0.0.1:5055 and choose Sell an Item. PORT overrides the default. Bootstrap loads from a CDN.

- Selecting a photo sends it to a disposable Daytona sandbox. The worker needs Python, pip and network access to install Pillow. It accepts still JPEG, PNG and WebP within a 5 MiB request and 24 megapixels. It corrects orientation, scales to 1280 pixels on the long edge and re-encodes without original metadata. The server requests sandbox deletion in a finally block.
- Only the cleaned JPEG goes to the configured model. Check every suggested detail. Visible features appear in the editable description. Condition requires evidence and the seller chooses pricing. The model can make mistakes. File validation cannot establish authenticity or detect every misleading photo.
- A Daytona error blocks the upload. An inference error leaves the cleaned image for manual entry. The signed session tracks the most recent processed photo. Use one draft tab per session. The server persists the processed photo on confirmation. The legacy JSON API still accepts filename references for compatibility.
- For a local demo with trusted photos, set $env:LOCAL_DEMO='1' before running run.py. This uses a local subprocess without sandbox isolation or AI. Restart after changing modes or credentials.

## Development

Run `..\.venv\Scripts\python.exe -m pytest -q`. Sponsor calls are mocked in tests. The worker tests use real Pillow images.

The Flask factory initializes SQLite and registers the marketplace blueprints. Session cookies protect pages and listing APIs. JWTs support account operations. Users own listings. Offers link buyers to listings, transactions connect trading partners and reviews reference transactions. Reports and admin tools share the same schema and navigation.

Adapted from [SwapLah Marketplace](https://github.com/PhyuSinMyat/SwapLah_MarketPlace) using the application, five SVGs, selected seed records and API tests. No original database or Git history is required.
