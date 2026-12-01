# Frontend React cho Cloud Image Resizer

Frontend dùng React, TypeScript và Vite. API backend chạy trên AWS Lambda qua API Gateway. Ảnh được upload trực tiếp lên S3, còn giao diện gọi API trạng thái để lấy kết quả.

## Chạy phát triển

```powershell
npm ci
```

Tạo `.env.local` theo `.env.example` với `VITE_API_BASE_URL` là URL gốc của HTTP API. Script `infrastructure/aws/deploy.ps1` tự tạo file này cho project được triển khai.

```powershell
npm run dev -- --host 127.0.0.1 --port 5173
```

Mở `http://127.0.0.1:5173`. Backend tiếp tục chạy trên AWS khi frontend được chạy cục bộ.

## Kiểm tra và build

```powershell
npm run lint
npm test
npm run build
```

Thư mục `dist` chứa bản website tĩnh. Script triển khai tải thư mục này lên bucket frontend và làm mới cache CloudFront.

## API được sử dụng

| API | Chức năng |
| --- | --- |
| `POST /api/signed-url` | Gửi filename, contentType và fileSize để nhận URL upload cùng các header cần dùng |
| `PUT` tới URL S3 | Upload ảnh cùng Content-Type và If-None-Match |
| `GET /api/status?objectName=...` | Nhận trạng thái processing, completed hoặc failed |

Polling cách nhau khoảng hai giây, tối đa 90 lượt và tổng thời gian chờ 180 giây. Mỗi request API tối đa 15 giây; upload S3 tối đa 120 giây. Bộ kiểm tra HTTP dùng Node.js 24 hoặc 22.18 trở lên. Phần trăm upload lấy từ XMLHttpRequest. Phần trăm trong giai đoạn xử lý là chỉ báo chờ theo số lượt polling. Khi completed, giao diện kiểm tra đủ ba URL kết quả.
