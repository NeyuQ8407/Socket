# LAN Chat & File Sharing

Ứng dụng chat và gửi file ngang hàng (P2P) trong mạng LAN. Mỗi máy vừa lắng nghe kết nối TCP vừa có thể chủ động kết nối đến máy khác. Các máy tìm nhau bằng UDP broadcast, không cần máy chủ trung tâm.

**GUI và CLI dùng chung giao thức TCP.** Bạn có thể chat và gửi file giữa hai cửa sổ GUI, hai terminal CLI hoặc một GUI và một CLI. Nên dùng cùng phiên bản mã nguồn trên cả hai máy.

[Báo cáo đồ án](Socket.pdf) · [Phân tích gói tin Wireshark](UDP_Handshaking.pdf)

## 1. Cài đặt

Dùng Python 3.9 trở lên. Mở terminal tại thư mục dự án. Nếu chưa có mã nguồn, chạy các lệnh sau.

```bash
git clone https://github.com/NeyuQ8407/Socket.git
cd Socket
```

**CLI** chạy được với thư viện chuẩn của Python. Có thể cài thêm `prompt_toolkit` để giữ dòng đang gõ khi có tin nhắn đến trong terminal tương tác.

```bash
python -m pip install prompt_toolkit
```

**GUI** cần Tkinter, CustomTkinter và Pillow.

```bash
python -m pip install customtkinter pillow
```

Trên Ubuntu hoặc Debian, nếu thiếu Tkinter, chạy `sudo apt install python3-tk`. Nếu hệ thống dùng lệnh `python3`, thay `python` bằng `python3` trong các ví dụ.

Hai máy cần liên lạc trực tiếp qua TCP và nhận được UDP broadcast của nhau. Trên Windows, nếu tường lửa hỏi quyền cho Python, chỉ cho phép trên mạng riêng mà bạn tin cậy. Dùng mạng ảo hoặc cùng Wi-Fi chưa chắc đã đủ nếu mạng chặn broadcast hoặc cách ly các thiết bị.

## 2. Chạy thử GUI với CLI

Mở hai terminal trên cùng máy hoặc chạy mỗi lệnh trên một máy trong cùng mạng LAN.

**Máy A hoặc terminal 1** chạy GUI.

```bash
python lan.py
```

Nhập tên `Alice` và chọn avatar. GUI thử chọn ngẫu nhiên một cổng TCP từ 10000 đến 20000. Nếu không thể dùng cổng đó, GUI để hệ điều hành cấp một cổng trống.

**Máy B hoặc terminal 2** chạy CLI.

```bash
python tcp_chat.py Bob 5002
```

1. Chờ một chu kỳ phát hiện peer, khoảng 3 giây. Trên CLI, gõ `/list` để tìm Alice. Nếu danh sách còn trống, gõ lại `/list` sau vài giây.
2. Trên CLI, gõ `/chat Alice`, sau đó nhập một tin nhắn. Trên GUI, chọn Bob ở thanh bên và trả lời.
3. Trên CLI, gõ `/send README.md`. Trên GUI, bấm nút tải xuống để nhận hoặc nút **×** để từ chối. Thử gửi ngược lại bằng nút đính kèm trên GUI. **CLI tự động nhận file** vào `Downloads/` cạnh `tcp_chat.py`.
4. Gõ `/leave` để đóng kết nối chat hiện tại. Bob vẫn có mặt trong danh sách online. Gõ `/quit` để thoát ứng dụng và gửi UDP `BYE`.

### Các lệnh CLI

Cú pháp khởi động là `python tcp_chat.py [tên] [cổng_tcp]`. Tên mặc định là `User`, cổng mặc định là `5001`. Khi chạy nhiều phiên trên cùng máy, chọn các cổng TCP khác nhau. Hai máy khác nhau có thể dùng cùng số cổng.

| Lệnh | Tác dụng |
|---|---|
| `/list` | Cập nhật danh sách, hiển thị số thứ tự, tên, IP, cổng TCP và trạng thái |
| `/chat Alice` hoặc `/chat 1` | Chọn peer theo tên hoặc số trong lần `/list` gần nhất và hiện tin chưa đọc |
| `/status away` hoặc `/status online` | Đổi trạng thái và phát `HELLO` ngay |
| Văn bản không bắt đầu bằng `/` | Gửi tin cho peer đang chọn |
| `/send README.md` | Gửi file cho peer đang chọn. Dùng đường dẫn tương đối hoặc tuyệt đối, không bọc trong dấu nháy |
| `/leave` | Đóng kết nối chat hiện tại |
| `/help` | Xem các lệnh |
| `/quit` | Dừng TCP và UDP rồi thoát |

### Khác biệt giữa hai giao diện

