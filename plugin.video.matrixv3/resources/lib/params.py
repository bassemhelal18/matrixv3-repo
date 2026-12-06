# -*- coding: utf-8 -*-
"""params.py - معالج العناوين الجديد (بديل ParameterHandler القديم).
The new parameter handler. Every plugin URL is built and read here:
  build_url(base, site='arabseed', action='list', sUrl='...') -> plugin://...?...
  Params(sys.argv[2]) -> read the values back, with types.
Values are URL-encoded safely, Arabic text included.
"""
from urllib.parse import urlencode, parse_qsl


def build_url(base, **kw):
    """يبني عنوان plugin من قيم واضحة. None يتشال."""
    clean = {k: v for k, v in kw.items() if v is not None}
    return base + '?' + urlencode(clean)


class Params(object):
    """قيم العنوان الحالي بعد فك الترميز."""

    def __init__(self, query=''):
        self._d = dict(parse_qsl(query.lstrip('?'), keep_blank_values=True))

    def get(self, key, default=''):
        return self._d.get(key, default)

    def get_int(self, key, default=0):
        try:
            return int(self._d.get(key, '') or default)
        except (TypeError, ValueError):
            return default

    def require(self, key):
        """قيمة لازمة؛ يرمي خطأ واضح لو ناقصة."""
        if key not in self._d:
            raise ValueError('missing required param: %s' % key)
        return self._d[key]

    def as_dict(self):
        return dict(self._d)

    def __repr__(self):
        return 'Params(%r)' % self._d
