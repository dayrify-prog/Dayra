import tempfile
import unittest
from unittest import mock
from pathlib import Path

from adintel import auto, brain, db, media, online, paste, server, site
from adintel.adapters.google import landing_from
from adintel.adapters import ADAPTERS
from adintel.schema import Ad


class Core(unittest.TestCase):
    DNA = {"hook": "offer", "visual": "product", "feeling": "saving", "proof": "none", "language": "ar", "text": "low"}

    def setUp(self):
        self.con = db.connect(":memory:")
        self.client = db.upsert_client(self.con, {"name": "t", "url": "https://t.example", "country": "SA"})
        self.comp = db.upsert_competitor(self.con, self.client, {"name": "c", "domain": "c.example"})

    def run_id(self):
        return self.con.execute("INSERT INTO runs(client_id) VALUES(?)", (self.client,)).lastrowid

    def test_dedupe_history_and_no_erasing(self):
        a = db.save_ad(self.con, Ad("google", "1", "u", copy="old", variations=2), self.run_id(), self.client, self.comp)
        first = self.con.execute("SELECT first_seen FROM ads").fetchone()[0]
        b = db.save_ad(self.con, Ad("google", "1", "u", variations=5), self.run_id(), self.client, self.comp)
        self.assertEqual(a, b)
        r = self.con.execute("SELECT * FROM ads").fetchall()
        self.assertEqual((len(r), r[0]["copy"], r[0]["variations"], r[0]["first_seen"]), (1, "old", 5, first))
        self.assertEqual([x[0] for x in self.con.execute("SELECT variations FROM ad_history ORDER BY run_id")], [2, 5])

    def test_media_saved_once(self):
        ad = Ad("google", "1", "u", screenshot=b"\x89PNGx")
        pk = db.save_ad(self.con, ad, self.run_id(), self.client)
        with tempfile.TemporaryDirectory() as d:
            media.save(self.con, d, pk, ad)
            media.save(self.con, d, pk, ad)
            p = self.con.execute("SELECT path FROM media").fetchall()
            self.assertEqual(len(p), 1)
            self.assertTrue((Path(d) / p[0][0]).exists())

    def test_landing_is_read_not_clicked(self):
        self.assertEqual(landing_from(["https://support.google.com/x", "https://www.googleadservices.com/pagead/aclk?sa=L&adurl=https://a.sa/p%3Fx%3D1"]), "https://a.sa/p?x=1")
        self.assertIsNone(landing_from(["https://www.googleadservices.com/pagead/aclk?sa=L"]))

    def test_only_allowed_sources(self):
        self.assertEqual(list(ADAPTERS), ["google"])   # Meta and TikTok are never opened automatically

    def test_removed_competitor_stays_removed_and_hidden(self):
        db.save_ad(self.con, Ad("google", "1", "u"), self.run_id(), self.client, self.comp)
        server.set_competitor(self.con, {"client": self.client, "id": self.comp, "status": "removed"})
        db.upsert_competitor(self.con, self.client, {"name": "c", "domain": "c.example", "status": "approved"})
        d = server.client_data(self.con, self.client)
        self.assertEqual((d["competitors"][0]["status"], d["ads"]), ("removed", []))

    def test_domains(self):
        self.assertEqual(server.clean_domain(" https://www.Shop.sa/shop?x=1 "), "shop.sa")
        for bad in ("", "javascript:alert(1)", "localhost", "127.0.0.1", "a b.com", "-"):
            with self.assertRaises(ValueError):
                server.clean_domain(bad)

    def test_days(self):
        self.assertEqual(server.days({"first_shown": "2026-01-01", "last_shown": "2026-01-10", "is_active": None}), 10)
        self.assertIsNone(server.days({"first_shown": None, "last_shown": "2026-01-10", "is_active": None}))

    def ad(self, i, run=None, **k):
        return db.save_ad(self.con, Ad("google", str(i), "u", **k), run or self.run_id(), self.client, self.comp)

    def opinion(self, ads, **k):
        return {**{x: "x" for x in brain.OPINION}, "destination": "website", "ads": ads, "confidence": .6, "dna": self.DNA, **k}

    def test_score_leaves_out_unknown_parts(self):
        self.assertEqual(brain.score({"similarity": 35, "price": None, "location": 18, "audience": 12, "advertising": 0}), 81)
        self.assertIsNone(brain.score({"price": None}))
        with self.assertRaises(brain.Refused):
            brain.score({"price": 21})

    def test_client_file_needs_proof(self):
        cfg = {"client": {"name": "n", "url": "https://n.example", "country": "SA"},
               "competitors": [{"name": "a", "domain": "a.example", "type": "direct", "reason": "r", "evidence": []}]}
        with self.assertRaises(brain.Refused):
            brain.import_client(self.con, cfg, server.clean_domain)
        cfg["competitors"][0]["evidence"] = ["https://a.example/p"]
        cid = brain.import_client(self.con, cfg, server.clean_domain)
        self.assertEqual(server.client_data(self.con, cid)["competitors"][0]["status"], "proposed")

    def test_analysis_refuses_what_is_not_in_the_ads(self):
        a = self.ad(1, copy="خصم 50%")
        ok = {"opinions": [self.opinion([a], offer="خصم 50%")], "insights": [{"kind": "test", "title": "t", "body": "b", "ads": [a], "confidence": .5}]}
        self.assertEqual(brain.import_analysis(self.con, self.client, ok), (1, 1))
        for bad in (self.opinion([a], offer="خصم 70%"), self.opinion([999]), self.opinion([a], why="ROAS عالي"), self.opinion([a], confidence=1), self.opinion([a], hook=""), self.opinion([a], dna={**self.DNA, "hook": "magic"})):
            with self.assertRaises(brain.Refused):
                brain.import_analysis(self.con, self.client, {"opinions": [bad]})
        with self.assertRaises(brain.Refused):
            brain.import_analysis(self.con, self.client, {"insights": [{"kind": "test", "title": "t", "body": "b", "ads": [], "confidence": .5}]})
        self.assertEqual(self.con.execute("SELECT offer FROM opinions").fetchall()[0][0], "خصم 50%")   # a refused file changes nothing

    def test_signal_shows_its_parts(self):
        s = brain.signal(365, 10, 6)
        self.assertEqual((s["score"], len(s["parts"])), (100, 3))
        self.assertEqual(list(brain.signal(100, None, None)["parts"]), ["days"])
        self.assertIsNone(brain.signal(0, 5, 2))

    def test_changes_between_two_looks(self):
        for ads in ({1: "a", 2: "b"}, {2: "c", 3: "d"}):
            run = self.run_id()
            for i, text in ads.items():
                self.ad(i, run, copy=text)
            self.con.execute("INSERT INTO run_sources(run_id,platform,target,status,ads,competitor_id) VALUES(?,?,?,?,?,?)", (run, "google", "c", "ok", 2, self.comp))
        c = server.changes(self.con, self.client)[0]
        self.assertEqual((len(c["added"]), len(c["gone"]), c["text"][0]["old"], c["text"][0]["new"]), (1, 1, "b", "c"))

    def test_manual_ad_and_file(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(server, "DATA", Path(d)):
            r = server.add_manual(self.con, {"client": self.client, "competitor": self.comp, "platform": "meta", "url": "https://www.facebook.com/ads/library/?id=77", "copy": "=1+1"})
            server.save_file(self.con, r["id"], b"\x89PNG123")
            with self.assertRaises(ValueError):
                server.save_file(self.con, r["id"], b"<svg onload=x>")
            only_file = server.add_manual(self.con, {"client": self.client, "platform": "x", "file": "ab"})["id"]
            with self.assertRaises(ValueError):
                server.save_file(self.con, only_file, b"text")
            self.assertEqual(len(server.load_ads(self.con, self.client)), 1)   # a refused file leaves no empty ad behind
            for bad in ({"platform": "meta"}, {"platform": "nope", "url": "https://a.sa"}, {"platform": "meta", "url": "javascript:alert(1)"}):
                with self.assertRaises(ValueError):
                    server.add_manual(self.con, {"client": self.client, **bad})
        a = server.load_ads(self.con, self.client)[0]
        self.assertEqual((a["ad_id"], a["text_from"], a["added_by"], len(a["media"])), ("77", "person", "person", 1))
        self.assertIn("'=1+1", server.export(self.con, self.client).decode())   # never runs as a formula

    def test_collect_needs_an_approved_competitor(self):
        with self.assertRaises(ValueError):
            server.run_job(self.con, {"client": self.client}, "collect")

    def test_pasted_meta_page(self):   # made-up text in the layout of the page
        text = """~3 results\nActive\nLibrary ID: 1234567890123456\nStarted running on 12 Dec 2026\nPlatforms\n2 ads use this creative and text\nSee summary details
A Co\nSponsored\nhello\nworld\nA.SA\nTitle\nShop now\nInactive\nLibrary ID: 9876543210987654\nNov 1, 2026 - Dec 3, 2026\nB Co\nSponsored\nb text
\u0646\u0634\u0637\n\u0645\u0639\u0631\u0641 \u0627\u0644\u0645\u0643\u062a\u0628\u0629: \u0661\u0661\u0661\u0661\u0662\u0662\u0662\u0662\u0663\u0663\u0663\u0663\u0664\u0664\u0664\u0664\n\u0628\u062f\u0623 \u0641\u064a \u0665 \u062f\u064a\u0633\u0645\u0628\u0631 \u0662\u0660\u0662\u0666"""
        a, b, c = paste.meta(text)
        self.assertEqual((a.advertiser, a.copy, a.headline, a.cta, a.first_shown, a.is_active, a.variations), ("A Co", "hello\nworld", "Title", "Shop now", "2026-12-12", True, 2))
        self.assertEqual((b.advertiser, b.copy, b.first_shown, b.last_shown, b.is_active), ("B Co", "b text", "2026-11-01", "2026-12-03", False))
        self.assertEqual((c.ad_id, c.first_shown, c.is_active), ("1111222233334444", "2026-12-05", True))
        r = server.add_pasted(self.con, {"client": self.client, "competitor": self.comp, "text": text, "keep": [a.ad_id]})
        self.assertEqual((r["saved"], len(server.load_ads(self.con, self.client))), (1, 1))
        with self.assertRaises(ValueError):
            server.add_pasted(self.con, {"client": self.client, "text": "nothing here"})

    def test_missing_claude_is_explained(self):
        with mock.patch.object(auto.shutil, "which", return_value=None), self.assertRaises(SystemExit) as e:
            auto.ask_claude("x", None)
        self.assertIn("Claude Code", str(e.exception))

    def test_online_requests_are_checked(self):
        ok = online.check({"id": "a", "data": {"kind": "new", "url": "https://www.Shop.sa/x", "country": "XX", "links": ["a.com"], "evil": 1}})
        self.assertEqual((ok["domain"], ok["slug"], ok["country"], ok["links"], "evil" in ok), ("shop.sa", "shop-sa", "SA", ["a.com"], False))
        links = online.check({"id": "b", "data": {"kind": "links", "url": "shop.sa", "links": ["https://www.tiktok.com/@a/video/12", "https://evil.com/$(x)"]}})
        self.assertEqual(links["links"], ["https://www.tiktok.com/@a/video/12"])
        for bad in ({"kind": "shell", "url": "a.com"}, {"kind": "new", "url": "localhost"}, {"kind": "new", "url": "a.com; rm x"}, {"kind": "new", "url": "http://127.0.0.1/"}):
            with self.assertRaises(ValueError, msg=str(bad)):
                online.check({"id": "c", "data": bad})

    def test_page_signals(self):
        d = {"hrefs": ["https://wa.me/966", "tel:1", "https://x.sa/cart"], "text": "السعر 150.14 ر.س\n052\n⃁ 54.05 /m²\n1,200 ريال", "buttons": [], "forms": 0}
        s = site.signals(d)
        self.assertEqual((s["whatsapp"], s["cart"], s["business_guess"], s["prices"]), (True, True, "ecommerce", ["150.14 ر.س", "⃁ 54.05", "1,200 ريال"]))

class Public(unittest.TestCase):
    """The public host: separate results behind their own links, limits, and AI answers that are checked before they are saved."""
    def hub(self, tmp):
        from adintel import host
        with mock.patch.object(host.Hub, "work", lambda self: None):
            return host.Hub(Path(tmp) / "r", Path(tmp) / "s", FakeStore())

    def test_results_are_separate_and_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = self.hub(tmp)
            a = h.answer({"id": 1, "path": "/api/start", "body": {"url": "one.com", "links": ["rival.com"]}})["data"]["token"]
            b = h.answer({"id": 2, "path": "/api/start", "body": {"url": "two.com"}})["data"]["token"]
            self.assertNotEqual(a, b)
            r = h.answer({"id": 3, "path": "/api/manual", "token": a, "body": {"client": 9, "platform": "meta", "url": "https://x.com/ad"}})
            self.assertIn("data", r)
            h.flush()
            import shutil
            shutil.rmtree(h.root / a)   # the host restarted
            d = h.answer({"id": 4, "path": "/api/client", "token": a})["data"]
            self.assertEqual((d["client"]["url"], len(d["ads"]), d["competitors"][0]["domain"]), ("https://one.com/", 1, "rival.com"))
            self.assertEqual(len(h.answer({"id": 5, "path": "/api/client", "token": b})["data"]["ads"]), 0)

    def test_bad_calls_are_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            h = self.hub(tmp)
            for q in ({"path": "/api/client", "token": "../../etc/passwd"}, {"path": "/api/client", "token": "a" * 20}, {"path": "/api/start", "body": {"url": "http://169.254.169.254/"}},
                      {"path": "/api/start", "body": {"url": "localhost"}}, {"path": "/etc", "token": None}, {"path": "/api/start", "body": []}):
                self.assertIn("error", h.answer({"id": 1, **q}), q)

    def test_daily_limit_and_one_job_per_result(self):
        from adintel import host
        with tempfile.TemporaryDirectory() as tmp:
            h = self.hub(tmp)
            t = [h.start({"url": f"c{i}.com"})["token"] for i in range(4)]
            h.add(t[0], "auto")
            with self.assertRaises(ValueError):
                h.add(t[0], "auto")
            self.assertTrue(h.data(t[0])["progress"]["waiting"])
            with mock.patch.object(host, "JOBS_A_DAY", 2):
                h.add(t[1], "auto")
                with self.assertRaises(ValueError):
                    h.add(t[2], "auto")

    def test_private_addresses_are_never_read(self):
        from adintel import site
        for h in ("127.0.0.1", "169.254.169.254", "10.0.0.5", "localhost", "metadata", ""):
            self.assertFalse(site.public(h), h)
        self.assertTrue(site.public("8.8.8.8"))

    def test_free_ai_answers_are_checked(self):
        from adintel import brain, free
        with tempfile.TemporaryDirectory() as tmp:
            con = db.connect(Path(tmp) / "a.db")
            cid = db.upsert_client(con, {"name": "c", "url": "https://c.com/", "country": "SA"})
            run = db.new_run(con, cid, "collect")
            pks = [db.save_ad(con, Ad("google", f"CR{i}", "https://x.com", copy="خصم 20% على الكل" if i < 2 else "نص"), run, cid) for i in range(3)]
            groups = sorted(free.todo(con, cid), key=len, reverse=True)
            self.assertEqual([len(g) for g in groups], [2, 1])   # same words, one entry
            o = {**dict.fromkeys(brain.OPINION, "x"), "destination": "website", "relevant": True, "confidence": 2, "offer": "خصم 70%", "copy": "كلام متألف", "headline": "", "cta": "",
                 "dna": {"hook": "offer", "visual": "missing", "feeling": "saving", "proof": "none", "language": "ar", "text": "low", "colors": []}}
            good, bad = {**o, "ad": groups[0][0]["id"]}, {**o, "ad": groups[1][0]["id"], "why": "ROAS عالي"}
            with mock.patch.object(free, "ask", return_value={"ads": [good, bad, {**o, "ad": 999}]}):
                free.judge(con, cid, {}, groups, {})
            rows = con.execute("SELECT * FROM opinions").fetchall()
            self.assertEqual({r["ad"] for r in rows}, {a["id"] for a in groups[0]})
            self.assertTrue(all(r["offer"] == "مش واضح" and r["confidence"] <= .9 for r in rows))
            self.assertFalse(con.execute("SELECT 1 FROM ads WHERE copy='كلام متألف'").fetchone())
            ins = [{"kind": "dna", "title": "t", "body": "b", "competitor": "", "ads": [pks[0], 999], "confidence": .5}, {"kind": "gap", "title": "t", "body": "b", "competitor": "", "ads": [999], "confidence": .5}]
            with mock.patch.object(free, "ask", return_value={"insights": ins}):
                n = free.conclude(con, cid, {})
            self.assertEqual(n, 1)   # an insight without real ads is dropped
            con.close()

    def test_a_refusal_is_said_and_the_next_try_goes_on(self):
        from adintel import cli
        with tempfile.TemporaryDirectory() as tmp:
            con = db.connect(Path(tmp) / "a.db")
            cid = db.upsert_client(con, {"name": "c", "url": "https://c.com/", "country": "SA", "profile": {"niche": "x"}})
            for d in ("one.com", "two.com"):
                db.upsert_competitor(con, cid, {"name": d, "domain": d, "reason": "r", "status": "approved"})
            con.commit()
            asked = []

            def fake(a):
                run = db.new_run(con, cid, "collect")
                asked.append(sorted(a.only))
                for d, status in zip(sorted(a.only), ("ok", "blocked")):
                    comp = con.execute("SELECT id FROM competitors WHERE domain=?", (d,)).fetchone()[0]
                    cli.note(con, run, "google", d, status, 0, comp=comp)
            with mock.patch.object(auto, "DATA", Path(tmp)), mock.patch.object(auto, "setup", lambda ref: (con, dict(con.execute("SELECT * FROM clients").fetchone()),
                    [dict(r) for r in con.execute("SELECT * FROM competitors")])), mock.patch.object(auto, "collect", fake), mock.patch.object(auto, "enrich"):
                with self.assertRaises(SystemExit) as e:
                    auto.auto(mock.Mock(client="c.com", only=None, again=False))
                self.assertIn("Google", str(e.exception))
                auto.auto(mock.Mock(client="c.com", only=None, again=False))
            self.assertEqual(asked, [["one.com", "two.com"], ["two.com"]])
            con.close()


class FakeStore:
    def __init__(self):
        self.d = {}

    def save(self, t, data):
        self.d[t] = data

    def load(self, t):
        return self.d.get(t)


if __name__ == "__main__":
    unittest.main()
