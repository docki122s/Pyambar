#!/usr/bin/env python3
"""Comprehensive end-to-end test suite for Dockigraph v7.0 (Telegram Edition).
Run: python3 test_dockigraph.py
"""
import json
import queue
import shutil
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common

DEFAULT_DB_NAME = common.DB_PATH.name
TMP = Path(tempfile.mkdtemp(prefix="cb_test_"))
common.DATA_DIR = TMP
common.DB_PATH = TMP / "dockigraph.db"
common.UPLOADS_DIR = TMP / "u"
common.AVATARS_DIR = TMP / "a"
common.WALLPAPERS_DIR = TMP / "w"
common.ROOMAUDIO_DIR = TMP / "r"
common.FILES_DIR = TMP / "f"
(TMP / "f").mkdir()

import server
from client_core import Client

PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"  ok   {name}")
    else:
        FAIL += 1
        print(f"  FAIL {name}" + (f" ({detail})" if detail else ""))


def make_user(port, username, display_name):
    c = Client()
    c.connect("127.0.0.1", port)
    r = c.call("register", username=username, password="Str0ng-Password1!",
               display_name=display_name, sec_question="سوال امنیتی تست؟", sec_answer="javabetest")
    assert r.get("ok"), r
    c.ev = []
    c.on_event = lambda e: c.ev.append(e)

    def ok(op, **kw):
        res = c.call(op, **kw)
        assert res.get("ok"), f"{op} failed: {res}"
        return res

    c.ok = ok
    return c, r["me"]


def evs(c, kind, wait=0.15):
    time.sleep(wait)
    while True:
        try:
            c.inbox.get_nowait()()
        except queue.Empty:
            break
    out = [e for e in c.ev if e.get("event") == kind]
    c.ev = [e for e in c.ev if e.get("event") != kind]
    return out


