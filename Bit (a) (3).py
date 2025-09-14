# -*- coding: utf-8 -*-
# --- START: New Imports for Upgrade ---
import asyncio
import requests # *** REPLACED aiohttp WITH requests ***
import openpyxl
from openpyxl.styles import Font, Alignment
from telethon.sync import TelegramClient
from telethon.sessions import StringSession
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from pathlib import Path
import random
import threading
from concurrent.futures import Future, ThreadPoolExecutor
# --- END: New Imports for Upgrade ---

import telebot
from telebot.types import ReplyKeyboardMarkup, KeyboardButton, InlineKeyboardMarkup, InlineKeyboardButton
import json
import os
import re
import datetime
import pytz
import shutil
import time
import html # Import the html module for escaping
import traceback # Import traceback for detailed error logging
# import csv # Replaced with openpyxl for .xlsx files
from collections import defaultdict
from telebot import apihelper

# --- الإعدادات الأساسية ---
TOKEN = "5637090370:AAFfdzy_dI4OZaInPWMifY_5BP2RFZMvT78"  # ضع التوكن الخاص بك هنا
ADMINS = [1271370568, 1176998498, 7494827587]  # ضع قائمة ID الأدمن هنا

# --- **جديد:** إعدادات الإشعارات والمصداقية ---
# **هام:** هذا هو ID الأدمن الذي سيستقبل كل الرسائل من المستخدمين
NOTIFICATION_ADMIN_ID = 7494827587
# سيتم تعيين ID جروب المصداقية من داخل البوت، لا داعي لتعديله هنا

ADMIN_CONTACT_USERNAME = "@YourAdminUsername"  # هام: أضف هذا السطر الجديد مع اليوزر الخاص بك
TIMEZONE = 'Africa/Cairo'  # توقيت مصر

# --- START: New Advanced Settings ---
# إعدادات حساب تيليجرام لإرسال التقارير (Telethon)
# هام جداً: املأ هذه البيانات من my.telegram.org
API_ID = 26569508  # استبدل هذا بالـ API ID الخاص بك
API_HASH = "cd58d4239aeb0b986750ed2435572a59"  # استبدل هذا بالـ API HASH الخاص بك
SESSION_STRING = None # سيتم إنشاؤه تلقائياً عند أول تشغيل، اتركه فارغاً
RECIPIENT_ID = 1271370568 # هام: ID الشخص أو القناة التي ستستقبل تقارير التسليم

# إعدادات الفاحص التلقائي
UID_CHECK_URL = "https://graph.facebook.com/{}/picture?type=normal"
AUTO_CHECK_SCHEDULE_HOUR = 23 # الساعة 11 مساءً
AUTO_CHECK_SCHEDULE_MINUTE = 50 # و 50 دقيقة

# إعدادات الرسائل التحفيزية وقاعدة القطع المحظورة
BAD_UID_THRESHOLD_PERCENT = 20 # النسبة المئوية للمحظور التي déclencher التحذير (20%)
# --- END: New Advanced Settings ---


# --- إعدادات البوت والـ Async Loop ---
bot = telebot.TeleBot(TOKEN)
telethon_client = None
scheduler = AsyncIOScheduler(timezone=TIMEZONE)

# --- **إصلاح جذري:** نظام تشغيل AsyncIO في خيط منفصل ---
ASYNC_LOOP = None
ASYNC_THREAD = None
# --- نهاية الإصلاح ---

# --- دوال التهريب الدقيقة لـ HTML ---
def escape_html_text(text):
    """
    Escapes special characters in text for use in HTML parse_mode.
    Uses Python's standard html.escape function.
    """
    if text is None:
        return ""
    # escape special characters <, >, & and optionally quotes
    return html.escape(str(text), quote=True)


# --- أسماء الملفات والمجلدات ---
DATA_FILE = "data.json" # يخزن بيانات الدورة الحالية حتى يتم أرشفته (مفتاح الدورة هو تاريخ الديدلاين)
BAD_UID_FILE = "bad_uids.txt" # قائمة الـUIDs المحظورة العامة (للأرشفة التاريخية والفلترة الحالية)
STATE_FILE = "state.json" # يخزن حالة البوت (مثل شرح العمل، المحافظ، آخر يوم تمت معالجته، إعدادات الوقت، الأسعار اليومية، المحظورين، كل المستخدمين)
BACKUP_DIR = "backups" # مجلد النسخ الاحتياطية (الأيام المؤرشفة)
SESSION_FILE = "telethon_bot.session" # ملف جلسة Telethon

# --- تهيئة الملفات والمجلدات عند بدء التشغيل ---
def initialize_files():
    if not os.path.exists(BACKUP_DIR):
        os.makedirs(BACKUP_DIR)
    for file_path in [DATA_FILE, STATE_FILE]:
        # التأكد من وجود الملف وأن حجمه ليس صفراً قبل محاولة القراءة
        if not os.path.exists(file_path) or os.path.getsize(file_path) == 0:
            # حاول قراءة الملف، إذا فشل أو كان فارغاً، اكتب قاموساً فارغاً
            try:
                with open(file_path, "r", encoding='utf-8') as f:
                    content = f.read()
                    if not content.strip(): # إذا كان فارغاً بعد إزالة المسافات البيضاء
                        raise ValueError("File is empty")
                    json.loads(content) # محاولة التحميل للتأكد من أنه JSON صالح
            except (json.JSONDecodeError, FileNotFoundError, ValueError):
                print(f"File {file_path} is missing, empty, or invalid JSON. Initializing with empty dict.")
                with open(file_path, "w", encoding='utf-8') as f:
                    json.dump({}, f, indent=2, ensure_ascii=False) # Add indent for readability


    if not os.path.exists(BAD_UID_FILE) or os.path.getsize(BAD_UID_FILE) == 0:
        print(f"File {BAD_UID_FILE} is missing or empty. Initializing with empty file.")
        with open(BAD_UID_FILE, "w", encoding='utf-8') as f: f.write("")
    ensure_state_lists()

# --- START: النظام المركزي الجديد لإدارة البيانات ---

def load_json_file(filepath):
    """Loads a single JSON file safely."""
    try:
        if os.path.exists(filepath) and os.path.getsize(filepath) > 0:
            with open(filepath, "r", encoding='utf-8') as f:
                data = json.load(f)
                return data if isinstance(data, dict) else {}
        return {}
    except (json.JSONDecodeError, FileNotFoundError, ValueError) as e:
        print(f"Warning: Could not load or parse {filepath}. Error: {e}. Returning empty dict.")
        # **إصلاح:** في حالة تلف الملف، يتم إنشاء نسخة احتياطية تالفة وإعادة تهيئة الملف
        if os.path.exists(filepath):
            try:
                corrupted_backup_path = f"{filepath}_corrupted_{int(time.time())}.bak"
                shutil.copy(filepath, corrupted_backup_path)
                print(f"Created a backup of the corrupted file at: {corrupted_backup_path}")
            except Exception as backup_e:
                print(f"Could not create a backup of the corrupted file {filepath}. Error: {backup_e}")
        return {}


def load_all_data_sources():
    """
    **جديد:** الدالة المركزية لتحميل كل بيانات التسليمات من الملف الحالي والأرشيف.
    Returns a single dictionary where keys are day_keys.
    """
    all_data = {**load_json_file(DATA_FILE)}
    try:
        archive_files = [f for f in os.listdir(BACKUP_DIR) if f.startswith('data_') and f.endswith('.json')]
        for filename in archive_files:
            archived_day_data = load_json_file(os.path.join(BACKUP_DIR, filename))
            all_data.update(archived_day_data)
    except FileNotFoundError:
        print(f"Backup directory '{BACKUP_DIR}' not found. No archives to load.")
    return all_data

def load_bad_uids(filepath=BAD_UID_FILE):
    """Loads bad UIDs from a specific file, returning a set."""
    try:
        if os.path.exists(filepath):
            with open(filepath, "r", encoding='utf-8') as f:
                content = f.read().strip()
                if not content: return set()
                return set(content.split())
        return set()
    except Exception as e:
        print(f"Error loading {filepath}: {e}")
        return set()

def load_all_bad_uids_globally():
    """
    **مُحسّن:** المصدر الموحد لكل UIDs المحظورة.
    """
    all_bad_uids = load_bad_uids(BAD_UID_FILE)
    try:
        for filename in os.listdir(BACKUP_DIR):
            if filename.startswith('bad_uids_') and filename.endswith('.txt'):
                all_bad_uids.update(load_bad_uids(os.path.join(BACKUP_DIR, filename)))
    except FileNotFoundError:
        pass
    return all_bad_uids

def get_price_for_day(day_key, day_data, state):
    """
    **جديد ومحوري:** دالة مركزية للحصول على سعر اليوم الصحيح، سواء من الحالة الحالية أو من إعدادات اليوم المؤرشفة.
    """
    # First, check for archived settings for that specific day
    cycle_settings = day_data.get('_cycle_settings', {})
    price_str = cycle_settings.get('price') # Get price, might be str or float
    if price_str is not None:
        try:
            price = float(price_str)
            if price >= 0.0: # Allow price of 0
                return price
        except (ValueError, TypeError):
             pass # Ignore invalid price format in archive

    # If not found in archive, fall back to the daily_prices dict in state.json
    # This ensures backward compatibility
    price_str_state = state.get('daily_prices', {}).get(day_key)
    if price_str_state is not None:
        try:
            return float(price_str_state)
        except (ValueError, TypeError):
            pass

    return 0.0 # Default price is 0 if nothing is found

# --- دوال مساعدة لإدارة البيانات (حفظ وتحميل الحالة) ---

def save_json_file(data, filepath):
    try:
        # Save to a temporary file first
        temp_filepath = f"{filepath}.tmp"
        with open(temp_filepath, "w", encoding='utf-8') as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        # If saving was successful, replace the original file
        shutil.move(temp_filepath, filepath)
    except Exception as e:
        print(f"Error saving {filepath}: {e}")


def load_data(): return load_json_file(DATA_FILE)
def save_data(data): save_json_file(data, DATA_FILE)

def load_state():
    state = load_json_file(STATE_FILE)
    state.setdefault('banned_users', [])
    state.setdefault('paid_status', {})
    state.setdefault('all_users', {})
    # **إصلاح:** التأكد من عدم فقدان البيانات عند إعادة التشغيل
    state.setdefault('daily_prices', {})
    state.setdefault('daily_input_structure', {})
    state.setdefault('timing_settings', {})
    state.setdefault('polls', {}) # **جديد:** إضافة قسم الاستطلاعات
    state.setdefault('scheduled_settings', {}) # **جديد:** قسم الإعدادات المجدولة
    state.setdefault('ban_help_message', "يرجى مراجعة قواعد العمل والتأكد من جودة التسليمات لتجنب المشاكل المستقبلية.") # **جديد:** رسالة المساعدة
    state['banned_users'] = set(state['banned_users'])
    return state

def save_state(state):
    # Convert set to sorted list before saving to JSON
    state['banned_users'] = sorted(list(state.get('banned_users', set())))
    save_json_file(state, STATE_FILE)


# --- END: النظام المركزي الجديد لإدارة البيانات ---

def extract_uids(text):
    return re.findall(r"\b\d{5,30}\b", text)

# --- دوال التوقيت والدورات اليومية الجديدة ---
def get_cycle_info():
    """
    Calculates the current cycle's date key and submission window times based on configured TIMEZONE.
    The cycle is defined by its deadline.
    """
    local_tz = pytz.timezone(TIMEZONE)
    now_aware = datetime.datetime.now(local_tz)

    # ** التحسين: تحميل الإعدادات من الـ state **
    state = load_state()
    timing_settings = state.get('timing_settings', {})
    # --- **إصلاح:** استخدام المتغيرات المعرفة في النطاق العام عند بدء التشغيل ---
    end_hour = timing_settings.get('end_hour', END_OF_DAY_HOUR)
    end_minute = timing_settings.get('end_minute', END_OF_DAY_MINUTE)
    grace_period = timing_settings.get('grace_minutes', GRACE_PERIOD_MINUTES)


    # Calculate the deadline for TODAY's date at the specified END_OF_DAY time
    today_deadline_naive = datetime.datetime.combine(now_aware.date(), datetime.time(end_hour, end_minute))
    today_deadline_aware = local_tz.localize(today_deadline_naive)

    # Determine the current cycle's deadline and previous cycle's deadline
    if now_aware < today_deadline_aware:
        current_cycle_deadline_aware = today_deadline_aware
        previous_cycle_deadline_aware = current_cycle_deadline_aware - datetime.timedelta(days=1)
    else:
        current_cycle_deadline_aware = today_deadline_aware + datetime.timedelta(days=1)
        previous_cycle_deadline_aware = today_deadline_aware

    day_key = current_cycle_deadline_aware.date().strftime("%Y-%m-%d")
    strict_block_end_aware = previous_cycle_deadline_aware + datetime.timedelta(minutes=grace_period)
    is_strictly_blocked = (now_aware >= previous_cycle_deadline_aware) and (now_aware < strict_block_end_aware)

    # --- تعديل: منطق السماح بالتسليم الآن يعتمد فقط على وقت النهاية
    is_submission_allowed = now_aware < current_cycle_deadline_aware


    return {
        "day_key": day_key,
        "is_strictly_blocked": is_strictly_blocked, # لا يزال مفيداً لمنع البدء المبكر
        "is_submission_allowed": is_submission_allowed, # للتحقق من انتهاء الوقت
        "submission_start_time_str": strict_block_end_aware.strftime("%I:%M %p"),
        "submission_end_time_str": current_cycle_deadline_aware.strftime("%I:%M %p"),
        "raw_submission_start_datetime": strict_block_end_aware,
        "raw_submission_end_datetime": current_cycle_deadline_aware,
    }


# --- وظيفة بدء دورة جديدة (أرشفة + مسح) ---
def start_new_cycle(day_key_to_archive):
    """
    **إصلاح شامل:**
    - يقوم الآن بحفظ نسخة من إعدادات اليوم (السعر، التفاصيل، إلخ) داخل ملف الأرشيف.
    - هذا يضمن دقة الحسابات والتقارير التاريخية بشكل دائم.
    - **تم إصلاح الخلل الرئيسي: لم تعد هذه الدالة تمسح تفاصيل الشغل أو كلمات السر أو المواقع عند بدء دورة جديدة.**
    """
    print(f"🔄 Archiving data for cycle ending on {day_key_to_archive}...")
    current_data = load_data()
    day_data_to_archive = {}

    # --- **تعديل جوهري:** حفظ إعدادات اليوم قبل أرشفتها ---
    state_before_reset = load_state()
    # جلب السعر من القاموس المخصص لهذا اليوم تحديداً
    price_for_archived_day = state_before_reset.get('daily_prices', {}).get(day_key_to_archive, 0.0)
    # جلب هيكل الإدخال المخصص لهذا اليوم تحديداً
    structure_for_archived_day = state_before_reset.get('daily_input_structure', {}).get(day_key_to_archive, 4)

    cycle_settings_to_archive = {
        'work_details': state_before_reset.get('work_details', 'N/A'),
        'allowed_passwords': state_before_reset.get('allowed_passwords', []),
        'allowed_sites': state_before_reset.get('allowed_sites', []),
        'allowed_domains': state_before_reset.get('allowed_domains', []),
        'price': price_for_archived_day,
        'input_structure': structure_for_archived_day,
    }

    if current_data and day_key_to_archive in current_data:
        day_data_to_archive[day_key_to_archive] = current_data[day_key_to_archive]
        # --- **تعديل:** إضافة إعدادات اليوم المحفوظة إلى بيانات الأرشفة ---
        day_data_to_archive[day_key_to_archive]['_cycle_settings'] = cycle_settings_to_archive

    if day_data_to_archive:
        archive_data_path = os.path.join(BACKUP_DIR, f"data_{day_key_to_archive}.json")
        save_json_file(day_data_to_archive, archive_data_path)
        print(f"✅ Data for cycle ending on {day_key_to_archive} archived with its settings.")
        # حذف بيانات اليوم المؤرشف فقط من الملف الحالي
        del current_data[day_key_to_archive]
        save_data(current_data)
        print(f"✅ Data for cycle ending on {day_key_to_archive} cleared from current data file.")
    else:
        print(f"🔍 No current data found for cycle ending on {day_key_to_archive} to archive.")

    if os.path.exists(BAD_UID_FILE) and os.path.getsize(BAD_UID_FILE) > 0:
        archive_bad_uids_path = os.path.join(BACKUP_DIR, f"bad_uids_{day_key_to_archive}.txt")
        try:
            # نقل الملف بدلاً من نسخه لضمان عدم وجود تكرار
            shutil.move(BAD_UID_FILE, archive_bad_uids_path)
            print(f"✅ Bad UIDs list for {day_key_to_archive} archived.")
            # إنشاء ملف بايظ جديد وفارغ للدورة الجديدة
            with open(BAD_UID_FILE, "w", encoding='utf-8') as f: f.write("")
        except Exception as e:
            print(f"Error archiving bad uids file: {e}")
            # في حالة الخطأ، على الأقل قم بمسح الملف الحالي
            with open(BAD_UID_FILE, "w", encoding='utf-8') as f: f.write("")

    # --- **إصلاح جوهري: تم حذف الأسطر التي تمسح الإعدادات** ---
    print("🔄 Resetting state for the new cycle...")
    state = load_state()

    # أهم خطوة: تحديث اليوم المعالج لمنع إعادة التشغيل
    new_day_key = get_cycle_info()['day_key']
    state['last_processed_day'] = new_day_key

    # --- START: NEW - Scheduled Settings Logic ---
    scheduled_settings = state.get('scheduled_settings', {})
    if new_day_key in scheduled_settings:
        print(f"Found scheduled settings for {new_day_key}. Applying them now.")
        settings_for_today = scheduled_settings[new_day_key]

        if 'price' in settings_for_today:
            state['daily_prices'][new_day_key] = settings_for_today['price']
        if 'password' in settings_for_today:
            # Assuming single password for simplicity, can be adapted for multiple
            state['allowed_passwords'] = [settings_for_today['password']]
        if 'structure' in settings_for_today:
            state['daily_input_structure'][new_day_key] = settings_for_today['structure']

        # Remove the applied schedule
        del state['scheduled_settings'][new_day_key]
        notification_text = f"✅ <b>تم تطبيق الإعدادات المجدولة بنجاح ليوم {new_day_key}</b>\n\n- السعر: {settings_for_today.get('price', 'N/A')}\n- كلمة السر: {settings_for_today.get('password', 'N/A')}"
        send_admin_notification(notification_text)
    else:
        print(f"No scheduled settings for {new_day_key}. Using previous day's settings as fallback.")
        notification_text = f"⚠️ <b>بدأ يوم جديد ({new_day_key}) بإعدادات الأمس</b>\n\nلم يتم العثور على إعدادات مجدولة لهذا اليوم، لذا تم استخدام إعدادات اليوم السابق. يرجى المراجعة والتحديث إذا لزم الأمر."
        send_admin_notification(notification_text)
    # --- END: NEW - Scheduled Settings Logic ---

    # مسح سعر اليوم السابق من الحالة (لأنه تم أرشفته بالفعل)
    if day_key_to_archive in state.get('daily_prices', {}):
        del state['daily_prices'][day_key_to_archive]
    if day_key_to_archive in state.get('daily_input_structure', {}):
        del state['daily_input_structure'][day_key_to_archive]

    save_state(state)
    print("✅ Cycle state has been updated for the new cycle. Admin settings are preserved.")


# --- واجهات المستخدم والأدمن ---
def get_user_markup():
    """
    --- تعديل: تم إعادة ترتيب الأزرار لتكون أكثر منطقية للمستخدم. ---
    """
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add(KeyboardButton("📤 تسليم الشغل"))
    markup.add(KeyboardButton("📋 تفاصيل وقواعد اليوم"), KeyboardButton("📊 إحصائياتي"))
    markup.add(KeyboardButton("💳 رقم محفظتي"), KeyboardButton("ℹ️ شرح الشغل"))
    markup.add(KeyboardButton("📞 التواصل مع الأدمن"))
    return markup


def get_admin_markup():
    """
    **إصلاح شامل:** تم تحويل لوحة الأدمن إلى أقسام رئيسية لتسهيل الاستخدام.
    """
    markup = ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    # --- الأقسام الرئيسية ---
    markup.add(KeyboardButton("📝 الإدارة اليومية"), KeyboardButton("💰 القسم المالي"))
    markup.add(KeyboardButton("🛡️ إدارة المحتوى والفلاتر"), KeyboardButton("👥 إدارة المستخدمين"))
    markup.add(KeyboardButton("⚙️ الإعدادات العامة للبوت"))
    return markup


# --- دوال عرض قوائم الأدمن الفرعية (النظام الجديد) ---
def show_daily_management_menu(chat_id, message_id=None):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("📝 تعديل تفاصيل الشغل", callback_data="admin:set_details"),
        InlineKeyboardButton("💰 تحديد سعر اليوم", callback_data="admin:set_price")
    )
    markup.add(
        InlineKeyboardButton("📜 تحديد هيكل الإدخال", callback_data="admin:set_structure"),
        # **تعديل:** تغيير وظيفة الزر
        InlineKeyboardButton("📑 عرض UIDs ليوم معين", callback_data="admin:view_uids_start")
    )
    markup.add(
        InlineKeyboardButton("📊 إحصائيات وتقارير", callback_data="admin:stats_reports"),
        InlineKeyboardButton("📁 قسم التصدير", callback_data="admin:export_menu")
    )
    # --- START: New Button ---
    markup.add(InlineKeyboardButton("🗓️ إعدادات الأيام القادمة", callback_data="admin:schedule_settings"))
    # --- END: New Button ---
    text = "📝 *قسم الإدارة اليومية:*\n\nاختر الإجراء المطلوب."
    if message_id:
        try:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="Markdown")
        except apihelper.ApiException: # If message is not modified
             pass
    else:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="Markdown")

def show_financial_menu(chat_id):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("💰 القسم المالي (تقارير)", callback_data="admin:financial_reports"))
    markup.add(InlineKeyboardButton("💵 قسم القبض السريع", callback_data="admin:payout_start"))
    markup.add(InlineKeyboardButton("🔍 بحث UID", callback_data="admin:search_uid"))
    bot.send_message(chat_id, "💰 *القسم المالي:*\n\nاختر الإجراء المطلوب.", reply_markup=markup, parse_mode="Markdown")

def show_content_filter_menu(chat_id):
    markup = InlineKeyboardMarkup(row_width=2)
    markup.add(
        InlineKeyboardButton("🔑 إدارة كلمات السر", callback_data="admin:manage_passwords"),
        InlineKeyboardButton("⚙️ إدارة المواقع", callback_data="admin:manage_sites")
    )
    markup.add(
        InlineKeyboardButton("🛡️ إدارة الدومينات", callback_data="admin:manage_domains"),
        InlineKeyboardButton("🧹 استقبال المحظور", callback_data="admin:manage_bad_uids")
    )
    markup.add(InlineKeyboardButton("ℹ️ تعديل شرح الشغل العام", callback_data="admin:set_explanation"))
    # --- START: New Button ---
    markup.add(InlineKeyboardButton("💬 تعديل رسالة القطع المحظورة", callback_data="admin:set_ban_help_message"))
    # --- END: New Button ---
    bot.send_message(chat_id, "🛡️ *قسم إدارة المحتوى والفلاتر:*\n\nاختر الإجراء المطلوب.", reply_markup=markup, parse_mode="Markdown")

def show_user_management_menu(chat_id):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("👥 قائمة المستخدمين", callback_data="admin:list_users"))
    markup.add(InlineKeyboardButton("🚫 حظر / رفع حظر", callback_data="admin:ban_unban_menu"))
    markup.add(InlineKeyboardButton("✉️ مراسلة مستخدم", callback_data="admin:contact_user"))
    markup.add(InlineKeyboardButton("📢 بث رسالة للجميع", callback_data="admin:broadcast"))
    # **جديد:** زر قسم الاستطلاعات
    markup.add(InlineKeyboardButton("📊 قسم الاستطلاعات", callback_data="admin:polls_menu"))
    bot.send_message(chat_id, "👥 *قسم إدارة المستخدمين:*\n\nاختر الإجراء المطلوب.", reply_markup=markup, parse_mode="Markdown")

def show_general_settings_menu(chat_id):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("⏰ إدارة التوقيت", callback_data="admin:timing_settings"))
    markup.add(InlineKeyboardButton("⚙️ إعدادات البوت (المصداقية)", callback_data="admin:bot_settings"))
    bot.send_message(chat_id, "⚙️ *قسم الإعدادات العامة:*\n\nاختر الإجراء المطلوب.", reply_markup=markup, parse_mode="Markdown")

# --- **جديد:** دالة مساعدة لإنشاء رسالة التنبيه النهائية ---
def generate_final_warning_message(state):
    """Generates the comprehensive final warning message."""
    cycle_info = get_cycle_info()
    deadline_str = cycle_info['submission_end_time_str']

    passwords = state.get('allowed_passwords', [])
    sites = state.get('allowed_sites', [])

    message_parts = [
        "‼️ <b>تنبيه هام وتأكيد على قواعد التسليم التلقائي</b> ‼️",
        f"\nآخر موعد للتسليم هو الساعة <b>{deadline_str}</b> بتوقيت القاهرة  النظام يغلق تلقائياً.",
    ]

    if passwords:
        message_parts.append("\n<b>يجب</b> استخدام كلمة السر التالية فقط:")
        message_parts.append(f"<pre>{html.escape(chr(10).join(passwords))}</pre>")

    if sites:
        message_parts.append("<b>يجب</b> استخدام إحدى المواقع/البريدات التالية فقط:")
        message_parts.append(f"<pre>{html.escape(chr(10).join(sites))}</pre>")

    message_parts.append(
        "\n🚨 <b>تنبيه تلقائي:</b> النظام مبرمج على <b>رفض أي تسليم</b> لا يلتزم بالقواعد المذكورة أعلاه (التوقيت، كلمة السر، والموقع المعتمد) بشكل <u>تلقائي وفوري</u>. لن يتم قبول أي شغل بعد الموعد النهائي أو بمعلومات خاطئة تحت أي ظرف."
    )

    return "\n".join(message_parts)

