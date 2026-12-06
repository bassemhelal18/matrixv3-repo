# -*- coding: utf-8 -*-
"""تنضيف عناوين الأفلام والمسلسلات من كلام المواقع (مشاهدة، مترجم، اون لاين...).
بيتطبق مركزياً من items.Item على الأفلام والمسلسلات بس. السنة والموسم بيفضلوا."""
import re

_L = r'(?<![\w\u0600-\u06FF])%s(?![\w\u0600-\u06FF])'
# بتتشال في أي مكان (كلمة كاملة)
ANYWHERE = ('وتحميل', 'مشاهدة', 'مشاهده', 'تحميل', 'مترجمة', 'مترجم', 'اون لاين', 'أون لاين', 'اونلاين', 'أونلاين', 'اون-لاين', 'online')
# بتتشال من الأول بس
PREFIX = ('فيلم', 'مسلسل', 'برنامج', 'انمي', 'أنمي')
# بتتشال من الآخر بس (بعد السنة كمان)
TAIL = ('كاملة', 'كامل', 'HD', 'FULL', 'اكتر', 'مباشرة', '1080p', '720p', '480p', 'BluRay', 'WEB-DL')
_ANY = [re.compile(_L % re.escape(w), re.I) for w in ANYWHERE]
_PRE = re.compile(r'^\s*(?:%s)(?![\w\u0600-\u06FF])[\s\-:]*' % '|'.join(map(re.escape, PREFIX)))
_TAIL = re.compile(r'[\s\-:|]*(?<![\w\u0600-\u06FF])(?:%s)\s*$' % '|'.join(map(re.escape, TAIL)), re.I)


def clean(title):
    """'فيلم X 2019 مترجم اون لاين' -> 'X 2019'. لو التنضيف هيفضّي العنوان بنرجّع الأصلي."""
    orig = title or ''
    t = orig
    for rx in _ANY:
        t = rx.sub(' ', t)
    t = re.sub(r'\s+', ' ', t).strip()
    for _ in range(4):
        n = _PRE.sub('', t, count=1)
        n = _TAIL.sub('', n)
        if n == t:
            break
        t = n
    t = re.sub(r'\s+', ' ', t).strip(' -:|')
    return t or orig.strip()
