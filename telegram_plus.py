"""Dockigraph Telegram+ Feature Pack (mixin on DockigraphServer).

Adds full Telegram-parity capabilities:
- Rich multi-reactions + "Who reacted" list (op_react_list, op_set_quick_react)
- User-created Telegram Channels (channel=2): public @username, invite links, admin roles,
  post author signatures (sign_posts), unique view counters (op_view_messages), and threaded
  post discussion comments (op_comments, op_comment_add, op_comment_delete)
- Public channel & group discovery + one-tap join (op_search_public, op_join_public)
- Multiple pinned messages per chat (op_pins_list, op_unpin_all)
- Scheduled messages & Saved-Messages reminders (op_schedule_send, op_scheduled_list,
  op_scheduled_delete, op_scheduled_send_now) + background delivery loop
- Self-destruct / Auto-delete message timers (op_set_ttl) + automatic file/row cleanup
- Custom Chat Folders synced across devices (op_folders_get, op_folder_save, op_folder_delete)
- Delete-for-me (op_delete_for_me), Clear chat history (op_clear_history),
  Quick-save to Saved Messages (op_save_message), and Message Info (op_message_info)
- Telegram Emoji Status on profiles (op_set_emoji_status)
"""
import json
import re
import secrets
import sqlite3


FOLDER_ICONS = ("📁", "💼", "👥", "🎓", "🎮", "📢", "⭐", "❤️", "🔥", "🎵", "🏠", "🛒", "💻", "📚", "🔒")
TTL_LABELS = {
    0: "خاموش",
    60: "۱ دقیقه",
    3600: "۱ ساعت",
    86400: "۱ روز",
    604800: "۱ هفته",
}
_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _clean_text(val, limit, label="متن"):
    t = _CTRL.sub("", str(val or "").replace("\r\n", "\n")).strip()
    if len(t) > limit:
        return None, f"{label} خیلی طولانیه (حداکثر {limit} کاراکتر)"
    return t, None


