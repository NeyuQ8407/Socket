# LAN Chat & File Sharing

Ứng dụng chat và chia sẻ tệp tin ngang hàng (peer-to-peer) trong mạng LAN/Wi-Fi.
Các máy tự phát hiện nhau qua UDP broadcast, sau đó chat và gửi file trực tiếp qua TCP.
Không cần máy chủ trung tâm.

Báo cáo và minh chứng: [Báo cáo đồ án](Socket.pdf) · [Phân tích gói tin Wireshark](UDP_Handshaking.pdf).

Dự án gồm ba file Python, phải đặt cùng một thư mục:

| File | Vai trò |
|---|---|
| `udp_peer.py` | Phát hiện peer qua UDP broadcast (cổng 9999): HELLO/BYE, timeout, báo sự kiện `peer_heartbeat` / `peer_offline` |
| `tcp_chat.py` | Chat và truyền file qua TCP. GUI và CLI dùng chung lớp `TcpPeer`. `NetworkManager` chuyển sự kiện TCP cho GUI. Chứa cả CLI |
| `lan.py` | Giao diện đồ họa (CustomTkinter) |

## 1. Yêu cầu hệ thống

- Python 3.9 trở lên
- Hệ điều hành: Windows, Linux hoặc macOS
- Các máy phải nằm trong cùng một mạng LAN hoặc Wi-Fi (hoặc cùng mạng ảo như Hamachi/Radmin VPN)
- CLI dùng `prompt_toolkit` để giữ dòng đang nhập. GUI dùng CustomTkinter và Pillow (xem mục 2).

## 2. Cài đặt

Tải hoặc clone mã nguồn, rồi mở terminal tại thư mục chứa các file `.py`:

```bash
git clone https://github.com/NeyuQ8407/Socket.git
cd Socket
```

Cài thư viện để CLI giữ dòng đang gõ khi tin nhắn đến. Nếu thiếu thư viện này, CLI dùng chế độ nhập cơ bản.

~~~bash
python -m pip install prompt_toolkit
~~~

Chạy GUI: cài thư viện giao diện.

```bash
pip install customtkinter pillow
```

Trên Linux, nếu gặp lỗi thiếu Tk, cài gói hệ thống tương ứng, ví dụ `sudo apt install python3-tk`.

GUI tự vẽ logo và dùng avatar mặc định khi không có ảnh avatar riêng.

### Tường lửa

Lần đầu chạy trên Windows, hộp thoại Windows Security sẽ hỏi quyền cho Python. Chọn **Allow access** cho cả mạng Private và Public. Nếu không cho phép, gói broadcast UDP từ máy khác sẽ bị chặn và danh sách peer sẽ trống.

## 3. Chạy ứng dụng

Có hai chế độ. Chúng **không tương thích với nhau**: một instance CLI không thể chat với một instance GUI, dù cả hai đều thấy nhau trong danh sách. Hai bên phải cùng chế độ.

### Chế độ CLI (dòng lệnh)

```bash
python tcp_chat.py <tên> <cổng_tcp>
```

Ví dụ:

```bash
python tcp_chat.py Alice 5001
python tcp_chat.py Bob 5002
```

Mỗi instance cần một cổng TCP khác nhau. Nếu cổng đã bị chiếm, chương trình sẽ báo lỗi và bạn phải chọn cổng khác.

Các lệnh trong CLI:

| Lệnh | Tác dụng |
|---|---|
| `/list` | Xem số thứ tự, tên, IP, cổng TCP và trạng thái |
| `/status online` hoặc `/status away` | Đổi trạng thái và phát HELLO ngay |
| `/chat <tên hoặc số>` | Mở chat với một người |
| `<nội dung>` | Gửi tin nhắn cho người đang chat |
| `/send <đường_dẫn_file>` | Gửi file cho người đang chat |
| `/leave` | Đóng cuộc chat hiện tại |
| `/help` | Xem danh sách lệnh |
| `/quit` | Thoát chương trình |

