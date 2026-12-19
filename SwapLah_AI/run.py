"""Entry point — python run.py starts the dev server."""
import os
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), '.env'))

from app import create_app  # noqa: E402

app = create_app()

if __name__ == '__main__':
    # A02:2025 Security Misconfiguration — never run debug=True in production.
    # debug mode exposes an interactive debugger with full stack traces and
    # local variable values to any user who can trigger an exception.
    debug_mode = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(port=int(os.getenv('PORT', '5055')), debug=debug_mode)


