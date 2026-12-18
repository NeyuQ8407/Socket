"""Kiểm thử TCP thật trên loopback, không phát UDP ra LAN."""
import queue
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import tcp_chat as chat


def wait_event(events, action, complete=False):
    deadline = time.monotonic() + 5
    while True:
        event = events.get(timeout=max(0, deadline - time.monotonic()))
        if event["action"] == action and (not complete or event.get("is_complete")):
            return event


class SharedTCP(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.downloads = self.root / "Downloads"
        for name, value in (("DOWNLOADS_DIR", str(self.downloads)),
                            ("start_discovery", lambda *args, **kw: None),
                            ("stop_discovery", lambda: None)):
            mock = patch.object(chat, name, value)
            mock.start()
            self.addCleanup(mock.stop)
        self.gui_events = queue.Queue()
        self.gui = chat.NetworkManager("An", 0, 0, self.gui_events)
        self.gui.start()
        self.addCleanup(self.gui.stop)
        self.cli_events = queue.Queue()
        self.cli = chat.TcpPeer("Bình", 0, self.cli_events.put, auto_accept=True)
        self.cli.start_server()
        self.addCleanup(self.cli.stop)
        self.a = ("127.0.0.1", self.gui.tcp_port)
        self.b = ("127.0.0.1", self.cli.tcp_port)

    def test_chat(self):
        text = "Xin chào | bạn\n🙂"
        for i in range(3):
            self.gui.send_tcp_packet(*self.b, dict(type="text", content=text, msg_id=str(i)))
            event = wait_event(self.cli_events, "receive_msg")
            self.assertEqual((event["content"], event["msg_id"]), (text, str(i)))
        self.assertEqual(len(self.cli.connections), 1)
        conn = self.cli.open_chat(dict(ip=self.a[0], tcp_port=self.a[1], username="An"))
        chat.send_msg(conn, text)
        self.assertEqual(wait_event(self.gui_events, "receive_msg")["content"], text)
        chat.send_raw(conn, b"BYE|")
        wait_event(self.gui_events, "disconnected")
        self.gui.send_tcp_packet(*self.b, dict(type="text", content="new"))
        self.assertEqual(wait_event(self.cli_events, "receive_msg")["content"], "new")

    def test_gui_events(self):
        other = chat.NetworkManager("Chi", 0, 0, queue.Queue())
        other.start()
        self.addCleanup(other.stop)
        reply = {"sender": "Chi", "content": "abc"}
        for kind in ("typing", "text", "reaction", "stop_typing"):
            other.send_tcp_packet(*self.a, dict(type=kind, msg_id="1", content="ok",
                                                reply_to=reply, emoji="👍"))
        wait_event(self.gui_events, "receive_typing")
        self.assertEqual(wait_event(self.gui_events, "receive_msg")["reply_to"], reply)
        self.assertEqual(wait_event(self.gui_events, "receive_reaction")["emoji"], "👍")
        wait_event(self.gui_events, "receive_stop_typing")

    def test_files(self):
        path = self.root / "tài liệu.bin"
        path.write_bytes(bytes(range(256)) * 40960)
        self.cli.send_file(self.a, str(path))
        offer = wait_event(self.gui_events, "file_incoming_request")
        self.assertFalse(self.downloads.exists())
        self.gui.decide_file(offer["file_id"], True)
        result = wait_event(self.gui_events, "file_progress_update", True)
        wait_event(self.cli_events, "file_progress_update", True)
        self.assertEqual(Path(result["filepath"]).read_bytes(), path.read_bytes())
        path.write_bytes(b"")
        self.gui.send_file(self.b, str(path))
        result2 = wait_event(self.cli_events, "file_progress_update", True)
        wait_event(self.gui_events, "file_progress_update", True)
        self.assertNotEqual(result["filepath"], result2["filepath"])
        self.assertEqual(Path(result2["filepath"]).read_bytes(), b"")

    def test_decline_and_cancel(self):
        path = self.root / "test.bin"
        path.write_bytes(b"abc")
        self.cli.send_file(self.a, str(path))
        offer = wait_event(self.gui_events, "file_incoming_request")
        self.gui.decide_file(offer["file_id"], False)
        wait_event(self.cli_events, "file_cancelled")
        self.cli.send_file(self.a, str(path), "cancel")
        wait_event(self.gui_events, "file_incoming_request")
        self.cli.cancel_transfer("cancel")
        wait_event(self.gui_events, "file_cancelled")
        self.assertFalse(self.downloads.exists())

    def test_interrupted_file(self):
        with socket.create_connection(self.b, timeout=3) as sock:
            sock.sendall(b"FILE|test.bin|10|9000|An|")
            self.assertEqual(chat.recv_field(sock), "ACCEPT")
            sock.sendall(b"abc")
        wait_event(self.cli_events, "file_cancelled")
        deadline = time.monotonic() + 2
        while list(self.downloads.iterdir()) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(list(self.downloads.iterdir()), [])

    def test_cancel_during_download(self):
        with socket.create_connection(self.a, timeout=3) as sock:
            sock.sendall(b"FILE|test.bin|10000|9000|An|")
            fid = wait_event(self.gui_events, "file_incoming_request")["file_id"]
            self.gui.decide_file(fid, True)
            self.assertEqual(chat.recv_field(sock), "ACCEPT")
            sock.sendall(b"abc")
            wait_event(self.gui_events, "file_progress_update")
            self.gui.cancel_transfer(fid)
        deadline = time.monotonic() + 2
        while list(self.downloads.iterdir()) and time.monotonic() < deadline:
            time.sleep(0.01)
        self.assertEqual(list(self.downloads.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