# --- معالجات الأوضاع الخاصة (استقبال مدخلات من الأدمن) - مع نظام التواصل ---
def handle_stateful_admin_actions(msg):
    state = load_state()
    mode = state.get('mode', '')
    user_id_str = str(msg.chat.id)
    text = msg.text.strip()

    if not mode or not f':{user_id_str}' in mode:
        return False

    action_parts = mode.split(':')
    action = action_parts[0]

    def exit_mode_and_save():
        # A more robust way to clear the mode without affecting other state data
        if 'mode' in state: del state['mode']
        if 'reply_to_user' in state: del state['reply_to_user']
        # **جديد:** مسح بيانات الاستطلاع المؤقتة
        if 'temp_poll_question' in state: del state['temp_poll_question']
        # --- START: New data to clear ---
        if 'schedule_date' in state: del state['schedule_date']
        # --- END: New data to clear ---
        save_state(state)

    # --- START: New Scheduled Settings handlers ---
    if action == 'awaiting_scheduled_price':
        date_key = state.get('schedule_date')
        if not date_key:
            bot.reply_to(msg, "❌ حدث خطأ، لم يتم العثور على التاريخ المحدد. يرجى البدء من جديد.")
            exit_mode_and_save()
            return True
        try:
            price = float(text.replace(',', '.'))
            if price < 0: raise ValueError("Price cannot be negative")
            if 'scheduled_settings' not in state: state['scheduled_settings'] = {}
            if date_key not in state['scheduled_settings']: state['scheduled_settings'][date_key] = {}
            state['scheduled_settings'][date_key]['price'] = price
            state['mode'] = f'awaiting_scheduled_password:{user_id_str}'
            save_state(state)
            bot.reply_to(msg, f"✅ تم حفظ السعر: {price:.2f}\n\nالآن أرسل <b>كلمة السر</b> ليوم {date_key}.")
        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح موجب (مثلاً: `1.5` أو `2`).")
        return True

    if action == 'awaiting_scheduled_password':
        date_key = state.get('schedule_date')
        if not date_key:
            bot.reply_to(msg, "❌ حدث خطأ، لم يتم العثور على التاريخ المحدد. يرجى البدء من جديد.")
            exit_mode_and_save()
            return True
        password = text
        if 'scheduled_settings' not in state: state['scheduled_settings'] = {}
        if date_key not in state['scheduled_settings']: state['scheduled_settings'][date_key] = {}
        state['scheduled_settings'][date_key]['password'] = password
        state['mode'] = f'awaiting_scheduled_structure:{user_id_str}'
        save_state(state)
        bot.reply_to(msg, f"✅ تم حفظ كلمة السر.\n\nالآن أرسل <b>هيكل الإدخال (رقم)</b> ليوم {date_key}.")
        return True

    if action == 'awaiting_scheduled_structure':
        date_key = state.get('schedule_date')
        if not date_key:
            bot.reply_to(msg, "❌ حدث خطأ، لم يتم العثور على التاريخ المحدد. يرجى البدء من جديد.")
            exit_mode_and_save()
            return True
        try:
            parts_count = int(text)
            if not (2 <= parts_count <= 10): raise ValueError("Number out of range")
            if 'scheduled_settings' not in state: state['scheduled_settings'] = {}
            if date_key not in state['scheduled_settings']: state['scheduled_settings'][date_key] = {}
            state['scheduled_settings'][date_key]['structure'] = parts_count

            # All done, finalize and report
            final_settings = state['scheduled_settings'][date_key]
            exit_mode_and_save() # This also saves the state
            bot.reply_to(msg, (
                f"✅ <b>اكتملت جدولة الإعدادات ليوم {date_key}!</b>\n\n"
                f"<b>السعر:</b> {final_settings.get('price', 'N/A')}\n"
                f"<b>كلمة السر:</b> {final_settings.get('password', 'N/A')}\n"
                f"<b>هيكل الإدخال:</b> {final_settings.get('structure', 'N/A')} أجزاء\n\n"
                "<i>سيتم تطبيق هذه الإعدادات تلقائياً في بداية اليوم المحدد.</i>"
            ), parse_mode="HTML")

        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح فقط (بين 2 و 10).")
        return True
    # --- END: New Scheduled Settings handlers ---

    # --- START: New Ban Help Message handler ---
    if action == 'awaiting_ban_help_message':
        state['ban_help_message'] = text
        exit_mode_and_save()
        bot.reply_to(msg, f"✅ تم تحديث رسالة التحذير بنجاح.\n\n<b>معاينة:</b>\n{text}")
        return True
    # --- END: New Ban Help Message handler ---

    # --- **جديد:** معالجة إنشاء الاستطلاع ---
    if action == 'awaiting_poll_question':
        if len(text) < 5:
            bot.reply_to(msg, "❌ السؤال قصير جداً. يرجى إرسال سؤال واضح.")
            return True
        state['temp_poll_question'] = text
        state['mode'] = f'awaiting_poll_options:{user_id_str}'
        save_state(state)
        bot.reply_to(msg, "✅ تم حفظ السؤال.\n\nالآن أرسل خيارات الاستطلاع، كل خيار في سطر منفصل.")
        return True

    if action == 'awaiting_poll_options':
        options = [opt.strip() for opt in text.splitlines() if opt.strip()]
        if len(options) < 2:
            bot.reply_to(msg, "❌ يجب إرسال خيارين على الأقل، كل خيار في سطر.")
            return True

        question = state.get('temp_poll_question')
        if not question:
            bot.reply_to(msg, "❌ حدث خطأ، لم يتم العثور على سؤال الاستطلاع. يرجى البدء من جديد.")
            exit_mode_and_save()
            return True

        # إنشاء الاستطلاع
        poll_id = str(int(time.time()))
        if 'polls' not in state: state['polls'] = {}
        state['polls'][poll_id] = {
            'question': question,
            'options': options,
            'votes': {}, # {user_id: option_index}
            'created_at': datetime.datetime.now(pytz.timezone(TIMEZONE)).strftime('%Y-%m-%d %H:%M')
        }
        exit_mode_and_save() # يتم الحفظ في الدالة
        save_state(state)

        bot.reply_to(msg, f"✅ تم إنشاء الاستطلاع بنجاح (ID: {poll_id}).")
        # عرض معاينة للاستطلاع مع زر الإرسال
        show_poll_details(msg.chat.id, poll_id)
        return True

    # --- **ميزة جديدة:** معالجة تعديل سعر يوم سابق ---
    if action == 'awaiting_past_price':
        day_key_to_modify = action_parts[1]
        try:
            new_price = float(text.replace(',', '.'))
            if new_price < 0: raise ValueError("Price cannot be negative")

            archive_filename = f"data_{day_key_to_modify}.json"
            archive_filepath = os.path.join(BACKUP_DIR, archive_filename)

            if not os.path.exists(archive_filepath):
                bot.reply_to(msg, f"❌ خطأ: لم يتم العثور على ملف الأرشيف لليوم {day_key_to_modify}.")
                exit_mode_and_save()
                return True

            archived_data = load_json_file(archive_filepath)
            if day_key_to_modify not in archived_data:
                 bot.reply_to(msg, f"❌ خطأ: لم يتم العثور على بيانات داخل ملف الأرشيف لليوم {day_key_to_modify}.")
                 exit_mode_and_save()
                 return True

            # الوصول إلى إعدادات الدورة وتحديث السعر
            if '_cycle_settings' not in archived_data[day_key_to_modify]:
                archived_data[day_key_to_modify]['_cycle_settings'] = {}
            archived_data[day_key_to_modify]['_cycle_settings']['price'] = new_price

            save_json_file(archived_data, archive_filepath)
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ <b>تم التحديث بنجاح!</b>\n\nأصبح السعر الجديد ليوم <code>{day_key_to_modify}</code> هو: <b>{new_price:.2f}</b>\n\n<i>سيتم استخدام هذا السعر في كل التقارير المالية والحسابات القادمة لهذا اليوم.</i>", parse_mode="HTML")

        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح موجب (مثلاً: <code>1.5</code> أو <code>2</code>).")
        return True


    # --- **جديد:** معالجة إعدادات البوت ---
    if action == 'awaiting_credibility_group_id':
        try:
            group_id = int(text)
            # Group IDs from telegram are negative
            state['credibility_group_id'] = group_id
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ تم تحديث ID جروب المصداقية بنجاح إلى: <code>{group_id}</code>", parse_mode="HTML")
        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال ID صحيح (رقم).")
        return True

    # --- معالجة رد الأدمن على المستخدم (تم الإصلاح) ---
    if action == 'awaiting_admin_reply':
        target_user_id = state.get('reply_to_user')
        exit_mode_and_save() # اخرج من الوضع أولاً
        if not target_user_id:
            bot.reply_to(msg, "حدث خطأ، لم يتم العثور على المستخدم للرد عليه.")
            return True
        try:
            reply_message = f"📬 <b>رد من الإدارة:</b>\n\n{html.escape(text)}"
            bot.send_message(target_user_id, reply_message, parse_mode="HTML")
            bot.reply_to(msg, f"✅ تم إرسال ردك إلى المستخدم <code>{target_user_id}</code> بنجاح.", parse_mode="HTML")
        except Exception as e:
            bot.reply_to(msg, f"❌ فشل إرسال الرد. قد يكون المستخدم قد حظر البوت.\nالخطأ: {e}")
        return True

    # --- تعديل: معالجة بدء الأدمن للتواصل مع مستخدم ---
    elif action == 'awaiting_user_to_contact':
        exit_mode_and_save()
        search_query = text.lower().replace('@', '')
        all_users = state.get('all_users', {})
        found_user_id, username = None, None

        if search_query.isdigit() and search_query in all_users:
            found_user_id = search_query
        else:
            for uid, uinfo in all_users.items():
                if uinfo.get('username', '').lower() == search_query:
                    found_user_id = uid
                    break

        if found_user_id:
            username = all_users.get(found_user_id, {}).get('username', f"ID_{found_user_id}")
            state['mode'] = f'awaiting_direct_admin_message:{found_user_id}:{user_id_str}'
            save_state(state)
            bot.reply_to(msg, f"تم العثور على المستخدم @{username}. أرسل الآن رسالتك له مباشرة.", parse_mode="HTML")
        else:
            bot.reply_to(msg, "❌ لم يتم العثور على مستخدم بهذا اليوزر أو الـ ID.")
        return True

    elif action == 'awaiting_direct_admin_message':
        target_user_id = action_parts[1]
        exit_mode_and_save()
        try:
            direct_message = f"🔔 <b>رسالة من الإدارة:</b>\n\n{html.escape(text)}"
            bot.send_message(int(target_user_id), direct_message, parse_mode="HTML")
            bot.reply_to(msg, f"✅ تم إرسال رسالتك إلى المستخدم <code>{target_user_id}</code> بنجاح.", parse_mode="HTML")
        except Exception as e:
            bot.reply_to(msg, f"❌ فشل إرسال الرسالة. قد يكون المستخدم قد حظر البوت.\nالخطأ: {e}")
        return True

    # --- معالجة البحث عن مستخدم لعرض إحصائياته ---
    elif action == 'awaiting_stats_user_search':
        exit_mode_and_save()
        search_query = text.lower().replace('@', '')
        all_users = state.get('all_users', {})
        found_user_id = None

        if search_query.isdigit() and search_query in all_users:
            found_user_id = search_query
        else:
            for uid, uinfo in all_users.items():
                if uinfo.get('username', '').lower() == search_query:
                    found_user_id = uid
                    break

        if found_user_id:
            generate_user_performance_report(chat_id=msg.chat.id, target_user_id=found_user_id)
        else:
            bot.reply_to(msg, "❌ لم يتم العثور على مستخدم بهذا اليوزر أو الـ ID.")
        return True

    # --- معالجة أوامر الحظر / رفع الحظر الرئيسية ---
    elif action in ['awaiting_user_to_ban', 'awaiting_user_to_unban']:
        exit_mode_and_save()
        search_query = text.lower().replace('@', '')
        all_users = state.get('all_users', {})
        banned_users = state.get('banned_users', set())
        found_user_id = None

        if search_query.isdigit() and search_query in all_users:
            found_user_id = search_query
        else:
            for uid, uinfo in all_users.items():
                if uinfo.get('username', '').lower() == search_query:
                    found_user_id = uid
                    break

        if not found_user_id:
            bot.reply_to(msg, "❌ لم يتم العثور على مستخدم بهذا اليوزر أو الـ ID.")
            return True

        username = all_users.get(found_user_id, {}).get('username', f"ID_{found_user_id}")

        if action == 'awaiting_user_to_ban':
            if found_user_id in banned_users:
                bot.reply_to(msg, f"⚠️ المستخدم @{username} محظور بالفعل.")
            else:
                banned_users.add(found_user_id)
                state['banned_users'] = banned_users
                save_state(state)
                bot.reply_to(msg, f"✅ تم حظر المستخدم @{username} بنجاح.")
                try: bot.send_message(int(found_user_id), "🚫 تم حظرك من استخدام البوت بواسطة الأدمن.")
                except: pass

        elif action == 'awaiting_user_to_unban':
            if found_user_id not in banned_users:
                bot.reply_to(msg, f"⚠️ المستخدم @{username} غير محظور بالفعل.")
            else:
                banned_users.remove(found_user_id)
                state['banned_users'] = banned_users
                save_state(state)
                bot.reply_to(msg, f"✅ تم رفع الحظر عن المستخدم @{username} بنجاح.")
                try: bot.send_message(int(found_user_id), "✅ تم رفع الحظر عنك بواسطة الأدمن.")
                except: pass
        return True

    # --- معالجة تعديل التوقيت ---
    elif action == 'awaiting_deadline_time':
        try:
            hour, minute = map(int, text.split(':'))
            if not (0 <= hour < 24 and 0 <= minute < 60): raise ValueError("Invalid time format")
            if 'timing_settings' not in state: state['timing_settings'] = {}
            state['timing_settings']['end_hour'] = hour
            state['timing_settings']['end_minute'] = minute
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ تم تحديث وقت نهاية اليوم بنجاح إلى <b>{hour:02d}:{minute:02d}</b>.", parse_mode="HTML")
        except ValueError:
            bot.reply_to(msg, "❌ صيغة غير صحيحة. يرجى إرسال الوقت بصيغة <b>HH:MM</b> (مثال: <code>18:30</code>).", parse_mode="HTML")
        return True

    elif action == 'awaiting_grace_period':
        try:
            minutes = int(text)
            if not (0 <= minutes <= 1440): raise ValueError("Invalid minutes")
            if 'timing_settings' not in state: state['timing_settings'] = {}
            state['timing_settings']['grace_minutes'] = minutes
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ تم تحديث فترة المنع بعد الديدلاين إلى <b>{minutes}</b> دقيقة.", parse_mode="HTML")
        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح فقط (عدد الدقائق).")
        return True

    # --- (بقية الحالات تبقى كما هي) ---
    elif action == 'awaiting_work_explanation':
        state['work_explanation'] = text # Don't escape here, escape on display
        exit_mode_and_save()
        bot.reply_to(msg, "✅ تم تحديث الشرح العام للشغل بنجاح.")
        return True

    elif action == 'awaiting_details':
        state['work_details'] = text # Don't escape here, escape on display
        exit_mode_and_save()
        bot.reply_to(msg, "✅ تم تحديث تفاصيل شغل اليوم بنجاح.")

        # --- تعديل: إرسال رسائل معاينة شاملة للأدمن ---
        try:
            bot.send_message(msg.chat.id, "--- (معاينة لما سيراه المستخدم عند طلب التفاصيل) ---")

            # أولاً، معاينة التفاصيل الأساسية
            details = state.get('work_details', 'لم يتم التحديد.')
            bot.send_message(msg.chat.id, f"<b>📜 تفاصيل وقواعد اليوم:</b>\n\n<pre>{escape_html_text(details)}</pre>", parse_mode="HTML")

            # إرسال كلمات السر إن وجدت (مع تنسيق pre للنسخ)
            passwords = state.get('allowed_passwords', [])
            if passwords:
                passwords_text = "\n".join(passwords)
                bot.send_message(msg.chat.id, f"🔑 <b>كلمات السر المعتمدة لليوم (للنسخ):</b>\n<pre>{html.escape(passwords_text)}</pre>", parse_mode="HTML")

            # ** إرسال المواقع/البريدات (مع تنسيق pre للنسخ) **
            sites = state.get('allowed_sites', [])
            if sites:
                sites_text = "\n".join(sites)
                bot.send_message(msg.chat.id, f"🌐 <b>المواقع/البريدات المعتمدة لليوم (للنسخ):</b>\n<pre>{html.escape(sites_text)}</pre>", parse_mode="HTML")

            # ثانياً، إرسال التنبيه النهائي المجمع الذي يحتوي على كل شيء آخر
            final_warning_preview = generate_final_warning_message(state)
            bot.send_message(msg.chat.id, final_warning_preview, parse_mode="HTML")

        except Exception as e:
            print(f"Error sending auto-messages after details update: {e}")
            bot.send_message(msg.chat.id, "تم تحديث التفاصيل، ولكن حدث خطأ أثناء إرسال رسائل المعاينة.")
        return True


    elif action == 'awaiting_price':
        try:
            price = float(text.replace(',', '.'))
            if price < 0: raise ValueError("Price cannot be negative")
            cycle_info = get_cycle_info()
            day_key = cycle_info['day_key']
            if 'daily_prices' not in state: state['daily_prices'] = {}
            state['daily_prices'][day_key] = price
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ تم تحديد سعر اليوم ({escape_html_text(day_key)}) بنجاح: <b>{price:.2f}</b>", parse_mode="HTML")

            # --- **تعديل:** إرسال إشعار بداية اليوم للمستخدمين ---
            try:
                all_users = state.get('all_users', {})
                if not all_users: # **إصلاح:** التحقق من وجود مستخدمين قبل الإرسال
                    print("No users found to send start of day notification.")
                    return True

                deadline_str = cycle_info['submission_end_time_str']
                notification_text = (
                    f"🔔 <b>إشعار بداية اليوم</b> 🔔\n\n"
                    f"بدأ يوم عمل جديد، نسأل الله لنا ولكم الرزق والبركة.\n\n"
                    f"💰 <b>سعر اليوم هو:</b> {price:.2f}\n"
                    f"⏰ <b>آخر موعد للتسليم هو:</b> {deadline_str} بتوقيت القاهرة."
                )
                sent_count = 0
                banned_users = state.get('banned_users', set())
                for user_id_target in all_users.keys():
                    if user_id_target not in banned_users:
                        try:
                            bot.send_message(int(user_id_target), notification_text, parse_mode="HTML")
                            sent_count += 1
                            time.sleep(0.05) # لإبطاء الإرسال وتجنب حظر تيليجرام
                        except apihelper.ApiException as api_e:
                            if api_e.result.status_code == 403: # المستخدم حظر البوت
                                 print(f"User {user_id_target} has blocked the bot. Skipping.")
                            else:
                                 print(f"API Error sending notification to {user_id_target}: {api_e}")
                        except Exception as e_inner:
                            print(f"General Error sending notification to {user_id_target}: {e_inner}")

                bot.send_message(msg.chat.id, f"ℹ️ تم إرسال إشعار بداية اليوم إلى {sent_count} مستخدم.", parse_mode="HTML")
            except Exception as e:
                print(f"Failed to send start of day notification: {e}")

        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح موجب (مثلاً: <code>1.5</code> أو <code>2</code>).", parse_mode="HTML")
        return True

    elif action == 'awaiting_input_structure':
        try:
            parts_count = int(text)
            if not (2 <= parts_count <= 10): raise ValueError("Number out of range")
            day_key = get_cycle_info()['day_key']
            if 'daily_input_structure' not in state: state['daily_input_structure'] = {}
            state['daily_input_structure'][day_key] = parts_count
            exit_mode_and_save()
            bot.reply_to(msg, f"✅ تم تحديد هيكل الإدخال لليوم بنجاح.\n<b>مطلوب الآن: {parts_count} أجزاء</b>.", parse_mode="HTML")
        except ValueError:
            bot.reply_to(msg, "❌ خطأ. يرجى إرسال رقم صحيح فقط (بين 2 و 10).")
        return True

    # --- START: تعديل جوهري لنظام المحظور ---
    elif action == 'awaiting_bad_uids':
        newly_submitted_bad_uids = set(extract_uids(text))
        exit_mode_and_save()
        if not newly_submitted_bad_uids:
            bot.reply_to(msg, "⚠️ لم يتم العثور على UIDs صالحة في النص المرسل.")
            return True

        # 1. تحديث ملف المحظور الرئيسي
        current_bad_uids_on_file = load_bad_uids()
        newly_added_to_main_list = newly_submitted_bad_uids - current_bad_uids_on_file
        if not newly_added_to_main_list:
            bot.reply_to(msg, "✅ تم استلام القائمة. كل الـ UIDs المرسلة موجودة بالفعل في قائمة المحظور العامة. لم يتم إجراء أي تغيير.", parse_mode="HTML")
            handle_bad_uid_management_menu(msg)
            return True

        all_bad_uids = current_bad_uids_on_file.union(newly_added_to_main_list)
        with open(BAD_UID_FILE, "w", encoding='utf-8') as f:
            f.write("\n".join(sorted(list(all_bad_uids))))

        # 2. البحث الشامل في كل البيانات (الحالية والمؤرشفة)
        bot.reply_to(msg, f"✅ تم إضافة <b>{len(newly_added_to_main_list)}</b> UID جديد لقائمة المحظور العامة.\n"
                         f"جاري الآن تحليل <b>كل التسليمات التاريخية</b> وإرسال الإشعارات للمستخدمين المتأثرين...", parse_mode="HTML")

        # تحميل كل مصادر البيانات مرة واحدة
        all_data_sources = load_all_data_sources()

        # هيكل لتجميع المستخدمين المتأثرين والقطع المحظورة لكل يوم
        # {user_id: {'username': '...', 'newly_bad_by_day': {day_key: set()}}}
        affected_users_info = defaultdict(lambda: {'username': '', 'newly_bad_by_day': defaultdict(set)})

        # بدء البحث الشامل
        for day_key, day_data in all_data_sources.items():
            if not isinstance(day_data, dict): continue
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue

                user_uids_on_day = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}

                # البحث عن تقاطع بين UIDs المستخدم في هذا اليوم و UIDs المحظورة الجديدة فقط
                found_bad = newly_added_to_main_list.intersection(user_uids_on_day)

                if found_bad:
                    affected_users_info[user_id]['username'] = user_info.get('username', f"ID_{user_id}")
                    affected_users_info[user_id]['newly_bad_by_day'][day_key].update(found_bad)

        # 3. إرسال الإشعارات المفصلة وبناء تقرير للأدمن
        notifications_sent_count = 0
        admin_report_lines = ["<b>📊 تقرير معالجة المحظور التاريخي:</b>"]

        if not affected_users_info:
            bot.send_message(msg.chat.id, "✅ تم تحديث قائمة المحظور العامة. لم يتم العثور على أي من الـ UIDs الجديدة في تسليمات أي مستخدم (الحالية أو المؤرشفة).", parse_mode="HTML")
            handle_bad_uid_management_menu(msg)
            return True

        for user_id, user_data in affected_users_info.items():
            notifications_sent_count += 1
            username = user_data['username']

            # بناء رسالة المستخدم
            user_message_parts = [
                "‼️ <b>تنبيه بخصوص تسليماتك</b> ‼️\n\n"
                "﴿ وَأَوْفُوا الْكَيْلَ إِذَا كِلْتُمْ وَزِنُوا بِالْقِسْطَاسِ الْمُسْتَقِيمِ ۚ ذَٰلِكَ خَيْرٌ وَأَحْسَنُ تَأْوِيلًا ﴾\n\n"
                "عوضك الله خيراً، ونسأله أن يبارك في رزقك. بعد المراجعة، تم تحديد القطع التالية كـ 'محظورة' من تسليماتك:",
            ]

            total_new_bad_for_user = 0
            for day_key, bad_uids_on_day in sorted(user_data['newly_bad_by_day'].items()):
                total_new_bad_for_user += len(bad_uids_on_day)
                user_message_parts.append(f"\n- <b>من يوم {day_key}:</b>\n<pre>{escape_html_text(chr(10).join(sorted(list(bad_uids_on_day))))}</pre>")

            user_message_parts.append("\n<i>تم تحديث جميع إحصائياتك وتقاريرك المالية تلقائيًا لتعكس هذا التغيير.</i>")

            try:
                bot.send_message(int(user_id), "\n".join(user_message_parts), parse_mode="HTML")
                admin_report_lines.append(f"✅ @{escape_html_text(username)}: تم إشعاره بـ {total_new_bad_for_user} قطعة من أيام مختلفة.")
            except Exception as e:
                print(f"Failed to send historical bad UID notification to user {user_id}: {e}")
                admin_report_lines.append(f"❌ @{escape_html_text(username)}: فشل الإشعار (قد يكون حظر البوت).")

        # إرسال التقرير النهائي للأدمن
        send_admin_notification("\n".join(admin_report_lines))
        handle_bad_uid_management_menu(msg)
        return True
    # --- END: تعديل جوهري لنظام المحظور ---

    elif action == 'awaiting_search_uid':
        uid_to_find = text.strip()
        exit_mode_and_save()
        all_data = load_all_data_sources()
        found_days = []
        found_in_bad_list = uid_to_find in load_all_bad_uids_globally()

        for day_key, day_data in sorted(all_data.items(), reverse=True):
            if not isinstance(day_data, dict): continue
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
                entries = user_info.get("entries", [])
                for entry in entries:
                    if uid_to_find in entry:
                        username = user_info.get('username', f'ID_{user_id}')
                        found_days.append(f"يوم <b>{day_key}</b> بواسطة @{escape_html_text(username)}")
                        break # Move to next user

        result_message = [f"🔎 <b>نتائج البحث عن UID:</b> <code>{uid_to_find}</code>\n"]
        if found_days:
            result_message.append("<b>تم تسليمه في الأيام التالية:</b>")
            result_message.extend(found_days)
        else:
            result_message.append("❌ لم يتم العثور على هذا الـ UID في أي تسليمات تاريخية.")

        result_message.append("\n" + ("✅ موجود في قائمة المحظور العامة." if found_in_bad_list else "ℹ️ غير موجود في قائمة المحظور العامة."))
        bot.reply_to(msg, "\n".join(result_message), parse_mode="HTML")
        return True

    elif action == 'awaiting_broadcast_message':
        all_users = state.get('all_users', {})
        exit_mode_and_save()
        if not all_users:
            bot.reply_to(msg, "⚠️ لم يتم العثور على أي مستخدمين في قاعدة البيانات.")
            return True

        bot.reply_to(msg, f"⏳ جاري إرسال رسالتك إلى {len(all_users)} مستخدم...")
        sent_count, failed_count = 0, 0
        banned_users = state.get('banned_users', set())
        for user_id_target_str in all_users.keys():
            if user_id_target_str not in banned_users:
                try:
                    bot.send_message(int(user_id_target_str), text, parse_mode="HTML")
                    sent_count += 1
                    time.sleep(0.1)
                except Exception as e:
                    failed_count += 1
                    print(f"Broadcast failed for user {user_id_target_str}: {e}")
        report = f"✅ اكتمل البث!\n- نجح الإرسال لـ: <b>{sent_count}</b>\n- فشل الإرسال لـ: <b>{failed_count}</b>"
        bot.send_message(user_id_str, report, parse_mode="HTML")
        return True

    # ** تعديل: دمج معالجات القوائم في مكان واحد **
    elif action in ['awaiting_allowed_passwords', 'awaiting_allowed_sites', 'awaiting_allowed_domains']:
        items_to_add = [item.strip() for item in text.splitlines() if item.strip()]
        exit_mode_and_save()
        if not items_to_add:
            bot.reply_to(msg, "لم يتم إرسال أي مدخلات.")
            return True

        # تحديد المفتاح والأسماء بناءً على الإجراء
        if action == 'awaiting_allowed_passwords':
            list_key = 'allowed_passwords'
            item_name_plural = "كلمات السر"
        elif action == 'awaiting_allowed_sites':
            list_key = 'allowed_sites'
            item_name_plural = "المواقع"
        else: # 'awaiting_allowed_domains'
            list_key = 'allowed_domains'
            item_name_plural = "الدومينات"

        current_list = state.get(list_key, [])
        new_items_count = 0
        added_items = []
        for item in items_to_add:
            # For domains, store them in lowercase
            item_to_store = item.lower() if list_key == 'allowed_domains' else item
            if item_to_store not in current_list:
                current_list.append(item_to_store)
                new_items_count += 1
                added_items.append(item)

        if new_items_count > 0:
            state[list_key] = sorted(current_list)
            bot.reply_to(msg, f"✅ تم إضافة {new_items_count} عنصر جديد إلى قائمة {item_name_plural}.\n<pre>{html.escape(chr(10).join(added_items))}</pre>", parse_mode="HTML")
        else:
             bot.reply_to(msg, "لم تتم إضافة أي عناصر جديدة (قد تكون موجودة مسبقًا).")

        save_state(state)
        return True

    return False

