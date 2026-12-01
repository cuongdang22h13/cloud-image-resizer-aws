"""HTTP upload API and S3-triggered image processing for AWS Lambda."""

import base64
import io
import json
import logging
import os
import re
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import unquote_plus

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError
from PIL import Image, ImageOps, UnidentifiedImageError


logger = logging.getLogger()
logger.setLevel(logging.INFO)
region = os.environ.get("AWS_REGION", "ap-southeast-2")
s3 = boto3.client(
    "s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
    config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
)
UPLOAD_BUCKET = os.environ["UPLOAD_BUCKET"]
RESULT_BUCKET = os.environ["RESULT_BUCKET"]
TARGET_SIZES = (320, 640, 1024)
MAX_FILE_SIZE = 10 * 1024 * 1024
MAX_IMAGE_PIXELS = 50_000_000
ALLOWED_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
OBJECT_PATTERN = re.compile(r"^uploads/([0-9a-f-]{36})/[^/]+$")


def log_event(event, **fields):
    print(json.dumps({"event": event, **fields}, ensure_ascii=False), flush=True)


def response(status, payload):
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": "no-store"},
        "body": json.dumps(payload, ensure_ascii=False),
    }


def create_upload(event):
    body = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        body = base64.b64decode(body).decode("utf-8")
    payload = json.loads(body)
    if not isinstance(payload, dict):
        return response(400, {"error": "Dữ liệu yêu cầu không hợp lệ"})
    content_type = payload.get("contentType", "image/jpeg")
    if not isinstance(content_type, str) or content_type not in ALLOWED_TYPES:
        return response(400, {"error": "Chỉ hỗ trợ JPEG, PNG, WebP và GIF"})
    file_size = payload.get("fileSize")
    if type(file_size) is not int or not 0 < file_size <= MAX_FILE_SIZE:
        return response(400, {"error": "Dung lượng ảnh phải lớn hơn 0 và tối đa 10 MB"})
    filename = payload.get("filename", "image.jpg")
    if not isinstance(filename, str):
        return response(400, {"error": "Tên tệp không hợp lệ"})
    filename = re.sub(r"[^a-zA-Z0-9._-]", "-", filename)[:150] or "image.jpg"
    job_id = str(uuid.uuid4())
    object_name = f"uploads/{job_id}/{filename}"
    upload_url = s3.generate_presigned_url(
        "put_object",
        Params={
            "Bucket": UPLOAD_BUCKET, "Key": object_name, "ContentType": content_type,
            "IfNoneMatch": "*",
        },
        ExpiresIn=900,
        HttpMethod="PUT",
    )
    log_event("upload_url_created", job_id=job_id, object_name=object_name, file_size=file_size)
    return response(200, {
        "uploadUrl": upload_url,
        "uploadHeaders": {"If-None-Match": "*"},
        "objectName": object_name,
        "uploadBucket": UPLOAD_BUCKET,
        "resizedBucket": RESULT_BUCKET,
        "targetSizes": list(TARGET_SIZES),
        "jobId": job_id,
        "metadataPath": f"/api/status?objectName={object_name}",
    })


def get_status(event):
    object_name = (event.get("queryStringParameters") or {}).get("objectName", "")
    match = OBJECT_PATTERN.fullmatch(object_name)
    if not match:
        return response(400, {"error": "Mã xử lý không hợp lệ"})
    job_id = match.group(1)
    try:
        item = s3.get_object(Bucket=RESULT_BUCKET, Key=f"resized/metadata/{job_id}.json")
    except ClientError as exc:
        if exc.response["Error"]["Code"] in {"NoSuchKey", "404"}:
            return response(200, {"status": "processing", "sizes": {}})
        raise
    metadata = json.loads(item["Body"].read())
    if metadata["status"] == "completed":
        metadata["sizes"] = {
            size: s3.generate_presigned_url(
                "get_object", Params={"Bucket": RESULT_BUCKET, "Key": key}, ExpiresIn=3600
            )
            for size, key in metadata.pop("keys").items()
        }
        metadata["linksExpireInSeconds"] = 3600
    return response(200, metadata)


