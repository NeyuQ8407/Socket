# tcp_chat.py
# Module TCP Chat & File P2P dùng chung cho giao diện GUI (lan.py) và chế độ CLI:
#   - GUI: import NetworkManager từ tcp_chat (kết hợp udp_peer để tìm peer qua UDP)
#   - CLI: python tcp_chat.py <tên> <tcp_port>   (ví dụ: python tcp_chat.py Tai 9107)

import base64
from datetime import datetime
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import time
import uuid

from udp_peer import (
    broadcast_now,
    get_online_peers,
    start_discovery,
    stop_discovery,
    stop_event,
    update_profile as udp_update_profile,
)

BUF = 65536
SHOW_PROGRESS_STEP = 10     # in tiến độ mỗi 10%
DOWNLOADS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Downloads")
STAGING_DIR = os.path.join(tempfile.gettempdir(), "lan_messenger_staging")
os.makedirs(DOWNLOADS_DIR, exist_ok=True)


def format_size(size_in_bytes):
    if size_in_bytes < 1024:
        return f"{size_in_bytes} B"
    if size_in_bytes < 1024 * 1024:
        return f"{size_in_bytes / 1024:.1f} KB"
    if size_in_bytes < 1024 * 1024 * 1024:
        return f"{size_in_bytes / (1024 * 1024):.1f} MB"
    return f"{size_in_bytes / (1024 * 1024 * 1024):.1f} GB"


def safe_filename(filename):
    """Chỉ giữ tên file hợp lệ, tránh path traversal từ peer."""
    return os.path.basename(filename or "").strip() or "file"


def unique_save_path(directory, filename):
    clean_name = safe_filename(filename)
    base_name, ext = os.path.splitext(clean_name)
    save_path = os.path.join(directory, clean_name)
    counter = 1
    while os.path.exists(save_path) or os.path.exists(save_path + ".part"):
        save_path = os.path.join(directory, f"{base_name}_{counter}{ext}")
        counter += 1
    return save_path