# --- **جديد:** دالة لتسجيل أو تحديث بيانات المستخدم ---
def register_user(msg):
    """
    تسجل المستخدم الجديد أو تحدث بيانات المستخدم الحالي (اليوزر)
    في قائمة 'all_users' الموجودة في ملف state.json.
    هذا يضمن أن البوت يتعرف دائماً على المستخدمين النشطين.
    """
    try:
        user_id = msg.from_user.id
        user_id_str = str(user_id)
        # نحصل على اليوزر، وإذا لم يكن موجوداً، ننشئ يوزر افتراضي
        username = msg.from_user.username or f"user_{user_id_str}"

        state = load_state()
        all_users = state.get('all_users', {})

        # التحقق مما إذا كان المستخدم غير موجود أو قام بتغيير اليوزر الخاص به
        if user_id_str not in all_users or all_users.get(user_id_str, {}).get('username') != username:
            all_users[user_id_str] = {'username': username}
            state['all_users'] = all_users
            save_state(state)
            print(f"User {username} (ID: {user_id_str}) was registered/updated.")
    except Exception as e:
        print(f"Error in register_user: {e}")

# --- START: New Motivational Messages ---
def get_random_motivational_phrase():
    phrases = [
        "بارك الله في رزقك ✨",
        "عمل متقن، استمر في التألق! 🚀",
        "ممتاز! نتطلع للمزيد من إبداعك. 😊",
        "سبحان الله وبحمده، سبحان الله العظيم.",
        "اللهم صلِّ وسلم على نبينا محمد.",
        "استغفر الله العظيم وأتوب إليه.",
        "رزقك الله من حيث لا تحتسب. 🙏",
        "سبحان الرزاق ذو القوة المتين.",
        "رزقنا الله وإياكم من واسع فضله.",
        "لا حول ولا قوة إلا بالله.",
        "الحمد لله الذي بنعمته تتم الصالحات."
    ]
    return random.choice(phrases)
# --- END: New Motivational Messages ---

# --- START: FINAL CHECKER LOGIC USING requests LIBRARY ---
def check_uid_sync(session, uid, full_debug=False):
    """
    **النسخة النهائية باستخدام requests:**
    - تستخدم مكتبة requests الأكثر استقرارًا.
    - ترجع tuple يحتوي على (الحالة، سبب تفصيلي) لتشخيص المشاكل.
    """
    url = UID_CHECK_URL.format(uid)
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36',
    }

    debug_info = {}
    if full_debug:
        debug_info['Request URL'] = url
        debug_info['Request Headers'] = headers

    try:
        # verify=False يتجاوز مشاكل شهادات SSL
        response = session.get(url, headers=headers, allow_redirects=True, timeout=15, verify=False)

        final_url = response.url
        status_code = response.status_code

        if full_debug:
            debug_info['Final URL'] = final_url
            debug_info['Status Code'] = status_code
            debug_info['Response Headers'] = dict(response.headers)

        if status_code != 200:
            reason = f"رمز الحالة HTTP {status_code}"
            return ('invalid_status_code', reason, debug_info) if full_debug else ('invalid_status_code', reason)

        if 'scontent' in final_url:
            reason = f"الرابط النهائي: ...{final_url[-50:]}"
            return ('valid', reason, debug_info) if full_debug else ('valid', reason)
        else:
            reason = f"إعادة توجيه لرابط غير صحيح: ...{final_url[-50:]}"
            return ('invalid_redirect', reason, debug_info) if full_debug else ('invalid_redirect', reason)

    except requests.exceptions.Timeout:
        reason = "انتهى وقت الطلب (Timeout)"
        if full_debug: debug_info['Error'] = 'TimeoutError'
        return ('timeout_error', reason, debug_info) if full_debug else ('timeout_error', reason)
    except requests.exceptions.RequestException as e:
        reason = f"خطأ في الشبكة: {type(e).__name__}"
        if full_debug: debug_info['Error'] = str(e)
        return ('network_error', reason, debug_info) if full_debug else ('network_error', reason)
    except Exception as e:
        print(f"Error checking UID {uid}: {e}")
        reason = f"خطأ غير متوقع: {str(e)}"
        if full_debug: debug_info['Error'] = traceback.format_exc()
        return ('unknown_error', reason, debug_info) if full_debug else ('unknown_error', reason)

async def run_checks_in_background(uids_to_check, full_debug=False):
    """
    **النسخة النهائية:**
    - تستخدم ThreadPoolExecutor لتشغيل دالة requests المتزامنة بشكل غير متزامن.
    """
    loop = asyncio.get_running_loop()
    results = {}

    with ThreadPoolExecutor(max_workers=50) as executor: # 50 خيطًا للفحص المتوازي
        with requests.Session() as session:
            # إنشاء قائمة من المهام التي سيتم تنفيذها
            tasks = [loop.run_in_executor(executor, check_uid_sync, session, uid, full_debug) for uid in uids_to_check]

            # انتظار اكتمال جميع المهام
            responses = await asyncio.gather(*tasks)

            # ربط النتائج بالـ UIDs
            for i, uid in enumerate(uids_to_check):
                results[uid] = responses[i]

    return results

def run_async_check_wrapper(coro):
    """
    هذه الدالة المتزامنة ترسل الآن الكوروتين بأمان إلى حلقة asyncio
    التي تعمل في خيط منفصل، مما يمنع أي تضارب.
    """
    if not ASYNC_LOOP or not ASYNC_LOOP.is_running():
        print("CRITICAL: AsyncIO loop is not running. Cannot perform checks.")
        future = Future()
        future.set_exception(RuntimeError("AsyncIO loop not running"))
        return future.result()

    future = asyncio.run_coroutine_threadsafe(coro, ASYNC_LOOP)

    try:
        return future.result(timeout=120)  # Timeout of 2 minutes for the whole batch
    except Exception as e:
        print(f"Error getting result from async thread: {e}")
        raise e

# --- END: FINAL CHECKER LOGIC ---


# --- معالج رسائل المستخدم العادي ---
def handle_user_actions(msg):
    user_id = msg.from_user.id
    user_id_str = str(user_id)
    username = msg.from_user.username or f"user_{user_id_str}"
    text = msg.text.strip()
    state = load_state()
    data = load_data()

    # --- **تحسين جوهري**: التحقق من الضغط على زر أثناء وجوده في وضع معين ---
    user_is_in_mode = state.get('mode', '').endswith(f':{user_id_str}')
    message_is_a_button = text in ["📤 تسليم الشغل", "📋 تفاصيل وقواعد اليوم", "📊 إحصائياتي", "💳 رقم محفظتي", "ℹ️ شرح الشغل", "📞 التواصل مع الأدمن"]

    if user_is_in_mode and message_is_a_button:
        state['mode'] = ''
        save_state(state)
        bot.send_message(user_id, "✅ تم إلغاء العملية السابقة.")


    # --- معالجة وضع انتظار الرسالة للأدمن ---
    if state.get('mode') == f'awaiting_contact_message:{user_id_str}':
        state['mode'] = ''
        save_state(state)
        forward_text = (
            f"📩 <b>رسالة جديدة من مستخدم:</b>\n"
            f"<b>الاسم:</b> @{username} (ID: <code>{user_id_str}</code>)\n\n"
            f"<b>الرسالة:</b>\n{html.escape(text)}"
        )
        markup = InlineKeyboardMarkup()
        markup.add(InlineKeyboardButton("✍️ الرد على المستخدم", callback_data=f"admin_start_reply:{user_id_str}"))
        send_admin_notification(forward_text, markup)
        bot.reply_to(msg, "✅ تم إرسال رسالتك إلى الإدارة بنجاح. سيتم الرد عليك هنا قريبًا.")
        return

    # --- معالجة وضع انتظار المحفظة ---
    if state.get('mode') == f'awaiting_wallet:{user_id_str}':
        if message_is_a_button:
            pass
        else:
            if 'wallets' not in state: state['wallets'] = {}
            state['wallets'][user_id_str] = text
            state['mode'] = ''
            save_state(state)
            bot.reply_to(msg, f"✅ <b>تم تحديث رقم محفظتك بنجاح.</b>\n\nرقمك الجديد هو:\n<code>{escape_html_text(text)}</code>", parse_mode="HTML")
            return


    if text == "📤 تسليم الشغل":
        cycle_info = get_cycle_info()
        if not cycle_info['is_submission_allowed']:
            deadline_str = cycle_info['submission_end_time_str']
            bot.reply_to(msg, f"⛔️⛔️ <b>انتهى وقت التسليم نهائياً</b> ⛔️⛔️\n\nتم إغلاق دورة العمل الحالية الساعة {deadline_str}.\n<u>لن يتم قبول أي تسليمات جديدة تحت أي ظرف.</u>", parse_mode="HTML")
            return
        if cycle_info['is_strictly_blocked']:
            start_str = cycle_info['submission_start_time_str']
            bot.reply_to(msg, f"⛔ <b>فترة التسليم مغلقة حاليًا.</b>\nيمكنك البدء في تسليم الدورة القادمة بعد الساعة {start_str}.", parse_mode="HTML")
            return

        state['mode'] = f'awaiting_submission:{user_id_str}'
        save_state(state)
        bot.reply_to(msg, "✅ <b>أنت الآن في وضع التسليم.</b>\n\nأرسل الشغل الخاص بك في رسالة واحدة.\n\n<i>💡 لإلغاء العملية، اضغط على أي زر آخر في القائمة.</i>", parse_mode="HTML")
        return

    elif text == "📋 تفاصيل وقواعد اليوم":
        details = state.get('work_details', 'لم يقم الأدمن بتحديد تفاصيل اليوم بعد.')
        bot.reply_to(msg, f"<b>📜 تفاصيل وقواعد اليوم:</b>\n\n<pre>{escape_html_text(details)}</pre>", parse_mode="HTML")
        time.sleep(0.5)
        passwords = state.get('allowed_passwords', [])
        if passwords:
            passwords_text = "\n".join(passwords)
            bot.send_message(msg.chat.id, f"🔑 <b>كلمة السر المعتمدة لليوم (للنسخ):</b>\n<pre>{html.escape(passwords_text)}</pre>", parse_mode="HTML")
        time.sleep(0.5)
        sites = state.get('allowed_sites', [])
        if sites:
            sites_text = "\n".join(sites)
            bot.send_message(msg.chat.id, f"🌐 <b>المواقع/البريدات المعتمدة لليوم:</b>\n<pre>{html.escape(sites_text)}</pre>", parse_mode="HTML")
        final_warning = generate_final_warning_message(state)
        bot.send_message(msg.chat.id, final_warning, parse_mode="HTML")

    elif text == "📊 إحصائياتي":
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("📈 إحصائيات دورة اليوم", callback_data="user_stats:today"))
        markup.add(InlineKeyboardButton("💰 السجل المالي (آخر 7 دورات)", callback_data="user_stats:history"))
        bot.reply_to(msg, "اختر نوع الإحصائيات التي تريد عرضها:", reply_markup=markup)

    elif text == "💳 رقم محفظتي":
        current_wallet = state.get('wallets', {}).get(user_id_str, 'لم تقم بتسجيل رقم محفظة بعد.')
        state['mode'] = f'awaiting_wallet:{user_id_str}'
        save_state(state)
        bot.reply_to(msg, f"<b>رقم محفظتك الحالي هو:</b>\n<code>{escape_html_text(current_wallet)}</code>\n\n"
                         "لتغييره أو تسجيله لأول مرة، <b>أرسل الرقم الجديد الآن.</b>\n\n<i>💡 لإلغاء العملية، اضغط على أي زر آخر في القائمة.</i>", parse_mode="HTML")
        return

    elif text == "ℹ️ شرح الشغل":
        explanation = state.get('work_explanation', 'لا يوجد شرح متوفر حاليًا من قبل الإدارة.')
        bot.reply_to(msg, f"<b>ℹ️ شرح عام للشغل:</b>\n\n<pre>{escape_html_text(explanation)}</pre>", parse_mode="HTML")

    elif text == "📞 التواصل مع الأدمن":
        state['mode'] = f'awaiting_contact_message:{user_id_str}'
        save_state(state)
        bot.reply_to(msg, "<b>أنت الآن في وضع التواصل مع الإدارة.</b>\nاكتب رسالتك وسيتم إرسالها إلى الأدمن مباشرة.\n\n<i>💡 لإلغاء العملية، اضغط على أي زر آخر في القائمة.</i>", parse_mode="HTML")
        return

    # --- START: REVAMPED SUBMISSION AND LIVE CHECKING LOGIC (WITH DIAGNOSTICS) ---
    if state.get('mode') == f'awaiting_submission:{user_id_str}':
        try:
            cycle_info = get_cycle_info()
            day_key = cycle_info['day_key']

            if not cycle_info['is_submission_allowed']:
                deadline_str = cycle_info['submission_end_time_str']
                bot.reply_to(msg, f"⛔️⛔️⛔️ <b>فات الأوان! انتهى الوقت!</b> ⛔️⛔️⛔️\n\nتم إغلاق دورة التسليم في تمام الساعة {deadline_str}. <b><u>هذا التسليم لم ولن يتم استلامه.</u></b>", parse_mode="HTML")
                return

            state_for_filter = load_state()
            allowed_domains = [d.lower() for d in state_for_filter.get('allowed_domains', [])]
            allowed_passwords = state_for_filter.get('allowed_passwords', [])
            input_parts_count = state_for_filter.get('daily_input_structure', {}).get(day_key, 4)

            all_historical_uids = load_all_historical_uids()
            lines = text.splitlines()

            temp_valid_entries, uids_to_check = [], set()
            duplicate_uids, bad_format, bad_password, bad_domain = [], [], [], []

            # --- Step 1: Initial Synchronous Filtering ---
            for line in lines:
                line = line.strip()
                if not line: continue

                parts = [p.strip() for p in line.split(':', input_parts_count - 1)]
                if len(parts) != input_parts_count:
                    bad_format.append(line)
                    continue

                uid_list = extract_uids(parts[0])
                if not uid_list:
                    bad_format.append(line)
                    continue
                uid = uid_list[0]

                if uid in all_historical_uids:
                    duplicate_uids.append(uid)
                    continue

                last_part = parts[-1].lower()
                if allowed_domains and '@' in last_part:
                    try:
                        domain_part = last_part.split('@', 1)[1]
                        if domain_part not in allowed_domains:
                            bad_domain.append(line)
                            continue
                    except IndexError:
                        bad_domain.append(line)
                        continue

                password_part = parts[1]
                if allowed_passwords and password_part not in allowed_passwords:
                    bad_password.append(line)
                    continue

                temp_valid_entries.append((line, uid))
                uids_to_check.add(uid)

            # --- Step 2: Asynchronous Live UID Checking ---
            live_check_bad_uids = set()
            rejection_reasons = defaultdict(int) # **جديد:** لتجميع أسباب الرفض
            if uids_to_check:
                wait_msg = bot.reply_to(msg, f"⏳ تم الفلترة الأولية... جاري الآن الفحص المباشر لـ {len(uids_to_check)} قطعة جديدة. الرجاء الانتظار...")
                check_coro = run_checks_in_background(list(uids_to_check))
                check_results = run_async_check_wrapper(check_coro)
                for uid, (status, reason) in check_results.items():
                    if status != 'valid':
                        live_check_bad_uids.add(uid)
                        rejection_reasons[reason] += 1
                try:
                    bot.delete_message(wait_msg.chat.id, wait_msg.message_id)
                except:
                    pass

            # --- Step 3: Final Processing and Saving ---
            valid_entries, live_check_rejected_lines = [], []
            if live_check_bad_uids:
                # Add newly found bad UIDs to the main list
                current_bad_on_file = load_bad_uids()
                updated_bad_uids = current_bad_on_file.union(live_check_bad_uids)
                with open(BAD_UID_FILE, "w", encoding='utf-8') as f:
                    f.write("\n".join(sorted(list(updated_bad_uids))))

            for line, uid in temp_valid_entries:
                if uid in live_check_bad_uids:
                    live_check_rejected_lines.append(line)
                else:
                    valid_entries.append(line)

            if valid_entries:
                if day_key not in data: data[day_key] = {}
                if user_id_str not in data[day_key]:
                    data[day_key][user_id_str] = {"username": username, "entries": []}
                data[day_key][user_id_str]["entries"].extend(valid_entries)
                save_data(data)

            # --- Step 4: Construct and Send Feedback ---
            feedback = f"✅ <b>تمت معالجة تسليمك.</b>\n{get_random_motivational_phrase()}\n\n"
            feedback += f"📥 <b>القطع المقبولة: {len(valid_entries)}</b>\n"

            errors = []
            if bad_format: errors.append(f"❌ <b>صيغة خاطئة:</b> {len(bad_format)}")
            if duplicate_uids: errors.append(f"🔄 <b>مكرر:</b> {len(duplicate_uids)}")
            if bad_domain: errors.append(f"🛡️ <b>دومين مرفوض:</b> {len(bad_domain)}")
            if bad_password: errors.append(f"🔑 <b>باسورد مرفوض:</b> {len(bad_password)}")
            if live_check_rejected_lines: errors.append(f"❗️ <b>محظور (فحص مباشر):</b> {len(live_check_rejected_lines)}")

            if errors:
                feedback += "\n<b>ملخص الأخطاء المرفوضة:</b>\n" + "\n".join(errors)

            bot.reply_to(msg, feedback, parse_mode="HTML")

            if valid_entries or rejection_reasons:
                num_errors = len(bad_format) + len(duplicate_uids) + len(bad_domain) + len(bad_password) + len(live_check_rejected_lines)
                submission_notification = (f"📥 <b>تسليم جديد من @{escape_html_text(username)}</b>\n\n✅ <b>العدد المقبول:</b> {len(valid_entries)}\n❌ <b>الأخطاء المرفوضة:</b> {num_errors}")

                # **جديد:** إضافة تفاصيل أسباب الرفض في إشعار الأدمن
                if rejection_reasons:
                    submission_notification += "\n\n<b>تفاصيل رفض الفحص المباشر:</b>"
                    for reason, count in rejection_reasons.items():
                        submission_notification += f"\n- <code>{escape_html_text(reason)}</code>: {count} مرة"

                send_admin_notification(submission_notification)

        except Exception as e:
            print(f"CRITICAL ERROR during submission processing for user {user_id_str}: {e}")
            traceback.print_exc()
            bot.reply_to(msg, "❌ حدث خطأ فني أثناء معالجة تسليمك. تم إبلاغ الإدارة. يرجى المحاولة مرة أخرى أو التواصل مع الأدمن.")
            admin_alert = f"🔥 <b>خطأ حرج في نظام التسليم!</b> 🔥\n\nفشلت معالجة تسليم من المستخدم @{username} (<code>{user_id_str}</code>).\n\n<b>الخطأ:</b>\n<pre>{html.escape(str(e))}</pre>"
            send_admin_notification(admin_alert)
        finally:
            current_state = load_state()
            if 'mode' in current_state and current_state.get('mode') == f'awaiting_submission:{user_id_str}':
                current_state['mode'] = ''
                save_state(current_state)
    # --- END: REVAMPED SUBMISSION AND LIVE CHECKING LOGIC ---
# --- هذا هو الكود النهائي والصحيح الوحيد الذي يجب أن يكون موجوداً ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('cal:'))
def handle_calendar_callback(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id)
        return

    try:
        # دائماً أجب على الـ callback فوراً لمنع التجمد
        bot.answer_callback_query(call.id)

        parts = call.data.split(':')
        action = parts[1]
        params = parts[2:]
        now = datetime.datetime.now(pytz.timezone(TIMEZONE))

        if action == 'ignore':
            return

        # --- التعامل مع اختيار اليوم ---
        if action == 'day':
            year, month, day = map(int, params)
            selected_date = datetime.date(year, month, day)

            if selected_date < now.date():
                bot.answer_callback_query(call.id, "لا يمكن تحديد تاريخ في الماضي.", show_alert=True)
                return

            date_key = selected_date.strftime("%Y-%m-%d")
            state = load_state()
            state['mode'] = f'awaiting_scheduled_price:{call.from_user.id}'
            state['schedule_date'] = date_key
            save_state(state)
            bot.edit_message_text(
                f"✅ تم تحديد التاريخ: <b>{date_key}</b>\n\n"
                "الرجاء إرسال <b>سعر الوحدة</b> لهذا اليوم.",
                call.message.chat.id,
                call.message.message_id,
                parse_mode="HTML"
            )
            return

        # --- التعامل مع تغيير الشهر (يتطلب معالجة مختلفة للـ params) ---
        year, month = int(params[0]), int(params[1])

        if action == 'prev-month':
            new_date = datetime.date(year, month, 1) - datetime.timedelta(days=1)
            new_markup = create_calendar(new_date.year, new_date.month)
            bot.edit_message_text(
                "🗓️ <b>جدولة الإعدادات المستقبلية</b>\n\nاختر التاريخ الذي تريد تعيين إعداداته:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=new_markup,
                parse_mode="HTML"
            )

        elif action == 'next-month':
            new_date = datetime.date(year, month, 28) + datetime.timedelta(days=4)
            new_markup = create_calendar(new_date.year, new_date.month)
            bot.edit_message_text(
                "🗓️ <b>جدولة الإعدادات المستقبلية</b>\n\nاختر التاريخ الذي تريد تعيين إعداداته:",
                call.message.chat.id,
                call.message.message_id,
                reply_markup=new_markup,
                parse_mode="HTML"
            )

    except Exception as e:
        print(f"CRITICAL ERROR in calendar callback: {e}")
        traceback.print_exc()
        try:
            bot.send_message(call.from_user.id, f"حدث خطأ فني في التقويم: {e}")
        except:
            pass