Tệp nhận được lưu trong thư mục `Downloads/` nằm cạnh `tcp_chat.py`.

### Chế độ GUI

```bash
python lan.py
```

Nhập tên hiển thị và chọn avatar ở màn hình đăng nhập. Cổng TCP được chọn ngẫu nhiên trong khoảng 10000–20000, nên có thể chạy nhiều instance trên cùng một máy.

Các thao tác chính:

- Chọn một người trong sidebar để mở cuộc trò chuyện
- Gõ tin nhắn và gửi; bên kia thấy trạng thái "đang gõ"
- Nút đính kèm để gửi file; bên nhận bấm để chấp nhận hoặc từ chối
- Thanh tiến độ hiển thị khi đang truyền; có thể hủy giữa chừng
- Hồ sơ (tên, trạng thái, avatar) có thể đổi bất cứ lúc nào, các máy khác cập nhật ngay

Tệp nhận được lưu trong thư mục `Downloads/` cạnh `tcp_chat.py`. Tệp đang nhận dở được lưu tạm trong thư mục tạm của hệ điều hành (`lan_messenger_staging`) và tự dọn khi hủy.

## 4. Kiểm thử

### 4.1 Kiểm thử trên một máy

Mở hai terminal ở thư mục dự án:

```bash
# Terminal 1
python tcp_chat.py Alice 5001

# Terminal 2
python tcp_chat.py Bob 5002
```

Trên Bob, gõ `/list`. Sau khoảng 3 giây phải thấy Alice trong danh sách. Tiếp theo:

1. Alice gõ `/status away`. Bob kiểm tra trạng thái Away trong danh sách rồi mở chat. Bob gõ `/chat Alice`, rồi gõ một tin nhắn. Alice nhận thông báo tin chưa đọc nếu chưa chọn Bob.
2. Alice gõ `/chat Bob` để xem lại tin chưa đọc và trả lời. Thử gửi khi bên kia đang gõ để kiểm tra bản nháp.
3. Bob gõ `/send <một file nhỏ>`. Alice phải thấy thông báo nhận file và file xuất hiện trong `Downloads/`.
4. Bob gõ `/leave`, rồi `/quit`. Alice phải thấy Bob biến mất khỏi `/list` gần như ngay lập tức (nhờ gói BYE).

Ghi chú: nếu hai instance chạy trên cùng một máy, chúng vẫn thấy nhau vì khác cổng TCP. Chương trình lọc gói dội ngược của chính mình dựa trên cặp IP và cổng nên không cần cấu hình thêm.

### 4.2 Kiểm thử trên hai máy (LAN hoặc Wi-Fi)

1. Đảm bảo hai máy cùng mạng. Trên Wi-Fi công cộng hoặc một số Wi-Fi trường học, tính năng cách ly client có thể chặn hai máy thấy nhau. Khi đó hãy dùng điểm phát Wi-Fi từ điện thoại.
2. Máy A chạy `python tcp_chat.py Alice 5001`, máy B chạy `python tcp_chat.py Bob 5002`.
3. Kiểm tra `/list` như mục 4.1.
4. Nếu `/list` trống, xem mục 5 (Xử lý sự cố).

### 4.3 Kiểm thử GUI

Chạy `python lan.py` trên hai instance (hai terminal hoặc hai máy). Đăng nhập với hai tên khác nhau và kiểm tra:

- Hai bên thấy nhau trong sidebar và nhận được thông báo khi có người mới.
- Gửi tin hai chiều; tin đến khi người nhận đang ở cuộc chat khác được đánh dấu chưa đọc.
- Gửi file, chấp nhận ở phía nhận, theo dõi thanh tiến độ.
- Hủy giữa chừng: không còn file `.part` trong thư mục tạm.
- Từ chối: file không được lưu.
- Đóng một instance: instance còn lại thấy nó offline sau khoảng 10 giây, hoặc biến mất ngay nếu thoát bình thường.

### 4.4 Kiểm tra toàn vẹn file

Tạo file 10 MB để thử (Windows):