def make_telegram_plus(Fail, common, reserved_names):
    now = common.now

    class TelegramPlusMixin:
        # ----------------------------------------------------- reactions++
        def op_react_list(self, conn, req):
            """Return every user who reacted to a message (Telegram 'Who reacted' sheet)."""
            try:
                mid = int(req.get("message_id"))
            except (TypeError, ValueError):
                raise Fail("پیام نامعتبر")
            row = conn.db.execute("SELECT id, chat_id, deleted, kind FROM messages WHERE id=?", (mid,)).fetchone()
            if not row or row["deleted"] or row["kind"] == "system":
                raise Fail("پیام پیدا نشد")
            self._require_member(conn.db, row["chat_id"], conn.uid)
            c = conn.db.execute("SELECT channel FROM chats WHERE id=?", (row["chat_id"],)).fetchone()
            # In broadcast channels, only channel admins see individual voter identities (just like Telegram);
            # everyone still sees counts, and in groups/private chats everyone sees full reactor list.
            if c and c["channel"] and not self._can_post(conn.db, row["chat_id"], conn.uid):
                counts = [{"emoji": r["emoji"], "count": r["n"]} for r in conn.db.execute(
                    "SELECT emoji, COUNT(*) AS n FROM reactions WHERE message_id=? GROUP BY emoji ORDER BY n DESC",
                    (mid,))]
                return {"items": [], "counts": counts, "channel_hidden": True}
            rows = conn.db.execute(
                "SELECT r.emoji, r.created_at, u.id AS uid, u.username, u.display_name, u.avatar, u.avatar_at, "
                "u.emoji_status FROM reactions r JOIN users u ON u.id=r.user_id "
                "WHERE r.message_id=? ORDER BY r.created_at DESC LIMIT 300",
                (mid,),
            ).fetchall()
            items = [{
                "user_id": r["uid"],
                "username": r["username"],
                "display_name": r["display_name"],
                "avatar_at": r["avatar_at"] if r["avatar"] else 0,
                "emoji_status": r["emoji_status"] or "",
                "emoji": r["emoji"],
                "at": r["created_at"],
            } for r in rows]
            return {"items": items, "channel_hidden": False}

        def op_set_quick_react(self, conn, req):
            """Choose the user's preferred double-tap quick reaction emoji."""
            emoji = str(req.get("emoji") or "")
            if emoji not in common.REACTIONS:
                raise Fail("این واکنش مجاز نیست")
            with conn.db:
                conn.db.execute("UPDATE users SET quick_react=? WHERE id=?", (emoji, conn.uid))
            return {"quick_react": emoji}

        def op_set_emoji_status(self, conn, req):
            """Set or clear the user's Telegram-style profile emoji status."""
            emoji = str(req.get("emoji") or "").strip()
            if emoji and emoji not in common.EMOJI_STATUSES and emoji not in common.REACTIONS:
                raise Fail("این استاتوس اموجی مجاز نیست")
            with conn.db:
                conn.db.execute("UPDATE users SET emoji_status=? WHERE id=?", (emoji, conn.uid))
            self._broadcast_profile(conn.db, conn.uid)
            row = conn.db.execute("SELECT * FROM users WHERE id=?", (conn.uid,)).fetchone()
            return {"me": self._me_view(row)}

        # ----------------------------------------------------- Telegram channels
        def op_create_channel(self, conn, req):
            """Any user can create a broadcast channel (channel=2), public (@username) or private (invite link)."""
            self._room_guard(conn.uid, "mkchan", 6, 60, "خیلی سریع کانال می‌سازی؛ یه دقیقه صبر کن")
            title, err = _clean_text(req.get("title"), 50, "اسم کانال")
            if err:
                raise Fail(err)
            title = " ".join(title.split())
            if not title:
                raise Fail("اسم کانال رو بنویس")
            desc, err = _clean_text(req.get("description"), 240, "توضیح کانال")
            if err:
                raise Fail(err)
            uname_raw = str(req.get("username") or "").strip().lstrip("@")
            uname = None
            if uname_raw:
                if not common.USERNAME_RE.match(uname_raw) or len(uname_raw) < 4:
                    raise Fail("آیدی کانال باید ۴ تا ۳۲ کاراکتر (حرف انگلیسی، عدد یا _) باشه")
                if uname_raw.lower() in reserved_names or conn.db.execute(
                    "SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (uname_raw,)
                ).fetchone():
                    raise Fail("این آیدی قبلاً گرفته شده")
                uname = uname_raw
            sign_posts = 1 if req.get("sign_posts") else 0
            comments_on = 0 if req.get("comments_on") is False else 1
            tok = secrets.token_urlsafe(12)
            t = now()
            try:
                with conn.db:
                    cur = conn.db.execute(
                        "INSERT INTO chats(kind, title, owner_id, created_at, channel, description, username, invite, "
                        "sign_posts, comments_on, reactions_on) VALUES ('group',?,?,?,2,?,?,?,?,?,1)",
                        (title, conn.uid, t, desc, uname, tok, sign_posts, comments_on),
                    )
                    cid = cur.lastrowid
                    conn.db.execute(
                        "INSERT INTO members(chat_id, user_id, role, joined_at) VALUES (?,?,'owner',?)",
                        (cid, conn.uid, t),
                    )
            except sqlite3.IntegrityError:
                raise Fail("این آیدی قبلاً گرفته شده")
            self._system_message(conn.db, cid, f"کانال «{title}» ساخته شد")
            return {"chat": self._chat_view(conn.db, cid, conn.uid)}

        def op_channel_settings(self, conn, req):
            """Toggle channel/group options: sign_posts, comments_on, reactions_on."""
            chat_id, me = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            c = conn.db.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            if not c or c["kind"] != "group":
                raise Fail("این تنظیم فقط برای گروه و کانال است")
            can_manage = self._can_post(conn.db, chat_id, conn.uid) if c["channel"] else me["role"] in ("owner", "admin")
            if not can_manage:
                raise Fail("فقط مدیر می‌تونه این تنظیم رو تغییر بده")
            sets, vals = [], []
            for key in ("sign_posts", "comments_on", "reactions_on"):
                if key in req:
                    sets.append(f"{key}=?")
                    vals.append(1 if req[key] else 0)
            if not sets:
                raise Fail("چیزی برای تغییر نیست")
            with conn.db:
                conn.db.execute(f"UPDATE chats SET {', '.join(sets)} WHERE id=?", (*vals, chat_id))
            self._push_chat_update(conn.db, chat_id)
            return {"chat": self._chat_view(conn.db, chat_id, conn.uid)}

        def op_search_public(self, conn, req):
            """Discover public channels and groups by @username or title."""
            q = str(req.get("q") or "").strip().lstrip("@")
            if len(q) < 2 or len(q) > 50:
                return {"chats": []}
            like = f"%{q}%"
            rows = conn.db.execute(
                "SELECT c.*, (SELECT COUNT(*) FROM members m WHERE m.chat_id=c.id) AS cnt, "
                "EXISTS(SELECT 1 FROM members m WHERE m.chat_id=c.id AND m.user_id=?) AS joined "
                "FROM chats c WHERE c.kind='group' AND c.username IS NOT NULL "
                "AND (c.username LIKE ? COLLATE NOCASE OR c.title LIKE ? COLLATE NOCASE) "
                "ORDER BY cnt DESC, c.id DESC LIMIT 20",
                (conn.uid, like, like),
            ).fetchall()
            return {"chats": [{
                "id": r["id"],
                "title": r["title"],
                "username": r["username"],
                "description": r["description"] or "",
                "channel": bool(r["channel"]),
                "user_channel": r["channel"] == 2,
                "member_count": r["cnt"],
                "avatar_at": r["avatar_at"] if r["avatar"] else 0,
                "joined": bool(r["joined"]),
            } for r in rows]}

        def op_join_public(self, conn, req):
            """Join a public channel or group by its public @username or chat_id."""
            uname = str(req.get("username") or "").strip().lstrip("@")
            cid = req.get("chat_id")
            if uname:
                c = conn.db.execute(
                    "SELECT * FROM chats WHERE kind='group' AND username=? COLLATE NOCASE", (uname,)
                ).fetchone()
            else:
                try:
                    c = conn.db.execute(
                        "SELECT * FROM chats WHERE id=? AND kind='group' AND username IS NOT NULL", (int(cid),)
                    ).fetchone()
                except (TypeError, ValueError):
                    c = None
            if not c or not c["username"]:
                raise Fail("کانال یا گروه عمومی پیدا نشد")
            if self._ga_banned(conn.db, c["id"], conn.uid):
                raise Fail("از این گفتگو مسدود شدی")
            already = conn.db.execute(
                "SELECT 1 FROM members WHERE chat_id=? AND user_id=?", (c["id"], conn.uid)
            ).fetchone()
            if not already:
                with conn.db:
                    conn.db.execute(
                        "INSERT OR IGNORE INTO members(chat_id, user_id, joined_at) VALUES (?,?,?)",
                        (c["id"], conn.uid, now()),
                    )
                if not c["channel"]:
                    me = conn.db.execute("SELECT display_name FROM users WHERE id=?", (conn.uid,)).fetchone()
                    self._system_message(conn.db, c["id"], f"{me['display_name']} عضو گروه شد")
                self.push(self._member_ids(conn.db, c["id"]), {"event": "members_changed", "chat_id": c["id"]})
                self._push_chat_update(conn.db, c["id"])
            return {"chat": self._chat_view(conn.db, c["id"], conn.uid)}

        # ----------------------------------------------------- Channel post views & comments
        def op_view_messages(self, conn, req):
            """Record unique user views on channel posts and broadcast updated counts."""
            chat_id, _ = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            c = conn.db.execute("SELECT channel FROM chats WHERE id=?", (chat_id,)).fetchone()
            if not c or not c["channel"]:
                return {"views": {}}
            mids = req.get("message_ids")
            if not isinstance(mids, list):
                return {"views": {}}
            clean_ids = []
            for x in mids[:50]:
                try:
                    clean_ids.append(int(x))
                except (TypeError, ValueError):
                    pass
            if not clean_ids:
                return {"views": {}}
            t = now()
            changed = {}
            with conn.db:
                for mid in set(clean_ids):
                    ok = conn.db.execute(
                        "SELECT 1 FROM messages WHERE id=? AND chat_id=? AND deleted=0 AND kind!='system'",
                        (mid, chat_id),
                    ).fetchone()
                    if not ok:
                        continue
                    ins = conn.db.execute(
                        "INSERT OR IGNORE INTO message_views(message_id, user_id, viewed_at) VALUES (?,?,?)",
                        (mid, conn.uid, t),
                    ).rowcount
                    if ins:
                        cnt = conn.db.execute(
                            "SELECT COUNT(*) FROM message_views WHERE message_id=?", (mid,)
                        ).fetchone()[0]
                        changed[str(mid)] = cnt
            if changed:
                self.push(
                    self._member_ids(conn.db, chat_id),
                    {"event": "views_updated", "chat_id": chat_id, "views": changed},
                    exclude=conn,
                )
            return {"views": changed}

        def op_comments(self, conn, req):
            """Fetch discussion comments on a channel post."""
            try:
                mid = int(req.get("message_id"))
            except (TypeError, ValueError):
                raise Fail("پست نامعتبر")
            m = conn.db.execute("SELECT * FROM messages WHERE id=? AND deleted=0 AND kind!='system'", (mid,)).fetchone()
            if not m:
                raise Fail("پست پیدا نشد")
            self._require_member(conn.db, m["chat_id"], conn.uid)
            c = conn.db.execute("SELECT channel, comments_on FROM chats WHERE id=?", (m["chat_id"],)).fetchone()
            if not c or not c["channel"]:
                raise Fail("دیدگاه فقط برای پست‌های کاناله")
            rows = conn.db.execute(
                "SELECT cc.*, u.display_name, u.username, u.avatar, u.avatar_at, u.emoji_status "
                "FROM channel_comments cc LEFT JOIN users u ON u.id=cc.sender_id "
                "WHERE cc.message_id=? AND cc.deleted=0 ORDER BY cc.id ASC LIMIT 200",
                (mid,),
            ).fetchall()
            return {
                "comments_on": bool(c["comments_on"]),
                "comments": [{
                    "id": r["id"],
                    "message_id": r["message_id"],
                    "chat_id": r["chat_id"],
                    "sender_id": r["sender_id"],
                    "sender_name": r["display_name"] or "کاربر",
                    "username": r["username"] or "",
                    "avatar_at": r["avatar_at"] if r["avatar"] else 0,
                    "emoji_status": r["emoji_status"] or "",
                    "body": r["body"],
                    "created_at": r["created_at"],
                } for r in rows],
            }

        def op_comment_add(self, conn, req):
            """Post a comment under a channel post."""
            self._check_send_rate(conn.uid)
            try:
                mid = int(req.get("message_id"))
            except (TypeError, ValueError):
                raise Fail("پست نامعتبر")
            body, err = _clean_text(req.get("text"), 1500, "دیدگاه")
            if err:
                raise Fail(err)
            if not body:
                raise Fail("متن دیدگاه خالیه")
            m = conn.db.execute("SELECT * FROM messages WHERE id=? AND deleted=0 AND kind!='system'", (mid,)).fetchone()
            if not m:
                raise Fail("پست پیدا نشد")
            self._require_member(conn.db, m["chat_id"], conn.uid)
            c = conn.db.execute("SELECT channel, comments_on FROM chats WHERE id=?", (m["chat_id"],)).fetchone()
            if not c or not c["channel"] or not c["comments_on"]:
                raise Fail("دیدگاه برای این کانال غیرفعاله")
            if self._ga_banned(conn.db, m["chat_id"], conn.uid):
                raise Fail("از این کانال مسدود شدی")
            t = now()
            with conn.db:
                cur = conn.db.execute(
                    "INSERT INTO channel_comments(message_id, chat_id, sender_id, body, created_at) VALUES (?,?,?,?,?)",
                    (mid, m["chat_id"], conn.uid, body, t),
                )
                cid = cur.lastrowid
            u = conn.db.execute("SELECT * FROM users WHERE id=?", (conn.uid,)).fetchone()
            item = {
                "id": cid,
                "message_id": mid,
                "chat_id": m["chat_id"],
                "sender_id": conn.uid,
                "sender_name": u["display_name"],
                "username": u["username"],
                "avatar_at": u["avatar_at"] if u["avatar"] else 0,
                "emoji_status": u["emoji_status"] or "",
                "body": body,
                "created_at": t,
            }
            msg = self._msg_by_id(conn.db, mid)
            members = self._member_ids(conn.db, m["chat_id"])
            self.push(members, {"event": "comment_added", "comment": item}, exclude=conn)
            self.push(members, {"event": "message_updated", "message": msg})
            return {"comment": item, "message": msg}

        def op_comment_delete(self, conn, req):
            try:
                cid = int(req.get("comment_id"))
            except (TypeError, ValueError):
                raise Fail("دیدگاه نامعتبر")
            r = conn.db.execute("SELECT * FROM channel_comments WHERE id=? AND deleted=0", (cid,)).fetchone()
            if not r:
                raise Fail("دیدگاه پیدا نشد")
            self._require_member(conn.db, r["chat_id"], conn.uid)
            if r["sender_id"] != conn.uid and not self._can_post(conn.db, r["chat_id"], conn.uid):
                raise Fail("اجازه حذف این دیدگاه رو نداری")
            with conn.db:
                conn.db.execute("UPDATE channel_comments SET deleted=1, body='' WHERE id=?", (cid,))
            msg = self._msg_by_id(conn.db, r["message_id"])
            self.push(self._member_ids(conn.db, r["chat_id"]), {"event": "message_updated", "message": msg})
            return {"ok": True, "message": msg}

        # ----------------------------------------------------- Multiple pinned messages
        def op_pins_list(self, conn, req):
            chat_id, me = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            rows = conn.db.execute(
                "SELECT m.*, u.display_name AS sender_name, p.pinned_at FROM pinned_messages p "
                "JOIN messages m ON m.id=p.message_id LEFT JOIN users u ON u.id=m.sender_id "
                "WHERE p.chat_id=? AND m.deleted=0 AND m.id>? ORDER BY p.pinned_at DESC, p.message_id DESC LIMIT 50",
                (chat_id, me["cleared_id"]),
            ).fetchall()
            out = [self._msg(conn.db, r, conn.uid) for r in rows]
            if not out:
                c = conn.db.execute("SELECT pinned_id FROM chats WHERE id=?", (chat_id,)).fetchone()
                if c and c["pinned_id"] and c["pinned_id"] > me["cleared_id"]:
                    m = self._msg_by_id(conn.db, c["pinned_id"], conn.uid)
                    if m and not m["deleted"]:
                        out.append(m)
            return {"pins": out}

        def op_unpin_all(self, conn, req):
            chat_id, me = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            c = conn.db.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            if c["channel"]:
                if not self._can_post(conn.db, chat_id, conn.uid):
                    raise Fail("فقط مدیر کانال می‌تونه سنجاق‌ها رو برداره")
            elif c["kind"] == "group" and me["role"] not in ("owner", "admin"):
                raise Fail("فقط مدیر گروه می‌تونه سنجاق‌ها رو برداره")
            with conn.db:
                conn.db.execute("DELETE FROM pinned_messages WHERE chat_id=?", (chat_id,))
                conn.db.execute("UPDATE chats SET pinned_id=NULL WHERE id=?", (chat_id,))
            self._push_chat_update(conn.db, chat_id)
            return {}

        # ----------------------------------------------------- Self-destruct / Auto-delete TTL
        def op_set_ttl(self, conn, req):
            chat_id, me = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            try:
                secs = int(req.get("secs") or 0)
            except (TypeError, ValueError):
                raise Fail("زمان نامعتبر")
            if secs not in common.TTL_OPTIONS:
                raise Fail("زمان انتخاب‌شده معتبر نیست")
            c = conn.db.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            if c["channel"]:
                if not self._can_post(conn.db, chat_id, conn.uid):
                    raise Fail("فقط مدیر کانال می‌تونه تایمر حذف خودکار رو تنظیم کنه")
            elif c["kind"] == "group" and me["role"] not in ("owner", "admin"):
                raise Fail("فقط مدیر گروه می‌تونه تایمر حذف خودکار رو تنظیم کنه")
            if (c["ttl_secs"] or 0) == secs:
                return {"chat": self._chat_view(conn.db, chat_id, conn.uid)}
            with conn.db:
                conn.db.execute("UPDATE chats SET ttl_secs=? WHERE id=?", (secs, chat_id))
            u = conn.db.execute("SELECT display_name FROM users WHERE id=?", (conn.uid,)).fetchone()
            if secs:
                note = f"⏱ {u['display_name']} تایمر حذف خودکار پیام‌ها رو روی «{TTL_LABELS[secs]}» گذاشت"
            else:
                note = f"⏱ {u['display_name']} تایمر حذف خودکار پیام‌ها رو خاموش کرد"
            self._system_message(conn.db, chat_id, note)
            self._push_chat_update(conn.db, chat_id)
            return {"chat": self._chat_view(conn.db, chat_id, conn.uid)}

        # ----------------------------------------------------- Scheduled messages & reminders
        def op_schedule_send(self, conn, req):
            chat_id, _ = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            if not self._can_post(conn.db, chat_id, conn.uid):
                raise Fail("فقط مدیر می‌تونه تو این کانال پیام بذاره")
            self._check_not_blocked_private(conn.db, chat_id, conn.uid)
            text, err = _clean_text(req.get("text"), common.MAX_TEXT, "پیام")
            if err:
                raise Fail(err)
            if not text:
                raise Fail("متن پیام خالیه")
            try:
                send_at = int(req.get("send_at"))
            except (TypeError, ValueError):
                raise Fail("زمان ارسال نامعتبره")
            t = now()
            if send_at < t + 10:
                raise Fail("زمان ارسال باید حداقل ۱۰ ثانیه بعد از الان باشه")
            if send_at > t + 366 * 86400:
                raise Fail("زمان ارسال حداکثر می‌تونه تا یک سال آینده باشه")
            cnt = conn.db.execute(
                "SELECT COUNT(*) FROM scheduled_messages WHERE sender_id=? AND chat_id=?", (conn.uid, chat_id)
            ).fetchone()[0]
            if cnt >= 50:
                raise Fail("حداکثر ۵۰ پیام زمان‌بندی‌شده در هر چت مجازه")
            reply_to = req.get("reply_to")
            if reply_to is not None:
                try:
                    reply_to = int(reply_to)
                except (TypeError, ValueError):
                    reply_to = None
            quote, _ = _clean_text(req.get("reply_quote"), 300, "نقل‌قول")
            silent = 1 if req.get("silent") else 0
            with conn.db:
                cur = conn.db.execute(
                    "INSERT INTO scheduled_messages(chat_id, sender_id, body, reply_to, reply_quote, silent, send_at, created_at) "
                    "VALUES (?,?,?,?,?,?,?,?)",
                    (chat_id, conn.uid, text, reply_to, quote or "", silent, send_at, t),
                )
                sid = cur.lastrowid
            return {"scheduled": {
                "id": sid, "chat_id": chat_id, "body": text, "send_at": send_at,
                "silent": bool(silent), "created_at": t,
            }}

        def op_scheduled_list(self, conn, req):
            chat_id, _ = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            rows = conn.db.execute(
                "SELECT * FROM scheduled_messages WHERE chat_id=? AND sender_id=? ORDER BY send_at ASC",
                (chat_id, conn.uid),
            ).fetchall()
            return {"items": [{
                "id": r["id"], "chat_id": r["chat_id"], "body": r["body"],
                "send_at": r["send_at"], "silent": bool(r["silent"]), "created_at": r["created_at"],
            } for r in rows]}

        def op_scheduled_delete(self, conn, req):
            try:
                sid = int(req.get("sched_id"))
            except (TypeError, ValueError):
                raise Fail("شناسه نامعتبر")
            with conn.db:
                n = conn.db.execute(
                    "DELETE FROM scheduled_messages WHERE id=? AND sender_id=?", (sid, conn.uid)
                ).rowcount
            if not n:
                raise Fail("پیام زمان‌بندی‌شده پیدا نشد")
            return {}

        def op_scheduled_send_now(self, conn, req):
            try:
                sid = int(req.get("sched_id"))
            except (TypeError, ValueError):
                raise Fail("شناسه نامعتبر")
            r = conn.db.execute(
                "SELECT * FROM scheduled_messages WHERE id=? AND sender_id=?", (sid, conn.uid)
            ).fetchone()
            if not r:
                raise Fail("پیام زمان‌بندی‌شده پیدا نشد")
            with conn.db:
                conn.db.execute("DELETE FROM scheduled_messages WHERE id=?", (sid,))
            meta = {}
            if r["silent"]:
                meta["silent"] = True
            if r["reply_quote"]:
                meta["reply_quote"] = r["reply_quote"]
            reply_to = r["reply_to"]
            if reply_to and not conn.db.execute(
                "SELECT 1 FROM messages WHERE id=? AND chat_id=?", (reply_to, r["chat_id"])
            ).fetchone():
                reply_to = None
            msg = self._store_message(conn.db, conn.uid, r["chat_id"], r["body"], reply_to, meta=meta or None)
            self._announce(conn.db, r["chat_id"], msg, conn.uid, exclude=conn)
            return {"message": msg}

        def _tick_telegram_tasks(self, db):
            """Called every few seconds by the server housekeeper: deliver due scheduled messages & delete expired TTL messages."""
            t = now()
            # 1) Deliver due scheduled messages
            due = db.execute(
                "SELECT * FROM scheduled_messages WHERE send_at<=? ORDER BY send_at ASC LIMIT 30", (t,)
            ).fetchall()
            for r in due:
                with db:
                    gone = db.execute("DELETE FROM scheduled_messages WHERE id=?", (r["id"],)).rowcount
                if not gone:
                    continue
                try:
                    # Verify sender is still a member & allowed to post
                    if not db.execute(
                        "SELECT 1 FROM members WHERE chat_id=? AND user_id=?", (r["chat_id"], r["sender_id"])
                    ).fetchone():
                        continue
                    meta = {"scheduled": True}
                    if r["silent"]:
                        meta["silent"] = True
                    if r["reply_quote"]:
                        meta["reply_quote"] = r["reply_quote"]
                    reply_to = r["reply_to"]
                    if reply_to and not db.execute(
                        "SELECT 1 FROM messages WHERE id=? AND chat_id=?", (reply_to, r["chat_id"])
                    ).fetchone():
                        reply_to = None
                    msg = self._store_message(db, r["sender_id"], r["chat_id"], r["body"], reply_to, meta=meta)
                    self._announce(db, r["chat_id"], msg, r["sender_id"])
                    self.push([r["sender_id"]], {"event": "scheduled_sent", "id": r["id"], "chat_id": r["chat_id"]})
                except Exception:
                    pass
            # 2) Auto-delete expired self-destructing messages
            exp = db.execute(
                "SELECT * FROM messages WHERE expires_at IS NOT NULL AND expires_at<=? AND deleted=0 LIMIT 50", (t,)
            ).fetchall()
            touched_chats = set()
            for row in exp:
                try:
                    old_fp = row["file_path"]
                    self._game_on_message_deleted(db, row)
                    with db:
                        db.execute(
                            "UPDATE messages SET deleted=1, body='', file_path=NULL, file_name=NULL, meta=NULL, expires_at=NULL WHERE id=?",
                            (row["id"],),
                        )
                        db.execute("DELETE FROM pinned_messages WHERE chat_id=? AND message_id=?", (row["chat_id"], row["id"]))
                        db.execute("UPDATE chats SET pinned_id=NULL WHERE id=? AND pinned_id=?", (row["chat_id"], row["id"]))
                        db.execute("DELETE FROM reactions WHERE message_id=?", (row["id"],))
                    if old_fp and not common.file_in_use(db, old_fp):
                        common.remove_upload(old_fp)
                    msg = self._msg_by_id(db, row["id"])
                    self.push(self._member_ids(db, row["chat_id"]), {"event": "message_updated", "message": msg})
                    touched_chats.add(row["chat_id"])
                except Exception:
                    pass
            for cid in touched_chats:
                self._push_chat_update(db, cid)

        # ----------------------------------------------------- Custom Chat Folders
        def _folders_of(self, db, uid):
            rows = db.execute(
                "SELECT * FROM chat_folders WHERE user_id=? ORDER BY pos ASC, id ASC", (uid,)
            ).fetchall()
            out = []
            for r in rows:
                try:
                    cids = [int(x) for x in json.loads(r["chat_ids"] or "[]") if isinstance(x, int)]
                except Exception:
                    cids = []
                out.append({"id": r["id"], "title": r["title"], "icon": r["icon"] or "📁", "chat_ids": cids})
            return out

        def op_folders_get(self, conn, req):
            return {"folders": self._folders_of(conn.db, conn.uid)}

        def op_folder_save(self, conn, req):
            title, err = _clean_text(req.get("title"), 20, "اسم پوشه")
            if err:
                raise Fail(err)
            title = " ".join(title.split())
            if not title:
                raise Fail("اسم پوشه رو بنویس")
            icon = str(req.get("icon") or "📁").strip()
            if icon not in FOLDER_ICONS:
                icon = "📁"
            raw_ids = req.get("chat_ids") or []
            if not isinstance(raw_ids, list):
                raise Fail("لیست چت‌ها نامعتبره")
            my_chats = {r[0] for r in conn.db.execute("SELECT chat_id FROM members WHERE user_id=?", (conn.uid,))}
            cids = []
            for x in raw_ids[:100]:
                try:
                    xi = int(x)
                    if xi in my_chats and xi not in cids:
                        cids.append(xi)
                except (TypeError, ValueError):
                    pass
            fid = req.get("folder_id")
            if fid:
                try:
                    fid = int(fid)
                except (TypeError, ValueError):
                    raise Fail("پوشه نامعتبر")
                with conn.db:
                    n = conn.db.execute(
                        "UPDATE chat_folders SET title=?, icon=?, chat_ids=? WHERE id=? AND user_id=?",
                        (title, icon, json.dumps(cids), fid, conn.uid),
                    ).rowcount
                if not n:
                    raise Fail("پوشه پیدا نشد")
            else:
                cnt = conn.db.execute("SELECT COUNT(*) FROM chat_folders WHERE user_id=?", (conn.uid,)).fetchone()[0]
                if cnt >= 10:
                    raise Fail("حداکثر ۱۰ پوشه می‌تونی بسازی")
                with conn.db:
                    conn.db.execute(
                        "INSERT INTO chat_folders(user_id, title, icon, chat_ids, pos, created_at) VALUES (?,?,?,?,?,?)",
                        (conn.uid, title, icon, json.dumps(cids), cnt, now()),
                    )
            folders = self._folders_of(conn.db, conn.uid)
            self.push([conn.uid], {"event": "folders_updated", "folders": folders}, exclude=conn)
            return {"folders": folders}

        def op_folder_delete(self, conn, req):
            try:
                fid = int(req.get("folder_id"))
            except (TypeError, ValueError):
                raise Fail("پوشه نامعتبر")
            with conn.db:
                conn.db.execute("DELETE FROM chat_folders WHERE id=? AND user_id=?", (fid, conn.uid))
            folders = self._folders_of(conn.db, conn.uid)
            self.push([conn.uid], {"event": "folders_updated", "folders": folders}, exclude=conn)
            return {"folders": folders}

        # ----------------------------------------------------- Delete for me, Clear history, Quick save, Info
        def op_delete_for_me(self, conn, req):
            """Hide message(s) only for the requesting user (Telegram 'Delete for me')."""
            ids = req.get("message_ids")
            if ids is None and "message_id" in req:
                ids = [req.get("message_id")]
            if not isinstance(ids, list) or not ids:
                raise Fail("پیام نامعتبر")
            hidden = []
            chats_touched = set()
            with conn.db:
                for raw in ids[:100]:
                    try:
                        mid = int(raw)
                    except (TypeError, ValueError):
                        continue
                    row = conn.db.execute("SELECT id, chat_id FROM messages WHERE id=?", (mid,)).fetchone()
                    if not row:
                        continue
                    if not conn.db.execute(
                        "SELECT 1 FROM members WHERE chat_id=? AND user_id=?", (row["chat_id"], conn.uid)
                    ).fetchone():
                        continue
                    conn.db.execute(
                        "INSERT OR IGNORE INTO hidden_messages(user_id, message_id, chat_id) VALUES (?,?,?)",
                        (conn.uid, mid, row["chat_id"]),
                    )
                    hidden.append(mid)
                    chats_touched.add(row["chat_id"])
            for cid in chats_touched:
                view = self._chat_view(conn.db, cid, conn.uid)
                if view:
                    self.push([conn.uid], {"event": "chat_updated", "chat": view})
            return {"hidden": hidden}

        def op_clear_history(self, conn, req):
            """Clear chat history for me, or for both sides in a private chat (Telegram style)."""
            chat_id, _ = self._require_member(conn.db, req.get("chat_id"), conn.uid)
            c = conn.db.execute("SELECT * FROM chats WHERE id=?", (chat_id,)).fetchone()
            for_all = bool(req.get("for_all")) and c["kind"] == "private"
            mx = conn.db.execute("SELECT IFNULL(MAX(id),0) FROM messages WHERE chat_id=?", (chat_id,)).fetchone()[0]
            if for_all:
                paths = [r["file_path"] for r in conn.db.execute(
                    "SELECT DISTINCT file_path FROM messages WHERE chat_id=? AND file_path IS NOT NULL", (chat_id,)
                )]
                with conn.db:
                    conn.db.execute("DELETE FROM messages WHERE chat_id=?", (chat_id,))
                    conn.db.execute("DELETE FROM pinned_messages WHERE chat_id=?", (chat_id,))
                    conn.db.execute("UPDATE chats SET pinned_id=NULL WHERE id=?", (chat_id,))
                    conn.db.execute("UPDATE members SET last_read_id=0, cleared_id=0 WHERE chat_id=?", (chat_id,))
                for p in paths:
                    if not common.file_in_use(conn.db, p):
                        common.remove_upload(p)
                for u in self._member_ids(conn.db, chat_id):
                    self.push([u], {"event": "history_cleared", "chat_id": chat_id})
                self._push_chat_update(conn.db, chat_id)
            else:
                with conn.db:
                    conn.db.execute(
                        "UPDATE members SET cleared_id=?, last_read_id=MAX(last_read_id,?) WHERE chat_id=? AND user_id=?",
                        (mx, mx, chat_id, conn.uid),
                    )
                self.push([conn.uid], {"event": "history_cleared", "chat_id": chat_id})
                view = self._chat_view(conn.db, chat_id, conn.uid)
                if view:
                    self.push([conn.uid], {"event": "chat_updated", "chat": view})
            return {}

        def op_save_message(self, conn, req):
            """Instant one-tap forward into the user's Saved Messages chat."""
            key = f"{conn.uid}:{conn.uid}"
            row = conn.db.execute("SELECT id FROM chats WHERE pair_key=?", (key,)).fetchone()
            if row:
                sid = row["id"]
            else:
                with conn.db:
                    sid = conn.db.execute(
                        "INSERT INTO chats(kind, pair_key, created_at) VALUES ('private',?,?)", (key, now())
                    ).lastrowid
                    conn.db.execute(
                        "INSERT INTO members(chat_id, user_id, joined_at) VALUES (?,?,?)", (sid, conn.uid, now())
                    )
            res = self.op_forward(conn, {"message_id": req.get("message_id"), "chat_ids": [sid]})
            return {"saved_chat_id": sid, "chat": self._chat_view(conn.db, sid, conn.uid), **res}

        def op_message_info(self, conn, req):
            """Detailed Telegram message info: timestamps, views, group readers, reactions, TTL."""
            try:
                mid = int(req.get("message_id"))
            except (TypeError, ValueError):
                raise Fail("پیام نامعتبر")
            m = conn.db.execute("SELECT * FROM messages WHERE id=? AND deleted=0 AND kind!='system'", (mid,)).fetchone()
            if not m:
                raise Fail("پیام پیدا نشد")
            self._require_member(conn.db, m["chat_id"], conn.uid)
            c = conn.db.execute("SELECT kind, channel FROM chats WHERE id=?", (m["chat_id"],)).fetchone()
            views = conn.db.execute("SELECT COUNT(*) FROM message_views WHERE message_id=?", (mid,)).fetchone()[0]
            readers = []
            my_rr = conn.db.execute("SELECT read_receipts FROM users WHERE id=?", (conn.uid,)).fetchone()
            if (not c["channel"]) and m["sender_id"] == conn.uid and (my_rr is None or my_rr[0]):
                rrows = conn.db.execute(
                    "SELECT u.id, u.display_name, u.username, u.avatar, u.avatar_at, u.emoji_status "
                    "FROM members mm JOIN users u ON u.id=mm.user_id "
                    "WHERE mm.chat_id=? AND mm.user_id!=? AND mm.last_read_id>=? AND u.read_receipts=1 "
                    "ORDER BY u.display_name LIMIT 100",
                    (m["chat_id"], conn.uid, mid),
                ).fetchall()
                readers = [{
                    "id": r["id"], "display_name": r["display_name"], "username": r["username"],
                    "avatar_at": r["avatar_at"] if r["avatar"] else 0, "emoji_status": r["emoji_status"] or "",
                } for r in rrows]
            react_total = conn.db.execute("SELECT COUNT(*) FROM reactions WHERE message_id=?", (mid,)).fetchone()[0]
            return {
                "message_id": m["id"],
                "created_at": m["created_at"],
                "edited_at": m["edited_at"],
                "expires_at": m["expires_at"],
                "views": views,
                "readers": readers,
                "reactions_count": react_total,
                "file_size": m["file_size"],
                "file_name": m["file_name"],
            }

        # ----------------------------------------------------- Username editor, Calls log & Link resolver
        def op_check_username(self, conn, req):
            """Live Telegram @username availability check."""
            u = str(req.get("username") or "").strip().lstrip("@")
            me = conn.db.execute("SELECT username FROM users WHERE id=?", (conn.uid,)).fetchone()
            if me and me["username"].lower() == u.lower():
                return {"available": True, "same": True}
            if not common.USERNAME_RE.match(u):
                return {"available": False, "reason": "باید ۳ تا ۳۲ کاراکتر انگلیسی، عدد یا _ باشه"}
            if u.lower() in reserved_names:
                return {"available": False, "reason": "این نام کاربری رزرو شده"}
            taken_u = conn.db.execute("SELECT 1 FROM users WHERE username=? COLLATE NOCASE", (u,)).fetchone()
            taken_c = conn.db.execute("SELECT 1 FROM chats WHERE username=? COLLATE NOCASE", (u,)).fetchone()
            if taken_u or taken_c:
                return {"available": False, "reason": "این @آیدی قبلاً انتخاب شده"}
            return {"available": True, "same": False}

        def op_change_username(self, conn, req):
            """Change the logged-in user's @username (just like Telegram Settings -> Username)."""
            self._room_guard(conn.uid, "chuser", 6, 300, "خیلی سریع آیدی عوض می‌کنی؛ چند دقیقه صبر کن")
            u = str(req.get("username") or "").strip().lstrip("@")
            me = conn.db.execute("SELECT * FROM users WHERE id=?", (conn.uid,)).fetchone()
            if me["username"] == u:
                return {"me": self._me_view(me)}
            if me["username"].lower() == "dockigraph" and u.lower() != "dockigraph":
                raise Fail("آیدی حساب اصلی مدیر ثابت است")
            if not common.USERNAME_RE.match(u):
                raise Fail("آیدی باید ۳ تا ۳۲ کاراکتر (حرف انگلیسی، عدد یا _) باشه")
            if u.lower() in reserved_names:
                raise Fail("این نام کاربری رزرو شده")
            if conn.db.execute("SELECT 1 FROM chats WHERE username=? COLLATE NOCASE", (u,)).fetchone():
                raise Fail("این @آیدی متعلق به یک کانال یا گروه است")
            try:
                with conn.db:
                    conn.db.execute("UPDATE users SET username=? WHERE id=?", (u, conn.uid))
            except sqlite3.IntegrityError:
                raise Fail("این @آیدی قبلاً گرفته شده")
            self._broadcast_profile(conn.db, conn.uid)
            row = conn.db.execute("SELECT * FROM users WHERE id=?", (conn.uid,)).fetchone()
            return {"me": self._me_view(row)}

        def op_call_history(self, conn, req):
            """Telegram Calls tab: recent voice/video/missed calls across all the user's chats."""
            rows = conn.db.execute(
                "SELECT m.id, m.chat_id, m.body, m.created_at FROM messages m "
                "JOIN members mm ON mm.chat_id=m.chat_id AND mm.user_id=? "
                "WHERE m.kind='system' AND m.body LIKE '📞%' AND m.id>mm.cleared_id "
                "ORDER BY m.id DESC LIMIT 60",
                (conn.uid,),
            ).fetchall()
            out = []
            for r in rows:
                c = self._chat_view(conn.db, r["chat_id"], conn.uid)
                if not c:
                    continue
                missed = ("بی‌پاسخ" in r["body"]) or ("رد کرد" in r["body"])
                out.append({
                    "call_msg_id": r["id"],
                    "chat_id": r["chat_id"],
                    "title": c["title"],
                    "peer": c.get("peer"),
                    "kind": c["kind"],
                    "text": r["body"],
                    "missed": missed,
                    "created_at": r["created_at"],
                })
            return {"calls": out}

        def op_resolve_link(self, conn, req):
            """Resolve #@username or #@channel/msg_id Telegram-style deep links."""
            name = str(req.get("username") or req.get("handle") or "").strip().lstrip("@")
            if not name or not common.USERNAME_RE.match(name):
                raise Fail("لینک نامعتبر")
            c = conn.db.execute(
                "SELECT id FROM chats WHERE kind='group' AND username=? COLLATE NOCASE", (name,)
            ).fetchone()
            if c:
                res = self.op_join_public(conn, {"chat_id": c["id"]})
                return {"type": "chat", "chat": res["chat"]}
            u = conn.db.execute(
                "SELECT username FROM users WHERE username=? COLLATE NOCASE AND banned=0", (name,)
            ).fetchone()
            if u:
                res = self.op_open_private(conn, {"username": u["username"]})
                return {"type": "user", "chat": res["chat"]}
            raise Fail("کاربر یا کانالی با این آیدی پیدا نشد")

    return TelegramPlusMixin
