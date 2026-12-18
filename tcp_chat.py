# tcp_chat.py
# Module TCP Chat & File P2P dùng chung cho giao diện GUI (lan.py) và chế độ CLI:
#   - GUI: import NetworkManager từ tcp_chat (kết hợp udp_peer để tìm peer qua UDP)
#   - CLI: python tcp_chat.py <tên> <tcp_port>   (ví dụ: python tcp_chat.py Tai 9107)

import queue
from datetime import datetime
import json
import os
import select
import socket
import sys
import threading
import time
import uuid

from udp_peer import (
    broadcast_now,
    get_online_peers,
    start_discovery,
    stop_discovery,
    update_profile as udp_update_profile,
)

BUF = 65536
MAX_FRAME = 16 * 1024 * 1024
SHOW_PROGRESS_STEP = 10     # in tiến độ mỗi 10%
DOWNLOADS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Downloads")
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
    name = os.path.basename(filename or "").strip(" .")
    if not name or ":" in name or getattr(os.path, "isreserved", lambda _: False)(name):
        return "file"
    return name


def unique_save_path(directory, filename):
    clean_name = safe_filename(filename)
    base_name, ext = os.path.splitext(clean_name)
    save_path = os.path.join(directory, clean_name)
    counter = 1
    while os.path.exists(save_path) or os.path.exists(save_path + ".part"):
        save_path = os.path.join(directory, f"{base_name}_{counter}{ext}")
        counter += 1
    return save_path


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
        if len(buf) >= 4096:
            raise ValueError("Header quá dài")
        buf.extend(b)


def send_raw(conn, data):
    with conn.send_lock:
        conn.sock.sendall(data)



def field(value):
    return str(value).replace("|", "_")


def frame(kind, data):
    if len(data) > MAX_FRAME:
        raise ValueError("Tin nhắn quá dài")
    return f"{kind}|{len(data)}|".encode() + data


def send_msg(conn, text, metadata=None):
    # META và MSG cùng một lần ghi để các luồng không xen giữa hai gói.
    prefix = frame("META", json.dumps(metadata).encode()) if metadata else b""
    send_raw(conn, prefix + frame("MSG", text.encode("utf-8")))