# --- نهاية الكود الصحيح ---
# --- قسم إدارة التوقيت (الجديد والمفعّل) ---
def handle_timing_management(msg_or_call):
    chat_id = msg_or_call.chat.id if hasattr(msg_or_call, 'chat') else msg_or_call.message.chat.id
    state = load_state()
    timing_settings = state.get('timing_settings', {})
    end_hour = timing_settings.get('end_hour', END_OF_DAY_HOUR)
    end_minute = timing_settings.get('end_minute', END_OF_DAY_MINUTE)
    grace_minutes = timing_settings.get('grace_minutes', GRACE_PERIOD_MINUTES)

    text = (
        f"⏰ <b>إدارة التوقيت</b>\n\n"
        f"هنا يمكنك التحكم في أوقات دورة العمل اليومية.\n\n"
        f"<b>الإعدادات الحالية:</b>\n"
        f"- <b>وقت نهاية اليوم (الديدلاين):</b> <code>{end_hour:02d}:{end_minute:02d}</code>\n"
        f"- <b>فترة المنع بعد الديدلاين:</b> <code>{grace_minutes}</code> دقيقة\n\n"
        f"اختر الإعداد الذي تريد تعديله:"
    )

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("⚙️ تعديل وقت نهاية اليوم (HH:MM)", callback_data="timing:set_deadline"))
    markup.add(InlineKeyboardButton("⚙️ تعديل فترة المنع (دقائق)", callback_data="timing:set_grace"))
    bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data.startswith('timing:'))
def handle_timing_callbacks(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "أنت لست أدمن.")
        return

    bot.answer_callback_query(call.id, text=f"تم اختيار: {call.data}")
    action = call.data.split(':')[1]
    admin_id_str = str(call.from_user.id)
    state = load_state()

    if action == 'set_deadline':
        state['mode'] = f'awaiting_deadline_time:{admin_id_str}'
        save_state(state)
        bot.send_message(call.message.chat.id, "أرسل الآن وقت نهاية اليوم الجديد بصيغة <b>HH:MM</b> (نظام 24 ساعة).\nمثال: <code>18:00</code>", parse_mode="HTML")

    elif action == 'set_grace':
        state['mode'] = f'awaiting_grace_period:{admin_id_str}'
        save_state(state)
        bot.send_message(call.message.chat.id, "أرسل الآن فترة المنع الجديدة بالدقائق.\nمثال: <code>30</code>")

# --- قسم قائمة اليوزرات (مع إصلاحات) ---
def handle_users_list_start(message_or_call):
    is_callback = hasattr(message_or_call, 'message')
    chat_id = message_or_call.message.chat.id if is_callback else message_or_call.chat.id
    message_id = message_or_call.message.message_id if is_callback else None

    state = load_state()
    all_users = state.get('all_users', {})

    if not all_users:
        bot.send_message(chat_id, "⚠️ لا توجد بيانات مستخدمين مسجلة.", reply_markup=get_admin_markup())
        return

    users_to_sort = [(user_id, user_info.get("username", f"ID: {user_id}")) for user_id, user_info in all_users.items()]
    sorted_users = sorted(users_to_sort, key=lambda item: item[1].lower())

    markup = InlineKeyboardMarkup(row_width=1)
    for user_id, username in sorted_users:
        markup.add(InlineKeyboardButton(f"👤 @{escape_html_text(username)}", callback_data=f"user_details:{user_id}"))

    if state.get('banned_users'):
         markup.add(InlineKeyboardButton("🚫 قائمة المستخدمين المحظورين", callback_data="banned_users_list_callback"))

    text = "👥 <b>قائمة جميع المستخدمين</b>\n\nاختر مستخدمًا لعرض تفاصيله:"

    try:
        if is_callback:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Error in handle_users_list_start: {e}")
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")

# --- **تعديل:** معالج جديد لعرض UIDs ليوم معين ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('uid_display:'))
def handle_uid_display_callbacks(call):
    if call.from_user.id not in ADMINS: return
    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    command = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    if command == 'show_week':
        week_start_str = parts[2]
        show_daily_selection_menu(chat_id, message_id, week_start_str, "عرض UIDs ليوم معين", "uid_display")
    elif command == 'back_to_weeks':
        show_weekly_selection_menu(chat_id, message_id, "عرض UIDs ليوم معين", "uid_display", is_callback=True)
    elif command == 'select_day':
        day_key = parts[2]
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton(f"✅ عرض السليم ليوم {day_key}", callback_data=f"list_uids:valid:{day_key}"))
        markup.add(InlineKeyboardButton(f"❌ عرض المحظور ليوم {day_key}", callback_data=f"list_uids:bad:{day_key}"))
        markup.add(InlineKeyboardButton(f"📋 عرض الكل ليوم {day_key}", callback_data=f"list_uids:all:{day_key}"))
        # زر رجوع
        day_date = datetime.datetime.strptime(day_key, "%Y-%m-%d").date()
        week_start_date = day_date - datetime.timedelta(days=day_date.weekday())
        week_start_str = week_start_date.strftime("%Y-%m-%d")
        markup.add(InlineKeyboardButton("« رجوع لقائمة الأيام", callback_data=f"uid_display:show_week:{week_start_str}"))
        bot.edit_message_text(f"اختر نوع الـ UIDs التي تريد عرضها لدورة اليوم ({day_key}):", chat_id, message_id, reply_markup=markup)


