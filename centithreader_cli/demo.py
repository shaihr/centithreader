"""Generate a realistic multi-decade sample archive (including a full 100-email centithread and Hebrew/English threads) for testing and previewing the PWA."""

from __future__ import annotations

import datetime as dt
from typing import Any


def build_demo_archive() -> dict[str, Any]:
    """Build a synthetic 2005-2026 correspondence archive for UI testing and live preview."""
    threads: list[dict[str, Any]] = []

    def make_iso(ts: int, tz_hours: int = 2) -> str:
        tz = dt.timezone(dt.timedelta(hours=tz_hours))
        return dt.datetime.fromtimestamp(ts, tz=tz).isoformat(timespec="seconds")

    # Thread 1: Early correspondence (2005)
    t1_base = int(dt.datetime(2005, 10, 14, 21, 15, tzinfo=dt.timezone.utc).timestamp())
    t1_entries = [
        ("me", 0, "Okay, new rule: instead of starting a new subject line every Tuesday and losing half our stories in Gmail search, we stay on this exact thread until it hits 100.\n\nDeal? Also, I finally unpacked my backpack from South America and found two bus tickets from Huaraz still folded inside the rain cover."),
        ("friend", 38_400, "Deal. One hundred emails feels impossibly far away right now, which probably means we'll hit it before winter ends.\n\nKeep those bus tickets. Future us in twenty years is going to forget what a 14-hour night bus through the Andes actually felt like at 3 AM when the heater broke."),
        ("me", 172_900, "Email #3 and already giving advice to 2025 us! I started the semester schedule spreadsheet today. Three 8 AM lectures in Givat Ram. Pray for my alarm clock."),
        ("friend", 340_200, "Givat Ram in January wind at 8 AM builds character. Or mild hypothermia. Either way, bring the good thermos.\n\nI read that Borges story you mentioned on the train home—'The Garden of Forking Paths'. Can't stop thinking about how time branches quietly while you're busy making toast."),
        ("me", 520_000, "That exact line about branching time is why I underlined half the page in pencil. Let's meet Thursday night if neither of us drowns in problem sets."),
        ("friend", 690_500, "Thursday works. Same corner table, my treat on the black coffee."),
    ]
    t1_msgs = [
        {
            "id": f"demo_t1_{i}",
            "idx": i,
            "from": sender,
            "ts": t1_base + offset,
            "dateIso": make_iso(t1_base + offset, 2),
            "body": body,
        }
        for i, (sender, offset, body) in enumerate(t1_entries, start=1)
    ]
    threads.append(
        {
            "id": "demo_t1",
            "num": 1,
            "subject": "The First Centithread: Rules of engagement",
            "startTs": t1_msgs[0]["ts"],
            "endTs": t1_msgs[-1]["ts"],
            "messages": t1_msgs,
        }
    )

    # Thread 2: Short everyday 2-email logistics thread (2008)
    t2_base = int(dt.datetime(2008, 5, 19, 14, 5, tzinfo=dt.timezone.utc).timestamp())
    t2_msgs = [
        {
            "id": "demo_t2_1",
            "idx": 1,
            "from": "friend",
            "ts": t2_base,
            "dateIso": make_iso(t2_base, 3),
            "body": "Quick non-centithread ping: did I leave my olive jacket on the back of your chair last night?",
        },
        {
            "id": "demo_t2_2",
            "idx": 2,
            "from": "me",
            "ts": t2_base + 1_420,
            "dateIso": make_iso(t2_base + 1_420, 3),
            "body": "Found it! Safe on the coat hook, paperback still in the left pocket. Swing by whenever.",
        },
    ]
    threads.append(
        {
            "id": "demo_t2",
            "num": 2,
            "subject": "Olive jacket?",
            "startTs": t2_msgs[0]["ts"],
            "endTs": t2_msgs[-1]["ts"],
            "messages": t2_msgs,
        }
    )

    # Thread 3: Full 100-email Centithread (2010 - 2012) to test full 1..100 navigation
    t3_base = int(dt.datetime(2010, 3, 7, 19, 40, tzinfo=dt.timezone.utc).timestamp())
    topics = [
        ("moving boxes and fresh paint", "The living room still smells like turpentine and cardamom coffee, which honestly isn't the worst combination. Two bookshelves are up; twelve boxes of books remain on the floor judging me."),
        ("rain on the balcony", "First real autumn storm hit at midnight. Stood on the tiny balcony with a mug of tea watching the streetlamps reflect off the wet asphalt while the whole neighborhood went quiet."),
        ("late night debugging", "Spent four hours chasing a bug that turned out to be a single timezone offset during daylight saving switch. Computers were a mistake; tomorrow I'm becoming a carpenter."),
        ("Saturday morning hike", "Took the trail down toward Ein Karem before sunrise. Almond trees are just starting to bloom along the ridge—white petals everywhere against the limestone."),
        ("old radio playlist", "Heard 'Harvest Moon' come on the radio in a taxi tonight and immediately thought of that coastal drive back in 2006 when the cassette adapter kept slipping."),
        ("book recommendation", "Finished Stoner by John Williams on your insistence. Quietest book I've read in five years, and somehow it hit harder than any epic."),
        ("new espresso moka pot", "Retired the dented aluminum moka pot after seven loyal years. The replacement shines too much—needs at least forty mornings of stovetop patina."),
        ("airport layover thoughts", "Writing this from Gate C14 with forty minutes before boarding. Airports compress everyone into temporary philosophers staring out tall glass windows at luggage carts."),
        ("bicycle commute", "Fixed the rear inner tube twice this week. Still beats sitting in Ayalon traffic watching brake lights blink in Morse code."),
        ("weekend sourdough experiment", "Attempt number three actually rose instead of turning into an artisanal paperweight! Saving half a loaf before it disappears."),
    ]
    t3_msgs = []
    cur_ts = t3_base
    for idx in range(1, 101):
        sender = "me" if idx % 2 == 1 else "friend"
        topic_title, snippet = topics[(idx - 1) % len(topics)]
        if idx == 1:
            body = (
                "Kicking off Centithread #2 properly—March 2010 edition.\n\n"
                + snippet
                + "\n\nWhat's the view from your desk tonight?"
            )
        elif idx == 50:
            body = (
                "Halfway milestone—Email 50 of 100!\n\n"
                "Funny looking back to the top of this thread from last year: half the things we were worried about resolved themselves, and the rest turned into good stories.\n\n"
                + snippet
            )
        elif idx == 100:
            body = (
                "Number 100! Locking the vault on this centithread after almost two years.\n\n"
                "From unpacked bookshelves in 2010 to actual adulthood sneaking up on us in 2012. Your turn to christen the next hundred whenever inspiration strikes."
            )
        else:
            season_note = (
                f"Note #{idx} on {topic_title}:"
                if idx % 3 == 0
                else f"Catching up mid-week (#{idx}):"
            )
            reply_tail = (
                "\n\nLet me know how the rest of the week unfolds."
                if idx % 2 == 1
                else "\n\nTotally agree with your previous point, by the way—sleeping on a decision almost always clears the noise."
            )
            body = f"{season_note}\n\n{snippet}{reply_tail}"

        t3_msgs.append(
            {
                "id": f"demo_t3_{idx}",
                "idx": idx,
                "from": sender,
                "ts": cur_ts,
                "dateIso": make_iso(cur_ts, 3 if (idx % 4) else 2),
                "body": body,
            }
        )
        cur_ts += 490_000 + (idx * 3_100) % 210_000

    threads.append(
        {
            "id": "demo_t3",
            "num": 3,
            "subject": "Centithread II: Small apartments, long walks & half-baked theories",
            "startTs": t3_msgs[0]["ts"],
            "endTs": t3_msgs[-1]["ts"],
            "messages": t3_msgs,
        }
    )

    # Thread 4: Hebrew & bilingual correspondence (2016) to verify automatic RTL/LTR layout & search
    t4_base = int(dt.datetime(2016, 11, 4, 13, 20, tzinfo=dt.timezone.utc).timestamp())
    t4_entries = [
        ("friend", 0, "שישי בצהריים, סוף סוף שקט בבית אחרי שבוע מטורף.\n\nפתחתי את המרפסת ופתאום יש רוח קרירה של נובמבר שמזכירה לי את הימים שהיינו יושבים עם קפה שחור ומנסים לפתור את כל הבעיות של העולם בשעה וחצי."),
        ("me", 92_400, "אין כמו השעה הזאת של שישי בין שתיים לארבע כשהרחוב נרגע לגמרי.\n\nבדיוק מצאתי במגירה מחברת ישנה מ-2007 עם רשימת ספרים שהבטחנו לקרוא. חצי מהם באמת קראנו, שזה אחוז הצלחה מרשים מאוד בעיניי!\n\nFunny how a single notebook page brings back an entire year's handwriting."),
        ("friend", 265_000, "אחוז הצלחה של חמישים אחוז ברשימות קריאה זה כמעט נס מדעי. תביא את המחברת בפעם הבאה שנפגשים, מעניין מה עוד רשמנו שם בשוליים."),
        ("me", 480_100, "סגור. שמרתי אותה בתיק כדי שלא תיעלם לעוד עשור."),
    ]
    t4_msgs = [
        {
            "id": f"demo_t4_{i}",
            "idx": i,
            "from": sender,
            "ts": t4_base + offset,
            "dateIso": make_iso(t4_base + offset, 2),
            "body": body,
        }
        for i, (sender, offset, body) in enumerate(t4_entries, start=1)
    ]
    threads.append(
        {
            "id": "demo_t4",
            "num": 4,
            "subject": "מחשבות של יום שישי בצהריים (Centithread XIV)",
            "startTs": t4_msgs[0]["ts"],
            "endTs": t4_msgs[-1]["ts"],
            "messages": t4_msgs,
        }
    )

    # Thread 5: Recent correspondence (2025 - 2026)
    t5_base = int(dt.datetime(2025, 9, 14, 18, 30, tzinfo=dt.timezone.utc).timestamp())
    t5_entries = [
        ("me", 0, "Hard to believe we've been writing these centithreads for twenty years now. Back when we started the first one, smartphones didn't even exist and Gmail still had that little counter ticking up free megabytes on the login screen.\n\nLife moves in bigger jumps between emails these days—every couple of weeks instead of every forty-eight hours—but picking up right where we left off feels exactly the same."),
        ("friend", 1_120_000, "Twenty years! I did the math twice because it sounded fake.\n\nHonestly, the slower cadence has its own charm. Each email feels closer to an actual letter now—written after the kids are asleep, when there's finally space to think past tomorrow's calendar."),
        ("me", 2_410_000, "Speaking of old letters: I've been tinkering with an idea to build us a private little reader app for all these centithreads. Something simple on our phones with a 'Random Email' button so we can jump into a random Tuesday from 2009 and read forward."),
        ("friend", 3_590_000, "Please build that immediately. First thing I'm searching is how many times we claimed we were 'about to have a quiet month next month' over two decades. My guess is at least seventy."),
    ]
    t5_msgs = [
        {
            "id": f"demo_t5_{i}",
            "idx": i,
            "from": sender,
            "ts": t5_base + offset,
            "dateIso": make_iso(t5_base + offset, 2),
            "body": body,
        }
        for i, (sender, offset, body) in enumerate(t5_entries, start=1)
    ]
    threads.append(
        {
            "id": "demo_t5",
            "num": 5,
            "subject": "Centithread XXIII: Two decades in the inbox",
            "startTs": t5_msgs[0]["ts"],
            "endTs": t5_msgs[-1]["ts"],
            "messages": t5_msgs,
        }
    )

    total_messages = sum(len(t["messages"]) for t in threads)
    return {
        "version": 1,
        "demo": True,
        "generatedAt": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "participants": {
            "me": {"name": "Shai", "email": "shai@example.com"},
            "friend": {"name": "Amir", "email": "amir@example.com"},
        },
        "stats": {
            "threadCount": len(threads),
            "messageCount": total_messages,
            "firstTs": threads[0]["startTs"],
            "lastTs": threads[-1]["endTs"],
        },
        "threads": threads,
    }
