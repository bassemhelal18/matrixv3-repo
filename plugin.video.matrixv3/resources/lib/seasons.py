# -*- coding: utf-8 -*-
"""seasons.py - مساعدات مشتركة للمواقع اللي كل موسم فيها صفحة لوحده (Akwam, Moviztime): مفتاح الاسم ورقم الموسم."""
import re
from html import unescape

UNITS = {'الاول': 1, 'الأول': 1, 'الحادي': 1, 'الثاني': 2, 'الثانى': 2, 'الثالث': 3, 'الرابع': 4, 'الخامس': 5, 'السادس': 6,
         'السابع': 7, 'الثامن': 8, 'التاسع': 9, 'العاشر': 10}


def norm(name):
    """مفتاح مقارنة الاسم: حروف وأرقام بس (Grey's و Grey’s نفس الشيء)."""
    return re.sub(r'[\W_]+', '', unescape(name).casefold())


def season_num(title):
    """رقم الموسم من العنوان: أرقام أو ترتيب بالعربي (الثاني، الثالث عشر، العشرون...). مفيش = 1."""
    tail = unescape(title).partition('الموسم')[2].replace('|', ' ')
    m = re.search(r'\d+', tail)
    if m:
        return int(m.group(0))
    unit = 0
    for word in sorted(UNITS, key=len, reverse=True):
        if word in tail:
            unit = UNITS[word]
            break
    if 'العشرون' in tail:
        return 20 + (unit if unit < 10 else 0)  # العشرون / الحادي والعشرون
    if unit and unit < 10 and re.search(r'عشر(?!ون)', tail):
        return 10 + unit  # الحادي عشر .. التاسع عشر
    return unit or 1