def api_handler(event, context):
    method = event.get("requestContext", {}).get("http", {}).get("method", "")
    path = event.get("rawPath", "")
    try:
        if method == "OPTIONS":
            return response(204, {})
        if method == "GET" and path == "/health":
            return response(200, {"status": "ok", "provider": "aws"})
        if method == "POST" and path == "/api/signed-url":
            return create_upload(event)
        if method == "GET" and path == "/api/status":
            return get_status(event)
        return response(404, {"error": "Không tìm thấy API"})
    except (ValueError, UnicodeError):
        return response(400, {"error": "Dữ liệu yêu cầu không hợp lệ"})
    except Exception:
        logger.exception("API request failed")
        return response(500, {"error": "Lỗi dịch vụ AWS. Vui lòng thử lại."})


def load_image(image_bytes):
    with Image.open(io.BytesIO(image_bytes)) as original:
        if original.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
            raise ValueError("Định dạng dữ liệu ảnh không được hỗ trợ")
        if original.width * original.height > MAX_IMAGE_PIXELS:
            raise ValueError("Ảnh vượt quá giới hạn 50 triệu pixel")
        original.seek(0)
        image = ImageOps.exif_transpose(original)
        if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
            rgba = image.convert("RGBA")
            image = Image.new("RGB", rgba.size, "white")
            image.paste(rgba, mask=rgba.getchannel("A"))
        else:
            image = image.convert("RGB")
        image.load()
        return image


def resize_single(image, width):
    height = max(1, round(image.height * width / image.width))
    with image.resize((width, height), Image.Resampling.LANCZOS) as resized:
        output = io.BytesIO()
        resized.save(output, format="JPEG", quality=80)
        return width, output.getvalue()


def process_record(record):
    bucket = record["s3"]["bucket"]["name"]
    key = unquote_plus(record["s3"]["object"]["key"])
    match = OBJECT_PATTERN.fullmatch(key)
    if bucket != UPLOAD_BUCKET or not match:
        return
    job_id = match.group(1)
    started = time.perf_counter()
    log_event("resize_started", job_id=job_id, object_name=key)
    try:
        source = s3.get_object(Bucket=bucket, Key=key)
        if source["ContentLength"] > MAX_FILE_SIZE:
            raise ValueError("Ảnh vượt quá giới hạn 10 MB")
        image_bytes = source["Body"].read(MAX_FILE_SIZE + 1)
        if not image_bytes or len(image_bytes) > MAX_FILE_SIZE:
            raise ValueError("Dung lượng ảnh không hợp lệ")
        keys = {}
        with load_image(image_bytes) as image:
            with ThreadPoolExecutor(max_workers=3) as executor:
                results = executor.map(lambda width: resize_single(image, width), TARGET_SIZES)
                for width, data in results:
                    result_key = f"resized/{job_id}/{width}.jpg"
                    s3.put_object(
                        Bucket=RESULT_BUCKET, Key=result_key, Body=data,
                        ContentType="image/jpeg", CacheControl="private, max-age=3600",
                    )
                    keys[str(width)] = result_key
        metadata = {"status": "completed", "keys": keys}
    except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
        logger.exception("Invalid image for job %s", job_id)
        metadata = {"status": "failed", "error": "Ảnh không hợp lệ hoặc không thể giải mã"}
    except Exception:
        log_event("resize_retry_required", job_id=job_id)
        logger.exception("Transient processing failure")
        raise
    metadata.update({
        "job_id": job_id,
        "processed_at": datetime.now(timezone.utc).isoformat(),
        "duration_ms": round((time.perf_counter() - started) * 1000),
    })
    s3.put_object(
        Bucket=RESULT_BUCKET, Key=f"resized/metadata/{job_id}.json",
        Body=json.dumps(metadata).encode("utf-8"), ContentType="application/json",
        CacheControl="no-store",
    )
    log_event("resize_finished", job_id=job_id, status=metadata["status"], duration_ms=metadata["duration_ms"])


def resize_handler(event, context):
    for record in event.get("Records", []):
        process_record(record)