# =============================================================================
# 1. NETWORK MANAGER DÙNG CHUNG CHO GUI (lan.py)
# =============================================================================
class NetworkManager:
    """Quản lý kết nối P2P: UDP Discovery (qua udp_peer) + TCP JSON Lines & File P2P."""

    def __init__(self, username, tcp_port, avatar_index, gui_queue):
        self.username = username
        self.tcp_port = tcp_port
        self.avatar_index = avatar_index
        self.status = "Online"
        self.gui_queue = gui_queue
        self.running = True

        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.tcp_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        for port_candidate in [self.tcp_port] + list(range(10000, 20000)):
            try:
                self.tcp_socket.bind(('', port_candidate))
                self.tcp_port = port_candidate
                break
            except OSError:
                continue
        self.tcp_socket.listen(10)
        self.tcp_socket.settimeout(1.0)

        self._transfer_lock = threading.RLock()
        self.incoming_files = {}
        self.staged_files = {}
        self.cancelled_transfers = set()
        self.outgoing_files = {}

    def start(self):
        start_discovery(
            self.username,
            self.tcp_port,
            status=self.status,
            avatar_index=self.avatar_index,
            on_heartbeat=self._on_udp_heartbeat,
            on_bye=self._on_udp_bye,
        )
        threading.Thread(target=self.tcp_acceptor, daemon=True, name="TCP-Acceptor").start()

    def _on_udp_heartbeat(self, peer_info):
        if self.running:
            self.gui_queue.put({"action": "peer_heartbeat", **peer_info})

    def _on_udp_bye(self, ip, port, username):
        if self.running:
            self.gui_queue.put({
                "action": "peer_offline",
                "ip": ip,
                "port": port,
                "username": username,
            })

    def update_profile(self, new_username, new_status, new_avatar_index):
        self.username = new_username
        self.status = new_status
        self.avatar_index = new_avatar_index
        udp_update_profile(username=new_username, status=new_status, avatar_index=new_avatar_index)

    def broadcast_now(self):
        broadcast_now()

    def tcp_acceptor(self):
        while self.running:
            try:
                conn, addr = self.tcp_socket.accept()
                conn.settimeout(None)
                threading.Thread(
                    target=self.handle_tcp_connection,
                    args=(conn, addr),
                    daemon=True,
                ).start()
            except socket.timeout:
                continue
            except OSError:
                if not self.running:
                    break

    def handle_tcp_connection(self, conn, addr):
        transfers = set()
        try:
            self._read_packets(conn, addr, transfers)
        finally:
            with self._transfer_lock:
                for file_id in transfers:
                    if file_id in self.incoming_files:
                        self._fail_transfer(file_id, "Mất kết nối khi đang nhận tệp.")

    def _fail_transfer(self, file_id, reason):
        self._cleanup_incoming_file(file_id, mark_cancelled=True)
        self.gui_queue.put({"action": "file_cancelled", "file_id": file_id, "reason": reason})

    def _read_packets(self, conn, addr, transfers):
        buffer = b""
        with conn:
            while self.running:
                try:
                    chunk = conn.recv(BUF)
                    if not chunk:
                        break
                    buffer += chunk
                    while b'\n' in buffer:
                        line, buffer = buffer.split(b'\n', 1)
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            packet = json.loads(line.decode("utf-8"))
                            kind = packet.get("type")
                            if kind in ("file_meta", "file_data"):
                                file_id = packet["file_id"]
                                if kind == "file_data" or packet.get("auto_stream"):
                                    transfers.add(file_id)
                                    conn.settimeout(30)
                            self.process_packet(packet, addr)
                        except Exception as json_err:
                            print(f"Lỗi giải mã JSON packet: {json_err}")
                except OSError:
                    break

    def process_packet(self, packet, addr):
        pkt_type = packet.get("type")
        sender = packet.get("sender", "Bạn bè")
        sender_port = packet.get("sender_port", 0)
        peer_id = f"{addr[0]}:{sender_port}" if sender_port else addr[0]
        base = {"peer_ip": addr[0], "peer_port": sender_port, "peer_id": peer_id, "sender": sender}

        if pkt_type == "text":
            self.gui_queue.put({
                **base,
                "action": "receive_msg",
                "msg_id": packet.get("msg_id", str(uuid.uuid4())),
                "content": packet.get("content", ""),
                "reply_to": packet.get("reply_to"),
                "timestamp": packet.get("timestamp", datetime.now().strftime("%H:%M")),
                "reactions": packet.get("reactions", {}),
            })

        elif pkt_type == "typing":
            self.gui_queue.put({**base, "action": "receive_typing"})

        elif pkt_type == "stop_typing":
            self.gui_queue.put({**base, "action": "receive_stop_typing"})

        elif pkt_type == "reaction":
            self.gui_queue.put({
                **base,
                "action": "receive_reaction",
                "msg_id": packet.get("msg_id"),
                "emoji": packet.get("emoji"),
            })

        elif pkt_type == "file_meta":
            file_id = packet.get("file_id")
            clean_name = safe_filename(packet.get("filename"))
            filesize = packet.get("filesize", 0)
            auto_stream = packet.get("auto_stream", False)

            if auto_stream:
                try:
                    os.makedirs(STAGING_DIR, exist_ok=True)
                    tmp_path = os.path.join(STAGING_DIR, f"{file_id}.part")
                    fp = open(tmp_path, "wb")
                    with self._transfer_lock:
                        self.incoming_files[file_id] = {
                            "file": fp,
                            "tmp_path": tmp_path,
                            "path": None,
                            "filename": clean_name,
                            "received": 0,
                            "size": filesize,
                            "auto_stream": True,
                            "user_accepted": False,
                        }
                except OSError as e:
                    self.gui_queue.put({
                        "action": "file_cancelled",
                        "file_id": file_id,
                        "reason": f"Không thể nhận file tạm: {e}",
                    })
                    return

            self.gui_queue.put({
                **base,
                "action": "file_incoming_request",
                "file_id": file_id,
                "filename": clean_name,
                "filesize": filesize,
                "auto_stream": auto_stream,
            })

        elif pkt_type == "file_accept":
            self.gui_queue.put({
                "action": "file_accepted_by_peer",
                "file_id": packet.get("file_id"),
                "peer_ip": addr[0],
                "peer_port": sender_port,
            })

        elif pkt_type == "file_cancel":
            file_id = packet.get("file_id")
            self._cleanup_incoming_file(file_id, mark_cancelled=True)
            self.gui_queue.put({
                "action": "file_cancelled",
                "file_id": file_id,
                "reason": packet.get("reason", "Đối phương đã hủy chuyển file."),
            })

        elif pkt_type == "file_data":
            with self._transfer_lock:
                self._receive_file_chunk(packet)

    def _receive_file_chunk(self, packet):
        file_id = packet.get("file_id")
        if file_id in self.cancelled_transfers or file_id not in self.incoming_files:
            return
        entry = self.incoming_files[file_id]

        chunk_b64 = packet.get("chunk", "")
        is_done = packet.get("done", False)

        try:
            if chunk_b64:
                raw_data = base64.b64decode(chunk_b64, validate=True)
                entry["file"].write(raw_data)
                entry["received"] += len(raw_data)

            filesize = entry["size"]
            received = entry["received"]
            progress = min(1.0, received / filesize) if filesize > 0 else 1.0

            if received > filesize or (is_done and received != filesize):
                self._fail_transfer(file_id, f"Sai kích thước tệp ({received}/{filesize} byte).")
                return

            if received == filesize:
                entry["file"].close()
                if entry.get("auto_stream") and not entry.get("user_accepted"):
                    with self._transfer_lock:
                        self.incoming_files.pop(file_id, None)
                        self.staged_files[file_id] = {
                            "tmp_path": entry["tmp_path"],
                            "filename": entry["filename"],
                            "size": filesize,
                        }
                else:
                    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
                    final_path = entry["path"] or unique_save_path(DOWNLOADS_DIR, entry.get("filename"))
                    shutil.move(entry["tmp_path"], final_path)
                    with self._transfer_lock:
                        self.incoming_files.pop(file_id, None)
                    self.gui_queue.put({
                        "action": "file_progress_update",
                        "file_id": file_id,
                        "progress": 1.0,
                        "status": "Đã tải xuống",
                        "is_complete": True,
                        "filepath": final_path,
                    })
            elif not entry.get("auto_stream") or entry.get("user_accepted"):
                now = time.time()
                if now - entry.get("last_update", 0) > 0.05:
                    entry["last_update"] = now
                    self.gui_queue.put({
                        "action": "file_progress_update",
                        "file_id": file_id,
                        "progress": progress,
                        "status": f"Đang tải {int(progress * 100)}% ({format_size(received)}/{format_size(filesize)})",
                        "is_complete": False,
                    })
        except (OSError, ValueError) as e:
            self._cleanup_incoming_file(file_id, mark_cancelled=True)
            self.gui_queue.put({
                "action": "file_cancelled",
                "file_id": file_id,
                "reason": f"Lỗi ghi file: {e}",
            })

    def _cleanup_incoming_file(self, file_id, mark_cancelled=False):
        with self._transfer_lock:
            if mark_cancelled:
                self.cancelled_transfers.add(file_id)
            entry = self.incoming_files.pop(file_id, None)
            staged = self.staged_files.pop(file_id, None)
        if entry:
            try:
                entry["file"].close()
            except OSError:
                pass
            path = entry.get("tmp_path")
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass
        if staged:
            path = staged.get("tmp_path")
            if path and os.path.exists(path):
                try:
                    os.remove(path)
                except OSError:
                    pass

    def send_tcp_packet(self, target_ip, target_port, packet_dict):
        payload = dict(packet_dict)
        payload["sender_port"] = self.tcp_port
        payload["sender"] = self.username

        def task():
            try:
                line = json.dumps(payload, ensure_ascii=False) + "\n"
                with socket.create_connection((target_ip, target_port), timeout=6) as s:
                    s.sendall(line.encode('utf-8'))
            except OSError as error:
                self.gui_queue.put({"action": "send_error", "reason": str(error)})

        threading.Thread(target=task, daemon=True).start()

    def accept_incoming_file(self, file_id, filename, filesize, sender_ip, sender_port):
        os.makedirs(DOWNLOADS_DIR, exist_ok=True)
        with self._transfer_lock:
            staged = self.staged_files.pop(file_id, None)
            if file_id in self.cancelled_transfers:
                return
            in_flight = self.incoming_files.get(file_id)
            if in_flight and in_flight.get("auto_stream"):
                in_flight["user_accepted"] = True
                in_flight["path"] = unique_save_path(DOWNLOADS_DIR, filename)
                received = in_flight["received"]
                total = in_flight["size"]
                progress = min(1.0, received / total) if total > 0 else 0.0
                self.gui_queue.put({
                    "action": "file_progress_update",
                    "file_id": file_id,
                    "progress": progress,
                    "status": f"Đang tải {int(progress * 100)}% ({format_size(received)}/{format_size(total)})",
                    "is_complete": False,
                })
                return

        if staged:
            try:
                save_path = unique_save_path(DOWNLOADS_DIR, staged.get("filename") or filename)
                shutil.move(staged["tmp_path"], save_path)
                self.gui_queue.put({
                    "action": "file_progress_update",
                    "file_id": file_id,
                    "progress": 1.0,
                    "status": "Đã tải xuống",
                    "is_complete": True,
                    "filepath": save_path,
                })
            except OSError as e:
                self.gui_queue.put({
                    "action": "file_cancelled",
                    "file_id": file_id,
                    "reason": f"Không thể lưu file: {e}",
                })
            return

        save_path = unique_save_path(DOWNLOADS_DIR, filename)
        tmp_path = save_path + ".part"
        try:
            fp = open(tmp_path, "wb")
            with self._transfer_lock:
                self.incoming_files[file_id] = {
                    "file": fp,
                    "tmp_path": tmp_path,
                    "path": save_path,
                    "filename": safe_filename(filename),
                    "received": 0,
                    "size": filesize,
                    "auto_stream": False,
                    "user_accepted": True,
                }
            self.send_tcp_packet(sender_ip, sender_port, {"type": "file_accept", "file_id": file_id})
        except OSError as e:
            self.gui_queue.put({
                "action": "file_cancelled",
                "file_id": file_id,
                "reason": f"Không thể tạo file lưu: {e}",
            })

    def decline_incoming_file(self, file_id, sender_ip, sender_port):
        self._cleanup_incoming_file(file_id, mark_cancelled=True)
        self.send_tcp_packet(sender_ip, sender_port, {
            "type": "file_cancel",
            "file_id": file_id,
            "reason": "Người nhận đã từ chối nhận file.",
        })

    def cancel_transfer(self, file_id, target_ip=None, target_port=None):
        self._cleanup_incoming_file(file_id, mark_cancelled=True)
        if target_ip and target_port:
            self.send_tcp_packet(target_ip, target_port, {
                "type": "file_cancel",
                "file_id": file_id,
                "reason": "Người dùng đã hủy truyền file.",
            })

    def send_file_stream(self, file_id, filepath, target_ip, target_port,
                         filename=None, include_meta=False):
        """Đọc file, chia chunk 32KB, Base64 và stream qua TCP (kèm file_meta nếu auto-stream)."""
        def task():
            if not os.path.exists(filepath):
                self.gui_queue.put({
                    "action": "file_cancelled",
                    "file_id": file_id,
                    "reason": "Tệp tin không tồn tại!",
                })
                return

            filesize = os.path.getsize(filepath)
            sent = 0
            last_update = 0
            try:
                with socket.create_connection((target_ip, target_port), timeout=10) as s:
                    if include_meta:
                        meta_pkt = {
                            "type": "file_meta",
                            "file_id": file_id,
                            "filename": safe_filename(filename or os.path.basename(filepath)),
                            "filesize": filesize,
                            "auto_stream": True,
                            "sender": self.username,
                            "sender_port": self.tcp_port,
                        }
                        s.sendall((json.dumps(meta_pkt, ensure_ascii=False) + "\n").encode('utf-8'))

                    with open(filepath, "rb") as f:
                        while self.running:
                            with self._transfer_lock:
                                is_cancelled = file_id in self.cancelled_transfers
                            if is_cancelled:
                                s.sendall((json.dumps({
                                    "type": "file_cancel",
                                    "file_id": file_id,
                                    "sender": self.username,
                                    "sender_port": self.tcp_port,
                                    "reason": "Người gửi đã hủy",
                                }) + "\n").encode('utf-8'))
                                break

                            chunk = f.read(32768)
                            if not chunk:
                                s.sendall((json.dumps({
                                    "type": "file_data",
                                    "file_id": file_id,
                                    "chunk": "",
                                    "done": True,
                                    "sender": self.username,
                                    "sender_port": self.tcp_port,
                                }) + "\n").encode('utf-8'))
                                self.gui_queue.put({
                                    "action": "file_progress_update",
                                    "file_id": file_id,
                                    "progress": 1.0,
                                    "status": "Đã gửi",
                                    "is_complete": True,
                                })
                                break

                            sent += len(chunk)
                            is_done = (sent >= filesize)
                            s.sendall((json.dumps({
                                "type": "file_data",
                                "file_id": file_id,
                                "chunk": base64.b64encode(chunk).decode('ascii'),
                                "done": is_done,
                                "sender": self.username,
                                "sender_port": self.tcp_port,
                            }) + "\n").encode('utf-8'))

                            now = time.time()
                            if is_done or (now - last_update > 0.05):
                                last_update = now
                                progress = min(1.0, sent / filesize) if filesize > 0 else 1.0
                                self.gui_queue.put({
                                    "action": "file_progress_update",
                                    "file_id": file_id,
                                    "progress": progress,
                                    "status": (
                                        "Đã gửi" if is_done else
                                        f"Đang gửi {int(progress * 100)}% ({format_size(sent)}/{format_size(filesize)})"
                                    ),
                                    "is_complete": is_done,
                                })

                            if is_done:
                                break
                            time.sleep(0.005)
            except OSError as e:
                self.gui_queue.put({
                    "action": "file_cancelled",
                    "file_id": file_id,
                    "reason": f"Lỗi gửi file: {e}",
                })

        threading.Thread(target=task, daemon=True, name="FileSenderStream").start()

    def stop(self):
        self.running = False
        stop_discovery()
        with self._transfer_lock:
            all_ids = list(set(self.incoming_files.keys()) | set(self.staged_files.keys()))
        for file_id in all_ids:
            self._cleanup_incoming_file(file_id, mark_cancelled=False)
        try:
            self.tcp_socket.close()
        except OSError:
            pass


