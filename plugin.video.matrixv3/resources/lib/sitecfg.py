# -*- coding: utf-8 -*-
"""sitecfg.py - سجل المواقع: اسم، أيقونة، النطاق الافتراضي، وهل الموقع شغال.
Site registry. One row per site. Settings keys per site:
  site.<id>.enabled   toggle, off = hidden from the main menu and refused by the router
  plugin_<id>.domain  editable link (domain) of the site
Adding a site = one row here + its settings group + its module in sites/.
"""
from urllib.parse import urlsplit

from resources.lib import kodi

# الترتيب هنا هو ترتيب القائمة الرئيسية. label = رقم اسم الموقع في strings.po.
SITES = (
    {'id': 'arabseed', 'label': 30001, 'domain': 'm.myseed.tv', 'search': True},
    {'id': 'faselhd', 'label': 30155, 'domain': 'www.faselhd.cc', 'search': False},
    {'id': 'topcinema', 'label': 30186, 'domain': 'topcinemaa.tv', 'search': False},
    {'id': 'egydead', 'label': 30193, 'domain': 'egweg1.sbs', 'search': False},
    {'id': 'tuktukcinema', 'label': 30206, 'domain': 'tuktukcinemas.com', 'search': False},
    {'id': 'uhdmovies', 'label': 30208, 'domain': 'uhdmovies.ceo', 'search': False},
    {'id': 'shahid4u', 'label': 30210, 'domain': 'shahed4u.here', 'search': False},
    {'id': 'cimalight', 'label': 30212, 'domain': 'e.cimalight.co', 'search': False},
    {'id': 'cimawbs', 'label': 30214, 'domain': 'cima.my-cima.net', 'search': False},
    {'id': 'akwam', 'label': 30216, 'domain': 'akwam.ss', 'search': False},
    {'id': 'shooflive', 'label': 30218, 'domain': 'shooflive.watch', 'search': False},
    {'id': 'moviztime', 'label': 30220, 'domain': 'moviztime.site', 'search': False},
    {'id': 'taxielcima', 'label': 30222, 'domain': '1xb.txcima.com', 'search': False},
    {'id': 'laroza', 'label': 30234, 'domain': 'laroza1.mom', 'search': False},
)
BY_ID = {s['id']: s for s in SITES}


def enabled(site):
    """الموقع شغال؟ (الافتراضي نعم). موقع مش في السجل مش بيتقفل."""
    if site not in BY_ID:
        return True
    return kodi.setting('site.%s.enabled' % site, 'true').lower() != 'false'


def enabled_sites():
    return [s for s in SITES if enabled(s['id'])]


def clean_domain(value, default):
    """نضّف اللي كتبه المستخدم: يشيل https:// و / ومسافات. لو فاضي أو "-" يرجع الافتراضي."""
    v = (value or '').strip().strip('"\'')
    if v in ('', '-'):
        return default
    if '//' in v:
        v = urlsplit(v).netloc or v
    v = v.split('/')[0].strip()
    return v or default


def domain(site):
    """نطاق الموقع من الإعدادات (نظيف)."""
    default = BY_ID[site]['domain'] if site in BY_ID else ''
    return clean_domain(kodi.setting('plugin_%s.domain' % site, default), default)
