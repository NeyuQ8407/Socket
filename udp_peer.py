import socket
import time
import threading

UDP_PORT = 9999
BROADCAST_IP = '255.255.255.255'
HEARTBEAT_INTERVAL = 3   # gửi HELLO mỗi 3 giây
PEER_TIMEOUT = 10        # 10 giây không có tin -> offline

# Lưu người dùng theo định dạng:
# { ('192.168.1.5', 5001): {'username': 'UserA', 'status': 'Online', 'avatar_index': 0, 'last_seen': 12345.6} }
# Khóa là (ip, tcp_port) để nhiều người cùng IP (test trên 1 máy) không đè nhau
online_peers = {}
peer_lock = threading.Lock()

stop_event = threading.Event()   # dùng để tắt sạch tất cả các thread

_profile_lock = threading.Lock()
_my_profile = {
    'username': 'User',
    'tcp_port': 5001,
    'status': 'Online',
    'avatar_index': 0,
    'udp_port': UDP_PORT,
}
_broadcast_sock = None
_on_heartbeat_cb = None
_on_bye_cb = None
_on_timeout_cb = None


def get_local_ips():
    """Lấy các IP của chính máy này, dùng để bỏ qua gói do mình tự gửi."""
    ips = {'127.0.0.1'}
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ips.add(info[4][0])
    except socket.gaierror:
        pass
    try:
        # connect() với UDP không gửi gói nào, chỉ để hệ điều hành chọn IP đi ra ngoài
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(('8.8.8.8', 80))
        ips.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    return ips


def _sanitize_field(value):
    return str(value).replace('|', ' ')


def _send_udp_packet(sock, payload_bytes, udp_port):
    for target in (BROADCAST_IP, '<broadcast>'):
        try:
            sock.sendto(payload_bytes, (target, udp_port))
            return
        except OSError:
            continue


def broadcast_now():
    """Gửi ngay 1 gói HELLO chứa thông tin hồ sơ hiện tại."""
    with _profile_lock:
        username = _sanitize_field(_my_profile['username'])
        tcp_port = _my_profile['tcp_port']
        status = _sanitize_field(_my_profile['status'])
        avatar_index = _my_profile['avatar_index']
        udp_port = _my_profile['udp_port']
        sock = _broadcast_sock

    msg = f"HELLO|{username}|{tcp_port}|{status}|{avatar_index}".encode('utf-8')
    if sock is not None:
        _send_udp_packet(sock, msg, udp_port)
        return

    tmp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        tmp.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        _send_udp_packet(tmp, msg, udp_port)
    finally:
        tmp.close()


def update_profile(username=None, status=None, avatar_index=None):
    """Cập nhật thông tin hiển thị và quảng bá lại ngay."""
    with _profile_lock:
        if username is not None:
            _my_profile['username'] = username
        if status is not None:
            _my_profile['status'] = status
        if avatar_index is not None:
            _my_profile['avatar_index'] = avatar_index
    broadcast_now()


def start_broadcaster(my_username, my_tcp_port):
    global _broadcast_sock
    if '|' in my_username:
        raise ValueError("Username không được chứa ký tự '|'")

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
    with _profile_lock:
        _broadcast_sock = sock

    while not stop_event.is_set():
        broadcast_now()
        stop_event.wait(HEARTBEAT_INTERVAL)   # thay cho time.sleep, tắt được ngay

    with _profile_lock:
        username = _sanitize_field(_my_profile['username'])
        tcp_port = _my_profile['tcp_port']
        udp_port = _my_profile['udp_port']
        _broadcast_sock = None

    # Thoát thì báo cho mọi người để họ xóa mình khỏi danh sách ngay
    bye = f"BYE|{username}|{tcp_port}".encode('utf-8')
    _send_udp_packet(sock, bye, udp_port)
    sock.close()