# =============================================================================
# 2. CHẾ ĐỘ CLI ĐỘC LẬP (GIỮ NGUYÊN TƯƠNG THÍCH)
# =============================================================================
peers = {}                  # key (ip, tcp_port) -> Connection
peers_lock = threading.Lock()
current = None              # Connection đang chat
unread = {}                 # (ip, tcp_port) -> danh sách tin chưa đọc
known_peers = {}
last_list = []              # kết quả /list gần nhất, để chọn theo số
my_name = None
my_port = None

print_lock = threading.Lock()


def say(msg):
    with print_lock:
        print(msg)


class Connection:
    def __init__(self, sock, key, name):
        self.sock = sock
        self.key = key              # (ip, tcp_port) khớp với UDP
        self.name = name
        self.send_lock = threading.Lock()


# ---------- Đọc / ghi an toàn trên TCP stream ----------

def recv_exact(sock, n):
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(min(BUF, n - len(buf)))
        if not chunk:
            raise ConnectionError("peer đã đóng kết nối")
        buf.extend(chunk)
    return bytes(buf)


def recv_field(sock):
    """Đọc từng byte đến dấu '|' (dùng cho header)."""
    buf = bytearray()
    while True:
        b = sock.recv(1)
        if not b:
            raise ConnectionError("peer đã đóng kết nối")
        if b == b"|":
            return buf.decode("utf-8")
        buf.extend(b)


