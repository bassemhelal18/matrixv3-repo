# كل ملف هنا موقع واحد. الاستيراد بيسجّل الـ routes بتاعته.
# Each file here is one site; importing it registers its routes.
from resources.lib.sites import arabseed  # noqa: F401
from resources.lib.sites import faselhd  # noqa: F401
from resources.lib.sites import topcinema  # noqa: F401
from resources.lib.sites import egydead  # noqa: F401
from resources.lib.sites import tuktukcinema  # noqa: F401
from resources.lib.sites import uhdmovies  # noqa: F401
from resources.lib.sites import shahid4u  # noqa: F401
from resources.lib.sites import cimalight  # noqa: F401
from resources.lib.sites import cimawbs  # noqa: F401
from resources.lib.sites import akwam  # noqa: F401
from resources.lib.sites import shooflive  # noqa: F401
from resources.lib.sites import moviztime  # noqa: F401
from resources.lib.sites import taxielcima  # noqa: F401
from resources.lib.sites import laroza  # noqa: F401
# cimanow: متوقف في V3 دلوقتي (بوابة Turnstile). الكود موجود في cimanow.py ومش متسجّل.
# cimanow is parked: its gateway needs Turnstile. Code stays in cimanow.py, not registered.
from resources.lib import tmdbplay  # noqa: F401  (TMDb Helper play route for every site + auto)
