# -*- coding: utf-8 -*-
"""icons.py - أيقونات القوائم (كحلي وأصفر) من resources/media.
Menu art: every menu/site row gets icon + thumb + poster + fanart + clearlogo.
"""
import os

from resources.lib import kodi

# رقم نص القسم -> اسم ملف الأيقونة
BY_STRING_ID = {
    30001: 'arabseed', 30155: 'faselhd', 30186: 'topcinema', 30193: 'egydead', 30234: 'laroza', 30222: 'taxielcima', 30220: 'moviztime', 30218: 'shooflive', 30216: 'akwam', 30214: 'cimawbs', 30212: 'cimalight', 30210: 'shahid4u', 30208: 'uhdmovies', 30206: 'tuktukcinema', 30195: 'all_movies', 30196: 'all_movies', 30197: 'programs', 30198: 'foreign_series', 30199: 'foreign_series', 30200: 'dubbed_series', 30201: 'dubbed_series', 30202: 'plays', 30203: 'cartoon', 30187: 'netflix_series', 30142: 'continue', 30034: 'cimanow', 30002: 'search', 30040: 'settings', 30240: 'favorites',
    30010: 'foreign_movies', 30011: 'arabic_movies', 30012: 'netflix_movies',
    30013: 'asian_movies', 30014: 'turkish_movies', 30015: 'classic',
    30016: 'animation', 30017: 'dubbed_movies', 30018: 'indian_movies',
    30019: 'all_movies', 30020: 'foreign_series', 30021: 'arabic_series',
    30022: 'netflix_series', 30023: 'turkish_series', 30024: 'cartoon',
    30025: 'korean_series', 30026: 'dubbed_series', 30027: 'egyptian_series',
    30028: 'indian_series', 30029: 'wwe', 30030: 'programs', 30031: 'plays',
    30032: 'ramadan', 30033: 'korean_movies',
    30156: 'all_movies', 30157: 'foreign_movies', 30158: 'dubbed_movies', 30159: 'indian_movies',
    30160: 'asian_movies', 30161: 'animation', 30162: 'foreign_series', 30163: 'korean_series',
    30164: 'programs', 30165: 'cartoon',
}


def media(name):
    """مسار أيقونة، أو '' لو الملف مش موجود."""
    path = os.path.join(kodi.addon_path(), 'resources', 'media', name + '.png')
    return path if os.path.exists(path) else ''


def for_string(string_id):
    return media(BY_STRING_ID.get(string_id, ''))


def fanart():
    return os.path.join(kodi.addon_path(), 'fanart.jpg')


def clearlogo():
    return os.path.join(kodi.addon_path(), 'resources', 'art', 'clearlogo.png')