def main():
    srv = server.DockigraphServer("127.0.0.1", 0, db_path=common.DB_PATH, web_port=0)
    srv._may_add_directly = lambda db, adder, target: True
    srv.seed_admin()
    port = srv.start()
    wport = srv.web.listener.getsockname()[1]

    try:
        # 1. Branding & hello capabilities
        check("Default DB is dockigraph.db", DEFAULT_DB_NAME == "dockigraph.db", DEFAULT_DB_NAME)
        check("68 Telegram reactions configured", len(common.REACTIONS) == 68, len(common.REACTIONS))
        check("Admin username is dockigraph", server.ADMIN_USER == "dockigraph")

        c1, u1 = make_user(port, "ali_cb", "علی")
        c2, u2 = make_user(port, "sara_cb", "سارا")
        c3, u3 = make_user(port, "reza_cb", "رضا")

        h1 = c1.ok("hello", caps=["call"])
        check("hello returns all 68 reactions", len(h1.get("reactions", [])) == 68)
        check("hello returns emoji_statuses", "👑" in h1.get("emoji_statuses", []))
        check("hello returns max_reactions=3", h1.get("max_reactions") == 3)
        check("hello returns default quick_react", h1.get("quick_react") == "❤️")

        # 2. Emoji Status & Quick Reaction
        es = c1.ok("set_emoji_status", emoji="👑")
        check("emoji status saved on profile", es["me"]["emoji_status"] == "👑")
        qr = c1.ok("set_quick_react", emoji="🔥")
        check("quick_react updated", qr["quick_react"] == "🔥")
        check("invalid quick_react rejected", not c1.call("set_quick_react", emoji="NOT_EMOJI")["ok"])

        # 3. Supercharged Multi-Reactions + Who Reacted
        pm = c1.ok("open_private", username="sara_cb")["chat"]
        check("peer profile carries emoji_status",
              c2.ok("open_private", username="ali_cb")["chat"]["peer"]["emoji_status"] == "👑")
        m1 = c1.ok("send", chat_id=pm["id"], text="سلام به **Dockigraph** ++جدید++!")["message"]
        check("message carries sender_status", m1.get("sender_status") == "👑")

        r = c2.ok("react", message_id=m1["id"], emoji="❤️")
        check("1st reaction added", r["reacted"]["added"] is True and len(r["message"]["reactions"]) == 1)
        c2.ok("react", message_id=m1["id"], emoji="🔥")
        r = c2.ok("react", message_id=m1["id"], emoji="🎉")
        check("3 simultaneous reactions by same user", len(r["message"]["reactions"]) == 3)
        r = c2.ok("react", message_id=m1["id"], emoji="🤯")
        emos = [x["e"] for x in r["message"]["reactions"]]
        check("4th reaction evicts oldest and keeps 3", len(emos) == 3 and "🤯" in emos and "❤️" not in emos, emos)
        r = c1.ok("react", message_id=m1["id"], emoji="🔥")
        fire = next(x for x in r["message"]["reactions"] if x["e"] == "🔥")
        check("multi-user reaction aggregates both users", set(fire["users"]) == {u1["id"], u2["id"]})
        r = c2.ok("react", message_id=m1["id"], emoji="🎉")
        check("toggling one emoji off keeps user's other reactions",
              r["reacted"]["added"] is False and any(x["e"] == "🤯" for x in r["message"]["reactions"]))

        rl = c1.ok("react_list", message_id=m1["id"])
        check("react_list returns full who-reacted items", len(rl["items"]) == 3 and not rl["channel_hidden"])
        check("react_list includes reactor emoji_status", any(x["emoji_status"] == "👑" for x in rl["items"]))

        # 4. Quote Reply & Silent Send
        qm = c2.ok("send", chat_id=pm["id"], text="عالیه!", reply_to=m1["id"], reply_quote="Dockigraph", silent=True)["message"]
        check("silent flag stored & returned", qm.get("silent") is True)
        check("quote reply stored & returned", qm["reply"]["quote"] == "Dockigraph")

        # 5. Telegram Channels (create, search, join, views, signatures, comments, settings, admin)
        ch = c1.ok("create_channel", title="اخبار چوکتوربت", description="کانال رسمی تست",
                   username="dockigraph_news", sign_posts=True, comments_on=True)["chat"]
        check("user channel created (channel=2)", ch["channel"] is True and ch["user_channel"] is True and ch["can_post"] is True)
        check("duplicate channel username rejected", not c2.call("create_channel", title="کپی", username="dockigraph_news")["ok"])

        pub = c2.ok("search_public", q="dockigraph_news")["chats"]
        check("public channel discoverable by @username", any(x["id"] == ch["id"] for x in pub))
        pub_fa = c3.ok("search_public", q="چوکتوربت")["chats"]
        check("public channel discoverable by Persian title", any(x["id"] == ch["id"] for x in pub_fa))

        j2 = c2.ok("join_public", chat_id=ch["id"])["chat"]
        c3.ok("join_public", username="dockigraph_news")
        check("subscriber joined with can_post=False", j2["can_post"] is False and j2["member_count"] == 2)
        check("subscriber blocked from posting in channel", not c2.call("send", chat_id=ch["id"], text="هک")["ok"])

        post = c1.ok("send", chat_id=ch["id"], text="🚀 اولین پست رسمی کانال Dockigraph!")["message"]
        check("channel post carries author_sig", post.get("author_sig") == "علی")
        check("channel post has comments_on=True", post.get("comments_on") is True)

        # Unique view counters
        c1.ok("view_messages", chat_id=ch["id"], message_ids=[post["id"]])
        v1_dup = c1.ok("view_messages", chat_id=ch["id"], message_ids=[post["id"]])["views"]
        c2.ok("view_messages", chat_id=ch["id"], message_ids=[post["id"]])
        v3 = c3.ok("view_messages", chat_id=ch["id"], message_ids=[post["id"]])["views"]
        check("unique view count reaches 3 (no double count)", v1_dup == {} and v3.get(str(post["id"])) == 3, v3)
        check("views_updated pushed live to members", len(evs(c1, "views_updated")) >= 1)

        # Channel reactions privacy (subscribers see counts, admin sees full identities)
        c2.ok("react", message_id=post["id"], emoji="🔥")
        c3.ok("react", message_id=post["id"], emoji="🔥")
        sub_rl = c2.ok("react_list", message_id=post["id"])
        adm_rl = c1.ok("react_list", message_id=post["id"])
        check("channel hides reactor identities from non-admins", sub_rl["channel_hidden"] and sub_rl["counts"][0]["count"] == 2)
        check("channel shows full reactor list to admins", not adm_rl["channel_hidden"] and len(adm_rl["items"]) == 2)

        # Threaded channel comments
        cm = c2.ok("comment_add", message_id=post["id"], text="فوق‌العاده شد! 👏")
        check("comment added & comment_count=1", cm["message"]["comment_count"] == 1)
        cm_evs = evs(c1, "comment_added", wait=0.25)
        check("comment_added pushed live", len(cm_evs) >= 1, c1.ev[-3:])
        c3.ok("comment_add", message_id=post["id"], text="دقیقاً مثل تلگرامه 🔥")
        clist = c1.ok("comments", message_id=post["id"])["comments"]
        check("comments list returns both in order", len(clist) == 2 and clist[0]["sender_name"] == "سارا")
        del_cm = c2.ok("comment_delete", comment_id=cm["comment"]["id"])
        check("comment deletion decrements count", del_cm["message"]["comment_count"] == 1)

        # Promote c2 to channel admin -> can post!
        c1.ok("set_role", chat_id=ch["id"], user_id=u2["id"], admin=True)
        adm_post = c2.ok("send", chat_id=ch["id"], text="پست توسط ادمین سارا")["message"]
        check("promoted channel admin posts with own signature", adm_post.get("author_sig") == "سارا")

        # Disable reactions & comments via channel_settings
        c1.ok("channel_settings", chat_id=ch["id"], reactions_on=False, comments_on=False)
        check("disabled reactions blocks new react", not c3.call("react", message_id=adm_post["id"], emoji="👍")["ok"])
        check("disabled comments blocks new comment", not c3.call("comment_add", message_id=post["id"], text="x")["ok"])

        # 6. Telegram Quiz Mode Polls
        grp = c1.ok("create_group", title="گروه تست", usernames=["sara_cb", "reza_cb"])["chat"]
        qz = c1.ok("poll_create", chat_id=grp["id"], question="پایتخت ایران کدام است؟",
                   options=["اصفهان", "تهران", "شیراز"], quiz=1, correct_opt=1,
                   explanation="تهران از دوره قاجار پایتخت ایران است.")["message"]
        check("quiz hides correct_opt before answering", "correct_opt" not in qz["poll"] and qz["poll"]["quiz"] is True)
        v_wrong = c2.ok("poll_vote", poll_id=qz["poll"]["id"], options=[0])
        check("quiz reveals correct_opt & explanation after vote",
              v_wrong["poll"]["correct_opt"] == 1 and "قاجار" in v_wrong["poll"]["explanation"])
        check("quiz blocks changing answer after voting", not c2.call("poll_vote", poll_id=qz["poll"]["id"], options=[1])["ok"])
        v_right = c3.ok("poll_vote", poll_id=qz["poll"]["id"], options=[1])
        check("second user votes right answer cleanly", v_right["mine"] == [1] and v_right["poll"]["counts"] == [1, 1, 0])

        # 7. Multiple Pinned Messages
        gm1 = c1.ok("send", chat_id=grp["id"], text="سنجاق اول")["message"]
        gm2 = c1.ok("send", chat_id=grp["id"], text="سنجاق دوم")["message"]
        gm3 = c1.ok("send", chat_id=grp["id"], text="سنجاق سوم")["message"]
        c1.ok("pin", chat_id=grp["id"], message_id=gm1["id"], silent=True)
        c1.ok("pin", chat_id=grp["id"], message_id=gm2["id"], silent=True)
        c1.ok("pin", chat_id=grp["id"], message_id=gm3["id"], silent=True)
        pins = c1.ok("pins_list", chat_id=grp["id"])["pins"]
        check("3 messages pinned simultaneously", len(pins) == 3 and pins[0]["id"] == gm3["id"])
        c1.ok("pin", chat_id=grp["id"], message_id=gm2["id"], unpin=True)
        check("single unpin keeps other 2 pins", len(c1.ok("pins_list", chat_id=grp["id"])["pins"]) == 2)
        c1.ok("unpin_all", chat_id=grp["id"])
        check("unpin_all clears all pins", len(c1.ok("pins_list", chat_id=grp["id"])["pins"]) == 0)

        # 8. Scheduled Messages (send_now + automatic delivery)
        sc1 = c1.ok("schedule_send", chat_id=pm["id"], text="پیام زمان‌بندی ۱", send_at=common.now() + 300, silent=True)
        sc2 = c1.ok("schedule_send", chat_id=pm["id"], text="پیام زمان‌بندی اتومات", send_at=common.now() + 60)
        check("2 scheduled messages queued", len(c1.ok("scheduled_list", chat_id=pm["id"])["items"]) == 2)
        sn = c1.ok("scheduled_send_now", sched_id=sc1["scheduled"]["id"])
        check("scheduled_send_now delivers immediately", sn["message"]["body"] == "پیام زمان‌بندی ۱" and sn["message"]["silent"] is True)

        tdb = common.connect_db(common.DB_PATH)
        with tdb:
            tdb.execute("UPDATE scheduled_messages SET send_at=? WHERE id=?", (common.now() - 2, sc2["scheduled"]["id"]))
        srv._tick_telegram_tasks(tdb)
        hist = c2.ok("history", chat_id=pm["id"], limit=20)["messages"]
        check("due scheduled message auto-delivered by background worker",
              any(m["body"] == "پیام زمان‌بندی اتومات" for m in hist))

        # 9. Auto-Delete / Self-Destruct Timer (TTL)
        ttl_res = c1.ok("set_ttl", chat_id=pm["id"], secs=60)["chat"]
        check("chat ttl_secs set to 60", ttl_res["ttl_secs"] == 60)
        exp_m = c1.ok("send", chat_id=pm["id"], text="پیام محوشونده محرمانه")["message"]
        check("new message stamped with expires_at", exp_m.get("expires_at", 0) > common.now())
        with tdb:
            tdb.execute("UPDATE messages SET expires_at=? WHERE id=?", (common.now() - 1, exp_m["id"]))
        srv._tick_telegram_tasks(tdb)
        tdb.close()
        hist2 = c2.ok("history", chat_id=pm["id"], limit=20)["messages"]
        check("expired TTL message automatically purged",
              all(m["deleted"] and m["body"] == "" for m in hist2 if m["id"] == exp_m["id"]))
        c1.ok("set_ttl", chat_id=pm["id"], secs=0)

        # 10. Forward++ (hide_sender + comment + silent)
        fwd = c2.ok("forward", message_id=m1["id"], chat_ids=[grp["id"]], hide_sender=True, silent=True, comment="اینو ببینید!")
        check("forward hide_sender strips fwd attribution", len(fwd["messages"]) == 2 and fwd["messages"][1]["fwd"] is None)
        check("forward includes companion comment", fwd["messages"][0]["body"] == "اینو ببینید!")

        # 11. Archived Chats & Custom Chat Folders
        arch = c1.ok("chat_settings", chat_id=grp["id"], archived=True)["chat"]
        check("chat archived flag persisted", arch["archived"] is True)
        c1.ok("chat_settings", chat_id=grp["id"], archived=False)
        fs = c1.ok("folder_save", title="کاری", icon="💼", chat_ids=[pm["id"], ch["id"]])["folders"]
        check("custom folder saved with icon & chats",
              len(fs) == 1 and fs[0]["icon"] == "💼" and set(fs[0]["chat_ids"]) == {pm["id"], ch["id"]})
        check("custom folder deleted", c1.ok("folder_delete", folder_id=fs[0]["id"])["folders"] == [])

        # 12. Quick Save, Message Info, Delete-for-Me & Clear History
        sv = c1.ok("save_message", message_id=qm["id"])
        check("save_message saves into Saved Messages", sv["chat"]["saved"] is True and len(sv["messages"]) == 1)

        c2.ok("read", chat_id=grp["id"], up_to=gm3["id"])
        info = c1.ok("message_info", message_id=gm3["id"])
        check("message_info lists group reader", any(r["username"] == "sara_cb" for r in info["readers"]))

        c1.ok("delete_for_me", message_id=m1["id"])
        h_c1 = c1.ok("history", chat_id=pm["id"], limit=30)["messages"]
        h_c2 = c2.ok("history", chat_id=pm["id"], limit=30)["messages"]
        check("delete_for_me hides only for caller, peer still sees it",
              not any(x["id"] == m1["id"] for x in h_c1) and any(x["id"] == m1["id"] for x in h_c2))

        c1.ok("clear_history", chat_id=pm["id"], for_all=False)
        check("clear_history(for_all=False) empties caller view only",
              c1.ok("history", chat_id=pm["id"], limit=30)["messages"] == []
              and len(c2.ok("history", chat_id=pm["id"], limit=30)["messages"]) > 0)

        c2.ok("clear_history", chat_id=pm["id"], for_all=True)
        check("clear_history(for_all=True) wipes private chat for both",
              c2.ok("history", chat_id=pm["id"], limit=30)["messages"] == [])

        # 13. Leave & delete user channel
        c3.ok("leave", chat_id=ch["id"])
        c1.ok("delete_group", chat_id=ch["id"])
        check("deleted user channel removed from public search", c2.ok("search_public", q="dockigraph_news")["chats"] == [])

        # 14. Web Gateway branding & assets
        def http_get(path):
            with urllib.request.urlopen(f"http://127.0.0.1:{wport}{path}", timeout=5) as resp:
                return resp.status, resp.read(), dict(resp.headers)

        st, html, hdrs = http_get("/")
        html_t = html.decode("utf-8")
        check("Web UI serves Dockigraph title & v7 assets",
              st == 200 and "<title>Dockigraph</title>" in html_t and "telegram.js" in html_t and "telegram.css" in html_t)
        check("Web UI has zero leftover old brand text",
              "Dockigraph" in html_t and "Windroida" not in html_t and "ChocktorBet" not in html_t and "ویندروید" not in html_t)
        check("Default CSP keeps strict frame-ancestors 'none'",
              "frame-ancestors 'none'" in hdrs.get("Content-Security-Policy", ""))
        st_m, mf, _ = http_get("/manifest.webmanifest")
        mf_obj = json.loads(mf)
        check("PWA manifest branded Dockigraph & Telegram #3390ec",
              st_m == 200 and mf_obj["name"] == "Dockigraph" and mf_obj["theme_color"] == "#3390ec")
        st_l, logo, _ = http_get("/static/logo.png")
        check("Custom Dockigraph Telegram logo PNG served", st_l == 200 and logo.startswith(b"\x89PNG") and len(logo) > 5000)
        st_d1, d1, _ = http_get("/static/tg-doodle.svg")
        st_d2, d2, _ = http_get("/static/tg-doodle-dark.svg")
        check("Telegram Day & Night doodle wallpaper SVGs served",
              st_d1 == 200 and b"<svg" in d1 and st_d2 == 200 and b"<svg" in d2)
        st_tj, tj, _ = http_get("/static/telegram.js")
        check("telegram.js served cleanly", st_tj == 200 and len(tj) > 10000)

        # 15. v7.5 Telegram features: dice, contact, location, vnote, spoiler, username, calls, resolve_link, verified
        dm_id = pm["id"]
        for emo, vmax in [("🎲", 6), ("🎯", 6), ("🏀", 5), ("⚽", 5), ("🎳", 6), ("🎰", 64)]:
            dmsg = c1.ok("send", chat_id=dm_id, dice=emo)["message"]
            check(f"server-rolled dice {emo} in 1..{vmax}",
                  dmsg.get("dice", {}).get("e") == emo and 1 <= dmsg["dice"]["v"] <= vmax)
        ct_msg = c1.ok("send", chat_id=dm_id, contact={"name": "Sara Karimi", "phone": "+989121234567"})["message"]
        check("share contact card delivered",
              ct_msg.get("contact", {}).get("name") == "Sara Karimi" and ct_msg["contact"].get("phone") == "+989121234567")
        loc_msg = c1.ok("send", chat_id=dm_id, location={"lat": 35.6997, "lon": 51.3380, "title": "Azadi Tower"})["message"]
        check("share location card delivered",
              abs(loc_msg.get("location", {}).get("lat", 0) - 35.6997) < 0.001 and loc_msg["location"].get("title") == "Azadi Tower")

        # Upload media with spoiler & circular video note via HTTP /upload
        mk = h1.get("media_key") or c1.ok("hello")["media_key"]
        tiny_png = (
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\x0cIDATx\x9cc\xf8\xcf\xc0\x00\x00\x03\x01\x01\x00\xc9\xfe\x92\xef\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        req_sp = urllib.request.Request(
            f"http://127.0.0.1:{wport}/upload?chat_id={dm_id}&name=secret.png&k={mk}&spoiler=1&silent=1",
            data=tiny_png, method="POST",
            headers={"Origin": f"http://127.0.0.1:{wport}", "Content-Type": "image/png"},
        )
        with urllib.request.urlopen(req_sp, timeout=5) as ur:
            sp_res = json.loads(ur.read())
        check("spoiler + silent photo upload stores metadata",
              sp_res.get("ok") and sp_res["message"]["file"].get("spoiler") is True and sp_res["message"].get("silent") is True)

        fake_webm = b"\x1a\x45\xdf\xa3" + b"\x00" * 64
        req_vn = urllib.request.Request(
            f"http://127.0.0.1:{wport}/upload?chat_id={dm_id}&name=videonote.webm&k={mk}&vnote=1&dur=7",
            data=fake_webm, method="POST",
            headers={"Origin": f"http://127.0.0.1:{wport}", "Content-Type": "video/webm"},
        )
        with urllib.request.urlopen(req_vn, timeout=5) as ur:
            vn_res = json.loads(ur.read())
        check("round video note upload stores vnote + dur",
              vn_res.get("ok") and vn_res["message"]["file"].get("vnote") is True and vn_res["message"]["file"].get("dur") == 7)

        # check_username & change_username
        chk_free = c3.ok("check_username", username="reza_tg75")
        chk_taken = c3.ok("check_username", username="sara_cb")
        check("check_username detects free & taken handles", chk_free["available"] is True and chk_taken["available"] is False)
        chg = c3.ok("change_username", username="reza_tg75")
        check("change_username updates user handle live", chg["me"]["username"] == "reza_tg75")

        # resolve_link for @user and @public_channel
        rl_u = c1.ok("resolve_link", username="@reza_tg75")
        check("resolve_link opens private chat with renamed @user",
              rl_u["type"] == "user" and rl_u["chat"]["peer"]["username"] == "reza_tg75")
        ch2 = c1.ok("create_channel", title="Telegram Official", description="News", username="tg_official")["chat"]
        rl_c = c2.ok("resolve_link", handle="@tg_official")
        check("resolve_link joins & opens public @channel",
              rl_c["type"] == "chat" and rl_c["chat"]["id"] == ch2["id"])

        # call_history + verified badge on system channel
        chist = c1.ok("call_history", limit=20)
        check("call_history returns list cleanly", isinstance(chist.get("calls"), list))
        sys_ch = next((x for x in c1.ok("chats")["chats"] if x.get("channel") and not x.get("user_channel")), None)
        check("official system channel has verified=True", bool(sys_ch and sys_ch.get("verified") is True))

        c1.close(); c2.close(); c3.close()
    finally:
        srv.stop()
        shutil.rmtree(TMP, ignore_errors=True)

    print(f"\nDockigraph v7.5 Telegram suite: {PASS} passed, {FAIL} failed")
    sys.exit(1 if FAIL else 0)


if __name__ == "__main__":
    main()