def send_raw(conn, data):
    with conn.send_lock:
        conn.sock.sendall(data)


# ---------- Quản lý kết nối ----------

def drop(conn, notify=False):
    global current
    with peers_lock:
        if peers.get(conn.key) is conn:
            del peers[conn.key]
        if current is conn:
            current = None
    try:
        conn.sock.close()
    except OSError:
        pass
    if notify:
        say(f"[*] {conn.name} đã ngắt kết nối")


def on_heartbeat(peer):
    key = (peer["ip"], peer["port"])
    with peers_lock:
        new_peer = key not in known_peers
        known_peers[key] = peer["username"]
    if new_peer:
        say(f"[*] {peer['username']} ({key[0]}:{key[1]}) đã trực tuyến")


def on_offline(ip, port, username=None):
    with peers_lock:
        if username is None and any(
            (peer["ip"], peer["tcp_port"]) == (ip, port) for peer in get_online_peers()
        ):
            return
        name = known_peers.pop((ip, port), None)
    if name is not None:
        say(f"[*] {name} ({ip}:{port}) đã ngoại tuyến")


def active_chat():
    with peers_lock:
        return current


def on_message(conn, text):
    with peers_lock:
        if current is not None and current.key == conn.key:
            say(f"[{conn.name}] {text}")
        else:
            messages = unread.setdefault(conn.key, [])
            messages.append(text)
            say(f"[*] Tin mới từ {conn.name} ({len(messages)} chưa đọc)")