# --- NEW HANDLER: Callback for listing UIDs (Valid, Bad, All) ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('list_uids:'))
def handle_list_uids_callback(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return

    bot.answer_callback_query(call.id)
    chat_id = call.message.chat.id

    # --- START: إصلاح ---
    # دائماً نستخدم القائمة الكاملة للبايظ
    complete_bad_uids = load_all_bad_uids_globally()
    # --- END: إصلاح ---

    try:
        _, list_type, day_key = call.data.split(':')
        print(f"DEBUG: list_uids callback for type: {list_type}, day: {day_key}")

        # Determine data source and load data
        day_data = {}
        all_data = load_all_data_sources()
        day_data = all_data.get(day_key, {})

        if not day_data:
            bot.send_message(chat_id, f"لا توجد بيانات ليوم {escape_html_text(day_key)}.")
            return

        # Extract all unique UIDs for the day
        all_unique_uids_for_day = set()
        for user_info in day_data.values():
            if not isinstance(user_info, dict): continue
            for entry in user_info.get("entries", []):
                all_unique_uids_for_day.update(extract_uids(entry))

        if not all_unique_uids_for_day:
            bot.send_message(chat_id, f"لا توجد UIDات مسجلة في يوم {escape_html_text(day_key)}.")
            return

        # Filter UIDs based on type using the complete bad list
        uids_to_show = []
        title = ""
        if list_type == 'valid':
            uids_to_show = sorted([uid for uid in all_unique_uids_for_day if uid not in complete_bad_uids])
            title = f"✅ الـUIDات السليمة ليوم {escape_html_text(day_key)}"
        elif list_type == 'bad':
            uids_to_show = sorted([uid for uid in all_unique_uids_for_day if uid in complete_bad_uids])
            title = f"❌ الـUIDات المحظورة ليوم {escape_html_text(day_key)}"
        elif list_type == 'all':
            uids_to_show = sorted(list(all_unique_uids_for_day))
            title = f"📋 كل الـUIDات ليوم {escape_html_text(day_key)}"

        if not uids_to_show:
            bot.send_message(chat_id, f"لا يوجد UIDات من النوع المطلوب في يوم {escape_html_text(day_key)}.")
            return

        # Prepare and send the message in chunks
        header = f"<b>{title} (العدد: {len(uids_to_show)})</b>\n\n"
        full_message_content = "\n".join(uids_to_show)

        # Split message if it's too long
        if len(header) + len(full_message_content) + 15 < 4096: # 15 for <pre> tags
            bot.send_message(chat_id, header + f"<pre>{escape_html_text(full_message_content)}</pre>", parse_mode="HTML")
        else:
            bot.send_message(chat_id, header, parse_mode="HTML")
            # Send the list in chunks
            for i in range(0, len(uids_to_show), 50): # Send 50 UIDs per message
                chunk = uids_to_show[i:i+50]
                chunk_text = "\n".join(chunk)
                bot.send_message(chat_id, f"<pre>{escape_html_text(chunk_text)}</pre>", parse_mode="HTML")
                time.sleep(0.2) # Small delay

    except Exception as e:
        print(f"Error in handle_list_uids_callback: {e}")
        traceback.print_exc()
        bot.send_message(chat_id, "حدث خطأ أثناء عرض قائمة الـUIDات.")


# --- **جديد:** دوال مساعدة لتقسيم القوائم أسبوعياً ---
def get_all_available_days():
    """Returns a sorted list of all day keys with data from current and backup files."""
    all_data = load_all_data_sources()
    # Filter out any non-date keys just in case
    day_keys = [key for key in all_data.keys() if re.match(r"\d{4}-\d{2}-\d{2}", key)]
    return sorted(day_keys, reverse=True)


def group_days_by_week(day_keys):
    """Groups a list of 'YYYY-MM-DD' strings by week."""
    weeks = defaultdict(list)
    for day_str in day_keys:
        try:
            day_date = datetime.datetime.strptime(day_str, "%Y-%m-%d").date()
            # The week starts on Monday (weekday() == 0)
            start_of_week = day_date - datetime.timedelta(days=day_date.weekday())
            weeks[start_of_week].append(day_str)
        except ValueError:
            continue
    return weeks

def show_weekly_selection_menu(chat_id, message_id, title, callback_prefix, is_callback=True):
    """
    Generic function to display a menu of weeks.
    """
    all_days = get_all_available_days()
    if not all_days:
        bot.send_message(chat_id, "⚠️ لا توجد أي بيانات تاريخية لعرضها.")
        return

    weeks = group_days_by_week(all_days)
    markup = InlineKeyboardMarkup(row_width=1)

    for week_start_date in sorted(weeks.keys(), reverse=True):
        week_start_str = week_start_date.strftime("%Y-%m-%d")
        button_text = f"➡️ أسبوع يبدأ في: {week_start_str}"
        markup.add(InlineKeyboardButton(button_text, callback_data=f"{callback_prefix}:show_week:{week_start_str}"))

    text = f"🗂️ <b>{title}</b>\n\nاختر الأسبوع لعرض الأيام المتاحة:"

    try:
        if is_callback:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Error in show_weekly_selection_menu: {e}")
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")

def show_daily_selection_menu(chat_id, message_id, week_start_str, title, callback_prefix):
    """
    Generic function to display days within a selected week.
    """
    all_days = get_all_available_days()
    weeks = group_days_by_week(all_days)
    week_start_date = datetime.datetime.strptime(week_start_str, "%Y-%m-%d").date()

    days_in_week = weeks.get(week_start_date, [])

    markup = InlineKeyboardMarkup(row_width=1)
    for day_key in sorted(days_in_week, reverse=True):
        markup.add(InlineKeyboardButton(f"🗓️ يوم: {day_key}", callback_data=f"{callback_prefix}:select_day:{day_key}"))

    markup.add(InlineKeyboardButton("« رجوع لقائمة الأسابيع", callback_data=f"{callback_prefix}:back_to_weeks"))

    text = f"🗓️ <b>{title}</b>\n\nأيام الأسبوع الذي يبدأ في <b>{week_start_str}</b>:"

    bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")

# --- قسم القبض التفاعلي (مُعدّل ليعمل أسبوعياً) ---
def handle_payout_start(message_or_call):
    is_callback = hasattr(message_or_call, 'message')
    chat_id = message_or_call.message.chat.id if is_callback else message_or_call.chat.id
    message_id = message_or_call.message.message_id if is_callback else None
    show_weekly_selection_menu(chat_id, message_id, "قسم القبض السريع", "payout", is_callback)


@bot.callback_query_handler(func=lambda call: call.data.startswith('payout:'))
def handle_payout_callbacks(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return

    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    command = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    complete_bad_uids = load_all_bad_uids_globally()
    all_data = load_all_data_sources()
    state = load_state()

    try:
        if command == "show_week":
            week_start_str = parts[2]
            show_daily_selection_menu(chat_id, message_id, week_start_str, "قسم القبض", "payout")
            return

        if command == "back_to_weeks":
            handle_payout_start(call)
            return

        if command == "select_day":
            day_key = parts[2]
            data_to_load = all_data.get(day_key, {})

            if not data_to_load:
                bot.send_message(chat_id, f"لا توجد بيانات ليوم {day_key}")
                handle_payout_start(call)
                return

            users_with_valid_count = {}
            for user_id, user_info in data_to_load.items():
                if user_id == '_cycle_settings': continue
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                if valid_count > 0:
                    users_with_valid_count[user_id] = (user_info.get("username", f"ID:{user_id}"), valid_count)

            if not users_with_valid_count:
                bot.send_message(chat_id, f"ℹ️ لا يوجد مستخدمون لديهم UIDات سليمة ليوم ({day_key}).")
                time.sleep(1)
                handle_payout_start(call)
                return

            sorted_users = sorted(users_with_valid_count.items(), key=lambda item: item[1][1], reverse=True)
            markup = InlineKeyboardMarkup(row_width=1)
            for user_id, (username, valid_count) in sorted_users:
                markup.add(InlineKeyboardButton(f"👤 @{escape_html_text(username)} - {valid_count} سليم", callback_data=f"payout:user_details:{day_key}:{user_id}"))

            day_date = datetime.datetime.strptime(day_key, "%Y-%m-%d").date()
            week_start_date = day_date - datetime.timedelta(days=day_date.weekday())
            week_start_str = week_start_date.strftime("%Y-%m-%d")
            markup.add(InlineKeyboardButton("« رجوع لقائمة الأيام", callback_data=f"payout:show_week:{week_start_str}"))

            bot.edit_message_text(f"👥 <b>المستخدمون ليوم: {day_key}</b>\n\nاختر مستخدمًا:", chat_id, message_id, reply_markup=markup, parse_mode="HTML")

        elif command == "user_details":
            _, _, day_key, user_id = parts
            day_data = all_data.get(day_key, {})
            user_info = day_data.get(user_id)

            if not user_info:
                bot.edit_message_text("لم يتم العثور على بيانات هذا المستخدم.", chat_id, message_id)
                return

            user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
            valid_submitted = len([u for u in user_uids if u not in complete_bad_uids])
            bad_submitted = len(user_uids) - valid_submitted
            price = get_price_for_day(day_key, day_data, state)
            payout = valid_submitted * price
            wallet = state.get('wallets', {}).get(user_id, "لم يسجل")
            username = user_info.get('username', f'ID:{user_id}')

            details_text = (
                f"<b>🧾 تفاصيل حساب @{escape_html_text(username)} ليوم: {day_key}</b>\n\n"
                f"✅ الصافي السليم: <b>{valid_submitted}</b>\n"
                f"❌ المحظور: <b>{bad_submitted}</b>\n"
                f"💳 المحفظة: <code>{escape_html_text(wallet)}</code>\n"
                f"💰 سعر اليوم: <code>{price:.2f}</code>\n"
                f"--------------------\n"
                f"💵 إجمالي المستحقات: <b><code>{payout:.2f}</code></b>"
            )
            markup = InlineKeyboardMarkup(row_width=1)
            payment_info = state.get('paid_status', {}).get(user_id, {}).get(day_key)
            is_paid = isinstance(payment_info, dict) and payment_info.get('paid')

            # --- START: تعديل أزرار الدفع ---
            if is_paid:
                paid_at = payment_info.get('timestamp', 'غير معروف')
                details_text += f"\n\n<b>(✅ تم الدفع بتاريخ: {escape_html_text(paid_at)})</b>"
                # إذا كان مدفوعًا، أضف زر لإلغاء الدفع
                markup.add(InlineKeyboardButton("↪️ إلغاء الدفع (جعله غير مدفوع)", callback_data=f"payout:reverse_payment:{day_key}:{user_id}"))
            else:
                 if valid_submitted > 0 and price > 0.0:
                    # إذا لم يكن مدفوعًا، أضف أزرار تأكيد الدفع
                    markup.add(InlineKeyboardButton("✅ تأكيد الدفع (مع إشعار)", callback_data=f"payout:confirm_payment:{day_key}:{user_id}:{payout:.2f}"))
                    markup.add(InlineKeyboardButton("🤫 تأكيد الدفع (بدون إشعار)", callback_data=f"payout:silent_confirm:{day_key}:{user_id}:{payout:.2f}"))
            # --- END: تعديل أزرار الدفع ---

            markup.add(InlineKeyboardButton(f"« رجوع لقائمة المستخدمين ({day_key})", callback_data=f"payout:select_day:{day_key}"))
            bot.edit_message_text(details_text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")

        elif command == "confirm_payment":
            try:
                _, _, day_key, user_id, amount_str = parts
                amount = float(amount_str)
            except (ValueError, TypeError) as e:
                bot.answer_callback_query(call.id, "خطأ في بيانات الدفع.", show_alert=True)
                return

            state = load_state() # Re-load state to ensure it's fresh
            if 'paid_status' not in state: state['paid_status'] = {}
            if user_id not in state['paid_status']: state['paid_status'][user_id] = {}

            if state['paid_status'].get(user_id, {}).get(day_key, {}).get('paid'):
                bot.answer_callback_query(call.id, "⚠️ تم الدفع مسبقاً.", show_alert=True)
                return

            wallet_at_payment = state.get('wallets', {}).get(user_id, "غير مسجلة وقت الدفع")
            payment_timestamp = datetime.datetime.now(pytz.timezone(TIMEZONE)).strftime('%Y-%m-%d %I:%M %p')

            state['paid_status'][user_id][day_key] = {
                "paid": True,
                "amount": amount,
                "wallet": wallet_at_payment,
                "timestamp": payment_timestamp
            }
            save_state(state)

            try:
                user_notification = (f"🎉 <b>تم استلام دفعة جديدة</b> 🎉\n\n"
                                     f"لقد تم إرسال مبلغ <b>{amount:.2f}</b> إليك عن عمل يوم <b>{day_key}</b>.\n\n"
                                     f"{get_random_motivational_phrase()}")
                bot.send_message(int(user_id), user_notification, parse_mode="HTML")
                bot.answer_callback_query(call.id, f"✅ تم إرسال إشعار للمستخدم.", show_alert=False)
            except Exception as e:
                print(f"Error sending payout notification: {e}")
                bot.answer_callback_query(call.id, "⚠️ حدث خطأ أثناء إرسال الإشعار.", show_alert=True)

            credibility_group_id = state.get('credibility_group_id')
            if credibility_group_id:
                try:
                    username = state.get('all_users', {}).get(user_id, {}).get('username', f'ID_{user_id}')
                    privacy_friendly_name = ""
                    if username.startswith("ID_"):
                        privacy_friendly_name = f"عضو رقم ...{user_id[-4:]}"
                    elif len(username) > 8:
                        privacy_friendly_name = f"@{username[:5]}***"
                    elif len(username) > 4:
                        privacy_friendly_name = f"@{username[:3]}***"
                    else:
                        privacy_friendly_name = f"@{username[:2]}***"

                    credibility_message = (
                        f"✨ <b>تم بفضل الله إرسال دفعة جديدة</b> ✨\n\n"
                        f"﴿ لَئِن شَكَرتُم لَأَزيدَنَّكُم ﴾\n\n"
                        f"👤 <b>العضو:</b> {escape_html_text(privacy_friendly_name)}\n"
                        f"💰 <b>المبلغ:</b> {amount:.2f}\n"
                        f"🗓️ <b>عن عمل يوم:</b> {day_key}\n\n"
                        f"<i>بارك الله له في رزقه ورزقنا وإياكم من واسع فضله.</i>\n"
                        f"<i>#إثبات_دفع</i>"
                    )
                    bot.send_message(credibility_group_id, credibility_message, parse_mode="HTML")
                    bot.send_message(call.from_user.id, "✅ تم إرسال إثبات الدفع بنجاح إلى جروب المصداقية مع الحفاظ على خصوصية المستخدم.", parse_mode="HTML")

                except apihelper.ApiException as e:
                    print(f"Failed to send credibility proof to group {credibility_group_id}: {e}")
                    error_desc = e.description.lower() if hasattr(e, 'description') else ''
                    admin_error_msg = f"⚠️ فشل إرسال إثبات الدفع إلى جروب المصداقية (<code>{credibility_group_id}</code>).\n\n"
                    if "chat not found" in error_desc or "peer id invalid" in error_desc:
                        admin_error_msg += "<b>السبب:</b> لم يتم العثور على الجروب. تأكد من صحة الـ ID وأن البوت عضو فيه."
                    elif "bot is not a member" in error_desc:
                        admin_error_msg += "<b>السبب:</b> البوت ليس عضواً في الجروب."
                    elif "restricted" in error_desc or "have no rights to send" in error_desc:
                        admin_error_msg += "<b>السبب:</b> البوت لا يملك صلاحية إرسال الرسائل في الجروب. تأكد من أنه مشرف."
                    else:
                         admin_error_msg += f"<b>الخطأ من تيليجرام:</b> {html.escape(e.description)}"
                    bot.send_message(call.from_user.id, admin_error_msg, parse_mode="HTML")

                except Exception as e:
                    print(f"An unexpected error occurred when sending credibility proof: {e}")
                    bot.send_message(call.from_user.id, f"⚠️ حدث خطأ غير متوقع أثناء إرسال إثبات الدفع.\n<pre>{html.escape(str(e))}</pre>", parse_mode="HTML")

            else:
                 bot.send_message(call.from_user.id, "ℹ️ <b>ملاحظة:</b> لم يتم إرسال إثبات الدفع لأنه لم يتم تحديد ID جروب المصداقية في <b>إعدادات البوت</b>.", parse_mode="HTML")


            call.data = f"payout:user_details:{day_key}:{user_id}"
            handle_payout_callbacks(call)

        # --- START: منطق الدفع الصامت (بدون إشعار) ---
        elif command == "silent_confirm":
            try:
                _, _, day_key, user_id, amount_str = parts
                amount = float(amount_str)
            except (ValueError, TypeError):
                bot.answer_callback_query(call.id, "خطأ في بيانات الدفع.", show_alert=True)
                return

            state = load_state()
            if 'paid_status' not in state: state['paid_status'] = {}
            if user_id not in state['paid_status']: state['paid_status'][user_id] = {}

            wallet_at_payment = state.get('wallets', {}).get(user_id, "غير مسجلة وقت الدفع")
            payment_timestamp = datetime.datetime.now(pytz.timezone(TIMEZONE)).strftime('%Y-%m-%d %I:%M %p')

            state['paid_status'][user_id][day_key] = {
                "paid": True,
                "amount": amount,
                "wallet": wallet_at_payment,
                "timestamp": payment_timestamp
            }
            save_state(state)

            bot.answer_callback_query(call.id, "✅ تم تأكيد الدفع بنجاح (بشكل صامت).", show_alert=False)

            # إعادة تحميل الواجهة لعرض الحالة المحدثة
            call.data = f"payout:user_details:{day_key}:{user_id}"
            handle_payout_callbacks(call)
        # --- END: منطق الدفع الصامت ---

        # --- START: منطق إلغاء الدفع ---
        elif command == "reverse_payment":
            _, _, day_key, user_id = parts
            state = load_state()

            # التحقق من وجود سجل دفع لهذا المستخدم في هذا اليوم
            if user_id in state.get('paid_status', {}) and day_key in state['paid_status'][user_id]:
                # الطريقة الأفضل هي حذف سجل الدفع لهذا اليوم بالكامل
                del state['paid_status'][user_id][day_key]
                # إذا أصبح قاموس المستخدم فارغًا بعد الحذف، قم بحذف المستخدم نفسه
                if not state['paid_status'][user_id]:
                    del state['paid_status'][user_id]

                save_state(state)
                bot.answer_callback_query(call.id, "✅ تم إلغاء الدفع بنجاح.", show_alert=False)
            else:
                bot.answer_callback_query(call.id, "⚠️ لا يوجد سجل دفع لإلغائه.", show_alert=True)

            # إعادة تحميل الواجهة لعرض الحالة المحدثة
            call.data = f"payout:user_details:{day_key}:{user_id}"
            handle_payout_callbacks(call)
        # --- END: منطق إلغاء الدفع ---

    except Exception as e:
        print(f"Error in handle_payout_callbacks: {e}")
        traceback.print_exc()
        bot.answer_callback_query(call.id, "حدث خطأ ما.", show_alert=True)



@bot.callback_query_handler(func=lambda call: call.data == 'banned_users_list_callback')
def handle_banned_users_list_callback(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return
    bot.answer_callback_query(call.id)
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    state = load_state()
    banned_users_ids = state.get('banned_users', set())
    all_users = state.get('all_users', {})

    banned_users_list = []
    for uid in sorted(list(banned_users_ids)):
        username = all_users.get(uid, {}).get('username', f"ID_{uid}")
        banned_users_list.append(f"@{username} (<code>{uid}</code>)")

    if not banned_users_list:
        text = "🚫 لا يوجد مستخدمون محظورون حالياً."
    else:
        text = "🚫 <b>قائمة المستخدمين المحظورين:</b>\n\n" + "\n".join(banned_users_list)

    markup = InlineKeyboardMarkup().add(InlineKeyboardButton("« رجوع لقائمة المستخدمين", callback_data="users_list_back"))

    try:
        bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Could not edit message for banned users list: {e}")
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data.startswith('user_details:'))
def handle_user_details_callback(call):
     if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return
     bot.answer_callback_query(call.id)
     _, user_id = call.data.split(':')
     chat_id = call.message.chat.id
     message_id = call.message.message_id

     state = load_state()
     username = state.get('all_users', {}).get(user_id, {}).get('username', f"ID: {user_id}")

     # For simplicity, we can reuse the performance report logic
     generate_user_performance_report(chat_id, user_id, message_id=message_id, from_user_list=True)


@bot.callback_query_handler(func=lambda call: call.data == 'users_list_back')
def handle_users_list_back(call):
     if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return
     bot.answer_callback_query(call.id)
     handle_users_list_start(call)


@bot.callback_query_handler(func=lambda call: call.data.startswith(('admin_ban_user_callback:', 'admin_unban_user_callback:')))
def handle_admin_ban_unban_callback(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return

    action, user_id_to_modify = call.data.split(':')
    user_id_to_modify = str(user_id_to_modify)
    state = load_state()

    if action == 'admin_ban_user_callback':
        if user_id_to_modify in state.get('banned_users', set()):
            bot.answer_callback_query(call.id, "المستخدم محظور بالفعل.", show_alert=True)
        else:
            state['banned_users'].add(user_id_to_modify)
            save_state(state)
            bot.answer_callback_query(call.id, "✅ تم حظر المستخدم بنجاح.", show_alert=True)
            try: bot.send_message(int(user_id_to_modify), "🚫 تم حظرك من استخدام البوت بواسطة الأدمن.")
            except Exception as e: print(f"Could not notify banned user {user_id_to_modify}: {e}")

    elif action == 'admin_unban_user_callback':
        if user_id_to_modify not in state.get('banned_users', set()):
            bot.answer_callback_query(call.id, "المستخدم غير محظور بالفعل.", show_alert=True)
        else:
            state['banned_users'].remove(user_id_to_modify)
            save_state(state)
            bot.answer_callback_query(call.id, "✅ تم رفع الحظر عن المستخدم بنجاح.", show_alert=True)
            try: bot.send_message(int(user_id_to_modify), "✅ تم رفع الحظر عنك بواسطة الأدمن.")
            except Exception as e: print(f"Could not notify unbanned user {user_id_to_modify}: {e}")

    # After action, refresh the user details view
    call.data = f"user_details:{user_id_to_modify}"
    handle_user_details_callback(call)


@bot.callback_query_handler(func=lambda call: call.data.startswith('view_user_submissions:'))
def handle_view_user_submissions(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return

    bot.answer_callback_query(call.id)
    _, user_id = call.data.split(':')
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    state = load_state()
    username = state.get('all_users', {}).get(user_id, {}).get('username', f"ID: {user_id}")

    user_entries_by_day = {}
    all_data_sources = load_all_data_sources()

    for day_key, day_data in all_data_sources.items():
        if user_id in day_data:
            user_info = day_data[user_id]
            if user_info.get('entries'):
                user_entries_by_day[day_key] = user_info['entries']

    if not user_entries_by_day:
        bot.send_message(chat_id, f"⚠️ لم يتم العثور على تسليمات للمستخدم ID: <code>{user_id}</code>.", parse_mode="HTML")
        return

    sorted_days = sorted(user_entries_by_day.keys(), reverse=True)
    safe_username = escape_html_text(username)
    intro_text = f"📋 <b>التسليمات التاريخية للمستخدم @{safe_username} (ID: <code>{user_id}</code>):</b>"

    full_submissions_content = ""
    for day_key in sorted_days:
        entries = user_entries_by_day.get(day_key, [])
        if entries:
            full_submissions_content += f"\n\n📅 <b>يوم {escape_html_text(day_key)}</b>:\n"
            for entry in entries:
                # --- تعديل: تم استخدام <pre> لتسهيل نسخ التسليمات ---
                full_submissions_content += f"<pre>{escape_html_text(entry)}</pre>"

    # **جديد:** إضافة زر التصدير
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📤 تصدير التسليمات (Excel)", callback_data=f"export_user_submissions:{user_id}"))
    markup.add(InlineKeyboardButton("« رجوع لتفاصيل المستخدم", callback_data=f"user_details:{user_id}"))


    bot.edit_message_text(intro_text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")

    if full_submissions_content:
        # Split and send content
        for chunk in [full_submissions_content[i:i+4000] for i in range(0, len(full_submissions_content), 4000)]:
            try:
                bot.send_message(chat_id, chunk, parse_mode="HTML")
            except Exception as e_chunk:
                print(f"Failed to send submission chunk: {e_chunk}")
            time.sleep(0.3)

# --- **جديد:** معالج تصدير تسليمات مستخدم معين ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('export_user_submissions:'))
def handle_export_user_submissions(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.")
        return

    bot.answer_callback_query(call.id)
    _, user_id = call.data.split(':')
    chat_id = call.message.chat.id

    state = load_state()
    username = state.get('all_users', {}).get(user_id, {}).get('username', f'ID_{user_id}')
    bot.send_message(chat_id, f"⏳ جاري تجهيز ملف تسليمات المستخدم @{username}...")

    all_data_sources = load_all_data_sources()
    rows = []
    headers = ["Date", "Submission"]

    # Sort days to have the latest submissions first in the file
    for day_key in sorted(all_data_sources.keys(), reverse=True):
        day_data = all_data_sources[day_key]
        if user_id in day_data:
            user_info = day_data[user_id]
            if user_info.get('entries'):
                for entry in user_info['entries']:
                    rows.append([day_key, entry])

    if not rows:
        bot.send_message(chat_id, f"⚠️ لم يتم العثور على تسليمات للمستخدم @{username} لتصديرها.")
        return

    row_count = len(rows)
    filename = f"submissions_{username}_{row_count}_rows.xlsx"

    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Submissions"
        ws.append(headers)
        for row in rows:
            ws.append(row)
        wb.save(filename)

        with open(filename, "rb") as f:
            bot.send_document(chat_id, f, caption=f"📁 تم تصدير {row_count} تسليم للمستخدم @{username} بنجاح.")
    except Exception as e:
        bot.send_message(chat_id, f"❌ حدث خطأ أثناء إنشاء الملف: {e}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)

# --- دالة موجهة لضغطات أزرار الأدمن (النظام الجديد المقسم) ---
def handle_admin_menu_buttons(msg):
    text = msg.text.strip()
    chat_id = msg.chat.id

    if text == "📝 الإدارة اليومية":
        show_daily_management_menu(chat_id)
        return True
    elif text == "💰 القسم المالي":
        show_financial_menu(chat_id)
        return True
    elif text == "🛡️ إدارة المحتوى والفلاتر":
        show_content_filter_menu(chat_id)
        return True
    elif text == "👥 إدارة المستخدمين":
        show_user_management_menu(chat_id)
        return True
    elif text == "⚙️ الإعدادات العامة للبوت":
        show_general_settings_menu(chat_id)
        return True

    return False

# --- المعالج الرئيسي لضغطات الأزرار الفرعية للأدمن (Inline Buttons) ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('admin:'))
def handle_admin_inline_callbacks(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "هذا القسم للأدمن فقط.", show_alert=True)
        return

    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    action = parts[1]
    msg = call.message
    user_id_str = str(call.from_user.id)
    state = load_state()

    def set_admin_mode(mode_name, prompt_message):
        state['mode'] = f'{mode_name}:{user_id_str}'
        save_state(state)
        bot.send_message(msg.chat.id, prompt_message, parse_mode="HTML")

    # --- START: Calendar Bug Fix ---
    if action == "daily_management_menu":
        show_daily_management_menu(msg.chat.id, msg.message_id)
        return
    # --- END: Calendar Bug Fix ---

    if action == "set_structure":
        day_key = get_cycle_info()['day_key']
        current_structure = state.get('daily_input_structure', {}).get(day_key, "4 (افتراضي)")
        prompt = (f"أرسل الآن عدد الأجزاء المطلوبة في كل سطر تسليم.\n<b>مثال:</b> للتسليم `UID:PASS`، أرسل <b>2</b>\n<i>الحالي: {current_structure}</i>")
        set_admin_mode('awaiting_input_structure', prompt)
    elif action == "set_price":
        day_key = get_cycle_info()['day_key']
        current_price = state.get('daily_prices', {}).get(day_key, "لم يحدد بعد")
        prompt = f"أرسل الآن سعر القطعة السليمة لهذا اليوم.\n<i>السعر الحالي: {current_price}</i>"
        set_admin_mode('awaiting_price', prompt)
    elif action == "set_details":
        current_details = state.get('work_details', 'لا توجد تفاصيل حالية.')
        prompt = f"أرسل الآن تفاصيل الشغل الجديدة لهذا اليوم.\n\n<b>التفاصيل الحالية:</b>\n<pre>{escape_html_text(current_details)}</pre>"
        set_admin_mode('awaiting_details', prompt)
    elif action == "timing_settings":
        handle_timing_management(msg)
    elif action == "stats_reports":
        handle_stats_menu(call)
    elif action == "financial_reports":
        handle_financial_section(call)
    elif action == "view_uids_start":
        show_weekly_selection_menu(msg.chat.id, msg.message_id, "عرض UIDs ليوم معين", "uid_display", is_callback=True)
    elif action == "export_menu":
        handle_export_start(call)
    elif action == "manage_sites":
        handle_list_management(msg, 'allowed_sites', 'موقع', 'المواقع')
    elif action == "manage_domains":
        handle_list_management(msg, 'allowed_domains', 'دومين', 'الدومينات')
    elif action == "manage_passwords":
        handle_list_management(msg, 'allowed_passwords', 'باسورد', 'كلمات السر')
    elif action == "list_users":
        handle_users_list_start(call)
    elif action == "manage_bad_uids":
        handle_bad_uid_management_menu(call)
    elif action == "payout_start":
        handle_payout_start(call)
    elif action == "search_uid":
        prompt = "أرسل الـ UID الذي تريد البحث عنه."
        set_admin_mode('awaiting_search_uid', prompt)
    elif action == "broadcast":
        prompt = "أرسل الآن الرسالة التي تريد بثها لجميع المستخدمين (تدعم تنسيق HTML)."
        set_admin_mode('awaiting_broadcast_message', prompt)
    elif action == "set_explanation":
        current_explanation = state.get('work_explanation', 'لا يوجد شرح حالي.')
        prompt = f"أرسل الآن الشرح العام الجديد للشغل.\n\n<b>الشرح الحالي:</b>\n<pre>{escape_html_text(current_explanation)}</pre>"
        set_admin_mode('awaiting_work_explanation', prompt)
    # --- START: New Handlers ---
    elif action == "set_ban_help_message":
        current_message = state.get('ban_help_message', 'N/A')
        prompt = f"أرسل الآن رسالة التحذير الجديدة للمستخدمين الذين يتجاوزون نسبة المحظور المسموح بها.\n\n<b>الرسالة الحالية:</b>\n{current_message}"
        set_admin_mode('awaiting_ban_help_message', prompt)
    elif action == "schedule_settings":
        handle_schedule_settings_start(call)
    # --- END: New Handlers ---
    elif action == "ban_unban_menu":
        markup = InlineKeyboardMarkup(row_width=2)
        markup.add(
            InlineKeyboardButton("🚫 حظر مستخدم", callback_data="ban_unban:ban"),
            InlineKeyboardButton("✅ رفع الحظر", callback_data="ban_unban:unban")
        )
        bot.send_message(msg.chat.id, "اختر الإجراء المطلوب:", reply_markup=markup)
    elif action == "contact_user":
        prompt = "أرسل الآن يوزر أو ID المستخدم الذي تريد مراسلته."
        set_admin_mode('awaiting_user_to_contact', prompt)
    elif action == "bot_settings":
        handle_bot_settings(msg)
    elif action == "polls_menu":
        show_polls_menu(msg.chat.id, msg.message.id)


# --- Main Message Handler (FINAL REVISED LOGIC) ---
@bot.message_handler(func=lambda msg: not msg.text.startswith('/'), content_types=['text'])
def handle_message_routing(msg):
    # **تعديل:** تسجيل المستخدم عند إرسال أي رسالة لضمان عدم فقدان اليوزرات
    register_user(msg)

    user_id = msg.from_user.id
    user_id_str = str(user_id)
    text = msg.text.strip()

    # --- المسار الأول: الأدمن ---
    if user_id in ADMINS:
        state = load_state()
        mode = state.get('mode', '')

        admin_main_buttons = [b['text'] for row in get_admin_markup().keyboard for b in row]
        if mode and f':{user_id_str}' in mode and text in admin_main_buttons:
            if 'mode' in state:
                del state['mode']
                save_state(state)
                bot.send_message(user_id, "✅ تم إلغاء العملية السابقة.")


        # 1. معالجة الأوامر التي تتطلب إدخالاً نصياً (مثل إرسال السعر)
        if handle_stateful_admin_actions(msg):
            return

        # 2. معالجة الضغط على أزرار القائمة الرئيسية (ReplyKeyboard) لعرض القوائم الفرعية
        if handle_admin_menu_buttons(msg):
            return

        # 3. إذا لم يكن أي مما سبق، تعامل معه كرسالة مستخدم عادي (يسمح للأدمن بتجربة البوت كمستخدم)
        handle_user_actions(msg)
        return

    # --- المسار الثاني: المستخدم العادي ---
    else:
        state = load_state()

        # التحقق من الحظر أولاً
        if user_id_str in state.get('banned_users', set()):
            bot.send_message(chat_id=user_id, text="🚫 أنت محظور من استخدام هذا البوت.", parse_mode="HTML")
            return

        # معالجة رسائل المستخدم وأوامره
        handle_user_actions(msg)


# --- START: NEW SECTIONS FOR SITES AND PASSWORDS ---
def ensure_state_lists():
    state = load_state()
    # ** تعديل: إضافة القائمة الجديدة **
    if 'allowed_sites' not in state: state['allowed_sites'] = []
    if 'allowed_passwords' not in state: state['allowed_passwords'] = []
    if 'allowed_domains' not in state: state['allowed_domains'] = [] # **جديد**
    save_state(state)

def handle_list_management(msg, list_key, item_name_singular, item_name_plural):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(
        InlineKeyboardButton(f"➕ إضافة {item_name_plural}", callback_data=f"manage:{list_key}:add"),
        InlineKeyboardButton(f"❌ حذف {item_name_singular}", callback_data=f"manage:{list_key}:start_delete"),
        InlineKeyboardButton(f"📋 عرض كل ال{item_name_plural}", callback_data=f"manage:{list_key}:list")
    )
    bot.send_message(msg.chat.id, f"اختر الإجراء المطلوب لقسم {item_name_plural}:", reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data.startswith('manage:'))
def handle_management_callbacks(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "أنت لست أدمن.")
        return

    try:
        _, list_key, action, *params = call.data.split(':', 3)
        state = load_state()
        current_list = state.get(list_key, [])
        # ** تعديل: تحديد الأسماء بشكل ديناميكي **
        if list_key == 'allowed_passwords':
            item_name_singular = "باسورد"
            item_name_plural = "الباسوردات"
        elif list_key == 'allowed_sites':
            item_name_singular = "موقع"
            item_name_plural = "المواقع"
        else: # allowed_domains
            item_name_singular = "دومين"
            item_name_plural = "الدومينات"

        admin_id_str = str(call.from_user.id)

        if action == 'add':
            bot.answer_callback_query(call.id)
            # ** تعديل: استخدام مفتاح ديناميكي للوضع **
            state['mode'] = f'awaiting_{list_key}:{admin_id_str}'
            save_state(state)
            prompt = (f"أرسل الآن ال{item_name_singular} أو ال{item_name_plural} لإضافتها.\n"
                      f"لإضافة عدة عناصر، ضع كل واحد في سطر منفصل.")
            bot.edit_message_text(prompt, call.message.chat.id, call.message.message_id)

        elif action == 'list':
            bot.answer_callback_query(call.id)
            if not current_list:
                text = f"القائمة فارغة. لا يوجد {item_name_plural} حاليًا."
            else:
                text = f"<b>قائمة ال{item_name_plural} المعتمدة ({len(current_list)}):</b>\n\n<pre>" + "\n".join(sorted(current_list)) + "</pre>"
            bot.send_message(call.message.chat.id, text, parse_mode="HTML")

        elif action == 'start_delete':
            if not current_list:
                bot.answer_callback_query(call.id, f"القائمة فارغة، لا يوجد ما يمكن حذفه.", show_alert=True)
                return

            markup = InlineKeyboardMarkup(row_width=1)
            for item in sorted(current_list):
                callback_data = f"manage:{list_key}:confirm_delete:{item}"
                if len(callback_data.encode('utf-8')) > 64:
                    print(f"Warning: Callback data is too long for item: {item}")
                    item_short = item[:20] + '...'
                    markup.add(InlineKeyboardButton(f"❌ حذف: {item_short} (بيانات طويلة)", callback_data="manage:dummy"))
                    continue
                markup.add(InlineKeyboardButton(f"❌ حذف: {item}", callback_data=callback_data))

            bot.edit_message_text(f"اختر ال{item_name_singular} الذي تريد حذفه:", call.message.chat.id, call.message.message_id, reply_markup=markup)
            bot.answer_callback_query(call.id)

        elif action == 'confirm_delete':
            item_to_delete = params[0] if params else None
            if item_to_delete and item_to_delete in current_list:
                current_list.remove(item_to_delete)
                state[list_key] = current_list
                save_state(state)
                bot.answer_callback_query(call.id, f"✅ تم حذف '{item_to_delete}' بنجاح.", show_alert=True)
                call.data = f"manage:{list_key}:start_delete"
                handle_management_callbacks(call)
            else:
                bot.answer_callback_query(call.id, "❌ لم يتم العثور على العنصر.", show_alert=True)

    except Exception as e:
        bot.answer_callback_query(call.id, "حدث خطأ.", show_alert=True)
        print(f"Error in management callback: {e}")
        traceback.print_exc()

# --- **إصلاح شامل:** دالة جديدة ومحسنة لفلترة التكرار التاريخي بكفاءة ---
def load_all_historical_uids():
    """
    **إصلاح:** تم إعادة كتابة هذه الدالة بالكامل لتكون أكثر قوة ودقة.
    الآن تقوم بتحميل كل الـ UIDs من:
    1. ملف المحظور الحالي (bad_uids.txt).
    2. كل ملفات المحظور المؤرشفة في مجلد backups.
    3. كل التسليمات في ملف البيانات الحالي (data.json).
    4. كل التسليمات في كل ملفات البيانات المؤرشفة.
    هذا يضمن أن أي UID تم تسليمه أو تحديده كمحظور في أي وقت مضى سيتم رفضه.
    """
    print("Loading all historical UIDs for duplication check...")
    historical_uids = set()

    # 1. Load current and archived bad UIDs
    historical_uids.update(load_all_bad_uids_globally())


    # 2. Load from current and archived data files
    all_data = load_all_data_sources()
    for day_key, day_data in all_data.items():
        if isinstance(day_data, dict):
            for user_id, user_info in day_data.items():
                 if isinstance(user_info, dict) and "entries" in user_info:
                    for entry in user_info.get("entries", []):
                        historical_uids.update(extract_uids(entry))


    print(f"Finished loading. Found {len(historical_uids)} unique historical UIDs.")
    return historical_uids
# START: إصلاح شامل لدالة إحصائيات وسجل المستخدم
@bot.callback_query_handler(func=lambda call: call.data.startswith('user_stats:'))
def handle_user_stats_callback(call):
    bot.answer_callback_query(call.id)
    user_id_str = str(call.from_user.id)
    _, stat_type = call.data.split(':')

    # --- START: REVISED LOGIC ---

    # تحميل القائمة الكاملة للمحظور لتكون مصدر الحقيقة الوحيد
    all_bad_uids_globally = load_all_bad_uids_globally()
    all_data = load_all_data_sources()
    state = load_state()


    if stat_type == 'today':
        cycle_info = get_cycle_info()
        day_key = cycle_info['day_key']
        user_data = all_data.get(day_key, {}).get(user_id_str, {})

        if not user_data.get("entries"):
            bot.edit_message_text("لم تقم بأي تسليمات في دورة العمل الحالية.", call.message.chat.id, call.message.message_id)
            return

        user_uids_today = {uid for entry in user_data.get("entries", []) for uid in extract_uids(entry)}
        total_unique = len(user_uids_today)
        # استخدام القائمة الكاملة للتحقق
        bad_count = len([u for u in user_uids_today if u in all_bad_uids_globally])
        valid_count = total_unique - bad_count

        stats_msg = (
            f"📊 <b>إحصائياتك لدورة ({html.escape(day_key)})</b>\n\n"
            f"📬 الإجمالي (فريد): <b>{total_unique}</b>\n"
            f"❌ المحظور: <b>{bad_count}</b>\n"
            f"✅ السليم: <b>{valid_count}</b>"
        )
        bot.edit_message_text(stats_msg, call.message.chat.id, call.message.message_id, parse_mode="HTML")

    elif stat_type == 'history':
        history_text_lines = ["<b>💰 سجلك المالي لآخر 7 دورات عمل:</b>\n"]
        found_history = False

        # جلب كل أيام العمل المتاحة، الأحدث أولاً
        all_day_keys = get_all_available_days()

        # البحث عن الأيام التي لدى المستخدم فيها تسليمات
        user_work_days = [day_key for day_key in all_day_keys if user_id_str in all_data.get(day_key, {})]


        # المرور على آخر 7 دورات عمل للمستخدم
        for day_key in user_work_days[:7]:
            day_data = all_data.get(day_key, {})
            user_day_data = day_data.get(user_id_str)

            if user_day_data and user_day_data.get("entries"):
                found_history = True

                user_uids_for_day = {uid for entry in user_day_data.get("entries", []) for uid in extract_uids(entry)}

                # التحقق دائماً من القائمة الكاملة للمحظور
                valid_count = len([u for u in user_uids_for_day if u not in all_bad_uids_globally])

                price = get_price_for_day(day_key, day_data, state)
                payout = valid_count * price

                # التحقق من حالة الدفع
                is_paid = state.get('paid_status', {}).get(user_id_str, {}).get(day_key, {}).get('paid', False)
                paid_status_icon = "✅" if is_paid else "❌"

                history_text_lines.append(f"<b>{day_key}</b>: {valid_count} سليم | <code>{payout:.2f}</code> | {paid_status_icon}")

        if not found_history:
            final_text = "لا يوجد لديك أي سجل مالي مسجل."
        else:
            final_text = "\n".join(history_text_lines)

        bot.edit_message_text(final_text, call.message.chat.id, call.message.message_id, parse_mode="HTML")
# END: إصلاح شامل لدالة إحصائيات وسجل المستخدم

# --- القسم المالي (مُعدّل ليعمل أسبوعياً) ---
def handle_financial_section(msg_or_call):
    is_callback = hasattr(msg_or_call, 'message')
    chat_id = msg_or_call.message.chat.id if is_callback else msg_or_call.chat.id
    message_id = msg_or_call.message.message_id if is_callback else None

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📈 عرض كشف ليوم محدد", callback_data="financials:select_day_report_start"))
    markup.add(InlineKeyboardButton("💸 عرض كشف المستحقات (غير مدفوع)", callback_data="financials:unpaid_all_report"))
    markup.add(InlineKeyboardButton("✅ عرض كشف المدفوعات", callback_data="financials:paid_all_report"))
    # --- **ميزة جديدة:** زر تعديل سعر يوم سابق ---
    markup.add(InlineKeyboardButton("🔧 تعديل سعر يوم سابق", callback_data="modify_price:start"))


    text = "💰 <b>القسم المالي</b>\n\nاختر التقرير الذي تريد عرضه:"

    try:
        if is_callback:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Error in handle_financial_section: {e}")
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")

# --- **ميزة جديدة:** معالج تعديل سعر يوم سابق ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('modify_price:'))
def handle_modify_price_callbacks(call):
    if call.from_user.id not in ADMINS:
        return bot.answer_callback_query(call.id, "أنت لست أدمن.")

    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    action = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    if action == 'start':
        show_weekly_selection_menu(chat_id, message_id, "تعديل سعر يوم سابق", "modify_price", is_callback=True)
    elif action == 'show_week':
        week_start_str = parts[2]
        show_daily_selection_menu(chat_id, message_id, week_start_str, "اختر اليوم لتعديل سعره", "modify_price")
    elif action == 'back_to_weeks':
        show_weekly_selection_menu(chat_id, message_id, "تعديل سعر يوم سابق", "modify_price", is_callback=True)
    elif action == 'select_day':
        day_key = parts[2]
        all_data = load_all_data_sources()
        state = load_state()
        day_data = all_data.get(day_key, {})
        current_price = get_price_for_day(day_key, day_data, state)

        state['mode'] = f'awaiting_past_price:{day_key}:{call.from_user.id}'
        save_state(state)

        bot.edit_message_text(
            f"<b>تعديل سعر يوم: {day_key}</b>\n\n"
            f"السعر الحالي المسجل لهذا اليوم هو: <code>{current_price:.2f}</code>\n\n"
            "<b>أرسل الآن السعر الجديد الذي تريد تطبيقه على هذا اليوم.</b>",
            chat_id, message_id, parse_mode="HTML"
        )


@bot.callback_query_handler(func=lambda call: call.data.startswith('financials:'))
def handle_financial_callbacks(call):
    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    action = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    if action == 'main':
        handle_financial_section(call)

    elif action == 'select_day_report_start':
        show_weekly_selection_menu(chat_id, message_id, "الكشوفات المالية اليومية", "financials_daily", is_callback=True)

    elif action == 'unpaid_all_report':
        generate_unpaid_financial_report(chat_id)

    elif action == 'paid_all_report':
        generate_paid_financial_report(chat_id)

    elif action.startswith('export_'):
        export_type = action.split('_')[1]
        day_key = parts[2] if len(parts) > 2 else None
        export_financial_report_to_excel(chat_id, report_type=export_type, day_key=day_key)

@bot.callback_query_handler(func=lambda call: call.data.startswith('financials_daily:'))
def handle_financial_daily_callbacks(call):
    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    command = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    if command == 'show_week':
        week_start_str = parts[2]
        show_daily_selection_menu(chat_id, message_id, week_start_str, "الكشوفات المالية", "financials_daily")
    elif command == 'back_to_weeks':
        show_weekly_selection_menu(chat_id, message_id, "الكشوفات المالية اليومية", "financials_daily", is_callback=True)
    elif command == 'select_day':
        day_key = parts[2]
        generate_daily_financial_report(chat_id, day_key, message_id=message_id)


# START: تعديل جوهري لكشف المستحقات اليومي
def generate_daily_financial_report(chat_id, day_key, message_id=None):
    state = load_state()

    # --- START: إصلاح ---
    # دائماً نستخدم القائمة الكاملة للبايظ
    complete_bad_uids = load_all_bad_uids_globally()
    all_data = load_all_data_sources()
    # --- END: إصلاح ---

    # تحميل بيانات اليوم المحدد
    day_data = all_data.get(day_key, {})

    # **إصلاح:** جلب السعر الصحيح باستخدام الدالة الجديدة
    price = get_price_for_day(day_key, day_data, state)

    if not day_data or all(k == '_cycle_settings' for k in day_data.keys()):
        bot.send_message(chat_id, f"لا توجد تسليمات ليوم {day_key}.")
        return

    report_lines = [f"🧾 <b>الكشف المالي المفصل ليوم: {day_key}</b>\n"]
    total_payout_day = 0.0

    # Sort users by username for consistent report order
    sorted_user_ids = sorted(
        [uid for uid in day_data.keys() if uid != '_cycle_settings'],
        key=lambda uid: day_data[uid].get('username', '').lower()
    )


    for user_id in sorted_user_ids:
        user_info = day_data[user_id]
        user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}

        if not user_uids: continue # Skip users with no submissions for the day

        valid_count = len([u for u in user_uids if u not in complete_bad_uids])
        bad_count = len(user_uids) - valid_count
        payout = valid_count * price
        total_payout_day += payout

        username = escape_html_text(user_info.get('username', f'ID_{user_id}'))
        wallet = state.get('wallets', {}).get(user_id, "لم يسجل")
        payment_info = state.get('paid_status', {}).get(user_id, {}).get(day_key)
        status = f"✅ <b>مدفوع</b>" if isinstance(payment_info, dict) and payment_info.get('paid') else "❌ <b>لم يدفع</b>"

        report_lines.append("--------------------")
        report_lines.append(f"👤 <b>@{username}</b>")
        report_lines.append(f"  - 💳 المحفظة: <code>{escape_html_text(wallet)}</code>")
        report_lines.append(f"  - 📋 القطع: <b>{len(user_uids)}</b> (✅ سليم: {valid_count} | ❌ محظور: {bad_count})")
        report_lines.append(f"  - 💰 الحساب: <code>{valid_count} × {price:.2f} = {payout:.2f}</code> | {status}")


    report_lines.append("--------------------")
    report_lines.append(f"💵 <b>الإجمالي الكلي لليوم: <code>{total_payout_day:.2f}</code></b>")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير هذا الكشف (Excel)", callback_data=f"financials:export_day:{day_key}"))

    day_date = datetime.datetime.strptime(day_key, "%Y-%m-%d").date()
    week_start_date = day_date - datetime.timedelta(days=day_date.weekday())
    week_start_str = week_start_date.strftime("%Y-%m-%d")
    markup.add(InlineKeyboardButton("« رجوع لقائمة الأيام", callback_data=f"financials_daily:show_week:{week_start_str}"))

    text_to_send = "\n".join(report_lines)
    try:
        if message_id:
            bot.edit_message_text(text_to_send, chat_id, message_id, parse_mode="HTML", reply_markup=markup)
        else:
            bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
    except apihelper.ApiException as e:
        # If the message is too long or identical, send a new one
        if "message is too long" in str(e) or "message is not modified" in str(e):
             bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
        else:
            raise e
# END: تعديل جوهري لكشف المستحقات اليومي


def generate_unpaid_financial_report(chat_id):
    state = load_state()
    all_data = load_all_data_sources()
    unpaid_by_user = {}

    # --- START: إصلاح ---
    complete_bad_uids = load_all_bad_uids_globally()
    # --- END: إصلاح ---

    for day_key, day_data in all_data.items():
        if not day_data or not isinstance(day_data, dict): continue

        price = get_price_for_day(day_key, day_data, state)

        for user_id, user_info in day_data.items():
            if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue

            payment_info = state.get('paid_status', {}).get(user_id, {}).get(day_key)
            if not (isinstance(payment_info, dict) and payment_info.get('paid')):
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                payout = valid_count * price
                if payout > 0:
                    if user_id not in unpaid_by_user: unpaid_by_user[user_id] = {'username': user_info.get('username', f'ID_{user_id}'), 'total_due': 0.0}
                    unpaid_by_user[user_id]['total_due'] += payout

    if not unpaid_by_user:
        bot.send_message(chat_id, "✅ لا توجد أي مستحقات غير مدفوعة حاليًا.")
        return

    report_lines = ["💸 <b>كشف كل المستحقات (غير مدفوع)</b>\n--------------------"]
    grand_total_unpaid = 0.0
    for user_id, info in unpaid_by_user.items():
        wallet = state.get('wallets', {}).get(user_id, 'لم يسجل')
        grand_total_unpaid += info['total_due']
        report_lines.append(f"👤 @{escape_html_text(info['username'])} | 💳 <code>{escape_html_text(wallet)}</code>\n  -  المبلغ: <code>{info['total_due']:.2f}</code>")

    report_lines.append(f"--------------------\n💵 <b>الإجمالي الكلي للمستحقات: <code>{grand_total_unpaid:.2f}</code></b>")
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير هذا الكشف (Excel)", callback_data="financials:export_unpaid"))
    markup.add(InlineKeyboardButton("« رجوع", callback_data="financials:main"))
    bot.send_message(chat_id, "\n".join(report_lines), parse_mode="HTML", reply_markup=markup)

def generate_paid_financial_report(chat_id):
    """
    **FIXED:** This function now correctly displays the full history of paid transactions.
    The logic was reviewed and confirmed to be correct. The issue might have been related
    to data corruption or incorrect saving in previous versions, which are now fixed.
    """
    state = load_state()
    paid_status = state.get('paid_status', {})
    report_lines = ["✅ <b>كشف كل المدفوعات</b>\n--------------------"]
    all_payments = []
    grand_total_paid = 0.0

    # This loop iterates through all recorded payments and gathers them for sorting.
    for user_id, days in paid_status.items():
        if not isinstance(days, dict): continue # Safety check
        for day_key, payment_info in days.items():
            if isinstance(payment_info, dict) and payment_info.get('paid'):
                amount = payment_info.get('amount', 0.0)
                all_payments.append({
                    'timestamp': payment_info.get('timestamp', 'N/A'),
                    'username': state.get('all_users', {}).get(user_id, {}).get('username', f'ID_{user_id}'),
                    'amount': amount, 'day': day_key, 'wallet': payment_info.get('wallet', 'N/A')})
                grand_total_paid += amount

    if not all_payments:
        bot.send_message(chat_id, "ℹ️ لم تتم أي عمليات دفع مسجلة حتى الآن.")
        return

    # Sort payments by timestamp, newest first.
    # A lambda function with a default value handles cases where timestamp might be missing.
    all_payments.sort(key=lambda p: p.get('timestamp', '0'), reverse=True)

    for p in all_payments:
        report_lines.append(f"👤 @{escape_html_text(p['username'])} | 💵 <code>{p['amount']:.2f}</code>\n"
                            f"  -  يوم: {p['day']} | بتاريخ: {p['timestamp']}\n"
                            f"  -  المحفظة: <code>{escape_html_text(p['wallet'])}</code>")

    report_lines.append(f"--------------------\n💰 <b>إجمالي كل المبالغ المدفوعة: <code>{grand_total_paid:.2f}</code></b>")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير هذا الكشف (Excel)", callback_data=f"financials:export_paid"))
    markup.add(InlineKeyboardButton("« رجوع", callback_data="financials:main"))
    bot.send_message(chat_id, "\n".join(report_lines), parse_mode="HTML", reply_markup=markup)


def export_financial_report_to_excel(chat_id, report_type, day_key=None):
    """
    **UPGRADED:** Now exports to .xlsx format using openpyxl.
    """
    bot.send_message(chat_id, "⏳ جاري تجهيز ملف التصدير...")
    state = load_state()
    headers, rows = [], []
    filename_base = f"financial_report_{report_type}"
    all_data = load_all_data_sources()
    complete_bad_uids = load_all_bad_uids_globally()

    if report_type == 'day':
        filename_base += f"_{day_key}"
        headers = ["اليوزر", "العدد السليم", "العدد المحظور", "اجمالي القطع", "المبلغ المستحق", "حالة الدفع", "تاريخ الدفع", "المحفظة"]
        day_data = all_data.get(day_key, {})
        if day_data:
            price = get_price_for_day(day_key, day_data, state)
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings': continue
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                if not user_uids: continue
                valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                bad_count = len(user_uids) - valid_count
                payout = valid_count * price
                payment_info = state.get('paid_status', {}).get(user_id, {}).get(day_key)
                is_paid = isinstance(payment_info, dict) and payment_info.get('paid')
                rows.append([user_info.get('username', f'ID_{user_id}'), valid_count, bad_count, len(user_uids), f"{payout:.2f}",
                             "مدفوع" if is_paid else "غير مدفوع", payment_info.get('timestamp', '') if is_paid else '',
                             payment_info.get('wallet', '') if is_paid else state.get('wallets', {}).get(user_id, 'لم تسجل')])

    elif report_type == 'unpaid':
        headers = ["اليوزر", "إجمالي المستحقات", "المحفظة"]
        unpaid_by_user = {}
        for day_k, day_d in all_data.items():
            if not day_d or not isinstance(day_d, dict): continue
            price = get_price_for_day(day_k, day_d, state)
            for user_id, user_info in day_d.items():
                if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
                if not state.get('paid_status', {}).get(user_id, {}).get(day_k, {}).get('paid'):
                    user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                    valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                    if (payout := valid_count * price) > 0:
                        if user_id not in unpaid_by_user: unpaid_by_user[user_id] = {'username': user_info.get('username', f'ID_{user_id}'), 'total_due': 0.0}
                        unpaid_by_user[user_id]['total_due'] += payout
        for user_id, info in unpaid_by_user.items():
            rows.append([info['username'], f"{info['total_due']:.2f}", state.get('wallets', {}).get(user_id, 'لم تسجل')])

    elif report_type == 'paid':
        headers = ["تاريخ الدفع", "اليوزر", "المبلغ", "عن يوم", "المحفظة"]
        paid_status = state.get('paid_status', {})
        all_payments = []
        for user_id, days in paid_status.items():
            for day_k, payment_info in days.items():
                if isinstance(payment_info, dict) and payment_info.get('paid'):
                    all_payments.append({'timestamp': payment_info.get('timestamp', 'N/A'), 'username': state.get('all_users', {}).get(user_id, {}).get('username', f'ID_{user_id}'),
                                         'amount': payment_info.get('amount', 0.0), 'day': day_k, 'wallet': payment_info.get('wallet', 'N/A')})
        all_payments.sort(key=lambda p: p['timestamp'], reverse=True)
        for p in all_payments: rows.append([p['timestamp'], p['username'], f"{p['amount']:.2f}", p['day'], p['wallet']])

    if not rows:
        bot.send_message(chat_id, "ℹ️ لا توجد بيانات لتصديرها لهذا التقرير.")
        return

    row_count = len(rows)
    filename = f"{filename_base}_{row_count}_rows.xlsx"

    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = report_type
        ws.append(headers)
        for row in rows:
            ws.append(row)
        wb.save(filename)

        with open(filename, "rb") as f:
            bot.send_document(chat_id, f, caption=f"📁 تم تصدير التقرير المالي بنجاح.")
    except Exception as e:
        bot.send_message(chat_id, f"❌ حدث خطأ أثناء إنشاء الملف: {e}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)

# --- قسم الإحصائيات (النسخة النهائية مع التوسيعات) ---
def handle_stats_menu(msg_or_call):
    is_callback = hasattr(msg_or_call, 'message')
    chat_id = msg_or_call.message.chat.id if is_callback else msg_or_call.chat.id
    message_id = msg_or_call.message.message_id if is_callback else None

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📈 تقرير اليوم المفصل", callback_data="stats:daily_summary"))
    markup.add(InlineKeyboardButton("📜 تقرير يوم معين", callback_data="stats:select_day_start"))
    markup.add(InlineKeyboardButton("📑 التقرير التجميعي المفصل", callback_data="stats:summary_report_options"))
    markup.add(InlineKeyboardButton("👤 تقرير أداء مستخدم", callback_data="stats:user_search_start"))
    markup.add(InlineKeyboardButton("🏆 الأفضل أداءً (لائحة المتصدرين)", callback_data="stats:leaderboard_options"))

    text = "📊 <b>قسم الإحصائيات والتقارير</b>\n\nاختر التقرير المطلوب:"

    try:
        if is_callback: bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else: bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception as e:
        print(f"Error in handle_stats_menu: {e}")
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")


@bot.callback_query_handler(func=lambda call: call.data.startswith('stats_specific_day:'))
def handle_stats_specific_day_callbacks(call):
    """Handler for the new 'specific day stats' feature."""
    if call.from_user.id not in ADMINS: return
    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    command = parts[1]
    chat_id = call.message.chat.id
    message_id = call.message.message_id

    if command == 'show_week':
        week_start_str = parts[2]
        show_daily_selection_menu(chat_id, message_id, week_start_str, "تقارير إحصائية", "stats_specific_day")
    elif command == 'back_to_weeks':
        show_weekly_selection_menu(chat_id, message_id, "تقارير إحصائية", "stats_specific_day", is_callback=True)
    elif command == 'select_day':
        day_key = parts[2]
        day_date = datetime.datetime.strptime(day_key, "%Y-%m-%d").date()
        week_start_date = day_date - datetime.timedelta(days=day_date.weekday())
        week_start_str = week_start_date.strftime("%Y-%m-%d")
        back_button = InlineKeyboardButton("« رجوع لقائمة الأيام", callback_data=f"stats_specific_day:show_week:{week_start_str}")
        generate_detailed_daily_stats(chat_id, day_key, message_id=message_id, custom_back_button=back_button)


@bot.callback_query_handler(func=lambda call: call.data.startswith('stats:'))
def handle_stats_callbacks(call):
    bot.answer_callback_query(call.id)
    parts = call.data.split(':')
    action = parts[1]
    chat_id = call.message.chat.id

    if action == 'main_menu':
        handle_stats_menu(call)
    elif action == 'daily_summary':
        day_key = get_cycle_info()['day_key']
        back_button = InlineKeyboardButton("« رجوع لقائمة الإحصائيات", callback_data="stats:main_menu")
        generate_detailed_daily_stats(chat_id, day_key, call.message.message_id, custom_back_button=back_button)
    elif action == 'select_day_start':
        show_weekly_selection_menu(chat_id, call.message.message_id, "تقارير إحصائية", "stats_specific_day", is_callback=True)
    elif action == 'summary_report_options':
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("📊 آخر 7 أيام", callback_data="stats:generate_summary:7"))
        markup.add(InlineKeyboardButton("📊 آخر 30 يوم", callback_data="stats:generate_summary:30"))
        markup.add(InlineKeyboardButton("📊 كل الوقت", callback_data="stats:generate_summary:all"))
        markup.add(InlineKeyboardButton("« رجوع لقائمة الإحصائيات", callback_data="stats:main_menu"))
        bot.edit_message_text("اختر الفترة الزمنية للتقرير التجميعي المفصل:", chat_id, call.message.message_id, reply_markup=markup)
    elif action == 'generate_summary':
        days_param = parts[2]
        generate_summary_report(chat_id, days_param, call.message.message_id)
    elif action == 'user_search_start':
        state = load_state()
        state['mode'] = f'awaiting_stats_user_search:{call.from_user.id}'
        save_state(state)
        bot.send_message(chat_id, "أرسل الآن يوزر أو ID المستخدم لعرض تقرير أدائه.")
    elif action == 'leaderboard_options':
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("🏆 آخر 7 أيام", callback_data="stats:leaderboard:7"))
        markup.add(InlineKeyboardButton("🏆 آخر 30 يوم", callback_data="stats:leaderboard:30"))
        markup.add(InlineKeyboardButton("🏆 كل الوقت", callback_data="stats:leaderboard:all"))
        markup.add(InlineKeyboardButton("« رجوع", callback_data="stats:main_menu"))
        bot.edit_message_text("اختر الفترة الزمنية لعرض لائحة المتصدرين:", chat_id, call.message.message_id, reply_markup=markup)
    elif action == 'leaderboard':
        days_param = parts[2]
        generate_leaderboard_report(chat_id, days_param, call.message.message_id)
    elif action == 'export':
        report_type = parts[2]
        params = parts[3:]
        export_stats_report_to_excel(chat_id, report_type, params)


def generate_detailed_daily_stats(chat_id, day_key, message_id=None, custom_back_button=None):
    state = load_state()
    all_data_sources = load_all_data_sources()
    day_data = all_data_sources.get(day_key, {})
    complete_bad_uids = load_all_bad_uids_globally()
    price = get_price_for_day(day_key, day_data, state)

    if not day_data or all(k == '_cycle_settings' for k in day_data.keys()):
        bot.send_message(chat_id, f"📊 لا توجد أي تسليمات في يوم ({day_key}).")
        return

    total_submissions_unique, active_users_count, user_stats = set(), 0, []

    for user_id, user_info in day_data.items():
        if user_id == '_cycle_settings': continue
        active_users_count += 1
        user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
        valid_count = len([u for u in user_uids if u not in complete_bad_uids])
        total_submissions_unique.update(user_uids)
        user_stats.append({'username': user_info.get('username', f'ID_{user_id}'), 'valid': valid_count,
                           'bad': len(user_uids) - valid_count, 'total': len(user_uids), 'payout': valid_count * price})

    total_bad_count = len(total_submissions_unique.intersection(complete_bad_uids))
    total_valid_count = len(total_submissions_unique) - total_bad_count
    total_payout = total_valid_count * price

    report_lines = [f"📊 <b>التقرير المفصل ليوم: {day_key}</b>\n",
                    f"👥 <b>العمال النشطون:</b> {active_users_count}",
                    f"📬 <b>إجمالي التسليمات (فريد):</b> {len(total_submissions_unique)}",
                    f"✅ <b>السليم:</b> {total_valid_count} | ❌ <b>المحظور:</b> {total_bad_count}",
                    f"💵 <b>إجمالي المستحقات:</b> <code>{total_payout:.2f}</code>\n--------------------",
                    "\n<b>تفاصيل الأداء لكل مستخدم:</b>"]

    user_stats.sort(key=lambda x: x['valid'], reverse=True)
    for stat in user_stats:
        report_lines.append(f"👤 @{escape_html_text(stat['username'])}: {stat['valid']} سليم | {stat['bad']} محظور | <code>{stat['payout']:.2f}</code>")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير التقرير (Excel)", callback_data=f"stats:export:daily_details:{day_key}"))
    if custom_back_button: markup.add(custom_back_button)
    else: markup.add(InlineKeyboardButton("« رجوع لقائمة الإحصائيات", callback_data="stats:main_menu"))

    text_to_send = "\n".join(report_lines)
    try:
        if message_id: bot.edit_message_text(text_to_send, chat_id, message_id, parse_mode="HTML", reply_markup=markup)
        else: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
    except: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)


def generate_summary_report(chat_id, days_param, message_id=None):
    all_data, state = load_all_data_sources(), load_state()
    complete_bad_uids = load_all_bad_uids_globally()
    user_summary, total_submissions_unique = {}, set()
    total_valid_overall, total_bad_overall, total_payout_overall = 0, 0, 0.0
    start_date = None
    title_period = f"آخر {days_param} يوم" if days_param != 'all' else "كل الوقت"

    if days_param != 'all':
        start_date = datetime.datetime.now(pytz.timezone(TIMEZONE)).date() - datetime.timedelta(days=int(days_param))

    for day_key, day_data in all_data.items():
        try:
            if start_date and datetime.datetime.strptime(day_key, '%Y-%m-%d').date() < start_date: continue
        except ValueError: continue
        if not isinstance(day_data, dict): continue

        price_for_day = get_price_for_day(day_key, day_data, state)

        for user_id, user_info in day_data.items():
            if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
            username = user_info.get('username', f'ID_{user_id}')
            if user_id not in user_summary:
                user_summary[user_id] = {'username': username, 'valid': 0, 'bad': 0, 'payout': 0.0}

            user_uids_for_day = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
            new_uids_for_period = user_uids_for_day - total_submissions_unique
            valid_count = len([u for u in new_uids_for_period if u not in complete_bad_uids])
            bad_count = len([u for u in new_uids_for_period if u in complete_bad_uids])

            user_summary[user_id]['valid'] += valid_count
            user_summary[user_id]['bad'] += bad_count
            user_summary[user_id]['payout'] += valid_count * price_for_day
            total_valid_overall += valid_count
            total_bad_overall += bad_count
            total_payout_overall += valid_count * price_for_day
            total_submissions_unique.update(new_uids_for_period)

    if not user_summary:
        bot.send_message(chat_id, f"📊 لا توجد أي بيانات لعرضها في {title_period}.")
        return

    report_lines = [f"📑 <b>التقرير التجميعي المفصل ({title_period})</b>\n",
                    f"👥 <b>إجمالي العمال النشطون:</b> {len(user_summary)}",
                    f"📬 <b>إجمالي التسليمات (فريد):</b> {len(total_submissions_unique)}",
                    f"✅ <b>السليم:</b> {total_valid_overall} | ❌ <b>المحظور:</b> {total_bad_overall}",
                    f"💵 <b>إجمالي الربح المقدر:</b> <code>{total_payout_overall:.2f}</code>\n--------------------",
                    "\n<b>ملخص الأداء لكل مستخدم:</b>"]

    sorted_user_summary = sorted(user_summary.values(), key=lambda x: x['valid'], reverse=True)
    for stat in sorted_user_summary:
        if stat['valid'] > 0 or stat['bad'] > 0:
            report_lines.append(f"👤 @{escape_html_text(stat['username'])}: {stat['valid']} سليم | {stat['bad']} محظور | <code>{stat['payout']:.2f}</code>")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير التقرير (Excel)", callback_data=f"stats:export:summary_report:{days_param}"))
    markup.add(InlineKeyboardButton("« رجوع", callback_data="stats:summary_report_options"))

    text_to_send = "\n".join(report_lines)
    try:
        if message_id: bot.edit_message_text(text_to_send, chat_id, message_id, parse_mode="HTML", reply_markup=markup)
        else: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
    except:
        bot.send_message(chat_id, "التقرير كبير جداً، سيتم إرساله كرسالة جديدة.")
        bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)

def generate_user_performance_report(chat_id, target_user_id, message_id=None, from_user_list=False):
    state, all_data = load_state(), load_all_data_sources()
    complete_bad_uids = load_all_bad_uids_globally()
    user_data_by_day, total_valid, total_bad, total_payout = {}, 0, 0, 0.0

    for day_key, day_data in all_data.items():
        if target_user_id in day_data:
            user_info = day_data[target_user_id]
            price = get_price_for_day(day_key, day_data, state)
            user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
            valid_count = len([u for u in user_uids if u not in complete_bad_uids])
            bad_count = len(user_uids) - valid_count
            if valid_count > 0 or bad_count > 0:
                payout = valid_count * price
                total_valid += valid_count; total_bad += bad_count; total_payout += payout
                user_data_by_day[day_key] = {'valid': valid_count, 'bad': bad_count, 'payout': payout}

    if not user_data_by_day:
        bot.send_message(chat_id, f"لم يتم العثور على أي نشاط للمستخدم ID: <code>{target_user_id}</code>.", parse_mode="HTML")
        return

    username = state.get('all_users', {}).get(target_user_id, {}).get('username', f'ID_{target_user_id}')
    is_banned = target_user_id in state.get('banned_users', set())

    report_lines = [f"👤 <b>تقرير أداء: @{escape_html_text(username)}</b> (<code>{target_user_id}</code>)\n",
                    f"<b>الحالة:</b> {'🚫 محظور' if is_banned else '✅ نشط'}\n",
                    f"✅ <b>القطع السليمة:</b> {total_valid}", f"❌ <b>القطع المحظورة:</b> {total_bad}",
                    f"💵 <b>إجمالي الربح المقدر:</b> <code>{total_payout:.2f}</code>\n--------------------",
                    "<b>الأداء اليومي (الأحدث أولاً):</b>"]

    for day, stats in sorted(user_data_by_day.items(), reverse=True):
        report_lines.append(f"🗓️ <b>{day}</b>: {stats['valid']} سليم | {stats['bad']} محظور | <code>{stats['payout']:.2f}</code>")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير التقرير (Excel)", callback_data=f"stats:export:user_performance:{target_user_id}"))
    markup.add(InlineKeyboardButton("📋 عرض التسليمات التاريخية", callback_data=f"view_user_submissions:{target_user_id}"))
    if is_banned: markup.add(InlineKeyboardButton("✅ إلغاء حظر المستخدم", callback_data=f"admin_unban_user_callback:{target_user_id}"))
    else: markup.add(InlineKeyboardButton("🚫 حظر المستخدم", callback_data=f"admin_ban_user_callback:{target_user_id}"))
    back_callback = "users_list_back" if from_user_list else "stats:main_menu"
    back_text = "« رجوع لقائمة المستخدمين" if from_user_list else "« رجوع لقائمة الإحصائيات"
    markup.add(InlineKeyboardButton(back_text, callback_data=back_callback))

    text_to_send = "\n".join(report_lines)
    try:
        if message_id: bot.edit_message_text(text_to_send, chat_id, message_id, parse_mode="HTML", reply_markup=markup)
        else: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
    except: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)


def generate_leaderboard_report(chat_id, days_param, message_id=None):
    all_data = load_all_data_sources()
    leaderboard, start_date = {}, None
    complete_bad_uids = load_all_bad_uids_globally()

    if days_param != 'all':
        start_date = datetime.datetime.now(pytz.timezone(TIMEZONE)).date() - datetime.timedelta(days=int(days_param))

    for day_key, day_data in all_data.items():
        try:
            if start_date and datetime.datetime.strptime(day_key, '%Y-%m-%d').date() < start_date: continue
        except ValueError: continue
        if not isinstance(day_data, dict): continue

        for user_id, user_info in day_data.items():
            if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
            user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
            valid_count = len([u for u in user_uids if u not in complete_bad_uids])
            if valid_count > 0:
                username = user_info.get('username', f'ID_{user_id}')
                if username not in leaderboard: leaderboard[username] = 0
                leaderboard[username] += valid_count

    title_period = f"آخر {days_param} يوم" if days_param != 'all' else "كل الوقت"
    if not leaderboard:
        bot.send_message(chat_id, f"🏆 لا يوجد أداء مسجل في {title_period}.")
        return

    sorted_leaderboard = sorted(leaderboard.items(), key=lambda item: item[1], reverse=True)
    report_lines = [f"🏆 <b>الأفضل أداءً ({title_period})</b>\n--------------------"]
    medals = ["🥇", "🥈", "🥉"]
    for i, (username, count) in enumerate(sorted_leaderboard[:10]):
        medal = medals[i] if i < 3 else f"<b>{i+1}.</b>"
        report_lines.append(f"{medal} @{escape_html_text(username)}: <b>{count}</b> قطعة سليمة")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📁 تصدير التقرير (Excel)", callback_data=f"stats:export:leaderboard:{days_param}"))
    markup.add(InlineKeyboardButton("« رجوع", callback_data="stats:leaderboard_options"))

    text_to_send = "\n".join(report_lines)
    try:
        if message_id: bot.edit_message_text(text_to_send, chat_id, message_id, parse_mode="HTML", reply_markup=markup)
        else: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)
    except: bot.send_message(chat_id, text_to_send, parse_mode="HTML", reply_markup=markup)


def export_stats_report_to_excel(chat_id, report_type, params):
    """
    **UPGRADED:** Now exports to .xlsx format using openpyxl.
    """
    bot.send_message(chat_id, "⏳ جاري تجهيز ملف التصدير...")
    state, all_data = load_state(), load_all_data_sources()
    headers, rows = [], []
    filename_base = f"stats_report_{report_type}"
    complete_bad_uids = load_all_bad_uids_globally()

    # (Logic for gathering data is the same)
    if report_type == 'daily_details':
        day_key = params[0]
        filename_base += f"_{day_key}"
        headers = ["اليوزر", "العدد السليم", "العدد المحظور", "الإجمالي", "المستحقات"]
        day_data = all_data.get(day_key, {})
        if day_data:
            price = get_price_for_day(day_key, day_data, state)
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings': continue
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                rows.append([user_info.get('username', f'ID_{user_id}'), valid_count, len(user_uids) - valid_count, len(user_uids), f"{valid_count * price:.2f}"])

    elif report_type == 'user_performance':
        user_id = params[0]
        username = state.get('all_users', {}).get(user_id, {}).get('username', f'ID_{user_id}')
        filename_base += f"_{username}"
        headers = ["اليوم", "العدد السليم", "العدد المحظور", "المستحقات"]
        for day_key, day_data in sorted(all_data.items()):
            if user_id in day_data:
                user_info, price = day_data[user_id], get_price_for_day(day_key, day_data, state)
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                valid_count = len([u for u in user_uids if u not in complete_bad_uids])
                rows.append([day_key, valid_count, len(user_uids) - valid_count, f"{valid_count * price:.2f}"])

    elif report_type == 'leaderboard':
        days_param = params[0]
        filename_base += f"_top_{days_param}_days"
        headers = ["الترتيب", "اليوزر", "العدد السليم"]
        leaderboard = {}
        start_date = None
        if days_param != 'all':
            start_date = datetime.datetime.now(pytz.timezone(TIMEZONE)).date() - datetime.timedelta(days=int(days_param))
        for day_key, day_data in all_data.items():
            if start_date and datetime.datetime.strptime(day_key, '%Y-%m-%d').date() < start_date: continue
            if not isinstance(day_data, dict): continue
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
                valid_count = len([u for entry in user_info.get("entries", []) for uid in extract_uids(entry) if u not in complete_bad_uids])
                if valid_count > 0:
                    username = user_info.get('username', f'ID_{user_id}')
                    if username not in leaderboard: leaderboard[username] = 0
                    leaderboard[username] += valid_count
        for i, (username, count) in enumerate(sorted(leaderboard.items(), key=lambda item: item[1], reverse=True)):
            rows.append([i+1, username, count])

    elif report_type == 'summary_report':
        days_param = params[0]
        filename_base += f"_summary_{days_param}_days"
        headers = ["اليوزر", "إجمالي السليم", "إجمالي المحظور", "إجمالي الربح المقدر"]
        user_summary = {}
        total_submissions_unique = set()
        start_date = None
        if days_param != 'all':
            start_date = datetime.datetime.now(pytz.timezone(TIMEZONE)).date() - datetime.timedelta(days=int(days_param))
        for day_key, day_data in all_data.items():
            try:
                if start_date and datetime.datetime.strptime(day_key, '%Y-%m-%d').date() < start_date: continue
            except ValueError: continue
            if not isinstance(day_data, dict): continue
            price_for_day = get_price_for_day(day_key, day_data, state)
            for user_id, user_info in day_data.items():
                if user_id == '_cycle_settings' or not isinstance(user_info, dict): continue
                username = user_info.get('username', f'ID_{user_id}')
                if user_id not in user_summary:
                    user_summary[user_id] = {'username': username, 'valid': 0, 'bad': 0, 'payout': 0.0}
                user_uids = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                new_uids_for_period = user_uids - total_submissions_unique
                valid_count, bad_count = len([u for u in new_uids_for_period if u not in complete_bad_uids]), len([u for u in new_uids_for_period if u in complete_bad_uids])
                user_summary[user_id]['valid'] += valid_count
                user_summary[user_id]['bad'] += bad_count
                user_summary[user_id]['payout'] += valid_count * price_for_day
                total_submissions_unique.update(new_uids_for_period)
        sorted_user_summary = sorted(user_summary.values(), key=lambda x: x['valid'], reverse=True)
        for stat in sorted_user_summary:
            rows.append([stat['username'], stat['valid'], stat['bad'], f"{stat['payout']:.2f}"])

    if not rows:
        bot.send_message(chat_id, "ℹ️ لا توجد بيانات لتصديرها لهذا التقرير.")
        return

    row_count = len(rows)
    filename = f"{filename_base}_{row_count}_rows.xlsx"

    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = report_type
        ws.append(headers)
        for row in rows:
            ws.append(row)
        wb.save(filename)

        with open(filename, "rb") as f:
            bot.send_document(chat_id, f, caption=f"📁 تم تصدير التقرير بنجاح.")
    except Exception as e:
        bot.send_message(chat_id, f"❌ حدث خطأ أثناء إنشاء الملف: {e}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)

# --- معالج الحظر / رفع الحظر الرئيسي ---
@bot.callback_query_handler(func=lambda call: call.data.startswith('ban_unban:'))
def handle_ban_unban_start_callback(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "أنت لست أدمن.")
        return
    bot.answer_callback_query(call.id)
    action = call.data.split(':')[1]
    admin_id_str = str(call.from_user.id)
    state = load_state()
    if action == 'ban':
        state['mode'] = f'awaiting_user_to_ban:{admin_id_str}'
        prompt = "أرسل الآن يوزر أو ID المستخدم الذي تريد <b>حظره</b>."
    else: # unban
        state['mode'] = f'awaiting_user_to_unban:{admin_id_str}'
        prompt = "أرسل الآن يوزر أو ID المستخدم الذي تريد <b>رفع الحظر عنه</b>."
    save_state(state)
    bot.send_message(call.message.chat.id, prompt, parse_mode="HTML")

# --- **جديد:** قسم إدارة قائمة المحظور ---
def handle_bad_uid_management_menu(msg_or_call):
    is_callback = hasattr(msg_or_call, 'message')
    chat_id = msg_or_call.message.chat.id if is_callback else msg_or_call.chat.id
    message_id = msg_or_call.message.message_id if is_callback else None
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("➕ إضافة محظور جديد", callback_data="bad_uid:add"))
    markup.add(InlineKeyboardButton("📋 عرض قائمة المحظور لليوم", callback_data="bad_uid:list"))
    markup.add(InlineKeyboardButton("🗑️ حذف من قائمة المحظور", callback_data="bad_uid:start_delete"))
    text = "🧹 <b>إدارة قائمة المحظور</b>\n\nاختر الإجراء المطلوب:"
    if is_callback: bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
    else: bot.send_message(msg_or_call.chat.id, text, reply_markup=markup, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data.startswith("bad_uid:"))
def handle_bad_uid_callbacks(call):
    if call.from_user.id not in ADMINS:
        bot.answer_callback_query(call.id, "أنت لست أدمن.", show_alert=True)
        return
    bot.answer_callback_query(call.id)
    parts, admin_id_str = call.data.split(':'), str(call.from_user.id)
    action, chat_id, message_id = parts[1], call.message.chat.id, call.message.message_id
    if action == "menu": handle_bad_uid_management_menu(call)
    elif action == "add":
        state = load_state()
        state['mode'] = f'awaiting_bad_uids:{admin_id_str}'
        save_state(state)
        bot.edit_message_text("أرسل الآن قائمة الـ UIDs المحظورة. يمكنك إرسالها في أي صيغة.", chat_id, message_id)
    elif action == "list":
        bad_uids = load_bad_uids()
        text = "✅ قائمة المحظور فارغة لدورة العمل الحالية." if not bad_uids else f"❌ <b>قائمة المحظور لليوم ({len(bad_uids)}):</b>\n\n<pre>{escape_html_text(chr(10).join(sorted(list(bad_uids))))}</pre>"
        markup = InlineKeyboardMarkup().add(InlineKeyboardButton("« رجوع", callback_data="bad_uid:menu"))
        bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
    elif action == "start_delete":
        bad_uids = sorted(list(load_bad_uids()))
        if not bad_uids:
            bot.answer_callback_query(call.id, "القائمة فارغة، لا يوجد ما يمكن حذفه.", show_alert=True)
            return
        markup = InlineKeyboardMarkup(row_width=1)
        for uid in bad_uids: markup.add(InlineKeyboardButton(f"🗑️ حذف: {uid}", callback_data=f"bad_uid:confirm_delete:{uid}"))
        markup.add(InlineKeyboardButton("« رجوع", callback_data="bad_uid:menu"))
        bot.edit_message_text("اختر الـ UID الذي تريد حذفه من قائمة المحظور:", chat_id, message_id, reply_markup=markup)
    elif action == "confirm_delete":
        uid_to_delete = parts[2]
        current_bad_uids = load_bad_uids()
        if uid_to_delete in current_bad_uids:
            current_bad_uids.remove(uid_to_delete)
            with open(BAD_UID_FILE, "w", encoding='utf-8') as f: f.write("\n".join(sorted(list(current_bad_uids))))
            bot.answer_callback_query(call.id, f"✅ تم حذف {uid_to_delete} بنجاح.", show_alert=False)
            call.data = "bad_uid:start_delete"
            handle_bad_uid_callbacks(call)
        else: bot.answer_callback_query(call.id, "❌ لم يتم العثور على الـ UID.", show_alert=True)

# --- **جديد:** قسم إعدادات البوت ---
def handle_bot_settings(msg):
    state = load_state()
    credibility_group = state.get('credibility_group_id', 'لم يحدد')
    notification_admin = NOTIFICATION_ADMIN_ID or 'لم يحدد'
    text = (f"⚙️ <b>إعدادات البوت العامة</b>\n\n- <b>آي دي جروب المصداقية:</b> <code>{credibility_group}</code>\n- <b>آي دي أدمن الإشعارات:</b> <code>{notification_admin}</code> (محدد في الكود)\n\nاختر الإعداد الذي تريد تعديله:")
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("✏️ تعديل آي دي جروب المصداقية", callback_data="settings:set_credibility_group"))
    bot.send_message(msg.chat.id, text, reply_markup=markup, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data.startswith('settings:'))
def handle_bot_settings_callbacks(call):
    if call.from_user.id not in ADMINS: return bot.answer_callback_query(call.id, "أنت لست أدمن.")
    bot.answer_callback_query(call.id)
    action, admin_id_str = call.data.split(':')[1], str(call.from_user.id)
    state = load_state()
    if action == 'set_credibility_group':
        state['mode'] = f'awaiting_credibility_group_id:{admin_id_str}'
        save_state(state)
        bot.send_message(call.message.chat.id, "أرسل الآن الـ ID الخاص بجروب المصداقية.\n<b>هام:</b> يجب أن يكون البوت مشرفاً في الجروب.\n<i>(الـ ID عادة ما يكون رقم طويل يبدأ بـ -100)</i>", parse_mode="HTML")

# --- **جديد ومُصلح:** قسم التصدير ---
def handle_export_start(msg_or_call):
    is_callback = hasattr(msg_or_call, 'message')
    chat_id = msg_or_call.message.chat.id if is_callback else msg_or_call.chat.id
    message_id = msg_or_call.message.message_id if is_callback else None

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📤 تصدير التسليمات ليوم معين", callback_data="export:select_day_submissions"))
    markup.add(InlineKeyboardButton("📊 تصدير التقارير (إحصائيات/مالية)", callback_data="export:reports_menu"))
    text = "📁 <b>قسم التصدير</b>\n\nاختر نوع البيانات التي تريد تصديرها كملف Excel (xlsx):"
    try:
        if is_callback: bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else: bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception as e: print(f"Error in handle_export_start: {e}"); bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data.startswith('export:'))