| Chức năng | GUI | CLI |
|---|---|---|
| Tin nhắn và file | Gửi và nhận | Gửi và nhận |
| Tin chưa đọc | Hiển thị trên thanh bên | Thông báo số tin và hiện nội dung khi mở chat |
| Trích dẫn, cảm xúc, báo đang gõ | Hỗ trợ khi hai bên dùng GUI | Chỉ hiện nội dung tin nhắn |
| Nhận file | Chấp nhận hoặc từ chối trong 120 giây | Tự động chấp nhận |
| Tiến độ truyền file | Thanh tiến độ và nút hủy | In tiến độ ra terminal |
| Hồ sơ | Đổi tên, trạng thái và avatar | Đổi trạng thái bằng `/status` |

## 3. Tổ chức mã nguồn

Đặt ba module ứng dụng trong cùng thư mục.

| File | Vai trò |
|---|---|
| [lan.py](lan.py) | Giao diện CustomTkinter. Khởi động TCP trước rồi dùng cổng thực tế để khởi động UDP. Nhận sự kiện từ cả hai qua `gui_queue` |
| [tcp_chat.py](tcp_chat.py) | Lớp `TcpPeer` xử lý TCP chung. `NetworkManager` kế thừa `TcpPeer` và dùng hàng đợi gửi cho GUI. CLI dùng `TcpPeer` trực tiếp |
| [udp_peer.py](udp_peer.py) | Phát và nhận thông báo UDP, quản lý danh sách online và kiểm tra timeout cho cả GUI và CLI |
| [test_tcp_chat.py](test_tcp_chat.py) | Kiểm thử TCP trên địa chỉ loopback, dùng thư mục tải xuống tạm riêng cho bài kiểm thử |
| [avt.jpg](avt.jpg) | Ảnh để GUI cắt thành bốn avatar. Nếu thiếu ảnh, GUI dùng avatar mặc định |

### UDP phát hiện peer

UDP dùng cổng `9999`. Mỗi peer được nhận diện bằng cặp **IP nguồn và cổng TCP được quảng bá**. Nhờ đó nhiều phiên trên cùng máy có thể phân biệt nhau.

- Mỗi 3 giây, ứng dụng phát `HELLO|tên|cổng_TCP|trạng_thái|avatar_index`. Khi đổi hồ sơ, ứng dụng phát lại ngay.
- Khi nhận `HELLO`, module UDP cập nhật thời điểm `last_seen` và phát sự kiện `peer_heartbeat`. Cờ `is_new` cho biết peer vừa xuất hiện trong danh sách.
- Khi thoát bình thường, ứng dụng gửi `BYE|tên|cổng_TCP`. Bên nhận xóa peer đang online và phát `peer_offline`.
- Cứ 2 giây, `check_timeouts()` kiểm tra danh sách. Nếu quá 10 giây chưa nhận `HELLO`, module UDP xóa peer và phát cùng sự kiện `peer_offline`. Vì vậy khi mất mạng, peer thường biến mất sau khoảng 10–12 giây tính từ `HELLO` cuối.

GUI nhận sự kiện qua `gui_queue.put`, CLI nhận qua `console_event`. Chỉ module UDP theo dõi thời gian hết hạn của peer.

### TCP chat

Kết nối chat được mở bằng `HI|tên|cổng_TCP|` và được tái sử dụng cho nhiều tin nhắn. TCP `BYE|` đóng cuộc chat, còn UDP `BYE` thông báo rời mạng.

| Khung dữ liệu | Nội dung |
|---|---|
| `MSG` | Văn bản UTF-8, ví dụ `MSG\|5\|Hello` |
| `META` | JSON mà GUI gửi ngay trước `MSG` để mang tên người gửi, mã tin, thời gian và trích dẫn |
| `EVENT` | JSON cho các sự kiện `typing`, `stop_typing` và `reaction` |

Ba loại trên dùng cấu trúc `loại|số_byte|dữ_liệu`. Độ dài tính theo byte, tối đa 16 MiB cho phần dữ liệu mỗi khung. `recv_field()` đọc từng trường tiêu đề đến dấu `|`, còn `recv_exact()` đọc đủ số byte đã khai báo kể cả khi TCP chia một tin thành nhiều lần nhận.

### TCP truyền file

Mỗi file dùng một kết nối TCP riêng, nên hai bên vẫn có thể chat trong lúc truyền.

1. Bên gửi gửi tiêu đề `FILE|tên_file|kích_thước_byte|cổng_TCP|người_gửi|` rồi chờ phản hồi. GUI có tối đa 120 giây để quyết định. Bên gửi đặt thời gian chờ phản hồi là 125 giây.
2. Nếu bên nhận trả `DECLINE|`, việc truyền dừng lại. Sau `ACCEPT|`, bên gửi truyền dữ liệu nhị phân trực tiếp, mỗi lần đọc tối đa 64 KiB.
3. Bên nhận ghi vào `Downloads/tên_file.part`. Nếu tên đã tồn tại hoặc đang được nhận, ứng dụng chọn tên có hậu tố như `_1`, `_2`.
4. Khi nhận đủ số byte, bên nhận đổi tên file tạm thành tên cuối và trả `DONE|`. Bên gửi chỉ báo hoàn tất sau khi nhận xác nhận này.
5. Khi hủy hoặc mất kết nối trong lúc truyền, bên nhận cố gắng xóa file dở dang. Kết nối chat hoạt động độc lập với kết nối file.