def close_socket(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    sock.close()


class Transfer:
    def __init__(self, sock=None):
        self.sock = sock
        self.decision = threading.Event()
        self.accepted = False
        self.cancelled = False


class TcpPeer:
    """TCP chung cho CLI và GUI. Mỗi peer vừa lắng nghe vừa chủ động kết nối."""

    def __init__(self, username, port, emit, auto_accept=False, fallback=False):
        self.username = username
        self.emit = emit
        self.auto_accept = auto_accept
        self.running = True
        self.lock = threading.RLock()
        self.connect_lock = threading.Lock()
        self.peers = {}
        self.connections = set()
        self.transfers = {}
        self.tcp_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            self.tcp_socket.bind(("", port))
        except OSError:
            if not fallback:
                self.tcp_socket.close()
                raise
            self.tcp_socket.bind(("", 0))
        self.tcp_port = self.tcp_socket.getsockname()[1]
        self.tcp_socket.listen(10)
        self.tcp_socket.settimeout(1)

    def start_server(self):
        def loop():
            while self.running:
                try:
                    sock, addr = self.tcp_socket.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self.handle_incoming, args=(sock, addr), daemon=True).start()
        threading.Thread(target=loop, daemon=True).start()

    def handle_incoming(self, sock, addr):
        with sock:
            try:
                sock.settimeout(5)
                kind = recv_field(sock)
                if kind == "HI":
                    name = recv_field(sock)
                    port = int(recv_field(sock))
                    conn = Connection(sock, (addr[0], port), name)
                    self.register(conn)
                    self.emit(dict(action="connected", sender=name, key=conn.key))
                    self.receiver(conn)
                elif kind == "FILE":
                    self.recv_file(sock, addr[0])
            except (OSError, ValueError):
                return

    def register(self, conn):
        conn.sock.settimeout(None)
        with self.lock:
            if not self.running:
                raise ConnectionError("Đã dừng TCP")
            self.connections.add(conn)
            self.peers.setdefault(conn.key, conn)

    def open_chat(self, peer):
        key = (peer["ip"], peer["tcp_port"])
        with self.connect_lock:
            with self.lock:
                if key in self.peers:
                    return self.peers[key]
            sock = socket.create_connection(key, timeout=3)
            conn = Connection(sock, key, peer["username"])
            try:
                send_raw(conn, f"HI|{field(self.username)}|{self.tcp_port}|".encode())
                self.register(conn)
            except OSError:
                sock.close()
                raise
            threading.Thread(target=self.receiver, args=(conn,), daemon=True).start()
            return conn

    def drop(self, conn):
        with self.lock:
            if conn not in self.connections:
                return
            self.connections.remove(conn)
            if self.peers.get(conn.key) is conn:
                del self.peers[conn.key]
                # Hai bên có thể mở chat cùng lúc.
                for other in self.connections:
                    if other.key == conn.key:
                        self.peers[conn.key] = other
                        break
            if conn.key not in self.peers:
                self.emit(dict(action="disconnected", key=conn.key, sender=conn.name))
        close_socket(conn.sock)

    def receiver(self, conn):
        ip, port = conn.key
        base = dict(peer_ip=ip, peer_port=port, peer_id=f"{ip}:{port}", key=conn.key)
        meta = {}
        try:
            while self.running:
                kind = recv_field(conn.sock)
                if kind == "BYE":
                    break
                if kind not in ("MSG", "META", "EVENT"):
                    raise ValueError("Loại gói không hợp lệ")
                length = int(recv_field(conn.sock))
                if not 0 <= length <= MAX_FRAME:
                    raise ValueError("Kích thước gói không hợp lệ")
                data = recv_exact(conn.sock, length).decode("utf-8")
                if kind == "MSG":
                    self.emit(dict(base, action="receive_msg", content=data,
                                   sender=meta.get("sender", conn.name),
                                   msg_id=meta.get("msg_id", str(uuid.uuid4())),
                                   timestamp=meta.get("timestamp", datetime.now().strftime("%H:%M")),
                                   reply_to=meta.get("reply_to")))
                    meta = {}
                    continue
                packet = json.loads(data)
                if not isinstance(packet, dict):
                    raise ValueError("Sai định dạng dữ liệu")
                if kind == "META":
                    meta = packet
                elif packet.get("type") in ("typing", "stop_typing", "reaction"):
                    self.emit(dict(base, action="receive_" + packet["type"],
                                   sender=packet.get("sender", conn.name),
                                   msg_id=packet.get("msg_id"), emoji=packet.get("emoji")))
        except (OSError, ValueError):
            pass
        finally:
            self.drop(conn)

    def progress(self, fid, name, sending, count, size, path=None):
        complete = path is not None
        percent = count * 100 // size if size else 100
        verb = "Đang gửi" if sending else "Đang tải"
        status = f"{verb} {percent}% ({format_size(count)}/{format_size(size)})"
        if complete:
            status = "Đã gửi hoàn tất" if sending else "Đã tải xuống"
        self.emit(dict(action="file_progress_update", file_id=fid, filename=name,
                       progress=percent / 100, status=status, is_complete=complete,
                       filepath=path or ""))

    def copy_file(self, fid, name, size, read, write, sending):
        count, last = 0, -1
        while count < size:
            chunk = read(min(BUF, size - count))
            if not chunk:
                raise ConnectionError("Truyền file bị gián đoạn")
            write(chunk)
            count += len(chunk)
            pct = count * 100 // size
            if pct > last and pct < 100:
                self.progress(fid, name, sending, count, size)
                last = pct

    def decide_file(self, fid, accept):
        with self.lock:
            transfer = self.transfers.get(fid)
            if transfer:
                transfer.accepted = accept
                transfer.decision.set()

    def cancel_transfer(self, fid):
        with self.lock:
            transfer = self.transfers.get(fid)
            if transfer:
                transfer.cancelled = True
                transfer.decision.set()
                if transfer.sock:
                    close_socket(transfer.sock)

    def recv_file(self, sock, ip):
        name = safe_filename(recv_field(sock))
        size = int(recv_field(sock))
        port = int(recv_field(sock))
        sender = recv_field(sock)
        if size < 0 or not 1 <= port <= 65535:
            raise ValueError("Header file không hợp lệ")
        fid = str(uuid.uuid4())
        transfer = Transfer(sock)
        with self.lock:
            if not self.running:
                return
            self.transfers[fid] = transfer
        tmp = None
        try:
            self.emit(dict(action="file_incoming_request", file_id=fid, filename=name,
                           filesize=size, peer_ip=ip, peer_port=port, sender=sender))
            if not self.auto_accept:
                deadline = time.monotonic() + 120
                while not transfer.decision.wait(0.2):
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Hết thời gian chờ nhận file")
                    if select.select([sock], [], [], 0)[0]:
                        raise ConnectionError("Bên gửi đã ngắt kết nối")
                if not transfer.accepted:
                    if not transfer.cancelled:
                        sock.sendall(b"DECLINE|")
                    return
            sock.settimeout(30)
            os.makedirs(DOWNLOADS_DIR, exist_ok=True)
            with self.lock:
                final = unique_save_path(DOWNLOADS_DIR, name)
                fp = open(final + ".part", "xb")
                tmp = final + ".part"
            with fp:
                sock.sendall(b"ACCEPT|")
                self.copy_file(fid, name, size, sock.recv, fp.write, False)
            with self.lock:
                if transfer.cancelled:
                    return
                os.replace(tmp, final)
                tmp = None
            self.progress(fid, name, False, size, size, final)
            try:
                sock.sendall(b"DONE|")
            except OSError:
                pass  # File đã được lưu, chỉ mất xác nhận về bên gửi.
        except (OSError, ValueError) as exc:
            if not transfer.cancelled:
                self.emit(dict(action="file_cancelled", file_id=fid, reason=str(exc)))
        finally:
            with self.lock:
                self.transfers.pop(fid, None)
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def send_file(self, peer_key, path, fid=None):
        fid = fid or str(uuid.uuid4())
        transfer = Transfer()
        with self.lock:
            self.transfers[fid] = transfer

        def task():
            try:
                name = field(os.path.basename(path))
                with open(path, "rb") as fp, socket.create_connection(peer_key, timeout=5) as sock:
                    with self.lock:
                        if transfer.cancelled:
                            return
                        transfer.sock = sock
                    size = os.fstat(fp.fileno()).st_size
                    sock.settimeout(125)
                    sock.sendall(f"FILE|{name}|{size}|{self.tcp_port}|{field(self.username)}|".encode())
                    if recv_field(sock) != "ACCEPT":
                        raise ConnectionError("Đối phương đã từ chối")
                    sock.settimeout(30)
                    self.copy_file(fid, name, size, fp.read, sock.sendall, True)
                    if recv_field(sock) != "DONE":
                        raise ConnectionError("Chưa xác nhận lưu file")
                    self.progress(fid, name, True, size, size, path)
            except (OSError, ValueError) as exc:
                if not transfer.cancelled:
                    self.emit(dict(action="file_cancelled", file_id=fid, reason=str(exc)))
            finally:
                with self.lock:
                    self.transfers.pop(fid, None)
        threading.Thread(target=task, daemon=True).start()

    def stop(self):
        self.running = False
        self.tcp_socket.close()
        with self.lock:
            conns = list(self.connections)
            pending = list(self.transfers)
        for conn in conns:
            self.drop(conn)
        for fid in pending:
            self.cancel_transfer(fid)