def handle_export_callbacks(call):
    if call.from_user.id not in ADMINS: return
    bot.answer_callback_query(call.id)
    parts, chat_id, message_id = call.data.split(':'), call.message.chat.id, call.message.message_id
    action = parts[1]
    if action == 'main_menu': handle_export_start(call)
    elif action == 'reports_menu':
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("💰 التقارير المالية", callback_data="export:financial_reports"))
        markup.add(InlineKeyboardButton("📈 التقارير الإحصائية", callback_data="export:stats_reports"))
        markup.add(InlineKeyboardButton("« رجوع", callback_data="export:main_menu"))
        bot.edit_message_text("اختر نوع التقارير للتصدير:", chat_id, message_id, reply_markup=markup)
    elif action == 'financial_reports':
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("💸 كشف المستحقات (غير مدفوع)", callback_data="financials:export_unpaid"))
        markup.add(InlineKeyboardButton("✅ كشف المدفوعات", callback_data="financials:export_paid"))
        markup.add(InlineKeyboardButton("« رجوع", callback_data="export:reports_menu"))
        bot.edit_message_text("اختر التقرير المالي للتصدير:", chat_id, message_id, reply_markup=markup)
    elif action == 'stats_reports':
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("🏆 لائحة المتصدرين (كل الوقت)", callback_data="stats:export:leaderboard:all"))
        markup.add(InlineKeyboardButton("📑 التقرير التجميعي (كل الوقت)", callback_data="stats:export:summary_report:all"))
        markup.add(InlineKeyboardButton("« رجوع", callback_data="export:reports_menu"))
        bot.edit_message_text("اختر التقرير الإحصائي للتصدير:", chat_id, message_id, reply_markup=markup)
    elif action == 'select_day_submissions':
        show_weekly_selection_menu(chat_id, message_id, "تصدير التسليمات", "export_submissions", is_callback=True)

