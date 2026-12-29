"""Use the actual handler with temporary storage, fake tool listings and a captured Ollama request."""
import io
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server as s


class ChatRouting(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "test.json"
        dirs = {k: str(path.parent / k) for k in s.DEFAULT_CONFIG["tools"] if k.endswith("_dir")}
        path.write_text(json.dumps(dict(data_dir=tmp.name, num_ctx=131072,
                                        tools=dict(dirs, browser_link=False, browser_act=True))))
        self.addCleanup(s.REDACTOR.update, s.REDACTOR.copy())
        with patch.object(threading.Thread, "start"), patch.object(s.auto_prep, "start"), patch.object(s.room_api, "start"):
            self.app = app = s.App(s.load_config(str(path)))
        self.addCleanup(app.db.conn.close)
        self.addCleanup(app.ledger.conn.close)
        app.engines.ollama_up = lambda: True
        app.hub.connected = lambda g: True
        self.disabled = set()
        app.hub.enabled = lambda g, *args, **kw: g not in self.disabled
        app.hub.builtin_client = Mock(side_effect=lambda g: Mock(
            tools_cache=None, list_tools=lambda *a, **kw: [
                dict(name=name, description="test " + name) for name in s.BUILTIN_GROUPS[g]["fns"]]))
        app.hub.run = Mock(side_effect=AssertionError("No execution allowed"))
        self.h = h = object.__new__(s.make_handler(app))
        h.held = {}
        h.sse = lambda obj: True
        h.open_sse = lambda state: None
        self.requests = []

        def send(method, route, data, headers):
            self.assertEqual((method, route), ("POST", "/api/chat"))
            self.requests.append(json.loads(data))

        def receive():
            body = dict(message={"role": "assistant", "content": "안녕하세요."}, done=True,
                        done_reason="stop", eval_count=4, prompt_eval_count=42, prompt_eval_duration=12000000)
            response = io.BytesIO((json.dumps(body) + "\n").encode())
            response.status = 200
            return response
        app.upstream_conn = lambda: Mock(sock=None, request=send, getresponse=receive)

    def ask(self, text, cid=None):
        self.requests.clear()
        self.h.extra_log = {}
        self.h.chat_go((None, {"id": "demo"}), {"text": text, "conv_id": cid})
        self.assertEqual(self.h.extra_log["result"], "done")
        self.assertTrue(self.requests)
        self.app.hub.run.assert_not_called()
        body = self.requests[0]
        names = {t["function"]["name"] for t in body.get("tools", [])}
        self.assertEqual(self.h.extra_log["tools_sent"], len(self.requests[-1].get("tools", [])))
        return names

    def test_actual_greeting(self):
        self.assertFalse(self.ask("차선우, 안녕. 한 문장으로만 대답해."))
        self.app.hub.builtin_client.assert_not_called()
        self.assertNotIn("tools", self.requests[0])
        self.assertNotIn(s.TOOL_NOTE, str(self.requests[0]["messages"]))
        self.assertEqual(self.h.extra_log["prompt_eval_ms"], 12)

    def test_conversation(self):
        for text in ["오늘 기분이 어때?", "너무 힘들어", "클링이랑 크롬도 연결해놨는데 미치겠네",
                     "클링이랑 크롬도 연결해놨어", "클링이 뭐야?", "영상 광고 후킹 문구 써줘", "도구 없이 구글 검색 원리만 설명해"]:
            with self.subTest(text=text):
                self.assertFalse(self.ask(text))

    def test_chrome_and_kling_separate(self):
        self.assertIn("browser_open", self.ask("크롬으로 네이버 열어줘"))
        self.assertEqual({c.args[0] for c in self.app.hub.builtin_client.call_args_list}, {"browser_hands"})
        self.app.hub.builtin_client.reset_mock()
        names = self.ask("클링으로 영상 만들어줘")
        self.assertIn("text_to_video", names)
        self.assertFalse(names & {"browser_open", "comfy_video", "model_slot", "web_search", "pc_run"})
        self.assertFalse(self.ask("고마워"))
        self.assertIn("browser_open", self.ask("크롬에서 주문 내역 확인해줘"))
        self.assertTrue(self.app.v5_needs_card(dict(row=None, group="kling", fn="text_to_video")))

    def test_navigation_and_edit(self):
        names = self.ask("크롬에서 클링 열어줘")
        self.assertIn("browser_open", names)
        self.assertNotIn("text_to_video", names)
        self.assertIn("comfy_image", self.ask("이 프롬프트로 이미지 만들어줘"))
        names = self.ask("영상 편집해줘")
        self.assertIn("media_edit", names)
        self.assertNotIn("comfy_video", names)

    def test_disabled_tools_stay_off(self):
        self.disabled.update({"browser_hands", "kling"})
        self.assertNotIn("browser_open", self.ask("크롬 열어줘"))
        self.assertNotIn("text_to_video", self.ask("클링으로 영상 만들어줘"))

    def test_search(self):
        self.assertEqual(self.ask("오늘 서울 날씨 검색해줘"), {"web_search", "fetch_url"})

    def test_image_and_video(self):
        names = self.ask("제품 사진 한 장 그려줘")
        self.assertIn("comfy_image", names)
        self.assertFalse(names & {"text_to_image", "browser_open", "pc_run"})
        self.assertIn("comfy_video", self.ask("로컬에서 짧은 영상 만들어줘"))

    def test_combined_request(self):
        names = self.ask("서울 날씨 검색하고 결과를 파일로 저장해줘")
        self.assertTrue({"web_search", "pc_write_file"} <= names)
        self.assertNotIn("text_to_video", names)

    def test_task_then_chat_same_room(self):
        cid = self.h.create_conv("routing")
        self.assertIn("browser_open", self.ask("크롬으로 네이버 열어줘", cid))
        self.assertFalse(self.ask("오늘 기분 어때?", cid))
        self.assertFalse(self.ask("안녕", cid))
        self.assertFalse(self.ask("그래 오늘도 고마워", cid))

    def test_chat_preserves_connection_files(self):
        folder = Path(self.app.connectors_dir)
        folder.mkdir(exist_ok=True)
        marker = folder / "routing-test.json"
        marker.write_text("untouched")
        prior = [tuple(x) for x in self.app.db.q("SELECT * FROM tool_settings")]
        self.ask("안녕")
        self.assertEqual(marker.read_text(), "untouched")
        self.assertEqual(prior, [tuple(x) for x in self.app.db.q("SELECT * FROM tool_settings")])

    def test_mid_message(self):
        item = dict(id=10, text="크롬으로 쇼핑몰 열어줘")
        with patch.object(self.app.says, "take_now", side_effect=[[item], []]), patch.object(self.app.says, "settle"):
            self.assertIn("browser_open", self.ask("안녕"))

    def test_followup(self):
        before = {"groups": {"browser_hands"}, "task": False}
        self.assertIn("browser_hands", s.tool_fit.request_groups({}, "계속해줘", before))
        self.assertFalse(s.tool_fit.request_groups({}, "안녕", before))
        self.assertIn("comfy_image", s.tool_fit.request_groups({}, "노란 가방", before, force_image=True))
        self.assertIn("media_edit", s.tool_fit.request_groups({}, "응", before, required={"media_edit"}))
        self.assertNotIn("kling", s.tool_fit.request_groups({}, "클링 쓰지 마", before, blocked={"kling"}))

    def test_custom(self):
        sp = dict(group="my_tools", label="장부 도우미", mcp_name="ledger", words=["정산"])
        self.assertTrue(s.tool_fit.custom_match("ledger", sp, "장부 도우미 불러줘", set()))
        self.assertTrue(s.tool_fit.custom_match("ledger", sp, "정산 실행해줘", set()))
        self.assertFalse(s.tool_fit.custom_match("ledger", sp, "안녕", set()))