class NetworkManager(TcpPeer):
    """Nối các sự kiện TCP và UDP với hàng đợi của GUI."""

    def __init__(self, username, tcp_port, avatar_index, gui_queue):
        super().__init__(username, tcp_port, gui_queue.put, fallback=True)
        self.avatar_index = avatar_index
        self.status = "Online"
        self.gui_queue = gui_queue
        self.outbox = queue.Queue()

    def start(self):
        start_discovery(
            self.username,
            self.tcp_port,
            status=self.status,
            avatar_index=self.avatar_index,
            on_heartbeat=self._on_udp_heartbeat,
            on_bye=self._on_udp_bye,
        )
        self.start_server()
        threading.Thread(target=self.send_loop, daemon=True).start()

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

    def send_tcp_packet(self, target_ip, target_port, packet_dict):
        self.outbox.put(((target_ip, target_port), packet_dict))

    def send_loop(self):
        # Một hàng đợi giữ đúng thứ tự gõ, gửi tin và dừng gõ.
        while self.running:
            item = self.outbox.get()
            if item is None:
                return
            (ip, port), packet = item
            conn = None
            try:
                name = next((p["username"] for p in get_online_peers()
                             if (p["ip"], p["tcp_port"]) == (ip, port)), ip)
                conn = self.open_chat(dict(ip=ip, tcp_port=port, username=name))
                if packet["type"] == "text":
                    meta = dict(packet, sender=self.username)
                    content = meta.pop("content")
                    send_msg(conn, content, meta)
                else:
                    data = json.dumps(dict(packet, sender=self.username)).encode()
                    send_raw(conn, frame("EVENT", data))
            except (OSError, ValueError) as exc:
                if conn:
                    self.drop(conn)
                self.emit(dict(action="send_error", reason=str(exc)))

    def stop(self):
        self.outbox.put(None)
        super().stop()
        stop_discovery()