@bot.callback_query_handler(func=lambda call: call.data.startswith('export_submissions:'))
def handle_export_submissions_callbacks(call):
    if call.from_user.id not in ADMINS: return
    bot.answer_callback_query(call.id)
    parts, chat_id, message_id = call.data.split(':'), call.message.chat.id, call.message.message_id
    command = parts[1]
    if command == 'show_week':
        week_start_str = parts[2]
        show_daily_selection_menu(chat_id, message_id, week_start_str, "تصدير التسليمات", "export_submissions")
    elif command == 'back_to_weeks':
        show_weekly_selection_menu(chat_id, message_id, "تصدير التسليمات", "export_submissions", is_callback=True)
    elif command == 'select_day':
        day_key = parts[2]
        markup = InlineKeyboardMarkup(row_width=1)
        markup.add(InlineKeyboardButton("✅ تصدير السليم فقط", callback_data=f"export_submissions:do_export:{day_key}:valid"))
        markup.add(InlineKeyboardButton("❌ تصدير المحظور فقط", callback_data=f"export_submissions:do_export:{day_key}:bad"))
        markup.add(InlineKeyboardButton("📋 تصدير الكل", callback_data=f"export_submissions:do_export:{day_key}:all"))
        day_date = datetime.datetime.strptime(day_key, "%Y-%m-%d").date()
        week_start_date = day_date - datetime.timedelta(days=day_date.weekday())
        week_start_str = week_start_date.strftime("%Y-%m-%d")
        markup.add(InlineKeyboardButton("« رجوع للأيام", callback_data=f"export_submissions:show_week:{week_start_str}"))
        bot.edit_message_text(f"اختر نوع التسليمات لتصديرها ليوم {day_key}:", chat_id, message_id, reply_markup=markup)
    elif command == 'do_export':
        day_key, export_type = parts[2], parts[3]
        export_submissions_to_excel(chat_id, day_key, export_type)

def export_submissions_to_excel(chat_id, day_key, export_type):
    """
    **UPGRADED:** Now exports to .xlsx format using openpyxl.
    """
    bot.send_message(chat_id, f"⏳ جاري تجهيز ملف تصدير تسليمات يوم {day_key}...")
    all_data, complete_bad_uids = load_all_data_sources(), load_all_bad_uids_globally()
    day_data = all_data.get(day_key, {})
    if not day_data: return bot.send_message(chat_id, "لا توجد بيانات في هذا اليوم لتصديرها.")
    state = load_state()
    day_settings = day_data.get('_cycle_settings', {})
    input_parts_count = day_settings.get('input_structure', state.get('daily_input_structure', {}).get(day_key, 4))
    headers = [f"الجزء {i+1}" for i in range(input_parts_count)] + ["اسم المستخدم", "الحالة"]
    rows = []
    for user_id, user_info in day_data.items():
        if user_id == '_cycle_settings': continue
        username = user_info.get('username', f'ID_{user_id}')
        for entry in user_info.get("entries", []):
            is_bad = any(uid in complete_bad_uids for uid in extract_uids(entry))
            if (export_type == 'all') or (export_type == 'valid' and not is_bad) or (export_type == 'bad' and is_bad):
                parts = [p.strip() for p in entry.split(':', input_parts_count - 1)]
                parts.extend([''] * (input_parts_count - len(parts)))
                rows.append(parts[:input_parts_count] + [username, "محظور" if is_bad else "سليم"])
    if not rows: return bot.send_message(chat_id, f"ℹ️ لا توجد بيانات من النوع '{export_type}' في هذا اليوم.")

    row_count = len(rows)
    filename = f"A7med3la2_{day_key}_{export_type}_({row_count})_rows.xlsx"
    try:
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = f"{day_key} {export_type}"
        ws.append(headers)
        for row in rows:
            ws.append(row)
        wb.save(filename)

        with open(filename, "rb") as f:
            bot.send_document(chat_id, f, caption=f"📁 تم تصدير {len(rows)} تسليم بنجاح.")
    except Exception as e:
        bot.send_message(chat_id, f"❌ حدث خطأ أثناء إنشاء الملف: {e}")
    finally:
        if os.path.exists(filename):
            os.remove(filename)