def receiver(conn):
    """Một thread cho mỗi kết nối chat: nhận MSG / BYE."""
    try:
        while not stop_event.is_set():
            kind = recv_field(conn.sock)
            if kind == "MSG":
                length = int(recv_field(conn.sock))
                text = recv_exact(conn.sock, length).decode("utf-8", "replace")
                on_message(conn, text)
            elif kind == "BYE":
                break
            else:
                raise ValueError(f"gói không hợp lệ: {kind}")
    except (OSError, ValueError):
        pass
    finally:
        drop(conn, notify=True)


# ---------- Nhận file ----------

def recv_file(sock):
    name = safe_filename(recv_field(sock))
    size = int(recv_field(sock))
    os.makedirs(DOWNLOADS_DIR, exist_ok=True)
    final = unique_save_path(DOWNLOADS_DIR, name)
    tmp = final + ".part"
    say(f"[*] Nhận {name} ({size} bytes)...")
    try:
        with open(tmp, "wb") as f:
            got, last = 0, -SHOW_PROGRESS_STEP
            while got < size:
                chunk = sock.recv(min(BUF, size - got))
                if not chunk:
                    raise ConnectionError("truyền file bị gián đoạn")
                f.write(chunk)
                got += len(chunk)
                pct = got * 100 // size if size else 100
                if pct >= last + SHOW_PROGRESS_STEP or got == size:
                    say(f"    {name}: {pct}%")
                    last = pct
        os.replace(tmp, final)
        say(f"[*] Đã lưu {final}")
    except (OSError, ValueError) as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        say(f"[!] Lỗi nhận file {name}: {e}")


