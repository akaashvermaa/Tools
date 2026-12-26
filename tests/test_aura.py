import io
import os
import unittest

from PIL import Image

from aura import image_tools, job_progress, media_jobs, pdf_tools, server, yt_jobs


def _make_png(width: int = 80, height: int = 60, color=(20, 120, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (width, height), color).save(buf, format="PNG")
    return buf.getvalue()


def _make_pdf(pages: int = 3) -> bytes:
    imgs = [(f"p{i}.png", _make_png(100, 100, (i * 40 % 255, 80, 160))) for i in range(pages)]
    return pdf_tools.files_to_pdf(imgs, fit_a4=True, compress=False)


class PdfToolsTests(unittest.TestCase):
    def test_parse_page_ranges(self):
        self.assertEqual(pdf_tools.parse_page_ranges("1-3, 5, 8-10", 10), [0, 1, 2, 4, 7, 8, 9])
        self.assertEqual(pdf_tools.parse_page_ranges("2-2, 1", 5), [0, 1])
        with self.assertRaises(ValueError):
            pdf_tools.parse_page_ranges("abc", 5)

    def test_merge_split_organize_protect_stamp(self):
        pdf = _make_pdf(3)
        self.assertEqual(pdf_tools.page_count(pdf), 3)

        merged = pdf_tools.merge_pdfs([("a.pdf", pdf), ("b.pdf", pdf)])
        self.assertEqual(pdf_tools.page_count(merged), 6)

        extracted, count = pdf_tools.extract_pages(pdf, "1, 3")
        self.assertEqual(count, 2)
        self.assertEqual(pdf_tools.page_count(extracted), 2)

        parts = pdf_tools.split_every_n(pdf, 2, "doc")
        self.assertEqual(len(parts), 2)

        reordered = pdf_tools.organize_pages(pdf, [{"page": 2, "rotate": 90}, {"page": 0, "rotate": 0}])
        self.assertEqual(pdf_tools.page_count(reordered), 2)

        locked = pdf_tools.protect_pdf(pdf, "secret123")
        with self.assertRaises(ValueError):
            pdf_tools.unlock_pdf(locked, "wrong")
        unlocked = pdf_tools.unlock_pdf(locked, "secret123")
        self.assertEqual(pdf_tools.page_count(unlocked), 3)

        stamped = pdf_tools.stamp_pdf(pdf, watermark="DRAFT", numbering="Page 1 of N")
        self.assertEqual(pdf_tools.page_count(stamped), 3)

    def test_docx_xml_characters_escaped(self):
        if not pdf_tools.DOCX_SUPPORT:
            self.skipTest("DOCX support not installed")
        from docx import Document

        doc = Document()
        doc.add_paragraph("R&D <test> > 0")
        buf = io.BytesIO()
        doc.save(buf)
        pdf = pdf_tools.docx_to_pdf_bytes(buf.getvalue())
        self.assertEqual(pdf_tools.page_count(pdf), 1)


class ImageToolsTests(unittest.TestCase):
    def test_resize_and_convert(self):
        png = _make_png(200, 100)
        outputs, _ = image_tools.resize_images([("sample.png", png)], mode="fit", width=100, height=100, fmt="jpg")
        self.assertEqual(len(outputs), 1)
        name, data = outputs[0]
        self.assertTrue(name.endswith(".jpg"))
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual(img.size, (100, 50))

        ico = image_tools.convert_image(png, "ico")
        self.assertGreater(len(ico), 0)

    def test_prepare_form_image_photo(self):
        png = _make_png(400, 300)
        name, data = image_tools.prepare_form_image(("id.png", png), kind="photo", width=200, height=200, fmt="jpg", max_kb=50)
        self.assertEqual(name, "id_upload.jpg")
        self.assertLessEqual(len(data), 50_000)
        with Image.open(io.BytesIO(data)) as img:
            self.assertEqual(img.size, (200, 200))

    def test_inspect_metadata_and_hex_color(self):
        png = _make_png(123, 77)
        meta = image_tools.inspect_metadata(png, "shot.png")
        self.assertEqual(meta["width"], 123)
        self.assertEqual(meta["height"], 77)
        self.assertEqual(meta["format"], "PNG")
        self.assertFalse(meta["has_gps"])
        self.assertEqual(image_tools._parse_hex_color("#ffffff"), (255, 255, 255))
        self.assertIsNone(image_tools._parse_hex_color(""))
        with self.assertRaises(ValueError):
            image_tools._parse_hex_color("not-a-color")


class MediaAndYtTests(unittest.TestCase):
    def test_media_parse_time_and_build_command(self):
        self.assertEqual(media_jobs.parse_time("90"), 90.0)
        self.assertEqual(media_jobs.parse_time("1:30"), 90.0)
        self.assertEqual(media_jobs.parse_time("01:02:03.5"), 3723.5)
        with self.assertRaises(media_jobs.MediaError):
            media_jobs.parse_time("bad")

        plan = media_jobs.build_command("trim", {"start": "10", "end": "25", "mode": "fast"}, "clip.mp4")
        self.assertEqual(plan["start"], 10.0)
        self.assertEqual(plan["limit"], 15.0)
        self.assertEqual(plan["ext"], "mp4")

        comp = media_jobs.build_command("compress", {"level": "Balanced", "max_height": "720p", "target_mb": "25"}, "clip.mp4")
        self.assertEqual(comp["target_mb"], 25.0)
        self.assertEqual(comp["ext"], "mp4")

        spd = media_jobs.build_command("speed", {"speed": "1.5"}, "clip.mp4")
        self.assertEqual(spd["suffix"], "_1.5x")
        self.assertIn("atempo=1.5", spd["output_opts"])

        rot = media_jobs.build_command("rotate", {"direction": "cw90"}, "clip.mp4")
        self.assertEqual(rot["suffix"], "_cw90")
        self.assertTrue(any("transpose=1" in x for x in rot["output_opts"]))

        norm = media_jobs.build_command("normalize", {}, "voice.mp3")
        self.assertEqual(norm["ext"], "mp3")
        self.assertTrue(any("loudnorm" in x for x in norm["output_opts"]))

        frm = media_jobs.build_command("frame", {"start": "5", "frame_format": "jpg"}, "clip.mp4")
        self.assertEqual(frm["ext"], "jpg")
        self.assertEqual(frm["start"], 5.0)

    def test_media_job_to_dict_handles_missing_file(self):
        job = media_jobs.MediaJob("clip.mp4")
        job.files = [os.path.join(job.dir, "does-not-exist.mp4")]
        data = job.to_dict()
        self.assertIsNone(data["size"])
        self.assertIsNot(data["log"], job.log)

    def test_yt_url_validation_and_job_dict_copy(self):
        self.assertTrue(yt_jobs.is_valid_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "youtube"))
        self.assertTrue(yt_jobs.is_valid_url("https://youtu.be/dQw4w9WgXcQ", "youtube"))
        self.assertFalse(yt_jobs.is_valid_url("https://example.com/watch?v=1", "youtube"))
        self.assertTrue(yt_jobs.is_valid_url("https://fb.watch/abc123", "facebook"))
        self.assertTrue(yt_jobs.is_valid_url("https://www.instagram.com/reel/abc/", "instagram"))

        job = yt_jobs._Job("https://youtu.be/dQw4w9WgXcQ", "youtube")
        job.add_log("hello")
        snap = job.to_dict()
        self.assertEqual(snap["log"], ["hello"])
        self.assertIsNot(snap["log"], job.log)

    def test_progress_tracker_monotonic(self):
        t = [0.0]
        tracker = job_progress.ProgressTracker(clock=lambda: t[0])
        tracker.on_hook({"status": "downloading", "filename": "v.mp4", "downloaded_bytes": 50, "total_bytes": 100, "info_dict": {}})
        p1 = tracker.progress
        self.assertGreater(p1, 0.0)
        t[0] = 4.0
        tracker.on_hook({"status": "downloading", "filename": "v.mp4", "downloaded_bytes": 20, "total_bytes": 100, "info_dict": {}})
        self.assertGreaterEqual(tracker.progress, p1)
        tracker.finish()
        self.assertEqual(tracker.progress, 1.0)


