# Cloud Image Resizer trên AWS

Ứng dụng tạo ba phiên bản JPEG rộng 320, 640 và 1024 px sau khi người dùng tải ảnh lên Amazon S3. Giao diện React nhận URL upload từ HTTP API, upload trực tiếp lên S3, rồi polling trạng thái xử lý của AWS Lambda.

## Nhóm thực hiện và tài liệu

Nhóm 6 triển khai và hoàn thiện hệ thống xử lý ảnh trên AWS.

- [Báo cáo cuối kỳ DOCX](deliverables/bao-cao-nhom-6-aws.docx)
- [Slide thuyết trình PPTX](deliverables/thuyet-trinh-nhom-6-aws.pptx)
- [Ảnh demo](assets/demo)
- [Biểu đồ và dữ liệu CloudWatch](assets/evidence)

Các tệp Word và PowerPoint được đồng bộ từ phiên bản hiện tại trên máy. `deliverables/files.json` ghi tên tệp gốc và SHA-256 để đối chiếu. Hướng dẫn cài đặt, triển khai và kiểm thử nằm bên dưới.

## Demo

Website đang triển khai tại https://d1h42cglav0hjq.cloudfront.net

API đang triển khai tại https://5nsbtgbxck.execute-api.ap-southeast-2.amazonaws.com

Vùng tài nguyên là Sydney, `ap-southeast-2`. Thông tin triển khai cụ thể nằm trong `infrastructure/aws/deployment.json`.

## Cấu trúc mã nguồn

```text
backend/aws/handler.py                 API và hàm resize trên AWS Lambda
backend/aws/requirements.txt           Thư viện Python cho Lambda
frontend/src/                         Giao diện React và polling
infrastructure/aws/template.yaml       Toàn bộ tài nguyên CloudFormation
infrastructure/aws/deploy.ps1          Đóng gói và triển khai lại
infrastructure/aws/start-demo.ps1      Chạy frontend trên laptop
infrastructure/aws/smoke_test.py       Kiểm thử tích hợp
infrastructure/aws/benchmark.py        Đo thời gian với ảnh mẫu
image-test/                           Bộ ảnh dùng kiểm thử
```

## Triển khai và chạy thử

Chuẩn bị Python, Node.js và AWS CLI v2 trên máy triển khai. Đăng nhập AWS bằng profile có quyền tạo các tài nguyên của ứng dụng.

```powershell
aws login --profile cloud-image-resizer --region ap-southeast-2
cd frontend
npm ci
cd ..
./infrastructure/aws/deploy.ps1
python -m pip install Pillow==11.1.0
python infrastructure/aws/smoke_test.py
```

Script triển khai tạo cấu hình `frontend/.env.local`, build frontend và tải các file tĩnh lên S3 phía sau CloudFront. Cách sử dụng đường dẫn AWS CLI được chuẩn bị trên máy hiện tại nằm trong `infrastructure/aws/README.md`.

## Giới hạn và hành vi

Ảnh đầu vào có dung lượng tối đa 10 MiB, tương đương 10.485.760 byte. Giao diện dùng ký hiệu MB cho ngưỡng này. Backend giới hạn thêm 50 triệu pixel để kiểm soát bộ nhớ khi giải mã. Các định dạng được hỗ trợ là JPEG, PNG, WebP và GIF. GIF dùng khung hình đầu tiên. Ảnh trong suốt được ghép nền trắng trước khi xuất JPEG. Ảnh nhỏ cũng được phóng lên chiều rộng đích.

URL upload có hiệu lực 15 phút và yêu cầu ghi object mới. Mỗi lượt upload dùng UUID riêng, kể cả khi tên tệp giống nhau. URL đọc kết quả có hiệu lực một giờ. Người giữ URL có thể sử dụng URL trong thời hạn đó. Các bucket dữ liệu bật Public Access Block.

API demo chưa có đăng nhập người dùng. HTTP API được giới hạn ở 5 request/giây với burst 10. Các chỉ số CloudWatch đếm lượt xử lý ghi log. Nếu một sự kiện được xử lý lặp lại, số lượt ghi nhận có thể lớn hơn số ảnh khác nhau.

Phần monitoring của dự án sử dụng log JSON theo mã xử lý và dashboard CloudWatch theo dõi thành công, thất bại và thời lượng. Số liệu thực nghiệm nằm trong các file kết quả kiểm thử cùng thư mục triển khai.

## Kiểm tra trước khi nộp

Dùng Node.js 24 hoặc Node.js 22.18 trở lên và Python 3.13. Trong thư mục `frontend`, chạy `npm ci`, `npm run lint`, `npm test` và `npm run build`. Bộ kiểm thử HTTP sử dụng máy chủ cục bộ để xác nhận request không có header và response có body bị treo đều kết thúc đúng timeout.

Frontend giới hạn mỗi yêu cầu API 15 giây, upload S3 120 giây và tổng thời gian polling 180 giây (tối đa 90 lượt). Timeout trình duyệt không hủy worker AWS đang chạy. Các hằng số nằm trong `frontend/src/config.ts`.

Sau khi đăng nhập AWS CLI, chạy `python infrastructure/aws/smoke_test.py` để kiểm tra tích hợp. Chạy `python infrastructure/aws/export_monitoring.py` để xuất ba biểu đồ thật bằng API CloudWatch cùng log liên kết job của phiên smoke test mới nhất. Dữ liệu nằm trong `assets/evidence/cloudwatch-evidence.json`; biểu đồ không phải ảnh chụp AWS Console. Log chỉ lưu 7 ngày nên dữ liệu cũ có thể hết hạn.

`benchmark-results.json` lưu chín lượt đo ngày 30/11/2026. Ba file có hai nội dung pixel khác nhau: `test004.jpg` và `Pi7_Tool_test004.jpg` giải mã thành cùng ảnh 1024 × 1024; `test012.jpg` có kích thước 6720 × 4480. Đây không phải thí nghiệm có kiểm soát để suy ra ảnh hưởng riêng của số byte.

Nhóm 6 triển khai và hoàn thiện hệ thống trên AWS, gồm cấu hình hạ tầng, ứng dụng, kiểm thử và monitoring theo mục 5.2.4. Bản mã nguồn nộp không chứa thông tin xác thực. Google Fonts của giao diện không phải dịch vụ backend Google Cloud.

## Chạy frontend với API AWS đã có

Không cần triển khai lại hạ tầng khi chỉ chạy giao diện trên máy mới. Từ thư mục gốc repository, cài thư viện bằng `cd frontend`, `npm ci`, rồi `cd ..`. Tạo cấu hình endpoint từ file deployment hiện có và khởi động:

```powershell
$demoDeployment = Get-Content -Raw infrastructure/aws/deployment.json | ConvertFrom-Json
('VITE_API_BASE_URL=' + $demoDeployment.ApiBaseUrl) | Set-Content -Encoding utf8 frontend/.env.local
./infrastructure/aws/start-demo.ps1
```

Mở http://127.0.0.1:5173. Backend AWS phải còn hoạt động và máy cần Internet; thao tác này không yêu cầu đăng nhập CLI nếu chỉ dùng API demo công khai. Muốn tạo lại hạ tầng thì dùng quy trình deploy ở trên.