# ---------- Server TCP ----------

def handle_incoming(sock, addr):
    try:
        sock.settimeout(5)
        kind = recv_field(sock)

        if kind == "HI":                    # kết nối chat
            name = recv_field(sock)
            port = int(recv_field(sock))
            sock.settimeout(None)
            conn = Connection(sock, (addr[0], port), name)
            with peers_lock:
                peers[conn.key] = conn
            say(f"[*] {name} đã kết nối chat với bạn")
            receiver(conn)

        elif kind == "FILE":                # kết nối truyền file riêng
            sock.settimeout(30)
            try:
                recv_file(sock)
            finally:
                sock.close()

        else:
            sock.close()
    except (OSError, ValueError):
        try:
            sock.close()
        except OSError:
            pass


def start_server(port):
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(5)
    srv.settimeout(1.0)

    def loop():
        while not stop_event.is_set():
            try:
                sock, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=handle_incoming, args=(sock, addr),
                             daemon=True).start()
        srv.close()

    threading.Thread(target=loop, daemon=True).start()
    say(f"[*] Đang nghe TCP trên port {port}")


# ---------- Phía gửi ----------

def open_chat(peer):
    key = (peer["ip"], peer["tcp_port"])
    with peers_lock:
        if key in peers:
            return peers[key]

    sock = socket.create_connection(key, timeout=3)
    sock.settimeout(None)
    conn = Connection(sock, key, peer["username"])
    send_raw(conn, f"HI|{my_name}|{my_port}|".encode("utf-8"))
    with peers_lock:
        peers[key] = conn
    threading.Thread(target=receiver, args=(conn,), daemon=True).start()
    return conn


def send_msg(conn, text):
    data = text.encode("utf-8")
    send_raw(conn, f"MSG|{len(data)}|".encode("utf-8") + data)


def send_file(peer_key, path):
    name = os.path.basename(path)
    size = os.path.getsize(path)
    try:
        with socket.create_connection(peer_key, timeout=5) as s:
            s.settimeout(30)
            s.sendall(f"FILE|{name}|{size}|".encode("utf-8"))
            with open(path, "rb") as f:
                sent, last = 0, -SHOW_PROGRESS_STEP
                while chunk := f.read(BUF):
                    s.sendall(chunk)
                    sent += len(chunk)
                    pct = sent * 100 // size if size else 100
                    if pct >= last + SHOW_PROGRESS_STEP or sent == size:
                        say(f"    gửi {name}: {pct}%")
                        last = pct
        say(f"[*] Đã gửi {name} xong")
    except OSError as e:
        say(f"[!] Gửi file {name} lỗi: {e}")


# ---------- Lệnh người dùng ----------

def resolve(arg):
    if arg.isdigit():
        i = int(arg) - 1
        return last_list[i] if 0 <= i < len(last_list) else None
    for p in last_list:
        if p["username"] == arg:
            return p
    return None