def start_listener(my_tcp_port, udp_port=UDP_PORT):
    local_ips = get_local_ips()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, 'SO_REUSEPORT'):       # Linux/macOS: cho phép chạy nhiều bản để test
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        except OSError:
            pass
    try:
        sock.bind(('0.0.0.0', udp_port))
    except OSError as e:
        print(f"[UDP Lỗi bind port {udp_port}] {e}")
        sock.close()
        return
    sock.settimeout(1.0)                       # để vòng lặp kiểm tra được stop_event

    while not stop_event.is_set():
        try:
            data, addr = sock.recvfrom(2048)
        except socket.timeout:
            continue
        except OSError as e:
            if not stop_event.is_set():
                print(f"[UDP Lỗi nhận] {e}")
            break

        try:
            parts = data.decode('utf-8', errors='ignore').split('|')
            if len(parts) < 3:
                continue
            msg_type = parts[0]
            username = parts[1]
            tcp_port = int(parts[2])
            status = parts[3] if len(parts) >= 4 and parts[3] else 'Online'
            avatar_index = (int(parts[4])
                            if len(parts) >= 5 and parts[4].lstrip('-').isdigit()
                            else 0)
        except (UnicodeDecodeError, ValueError):
            continue                           # gói rác -> bỏ qua

        ip = addr[0]

        # Bỏ qua gói do chính mình gửi (broadcast sẽ dội ngược về)
        if ip in local_ips and tcp_port == my_tcp_port:
            continue

        key = (ip, tcp_port)
        if msg_type == "HELLO":
            with peer_lock:
                online_peers[key] = {
                    'username': username,
                    'status': status,
                    'avatar_index': avatar_index,
                    'last_seen': time.monotonic()
                }
            if _on_heartbeat_cb is not None:
                _on_heartbeat_cb({
                    'ip': ip,
                    'port': tcp_port,
                    'username': username,
                    'status': status,
                    'avatar_index': avatar_index,
                    'timestamp': time.time(),
                })
        elif msg_type == "BYE":
            with peer_lock:
                online_peers.pop(key, None)
            if _on_bye_cb is not None:
                _on_bye_cb(ip, tcp_port, username)

    sock.close()


def check_timeouts():
    while not stop_event.wait(2):              # 2 giây kiểm tra 1 lần
        now = time.monotonic()
        with peer_lock:
            expired = [k for k, d in online_peers.items()
                       if now - d['last_seen'] > PEER_TIMEOUT]
            for k in expired:
                del online_peers[k]
        if _on_timeout_cb is not None:
            for key in expired:
                _on_timeout_cb(*key)


def get_online_peers():
    """Trả về BẢN SAO danh sách, để phần UI/TCP đọc an toàn không cần tự khóa.
    Kết quả: [{'username': 'B', 'ip': '192.168.1.5', 'tcp_port': 5002, 'status': 'Online', 'avatar_index': 0}, ...]"""
    with peer_lock:
        return [{
            'username': d['username'],
            'ip': k[0],
            'tcp_port': k[1],
            'status': d.get('status', 'Online'),
            'avatar_index': d.get('avatar_index', 0),
        } for k, d in online_peers.items()]


def start_discovery(my_username, my_tcp_port, status="Online", avatar_index=0,
                    on_heartbeat=None, on_bye=None, udp_port=UDP_PORT, on_timeout=None):
    """Hàm duy nhất mà phần còn lại của chương trình cần gọi."""
    global _on_heartbeat_cb, _on_bye_cb, _on_timeout_cb
    clean_username = _sanitize_field(my_username)
    with _profile_lock:
        _my_profile['username'] = clean_username
        _my_profile['tcp_port'] = my_tcp_port
        _my_profile['status'] = _sanitize_field(status)
        _my_profile['avatar_index'] = avatar_index
        _my_profile['udp_port'] = udp_port

    with peer_lock:
        online_peers.clear()

    _on_heartbeat_cb = on_heartbeat
    _on_bye_cb = on_bye
    _on_timeout_cb = on_timeout

    stop_event.clear()
    for target, args in (
        (start_broadcaster, (clean_username, my_tcp_port)),
        (start_listener, (my_tcp_port, udp_port)),
        (check_timeouts, ()),
    ):
        threading.Thread(target=target, args=args, daemon=True).start()


def stop_discovery():
    stop_event.set()
    time.sleep(0.3)   # chờ broadcaster kịp gửi BYE


if __name__ == "__main__":
    import sys
    name = sys.argv[1] if len(sys.argv) > 1 else "User"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5001

    start_discovery(name, port)
    print(f"[{name}] đang chạy. Ctrl+C để thoát.")
    try:
        while True:
            time.sleep(3)
            print("Online:", get_online_peers())
    except KeyboardInterrupt:
        stop_discovery()
