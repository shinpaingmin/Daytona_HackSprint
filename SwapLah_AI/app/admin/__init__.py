from flask import Blueprint

admin_bp = Blueprint('admin', __name__)

from . import routes  # noqa: E402, F401  (circular import intentional — Flask pattern)
from . import dashboard  # noqa: E402, F401  (US-25 admin dashboard route)
from . import restore  # noqa: E402, F401  (US-28 admin restore removed listing)
from . import audit  # noqa: E402, F401  (US-35 admin audit log)
from . import pages  # noqa: E402, F401  (US-45/US-48 server-rendered admin screens)