# ---------- Giao diện dòng lệnh ----------
tcp = None
peers_lock = threading.Lock()
current = None  # (ip, port) của cuộc trò chuyện đang chọn
unread = {}
known_peers = {}
last_list = []
print_lock = threading.Lock()


def say(msg):
    with print_lock:
        print(msg)


def console_event(event):
    global current
    action = event["action"]
    key = event.get("key")
    if action == "connected":
        say(f"[*] {event['sender']} đã kết nối chat với bạn")
    elif action == "disconnected":
        with peers_lock:
            if current == key:
                current = None
        say(f"[*] {event['sender']} đã ngắt kết nối")
    elif action == "receive_msg":
        with peers_lock:
            if current == key:
                say(f"[{event['sender']}] {event['content']}")
            else:
                messages = unread.setdefault(key, [])
                messages.append(event["content"])
                say(f"[*] Tin mới từ {event['sender']} ({len(messages)} chưa đọc)")
    elif action == "file_incoming_request":
        say(f"[*] Nhận {event['filename']} ({event['filesize']} bytes)...")
    elif action == "file_progress_update":
        if event["is_complete"]:
            say(f"[*] {event['status']}: {event['filepath']}")
        elif round(event["progress"] * 100) % SHOW_PROGRESS_STEP == 0:
            say(f"    {event['filename']}: {event['status']}")
    elif action == "file_cancelled":
        say(f"[!] Hủy truyền file: {event['reason']}")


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
    with tcp.lock, peers_lock:
        return tcp.peers.get(current)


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
        conn = tcp.open_chat(p)
    except OSError as e:
        say(f"[!] Không kết nối được {p['username']}: {e}")
        return
    with tcp.lock, peers_lock:
        if conn.key not in tcp.peers:
            say("[!] Kết nối đã đóng. Hãy thử lại.")
            return
        current = conn.key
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
    tcp.drop(conn)
    say(f"[*] Đã đóng chat với {conn.name}")


def cmd_send(arg):
    conn = active_chat()
    if conn is None:
        say("Hãy /chat với ai đó trước khi gửi file.")
        return
    if not arg or not os.path.isfile(arg):
        say("[!] File không tồn tại.")
        return
    tcp.send_file(conn.key, arg)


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
    tcp.stop()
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
            tcp.drop(conn)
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
    global tcp
    my_name = sys.argv[1] if len(sys.argv) > 1 else "User"
    my_port = int(sys.argv[2]) if len(sys.argv) > 2 else 5001

    tcp = TcpPeer(my_name, my_port, console_event, auto_accept=True)
    tcp.start_server()
    say(f"[*] Đang nghe TCP trên port {tcp.tcp_port}")
    start_discovery(my_name, tcp.tcp_port, on_heartbeat=on_heartbeat,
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