```bash
fsutil file createnew test.bin 10485760
```

Gửi file này sang instance khác, rồi so sánh mã băm SHA-256 của hai bản:

```bash
certutil -hashfile test.bin SHA256
certutil -hashfile Downloads\test.bin SHA256
```

Hai dòng mã băm phải giống hệt nhau. Trên Linux/macOS dùng `sha256sum` thay thế.

### 4.5 Bắt gói tin bằng Wireshark (tùy chọn)

- Bộ lọc `udp.port == 9999` để xem HELLO định kỳ mỗi 3 giây và BYE khi thoát.
- Bộ lọc `tcp.port == <cổng>` để xem bắt tay TCP ba bước và dữ liệu.
- Với test trên một máy, chọn **Npcap Loopback Adapter** (cần cài Npcap với tùy chọn hỗ trợ loopback).
- Với test trên hai máy, chọn đúng card mạng đang có IP trong dải LAN (`ipconfig` để kiểm tra).

## 5. Xử lý sự cố

| Triệu chứng | Nguyên nhân thường gặp | Cách khắc phục |
|---|---|---|
| `/list` không thấy ai | Tường lửa chặn UDP 9999; máy khác không cùng mạng; Wi-Fi cách ly client | Cho phép Python trong tường lửa; kiểm tra cùng subnet bằng `ipconfig`; đổi sang mạng khác |
| `Address already in use` khi khởi động CLI | Cổng TCP đã bị chương trình khác dùng | Chọn cổng khác trong tham số thứ hai |
| `ModuleNotFoundError: udp_peer` | Thiếu `udp_peer.py` hoặc chạy sai thư mục | Đặt đủ các file cùng một thư mục, chạy lệnh từ thư mục đó |
| `ModuleNotFoundError: customtkinter` | Chưa cài thư viện GUI | `pip install customtkinter pillow` |
| Chat CLI không nhận được tin từ GUI | Hai chế độ không tương thích | Dùng cùng một chế độ cho cả hai bên |
| Gửi file báo lỗi giữa chừng | Mạng bị ngắt; máy nhận đóng chương trình | Gửi lại; file dở dang không được lưu vào `Downloads/` |
| Có IP lạ (ví dụ `26.x.x.x`) trong danh sách | Đang dùng mạng ảo (Hamachi, Radmin VPN) | Bình thường; hai máy cùng mạng ảo vẫn thấy nhau |

### Giao thức TCP dùng chung

GUI và CLI có thể chat và gửi file cho nhau. UDP vẫn dùng để tìm peer.

- Chat mở bằng `HI|tên|cổng|`, gửi nhiều tin `MSG|số_byte|nội_dung_UTF8` trên cùng kết nối và đóng bằng `BYE|` hoặc đóng socket.
- GUI gửi thêm `META|số_byte|JSON` ngay trước MSG để giữ mã tin, thời gian, tên và trích dẫn. `EVENT|số_byte|JSON` mang trạng thái gõ và cảm xúc. CLI chỉ hiển thị nội dung chat.
- Mỗi file dùng một kết nối riêng. Sau `FILE|tên_file|kích_thước|cổng|người_gửi|`, bên gửi chờ `ACCEPT|` hoặc `DECLINE|`. GUI chờ tối đa 120 giây để người dùng quyết định. CLI tự nhận vào `Downloads/`.
- Sau khi được chấp nhận, bên gửi truyền đúng số byte nhị phân đã khai báo. Bên nhận đổi tên file `.part` và trả `DONE|`. Hủy bằng cách đóng kết nối file.

## 6. Giới hạn đã biết
- Không giới hạn kích thước file nhận được.
- Chỉ hoạt động trong một mạng LAN/Wi-Fi hoặc mạng ảo; không hỗ trợ kết nối qua Internet.
- Dùng cùng phiên bản trên cả hai máy vì giao thức đã thay đổi.
- Bản CLI không tự dò cổng: cổng mặc định là 5001 và cổng được chọn phải còn trống.