## 4. Kiểm thử

### Kiểm thử TCP tự động

```bash
python -m unittest -v test_tcp_chat
```

Sáu bài kiểm thử bao gồm chat hai chiều và kết nối lại, sự kiện GUI, truyền file 10 MiB và file rỗng, trùng tên, từ chối, hủy và ngắt kết nối giữa chừng. Bộ kiểm thử dùng socket TCP thật trên `127.0.0.1`. Việc phát hiện peer qua UDP và thao tác trên cửa sổ GUI cần kiểm tra riêng.

### Kiểm tra thủ công

| Tình huống | Cách kiểm tra | Kết quả mong đợi |
|---|---|---|
| GUI và CLI | Làm theo mục 2 | Hai bên chat và gửi file được theo cả hai chiều |
| Hai CLI | Chạy `python tcp_chat.py Alice 5001` và `python tcp_chat.py Bob 5002`. Alice gõ `/status away`, Bob gõ lại `/list` | Trạng thái của Alice là `Away` |
| Hai GUI | Mở hai phiên `python lan.py`, thử gõ, trả lời tin và thả cảm xúc | Bên kia thấy các sự kiện tương ứng |
| Từ chối và hủy | Gửi file đến GUI, từ chối lần đầu. Gửi lại file lớn, chấp nhận rồi hủy khi đang tải | Không có file hoàn chỉnh mới, file `.part` được dọn khi xử lý hủy |
| Thoát và mất mạng | Thử `/quit`, sau đó chạy lại và ngắt mạng máy gửi | Peer biến mất khi nhận UDP `BYE` hoặc sau khi hết thời gian chờ `HELLO` |

### Kiểm tra toàn vẹn file

Trên Windows, tạo file thử 10 MiB ở máy gửi rồi gửi qua ứng dụng.

```powershell
fsutil file createnew test.bin 10485760
certutil -hashfile test.bin SHA256
```

Trên máy nhận, chạy lệnh sau từ thư mục dự án. Thay tên nếu ứng dụng đã thêm hậu tố.

```powershell
certutil -hashfile Downloads\test.bin SHA256
```

So sánh hai mã SHA-256. Trên Linux có thể dùng `sha256sum`, trên macOS dùng `shasum -a 256`.

### Quan sát bằng Wireshark

- Dùng `udp.port == 9999` để xem `HELLO` và `BYE`.
- Dùng `tcp.port == 5002` nếu kết nối được mở đến Bob ở cổng 5002. Thay bằng cổng lắng nghe của bên nhận kết nối khi đổi chiều.
- Chọn card mạng LAN hoặc Wi-Fi đang sử dụng. Khi kiểm tra kết nối qua `127.0.0.1`, chọn giao diện loopback.

## 5. Xử lý sự cố

| Triệu chứng | Cách kiểm tra |
|---|---|
| `/list` trống hoặc GUI không thấy peer | Chờ vài giây, kiểm tra UDP 9999, mạng con, tường lửa và chế độ cách ly thiết bị trên Wi-Fi |
| Thấy peer nhưng không chat hoặc gửi file được | Kiểm tra cổng TCP được quảng bá, quyền nhận kết nối của Python trên máy đích và phiên bản mã nguồn hai bên |
| CLI báo cổng đã được dùng | Chọn cổng khác, ví dụ `python tcp_chat.py Alice 5010` |
| CLI báo không tìm thấy người dùng | Gõ lại `/list`, sau đó dùng số thứ tự mới nhất với `/chat` |
| CLI báo file không tồn tại | Kiểm tra đường dẫn tính từ thư mục đang chạy lệnh. Với tên chứa khoảng trắng, nhập cả đường dẫn sau `/send` mà không thêm dấu nháy |
| Thiếu `udp_peer`, `customtkinter` hoặc `PIL` | Kiểm tra các module nằm cùng thư mục và cài thư viện bằng đúng trình Python ở mục 1 |

## 6. Giới hạn hiện tại

- Khi GUI chủ động mở chat với CLI, tin trả lời từ CLI có thể mang tên người gửi dạng `IP:cổng` trong phần trích dẫn. CLI gửi `MSG` không kèm `META`, nên GUI dùng tên đã lưu trên kết nối.
- Trạng thái online dựa trên UDP. Nếu mất các gói `HELLO` đủ lâu, peer có thể biến mất khỏi danh sách dù kết nối TCP vẫn hoạt động.
- Ứng dụng chưa xác thực peer hay mã hóa nội dung truyền. CLI tự nhận file và ứng dụng không đặt giới hạn dung lượng file. Chỉ nên chạy trong mạng tin cậy và kiểm tra dung lượng trống trước khi nhận.
- `DONE|` xác nhận bên nhận đã lưu đủ số byte. Ứng dụng chưa tự so sánh mã băm của hai bản.