def cmd_list():
    global last_list
    last_list = sorted(get_online_peers(), key=lambda p: p["username"].lower())
    if not last_list:
        say("(chưa có ai online)")
    for i, p in enumerate(last_list, 1):
        say(f"{i}. {p['username']} ({p['ip']}:{p['tcp_port']})  {p['status']}")


def cmd_chat(arg):
    global current
    if not arg:
        say("Dùng: /chat <tên|số>")
        return
    p = resolve(arg)
    if p is None and not arg.isdigit():
        cmd_list()
        p = resolve(arg)
    if p is None:
        say("[!] Không tìm thấy người này. Gõ /list trước.")
        return
    try:
        conn = open_chat(p)
    except OSError as e:
        say(f"[!] Không kết nối được {p['username']}: {e}")
        return
    with peers_lock:
        if peers.get(conn.key) is not conn:
            say("[!] Kết nối đã đóng. Hãy thử lại.")
            return
        current = conn
        say(f"[*] Đã kết nối {conn.name} ({conn.key[0]}:{conn.key[1]})")
        for text in unread.pop(conn.key, []):
            say(f"[{conn.name}] {text}")


def cmd_leave():
    conn = active_chat()
    if conn is None:
        say("Bạn chưa chat với ai.")
        return
    try:
        send_raw(conn, b"BYE|")
    except OSError:
        pass
    drop(conn)
    say(f"[*] Đã đóng chat với {conn.name}")


def cmd_send(arg):
    conn = active_chat()
    if conn is None:
        say("Hãy /chat với ai đó trước khi gửi file.")
        return
    if not arg or not os.path.isfile(arg):
        say("[!] File không tồn tại.")
        return
    threading.Thread(target=send_file, args=(conn.key, arg),
                     daemon=True).start()


def cmd_help():
    say("/list                  xem người online\n"
        "/status <online|away>  đổi trạng thái\n"
        "/chat <tên|số>         mở chat\n"
        "/send <file>           gửi file cho người đang chat\n"
        "/leave                 đóng chat hiện tại\n"
        "/help                  xem lệnh\n"
        "/quit                  thoát\n"
        "<nội dung>             gửi tin nhắn cho người đang chat")


def cmd_quit():
    with peers_lock:
        conns = list(peers.values())
    for conn in conns:
        try:
            send_raw(conn, b"BYE|")
        except OSError:
            pass
        drop(conn)
    stop_discovery()


def handle_line(line):
    if not line:
        return True
    if not line.startswith("/"):
        conn = active_chat()
        if conn is None:
            say("Chưa chat với ai. Dùng /chat <tên|số>")
            return True
        try:
            send_msg(conn, line)
        except OSError as e:
            say(f"[!] Gửi thất bại: {e}")
            drop(conn, notify=True)
        return True

    parts = line.split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd == "/list":
        cmd_list()
    elif cmd == "/status":
        status = arg.strip().capitalize()
        if status in ("Online", "Away"):
            udp_update_profile(status=status)
            say(f"[*] Trạng thái: {status}")
        else:
            say("Dùng: /status <online|away>")
    elif cmd == "/chat":
        cmd_chat(arg)
    elif cmd == "/leave":
        cmd_leave()
    elif cmd == "/send":
        cmd_send(arg)
    elif cmd == "/help":
        cmd_help()
    elif cmd == "/quit":
        cmd_quit()
        return False
    else:
        say("Lệnh không hợp lệ. Gõ /help để xem.")
    return True


def run_console(read_line):
    while True:
        try:
            line = read_line("> ").strip()
        except (EOFError, KeyboardInterrupt):
            line = "/quit"
        if not handle_line(line):
            break


def main():
    global my_name, my_port
    my_name = sys.argv[1] if len(sys.argv) > 1 else "User"
    my_port = int(sys.argv[2]) if len(sys.argv) > 2 else 5001

    start_server(my_port)
    start_discovery(my_name, my_port, on_heartbeat=on_heartbeat,
                    on_bye=on_offline, on_timeout=on_offline)
    say(f"[*] Chạy với tên {my_name}. Gõ /help để xem lệnh.")

    if sys.stdin.isatty() and sys.stdout.isatty():
        try:
            from prompt_toolkit import PromptSession
            from prompt_toolkit.patch_stdout import patch_stdout
        except ImportError:
            say("[!] Cài prompt_toolkit để giữ dòng đang nhập khi có tin đến.")
        else:
            session = PromptSession()
            with patch_stdout():
                run_console(session.prompt)
            return
    run_console(input)


if __name__ == "__main__":
    main()
