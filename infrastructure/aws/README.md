# Triển khai Cloud Image Resizer trên AWS

Giao diện React tải ảnh trực tiếp lên S3 bằng presigned URL. Sự kiện S3 ObjectCreated kích hoạt Lambda để tạo ba ảnh JPEG rộng 320, 640 và 1024 px. Chiều cao được tính theo tỷ lệ ảnh gốc. HTTP API cấp URL upload và cung cấp trạng thái xử lý cho giao diện.

## Các thành phần

| Thành phần | Chức năng |
| --- | --- |
| API Gateway HTTP API | Nhận yêu cầu cấp URL và kiểm tra trạng thái |
| Lambda API | Tạo URL ký số, đọc metadata và cấp URL đọc ảnh |
| S3 uploads | Lưu ảnh gốc dưới tên có UUID |
| Lambda resize | Đọc ảnh, resize bằng Pillow và ghi metadata |
| S3 results | Lưu ảnh JPEG và metadata |
| CloudWatch Logs | Ghi mã xử lý, trạng thái và thời lượng hàm |
| CloudWatch Dashboard | Theo dõi lượt thành công, thất bại và thời gian xử lý |
| S3 frontend và CloudFront | Cung cấp website HTTPS qua Origin Access Control |

Các bucket có Public Access Block. Website HTTPS được phục vụ bởi CloudFront. URL upload có hiệu lực 15 phút và được ký cùng điều kiện `If-None-Match: *` để chỉ ghi object mới. URL đọc ảnh có hiệu lực một giờ tính từ lúc API trả kết quả. Sau thời hạn đó, gọi lại API trạng thái để lấy URL mới.

Hai tệp cùng tên được lưu theo UUID khác nhau. Metadata chỉ ghi trạng thái `completed` sau khi đã lưu đủ ba ảnh. Ảnh hỏng được ghi `failed`. Lỗi dịch vụ tạm thời được trả về cho cơ chế retry của Lambda.

## Môi trường hiện tại

Project được triển khai ở Sydney, `ap-southeast-2`. Website đang hoạt động tại https://d1h42cglav0hjq.cloudfront.net . Thông tin endpoint, dashboard và tài nguyên nằm trong `deployment.json`. Cấu hình frontend nằm trong `frontend/.env.local` do script triển khai tạo. CloudFront phân phối nội dung ở các điểm biên của dịch vụ.

Phiên AWS CLI dùng profile `cloud-image-resizer`. Lambda sử dụng execution role của dịch vụ để hoạt động sau khi phiên CLI kết thúc.

## Triển khai lại

Chạy các lệnh từ thư mục gốc của repository trong PowerShell. Máy cần Python có pip, Node.js và AWS CLI v2. Cài dependency frontend bằng `npm ci` trong thư mục `frontend` khi chuẩn bị máy mới. Script đóng gói thư viện Python cho Linux và Python 3.13, triển khai stack, build frontend, tải file lên S3 và làm mới cache CloudFront.

```powershell
aws login --profile cloud-image-resizer --region ap-southeast-2
./infrastructure/aws/deploy.ps1
```

Nếu AWS CLI được chuẩn bị qua Codex trên máy hiện tại, truyền đường dẫn sau.

```powershell
$awsExe = Join-Path $env:LOCALAPPDATA 'CodexAwsTools\cli\Amazon\AWSCLIV2\aws.exe'
& $awsExe login --profile cloud-image-resizer --region ap-southeast-2
./infrastructure/aws/deploy.ps1 -AwsExe $awsExe
```

## Chạy giao diện

Máy cần Node.js và các dependency của frontend. Khi chuẩn bị trên máy mới, chạy `npm ci` trong thư mục `frontend` trước khi khởi động.

```powershell
./infrastructure/aws/start-demo.ps1
```

Mở `http://127.0.0.1:5173` để phát triển hoặc diễn thử frontend trên laptop. Website công khai có thể mở trực tiếp bằng URL HTTPS phía trên. Cả hai cách đều gọi cùng backend AWS và cần Internet.

## Kiểm thử hệ thống đã triển khai

Máy chạy kiểm thử cần Python và Pillow.

```powershell
python infrastructure/aws/smoke_test.py
python infrastructure/aws/benchmark.py
```

Script kiểm tra CORS preflight, API health, từ chối MIME không hỗ trợ, từ chối dung lượng khai báo quá 10 MB, kiểm tra mã xử lý, upload đồng thời hai ảnh cùng tên, ảnh PNG trong suốt, ba chiều rộng đầu ra và ảnh JPEG bị hỏng. Kết quả lần chạy gần nhất nằm trong `smoke-results.json`.

Thời gian `end_to_end_seconds` trong script tính từ yêu cầu cấp URL đến khi đã tải và kiểm tra đủ ba ảnh đầu ra, có cả độ trễ polling. Trường `function_duration_ms` tính công đoạn đọc ảnh, resize và lưu ba ảnh trong Lambda, trước lần ghi metadata cuối cùng. Benchmark chạy ba lần cho từng ảnh test004.jpg, test012.jpg và Pi7_Tool_test004.jpg rồi lưu `benchmark-results.json`. Đây là các phép đo riêng của bộ thử tự động.

## Giới hạn của bản demo

Giới hạn đầu vào là 10 MiB và 50 triệu pixel. GIF được xử lý bằng khung hình đầu tiên. API demo cấp URL upload cho người truy cập mà chưa có hệ thống đăng nhập người dùng. HTTP API giới hạn tốc độ ở mức 5 request/giây và burst 10. Log được lưu bảy ngày. Các tài nguyên tiếp tục tồn tại để dùng cho buổi bảo vệ và có mức sử dụng được ghi nhận vào project AWS.

Khi xóa CloudFormation stack, ba bucket ảnh gốc, ảnh kết quả và frontend được giữ lại theo chính sách `Retain`. Bucket gói triển khai được tạo riêng bởi script. Việc dọn toàn bộ dữ liệu cần được thực hiện theo đúng project sau khi nhóm hoàn thành việc sử dụng.
