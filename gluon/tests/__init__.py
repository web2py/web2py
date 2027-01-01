import os
from .test_admin_default import *
from .test_appadmin import *
from .test_authapi import *
from .test_cache import *
from .test_compileapp import *
from .test_contenttype import *
from .test_contribs import *
from .test_cron import *
from .test_csp_handlers import *
from .test_custom_import import *
from .test_dal import *
from .test_feedparser import *
from .test_fileutils import *
from .test_form import *
from .test_globals import *
from .test_html import *
from .test_http import *
from .test_languages import *
from .test_main import *
from .test_recfile import *
from .test_redis import *
from .test_router import *
from .test_routes import *
if not os.environ.get('W2P_SKIP_SCHEDULER_TESTS'):
    from .test_scheduler import *
from .test_serializers import *
from .test_sqlhtml import *
from .test_storage import *
from .test_tools import *
from .test_utils import *
from .test_web import *
from .test_webservices import *

# The star imports leave one module's fixtures here, and pytest would run them for the whole package.
# unittest finds each module's own fixtures through its test classes, so it does not need these.
del setUpModule, tearDownModule