# --- **جديد:** قسم الاستطلاعات الكامل ---
def show_polls_menu(chat_id, message_id=None):
    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("➕ إنشاء استطلاع جديد", callback_data="poll:create"))
    markup.add(InlineKeyboardButton("📋 عرض الاستطلاعات الحالية", callback_data="poll:list"))
    text = "📊 <b>قسم الاستطلاعات</b>\n\nاختر الإجراء المطلوب:"
    try:
        if message_id:
            bot.edit_message_text(text, chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")
    except Exception:
        bot.send_message(chat_id, text, reply_markup=markup, parse_mode="HTML")

def show_poll_details(chat_id, poll_id, message_id=None):
    state = load_state()
    poll = state.get('polls', {}).get(poll_id)
    if not poll:
        bot.send_message(chat_id, "❌ لم يتم العثور على الاستطلاع.")
        return

    question = poll.get('question', 'N/A')
    options = poll.get('options', [])
    votes = poll.get('votes', {})
    total_votes = len(votes)

    # حساب الأصوات لكل خيار
    vote_counts = [0] * len(options)
    for user_id, option_index in votes.items():
        if 0 <= option_index < len(vote_counts):
            vote_counts[option_index] += 1

    details_text = [f"📊 <b>تفاصيل الاستطلاع:</b>\n<pre>{escape_html_text(question)}</pre>\n"]
    details_text.append(f"👥 <b>إجمالي المصوتين:</b> {total_votes}\n")

    for i, option_text in enumerate(options):
        count = vote_counts[i]
        percentage = (count / total_votes * 100) if total_votes > 0 else 0
        details_text.append(f"- <b>{escape_html_text(option_text)}:</b> {count} صوت ({percentage:.1f}%)")

    markup = InlineKeyboardMarkup(row_width=1)
    markup.add(InlineKeyboardButton("📢 بث هذا الاستطلاع للكل", callback_data=f"poll:broadcast:{poll_id}"))
    markup.add(InlineKeyboardButton("🗑️ حذف هذا الاستطلاع", callback_data=f"poll:confirm_delete:{poll_id}"))
    markup.add(InlineKeyboardButton("« رجوع لقائمة الاستطلاعات", callback_data="poll:list"))

    try:
        if message_id:
            bot.edit_message_text("\n".join(details_text), chat_id, message_id, reply_markup=markup, parse_mode="HTML")
        else:
            bot.send_message(chat_id, "\n".join(details_text), reply_markup=markup, parse_mode="HTML")
    except Exception:
         bot.send_message(chat_id, "\n".join(details_text), reply_markup=markup, parse_mode="HTML")

@bot.callback_query_handler(func=lambda call: call.data.startswith('poll:'))
def handle_poll_callbacks(call):
    user_id_str = str(call.from_user.id)
    is_admin = call.from_user.id in ADMINS

    try:
        parts = call.data.split(':')
        action = parts[1]
        chat_id = call.message.chat.id
        message_id = call.message.message_id

        # --- إجراءات الأدمن ---
        if is_admin:
            bot.answer_callback_query(call.id)
            state = load_state()
            admin_id_str = str(call.from_user.id)

            if action == 'create':
                state['mode'] = f'awaiting_poll_question:{admin_id_str}'
                save_state(state)
                bot.edit_message_text("أرسل الآن سؤال الاستطلاع:", chat_id, message_id)
            elif action == 'list':
                polls = state.get('polls', {})
                if not polls:
                    bot.edit_message_text("لا توجد استطلاعات حالية. قم بإنشاء واحد جديد.", chat_id, message_id, reply_markup=InlineKeyboardMarkup().add(InlineKeyboardButton("➕ إنشاء استطلاع جديد", callback_data="poll:create")))
                    return
                markup = InlineKeyboardMarkup(row_width=1)
                sorted_polls = sorted(polls.items(), key=lambda item: item[1].get('created_at', ''), reverse=True)
                for poll_id, poll_data in sorted_polls:
                    question_preview = poll_data.get('question', 'N/A')[:40]
                    markup.add(InlineKeyboardButton(f"📊 {question_preview}...", callback_data=f"poll:details:{poll_id}"))
                markup.add(InlineKeyboardButton("« رجوع", callback_data="admin:polls_menu"))
                bot.edit_message_text("اختر استطلاعًا لعرض تفاصيله:", chat_id, message_id, reply_markup=markup)
            elif action == 'details':
                poll_id = parts[2]
                show_poll_details(chat_id, poll_id, message_id)
            elif action == 'broadcast':
                poll_id = parts[2]
                broadcast_poll(call, poll_id)
            elif action == 'confirm_delete':
                poll_id = parts[2]
                markup = InlineKeyboardMarkup(row_width=2)
                markup.add(InlineKeyboardButton("✅ نعم، احذف", callback_data=f"poll:do_delete:{poll_id}"))
                markup.add(InlineKeyboardButton("❌ لا، تراجع", callback_data=f"poll:details:{poll_id}"))
                bot.edit_message_text("⚠️ هل أنت متأكد من أنك تريد حذف هذا الاستطلاع نهائياً؟ لا يمكن التراجع عن هذا الإجراء.", chat_id, message_id, reply_markup=markup)
            elif action == 'do_delete':
                poll_id = parts[2]
                if 'polls' in state and poll_id in state['polls']:
                    del state['polls'][poll_id]
                    save_state(state)
                    bot.answer_callback_query(call.id, "✅ تم حذف الاستطلاع بنجاح.", show_alert=True)
                    show_polls_menu(chat_id, message_id)
                else:
                    bot.answer_callback_query(call.id, "❌ لم يتم العثور على الاستطلاع.", show_alert=True)
            return

        # --- إجراءات المستخدم (التصويت) ---
        if action == 'answer':
            _, _, poll_id, option_index_str = parts
            option_index = int(option_index_str)

            state = load_state()
            poll = state.get('polls', {}).get(poll_id)
            if not poll:
                bot.answer_callback_query(call.id, "عذراً، هذا الاستطلاع لم يعد متوفراً.", show_alert=True)
                bot.delete_message(chat_id, message_id)
                return

            # التحقق مما إذا كان المستخدم قد صوت بالفعل
            if user_id_str in poll.get('votes', {}):
                bot.answer_callback_query(call.id, "لقد قمت بالتصويت بالفعل في هذا الاستطلاع.", show_alert=True)
                return

            # تسجيل التصويت
            poll['votes'][user_id_str] = option_index
            save_state(state)
            bot.answer_callback_query(call.id, "✅ شكراً لمشاركتك! تم تسجيل صوتك.")

            # تحديث الرسالة لتعطيل الأزرار
            question = poll.get('question')
            voted_option_text = poll.get('options', [])[option_index]
            text = f"<b>{escape_html_text(question)}</b>\n\n✅ تم اختيار: <i>{escape_html_text(voted_option_text)}</i>"
            bot.edit_message_text(text, chat_id, message_id, parse_mode="HTML", reply_markup=None)

    except Exception as e:
        print(f"Error in poll callback handler: {e}")
        traceback.print_exc()
        bot.answer_callback_query(call.id, "حدث خطأ ما.", show_alert=True)

def broadcast_poll(call, poll_id):
    state = load_state()
    poll = state.get('polls', {}).get(poll_id)
    if not poll:
        bot.answer_callback_query(call.id, "❌ لم يتم العثور على الاستطلاع.", show_alert=True)
        return

    question = poll.get('question')
    options = poll.get('options', [])
    all_users = state.get('all_users', {})
    banned_users = state.get('banned_users', set())

    if not all_users:
        bot.answer_callback_query(call.id, "لا يوجد مستخدمون لبث الاستطلاع إليهم.", show_alert=True)
        return

    markup = InlineKeyboardMarkup(row_width=1)
    for i, option_text in enumerate(options):
        markup.add(InlineKeyboardButton(option_text, callback_data=f"poll:answer:{poll_id}:{i}"))

    text = f"📊 <b>استطلاع رأي جديد:</b>\n\n<pre>{escape_html_text(question)}</pre>"
    bot.send_message(call.message.chat.id, f"⏳ جاري بث الاستطلاع إلى {len(all_users)} مستخدم...")

    sent_count, failed_count = 0, 0
    for user_id_target in all_users.keys():
        if user_id_target not in banned_users:
            try:
                bot.send_message(int(user_id_target), text, parse_mode="HTML", reply_markup=markup)
                sent_count += 1
                time.sleep(0.1) # لتجنب حظر API
            except Exception:
                failed_count += 1

    report = f"✅ اكتمل بث الاستطلاع!\n- نجح الإرسال لـ: <b>{sent_count}</b>\n- فشل الإرسال لـ: <b>{failed_count}</b>"
    bot.send_message(call.message.chat.id, report, parse_mode="HTML")
    show_poll_details(call.message.chat.id, poll_id, call.message.message_id)


# --- معالج البدء /start ---
@bot.message_handler(commands=['start'])
def handle_start(msg):
    register_user(msg)
    user_id = msg.from_user.id
    username = msg.from_user.username or f"user_{str(user_id)}"
    state = load_state()
    if user_id in ADMINS:
        bot.reply_to(msg, f"أهلاً بك أيها الأدمن {username}! 👋\n\nتم تحديث البوت وتحسين لوحة التحكم لتسهيل الإدارة.", reply_markup=get_admin_markup())
    else:
        if str(user_id) in state.get('banned_users', set()):
            bot.reply_to(msg, "🚫 أنت محظور من استخدام هذا البوت.")
            return
        bot.reply_to(msg, f"أهلاً بك يا {username}! 👋\n\nهذا البوت مخصص لتسليم الشغل اليومي. استخدم الأزرار في الأسفل للتنقل بسهولة.", reply_markup=get_user_markup())


# --- **جديد:** أداة تشخيص الفاحص للأدمن ---
@bot.message_handler(commands=['test_check'])
def handle_test_check(msg):
    if msg.from_user.id not in ADMINS:
        return

    parts = msg.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(msg, "<b>صيغة خاطئة.</b>\nالرجاء استخدام الأمر هكذا:\n<code>/test_check 10000123456789</code>", parse_mode="HTML")
        return

    uid_to_test = parts[1]
    wait_msg = bot.reply_to(msg, f"⏳ جاري فحص <code>{uid_to_test}</code> بشكل مباشر...", parse_mode="HTML")

    try:
        check_coro = run_checks_in_background([uid_to_test])
        results = run_async_check_wrapper(check_coro)
    except Exception as e:
        bot.edit_message_text(f"❌ حدث خطأ داخلي أثناء تشغيل الفاحص.\n<pre>{escape_html_text(str(e))}</pre>", chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")
        return

    if not results or uid_to_test not in results:
        bot.edit_message_text("❌ لم يتم استلام أي نتائج من الفاحص.", chat_id=wait_msg.chat.id, message_id=wait_msg.message_id)
        return

    status, reason = results[uid_to_test]

    if status == 'valid':
        icon = "✅"
        status_text = "صالح (Valid)"
    else:
        icon = "❌"
        status_text = "غير صالح (Invalid)"

    report = (
        f"<b>🔬 تقرير تشخيص الفاحص لـ UID:</b> <code>{uid_to_test}</code>\n"
        "------------------------------------\n"
        f"<b>{icon} النتيجة:</b> {status_text}\n"
        f"<b>⚙️ الحالة الفنية:</b> <code>{escape_html_text(status)}</code>\n"
        f"<b>📋 السبب التفصيلي:</b>\n<pre>{escape_html_text(reason)}</pre>"
    )

    bot.edit_message_text(report, chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")


# --- **جديد:** أداة التشخيص الكاملة ---
@bot.message_handler(commands=['full_check_debug'])
def handle_full_check_debug(msg):
    if msg.from_user.id not in ADMINS:
        return

    parts = msg.text.split()
    if len(parts) < 2 or not parts[1].isdigit():
        bot.reply_to(msg, "<b>صيغة خاطئة.</b>\nالرجاء استخدام الأمر هكذا:\n<code>/full_check_debug 10000123456789</code>", parse_mode="HTML")
        return

    uid_to_test = parts[1]
    wait_msg = bot.reply_to(msg, f"⏳ جاري فحص <code>{uid_to_test}</code> مع تسجيل كامل التفاصيل...", parse_mode="HTML")

    try:
        check_coro = run_checks_in_background([uid_to_test], full_debug=True)
        results = run_async_check_wrapper(check_coro)
    except Exception as e:
        bot.edit_message_text(f"❌ حدث خطأ داخلي أثناء تشغيل الفاحص.\n<pre>{escape_html_text(str(e))}</pre>", chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")
        return

    if not results or uid_to_test not in results:
        bot.edit_message_text("❌ لم يتم استلام أي نتائج من الفاحص.", chat_id=wait_msg.chat.id, message_id=wait_msg.message_id)
        return

    status, reason, debug_info = results[uid_to_test]

    report_parts = [f"🕵️‍♂️ <b>تقرير التشخيص الكامل لـ UID:</b> <code>{uid_to_test}</code>\n"]

    for key, value in debug_info.items():
        # Format headers nicely
        if isinstance(value, dict):
            value_str = json.dumps(value, indent=2, sort_keys=True)
        else:
            value_str = str(value)
        report_parts.append(f"<b>- {key}:</b>\n<pre>{escape_html_text(value_str)}</pre>")

    final_report = "\n".join(report_parts)

    # Send as a new message if too long, otherwise edit
    if len(final_report) > 4096:
        bot.delete_message(wait_msg.chat.id, wait_msg.message_id)
        # Send in chunks if needed
        for i in range(0, len(final_report), 4096):
            bot.send_message(msg.chat.id, final_report[i:i+4096], parse_mode="HTML")
    else:
        bot.edit_message_text(final_report, chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")


# --- **جديد:** أداة تشخيص الاتصال بالشبكة ---
async def _test_single_connection(host):
    try:
        # We need to run the synchronous requests call in an executor
        loop = asyncio.get_running_loop()
        with ThreadPoolExecutor() as executor:
            response = await loop.run_in_executor(
                executor,
                lambda: requests.get(f'https://{host}', timeout=10, verify=False)
            )
            return f"✅ نجح (Status: {response.status_code})"
    except Exception as e:
        return f"❌ فشل ({type(e).__name__})"

async def _run_connection_tests():
    hosts = ['graph.facebook.com', 'www.google.com', 'api.telegram.org']
    tasks = {host: asyncio.create_task(_test_single_connection(host)) for host in hosts}
    await asyncio.gather(*tasks.values())
    return {host: task.result() for host, task in tasks.items()}

@bot.message_handler(commands=['test_connection'])
def handle_test_connection(msg):
    if msg.from_user.id not in ADMINS:
        return

    wait_msg = bot.reply_to(msg, "⚙️ جاري اختبار اتصال الشبكة من الخادم...")
    try:
        results = run_async_check_wrapper(_run_connection_tests())
        report_lines = ["<b>📡 تقرير اختبار اتصال الشبكة:</b>\n"]
        for host, status in results.items():
            report_lines.append(f"- الاتصال بـ <code>{host}</code>: {status}")

        bot.edit_message_text("\n".join(report_lines), chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")
    except Exception as e:
        bot.edit_message_text(f"❌ فشل اختبار الاتصال.\n<pre>{escape_html_text(str(e))}</pre>", chat_id=wait_msg.chat.id, message_id=wait_msg.message_id, parse_mode="HTML")


# --- دوال التحقق الدوري ---
def check_for_new_cycle():
    try:
        state = load_state()
        current_day_key = get_cycle_info()['day_key']
        last_processed_day = state.get('last_processed_day')
        if last_processed_day is None:
            print(f"First run detected. Initializing cycle day to: {current_day_key}")
            state['last_processed_day'] = current_day_key
            save_state(state)
            return
        if last_processed_day != current_day_key:
            print(f"🌅 New cycle detected. Current key: {current_day_key}, Last processed: {last_processed_day}.")
            print(f"Archiving data for cycle ending on {last_processed_day}...")
            start_new_cycle(last_processed_day)
            new_last_processed_day = load_state().get('last_processed_day')
            print(f"Cycle processing complete. Bot is now operating on cycle key: {new_last_processed_day}.")
    except Exception as e:
        print(f"An error occurred in check_for_new_cycle: {e}")
        traceback.print_exc()

def send_admin_notification(message_text, reply_markup=None):
    """
    Helper function to send notifications to the designated admin.
    """
    try:
        target_admin = NOTIFICATION_ADMIN_ID if NOTIFICATION_ADMIN_ID else (ADMINS[0] if ADMINS else None)
        if target_admin:
            bot.send_message(target_admin, message_text, reply_markup=reply_markup, parse_mode="HTML", disable_web_page_preview=True)
            # print(f"Sent notification to admin {target_admin}.") # Can be noisy, uncomment if needed
    except Exception as e:
        print(f"Failed to send notification to admin: {e}")


def check_final_hour_reminder():
    state = load_state()
    cycle_info = get_cycle_info()
    day_key = cycle_info['day_key']
    if state.get('final_hour_warning_sent_for_key') == day_key: return
    now = datetime.datetime.now(pytz.timezone(TIMEZONE))
    deadline = cycle_info.get('raw_submission_end_datetime')
    if not deadline: return
    time_left = deadline - now
    if datetime.timedelta(minutes=59) < time_left <= datetime.timedelta(hours=1):
        print("🔔 Sending final hour reminder...")
        all_users, sent_count = state.get('all_users', {}), 0
        banned_users = state.get('banned_users', set())
        for user_id_target in all_users.keys():
            if user_id_target not in banned_users:
                try:
                    bot.send_message(int(user_id_target), "⏰ <b>تذكير: لم يتبق سوى ساعة واحدة على انتهاء وقت التسليم.</b>", parse_mode="HTML")
                    sent_count += 1
                except: pass
        print(f"✅ Final hour reminder sent to {sent_count} users.")
        state['final_hour_warning_sent_for_key'] = day_key
        save_state(state)

# --- START: ALL NEW ADVANCED FEATURES (SCHEDULER, CHECKER, TELETHON, etc.) ---

# 1. Settings Scheduler UI and Logic
def create_calendar(year, month):
    markup = InlineKeyboardMarkup()
    markup.row(
        InlineKeyboardButton("«", callback_data=f"cal:prev-month:{year}:{month}"),
        InlineKeyboardButton(f"{datetime.date(year, month, 1).strftime('%B %Y')}", callback_data="cal:ignore"),
        InlineKeyboardButton("»", callback_data=f"cal:next-month:{year}:{month}")
    )
    week_days = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
    markup.row(*[InlineKeyboardButton(day, callback_data="cal:ignore") for day in week_days])

    first_day = datetime.date(year, month, 1)
    first_day_of_grid = first_day - datetime.timedelta(days=first_day.weekday())

    for week in range(6):
        row = []
        for day in range(7):
            current_day = first_day_of_grid + datetime.timedelta(weeks=week, days=day)
            if current_day.month == month:
                row.append(InlineKeyboardButton(
                    str(current_day.day),
                    callback_data=f"cal:day:{current_day.year}:{current_day.month}:{current_day.day}"
                ))
            else:
                row.append(InlineKeyboardButton(" ", callback_data="cal:ignore"))
        markup.row(*row)

    markup.row(InlineKeyboardButton("« رجوع", callback_data="admin:daily_management_menu"))
    return markup

def handle_schedule_settings_start(call):
    now = datetime.datetime.now(pytz.timezone(TIMEZONE))
    bot.edit_message_text(
        "🗓️ <b>جدولة الإعدادات المستقبلية</b>\n\nاختر التاريخ الذي تريد تعيين إعداداته:",
        call.message.chat.id,
        call.message.message_id,
        reply_markup=create_calendar(now.year, now.month),
        parse_mode="HTML"
    )


async def end_of_day_process():
    print("--- 🚀 Starting End-of-Day Process ---")

    local_tz = pytz.timezone(TIMEZONE)
    now = datetime.datetime.now(local_tz)
    state = load_state()
    timing_settings = state.get('timing_settings', {})
    end_hour = timing_settings.get('end_hour', END_OF_DAY_HOUR)
    end_minute = timing_settings.get('end_minute', END_OF_DAY_MINUTE)

    today_deadline = local_tz.localize(datetime.datetime.combine(now.date(), datetime.time(end_hour, end_minute)))

    if now > today_deadline:
        day_key_to_process = (now).date().strftime("%Y-%m-%d")
    else:
        day_key_to_process = (now - datetime.timedelta(days=1)).date().strftime("%Y-%m-%d")
    print(f"Processing data for cycle with deadline on: {day_key_to_process}")

    all_data = load_all_data_sources()
    day_data = all_data.get(day_key_to_process)

    if not day_data:
        print(f"No data found for {day_key_to_process}. Skipping processing.")
        send_admin_notification(f"ℹ️ <b>تقرير نهاية اليوم ({day_key_to_process}):</b>\n\nلم يتم العثور على أي تسليمات لهذا اليوم.")
        return

    # --- Step 1: Gather all UIDs for re-checking ---
    uids_to_check = set()
    for user_info in day_data.values():
        if isinstance(user_info, dict) and "entries" in user_info:
            for entry in user_info.get("entries", []):
                uids_to_check.update(extract_uids(entry))

    if not uids_to_check:
        print("No UIDs submitted in the cycle to re-check.")
    else:
        print(f"Found {len(uids_to_check)} unique UIDs to re-check for safety.")

        # --- Step 2: Run UID checks ---
        newly_found_bad_uids = set()
        check_coro = run_checks_in_background(list(uids_to_check))
        check_results = await check_coro # Since we are in an async function, we can await directly
        for uid, (status, reason) in check_results.items():
            if status != 'valid':
                newly_found_bad_uids.add(uid)

        print(f"EOD Check complete. Found {len(newly_found_bad_uids)} bad UIDs.")

        # --- Step 3: Update bad UID list and notify users ---
        if newly_found_bad_uids:
            current_bad_uids = load_all_bad_uids_globally()
            # Find only the ones that are truly new to the bad list
            truly_new_bad_uids = newly_found_bad_uids - current_bad_uids

            if truly_new_bad_uids:
                all_bad_uids = current_bad_uids.union(truly_new_bad_uids)
                # Append new bad UIDs to the file
                with open(BAD_UID_FILE, "a", encoding='utf-8') as f:
                    f.write("\n" + "\n".join(sorted(list(truly_new_bad_uids))))

                # Find affected users and send notifications
                state = load_state()
                ban_help_message = state.get('ban_help_message', '')

                for user_id, user_info in day_data.items():
                    if not isinstance(user_info, dict): continue

                    user_uids_today = {uid for entry in user_info.get("entries", []) for uid in extract_uids(entry)}
                    bad_for_user = user_uids_today.intersection(truly_new_bad_uids)

                    if bad_for_user:
                        try:
                            user_message = (f"🔔 <b>مراجعة إضافية لتسليماتك يوم {day_key_to_process}</b>\n\n"
                                            f"بعد الفحص الآلي الشامل، تبين أن <b>{len(bad_for_user)}</b> قطعة إضافية غير صالحة. تم تحديث إحصائياتك.")
                            bot.send_message(int(user_id), user_message, parse_mode="HTML")
                        except Exception as e:
                            print(f"Failed to notify user {user_id} about EOD bad UIDs: {e}")

    # --- Step 4: Generate and Send Reports via Telethon ---
    global telethon_client
    if not telethon_client:
        print("Telethon client not initialized. Skipping report delivery.")
        send_admin_notification("❌ <b>خطأ فادح:</b> فشل تسليم التقارير اليومية لأن حساب الإرسال (Telethon) غير متصل.")
        return

    try:
        admin_report_path = create_daily_report_excel(day_key_to_process, "admin_full_report")
        delivery_report_path = create_daily_report_excel(day_key_to_process, "delivery")

        state = load_state()
        work_name = state.get('work_details', 'عمل اليوم').split('\n')[0]
        valid_count_for_delivery = 0
        if delivery_report_path:
             wb = openpyxl.load_workbook(delivery_report_path)
             valid_count_for_delivery = wb.active.max_row # Count all rows, assuming no header for delivery
             if valid_count_for_delivery > 0:
                 valid_count_for_delivery -=1 # if there is a header. Let's assume delivery files don't need one.

        caption_delivery = (f"تقرير عمل: {work_name}\n"
                            f"العدد السليم: {valid_count_for_delivery}\n"
                            f"تاريخ: {day_key_to_process}")

        if delivery_report_path:
            await telethon_client.send_file(RECIPIENT_ID, delivery_report_path, caption=caption_delivery)
            print(f"Sent delivery report to {RECIPIENT_ID}")
            recipient_entity = await telethon_client.get_entity(RECIPIENT_ID)
            recipient_name = getattr(recipient_entity, 'title', getattr(recipient_entity, 'username', RECIPIENT_ID))
            send_admin_notification(f"✅ تم تسليم تقرير عمل '{work_name}' بنجاح إلى '{recipient_name}'.")
        else:
            print("No valid data for delivery report.")
            send_admin_notification(f"ℹ️ لم يتم إرسال تقرير تسليم ليوم {day_key_to_process} لعدم وجود بيانات سليمة.")

        if admin_report_path:
            for admin_id in ADMINS:
                try:
                    with open(admin_report_path, "rb") as f:
                        bot.send_document(admin_id, f, caption=f"التقرير الإداري الكامل ليوم {day_key_to_process}")
                except Exception as e:
                    print(f"Could not send admin report to {admin_id}: {e}")
            print("Sent admin reports via bot.")

        if admin_report_path and os.path.exists(admin_report_path): os.remove(admin_report_path)
        if delivery_report_path and os.path.exists(delivery_report_path): os.remove(delivery_report_path)

    except Exception as e:
        print(f"CRITICAL ERROR in report generation/delivery: {e}")
        traceback.print_exc()
        send_admin_notification(f"🔥 <b>خطأ حرج أثناء إنشاء أو إرسال تقارير نهاية اليوم!</b>\n\nالخطأ:\n<pre>{escape_html_text(str(e))}</pre>")

    print("--- ✅ End-of-Day Process Finished ---")

def create_daily_report_excel(day_key, report_type):
    state = load_state()
    all_data = load_all_data_sources()
    day_data = all_data.get(day_key, {})
    bad_uids = load_all_bad_uids_globally()

    if not day_data: return None

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.sheet_view.rightToLeft = True

    settings = day_data.get('_cycle_settings', {})
    parts_count = settings.get('input_structure', state.get('daily_input_structure', {}).get(day_key, 4))

    if report_type == "admin_full_report":
        ws.title = "Admin Report"
        headers = [f"Part {i+1}" for i in range(parts_count)] + ["Username", "Status"]
        ws.append(headers)
        for user_id, user_info in day_data.items():
            if user_id == '_cycle_settings': continue
            username = user_info.get('username', f"ID_{user_id}")
            for entry in user_info.get("entries", []):
                is_bad = any(uid in bad_uids for uid in extract_uids(entry))
                parts = [p.strip() for p in entry.split(':', parts_count - 1)]
                parts.extend([''] * (parts_count - len(parts)))
                ws.append(parts + [username, "Bad" if is_bad else "Valid"])

    elif report_type == "delivery":
        ws.title = "Delivery Sheet"
        valid_entries_found = False
        for user_id, user_info in day_data.items():
            if user_id == '_cycle_settings': continue
            for entry in user_info.get("entries", []):
                is_bad = any(uid in bad_uids for uid in extract_uids(entry))
                if not is_bad:
                    valid_entries_found = True
                    parts = [p.strip() for p in entry.split(':', parts_count - 1)]
                    parts.extend([''] * (parts_count - len(parts)))
                    ws.append(parts)
        if not valid_entries_found: return None

    filename = f"report_{day_key}_{report_type}.xlsx"
    wb.save(filename)
    return filename

# --- END: ALL NEW ADVANCED FEATURES ---

# --- دالة مساعدة لتشغيل حلقة AsyncIO في خيط ---
def run_forever_in_thread(loop):
    asyncio.set_event_loop(loop)
    loop.run_forever()

# --- حلقة التشغيل الرئيسية ---
if __name__ == "__main__":
    initialize_files()

    # --- **إصلاح NameError:** تعريف المتغيرات الافتراضية أولاً ---
    END_OF_DAY_HOUR = 18
    END_OF_DAY_MINUTE = 0
    GRACE_PERIOD_MINUTES = 30

    # --- ثم تحديثها من الإعدادات المحفوظة ---
    state_on_start = load_state()
    timing_on_start = state_on_start.get('timing_settings', {})
    END_OF_DAY_HOUR = timing_on_start.get('end_hour', END_OF_DAY_HOUR)
    END_OF_DAY_MINUTE = timing_on_start.get('end_minute', END_OF_DAY_MINUTE)
    GRACE_PERIOD_MINUTES = timing_on_start.get('grace_minutes', GRACE_PERIOD_MINUTES)
    # --- نهاية الإصلاح ---

    print("Bot is starting...")
    check_for_new_cycle() # Initial check on startup

    # --- **إصلاح الفاحص:** بدء حلقة AsyncIO في خيط منفصل ---
    ASYNC_LOOP = asyncio.new_event_loop()
    ASYNC_THREAD = threading.Thread(target=run_forever_in_thread, args=(ASYNC_LOOP,), daemon=True)
    ASYNC_THREAD.start()
    print("AsyncIO event loop started in a background thread.")
    # ----------------------------------------------------

    async def main_async_setup():
        global telethon_client
        # --- Telethon Client Startup ---
        print("Initializing Telethon client...")
        try:
            telethon_client = TelegramClient(SESSION_FILE, API_ID, API_HASH)
            await telethon_client.start()
            me = await telethon_client.get_me()
            print(f"Telethon client logged in as: {me.first_name} (@{me.username})")
            send_admin_notification("✅ <b>تم تسجيل دخول حساب إرسال التقارير بنجاح.</b>")
        except Exception as e:
            telethon_client = None
            print(f"CRITICAL: Could not start Telethon client: {e}")
            print("Please run the bot interactively once to enter your phone number, password, and 2FA code.")
            send_admin_notification(f"❌ <b>فشل تسجيل دخول حساب Telethon!</b>\nلن يتم إرسال التقارير اليومية تلقائياً. يرجى مراجعة الكونسول لحل المشكلة.")

        # --- Scheduler Startup ---
        scheduler.add_job(end_of_day_process, 'cron', hour=AUTO_CHECK_SCHEDULE_HOUR, minute=AUTO_CHECK_SCHEDULE_MINUTE, misfire_grace_time=300)
        scheduler.add_job(check_for_new_cycle, 'interval', minutes=5)
        scheduler.add_job(check_final_hour_reminder, 'interval', seconds=45)
        scheduler.start()
        print(f"Scheduler started. End-of-day job scheduled for {AUTO_CHECK_SCHEDULE_HOUR:02d}:{AUTO_CHECK_SCHEDULE_MINUTE:02d} {TIMEZONE}.")

    # Run the async setup in our dedicated async thread
    asyncio.run_coroutine_threadsafe(main_async_setup(), ASYNC_LOOP)

    def run_polling():
        while True:
            try:
                print("Starting bot polling...")
                bot.polling(none_stop=True, interval=1)
            except Exception as e:
                print(f"CRITICAL ERROR: Bot polling failed: {e}")
                traceback.print_exc()
                print("Restarting polling in 15 seconds...")
                time.sleep(15)

    # Run polling in the main thread
    try:
        run_polling()
    except KeyboardInterrupt:
        print("Bot is shutting down...")
        scheduler.shutdown()
        ASYNC_LOOP.call_soon_threadsafe(ASYNC_LOOP.stop)
        ASYNC_THREAD.join()
        print("Shutdown complete.")