class ServerRouteTests(unittest.TestCase):
    def setUp(self):
        server.app.config["TESTING"] = True
        self.client = server.app.test_client()

    def test_index_and_deps(self):
        res = self.client.get("/", headers={"Host": "127.0.0.1:5000"})
        self.assertEqual(res.status_code, 200)

    def test_imgmeta_endpoint(self):
        png = _make_png(90, 45)
        res = self.client.post(
            "/api/imgmeta",
            data={"file": (io.BytesIO(png), "meta.png")},
            headers={"Host": "127.0.0.1:5000"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["width"], 90)
        self.assertEqual(body["height"], 45)
        deps_res = self.client.get("/api/deps", headers={"Host": "127.0.0.1:5000"})
        self.assertEqual(deps_res.status_code, 200)
        self.assertIn("ffmpeg", deps_res.get_json())

    def test_host_and_csrf_guards(self):
        bad_host = self.client.get("/", headers={"Host": "evil.example:5000"})
        self.assertEqual(bad_host.status_code, 403)
        bad_csrf = self.client.post(
            "/api/yt/info",
            json={"url": "https://youtu.be/abc"},
            headers={"Host": "127.0.0.1:5000", "Sec-Fetch-Site": "cross-site"},
        )
        self.assertEqual(bad_csrf.status_code, 403)

    def test_imgresize_accepts_empty_optional_int(self):
        png = _make_png(120, 80)
        res = self.client.post(
            "/api/imgresize",
            data={
                "files": (io.BytesIO(png), "photo.png"),
                "mode": "percent",
                "percent": "50",
                "width": "",
                "height": "",
                "max_kb": "",
            },
            headers={"Host": "127.0.0.1:5000"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)

    def test_imgmeta_endpoint(self):
        png = _make_png(90, 45)
        res = self.client.post(
            "/api/imgmeta",
            data={"file": (io.BytesIO(png), "meta.png")},
            headers={"Host": "127.0.0.1:5000"},
            content_type="multipart/form-data",
        )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertEqual(body["width"], 90)
        self.assertEqual(body["height"], 45)


if __name__ == "__main__":
    unittest.main()
