"""Exercise the deployed API, direct upload, S3 event and image output."""

import concurrent.futures
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageOps


DEPLOYMENT = json.loads(Path(__file__).with_name("deployment.json").read_text(encoding="utf-8-sig"))
API = DEPLOYMENT["ApiBaseUrl"]


def request_json(path, payload=None, expected_status=200):
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        API + path, data=body,
        headers={"Content-Type": "application/json", "Origin": "http://localhost:5173"},
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as result:
            status, content = result.status, result.read()
    except urllib.error.HTTPError as error:
        status, content = error.code, error.read()
    assert status == expected_status, f"Unexpected API status {status}: {content.decode()}"
    return json.loads(content)


def upload_and_wait(data, filename, content_type, expected_status="completed", *, check_immutable=False):
    started = time.perf_counter()
    ticket = request_json("/api/signed-url", {
        "filename": filename, "contentType": content_type, "fileSize": len(data),
    })
    upload = urllib.request.Request(
        ticket["uploadUrl"], data=data, method="PUT",
        headers={"Content-Type": content_type, **ticket.get("uploadHeaders", {})},
    )
    with urllib.request.urlopen(upload, timeout=60) as result:
        assert result.status == 200
    # A signed upload ticket must not overwrite an already uploaded input.
    if check_immutable:
        try:
            urllib.request.urlopen(upload, timeout=30)
        except urllib.error.HTTPError as error:
            assert error.code == 412, f"Unexpected conditional PUT status {error.code}"
        else:
            raise AssertionError("An existing input was overwritten using a reused ticket")
    for attempt in range(90):
        metadata = request_json(ticket["metadataPath"])
        if metadata["status"] in {"completed", "failed"}:
            break
        time.sleep(2)
    else:
        raise AssertionError("Processing did not finish within the polling window")
    assert metadata["status"] == expected_status, metadata
    if expected_status == "completed":
        with Image.open(io.BytesIO(data)) as source:
            oriented = ImageOps.exif_transpose(source)
            source_width, source_height = oriented.size
        assert set(metadata["sizes"]) == {"320", "640", "1024"}
        for width, url in metadata["sizes"].items():
            with urllib.request.urlopen(url, timeout=30) as result:
                with Image.open(io.BytesIO(result.read())) as image:
                    assert image.width == int(width), image.size
                    assert image.height == max(1, round(int(width) * source_height / source_width)), image.size
                    assert image.format == "JPEG"
    return {
        "filename": filename, "job_id": ticket["jobId"],
        "status": metadata["status"], "function_duration_ms": metadata["duration_ms"],
        "end_to_end_seconds": round(time.perf_counter() - started, 3),
    }


def main():
    preflight = urllib.request.Request(
        API + "/api/signed-url", method="OPTIONS", headers={
            "Origin": "http://127.0.0.1:5173", "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type",
        },
    )
    with urllib.request.urlopen(preflight, timeout=30) as result:
        assert result.status == 204
        assert result.headers["Access-Control-Allow-Origin"] == "*"
    assert request_json("/health")["status"] == "ok"
    request_json("/api/signed-url", {
        "filename": "too-large.jpg", "contentType": "image/jpeg", "fileSize": 10485761,
    }, expected_status=400)
    request_json("/api/signed-url", {
        "filename": "text.txt", "contentType": "text/plain", "fileSize": 100,
    }, expected_status=400)
    request_json("/api/status?objectName=invalid", expected_status=400)

    fixtures = []
    for color in ("orange", "blue"):
        buffer = io.BytesIO()
        Image.new("RGB", (600, 400), color).save(buffer, format="JPEG")
        fixtures.append((buffer.getvalue(), "same-name.jpg", "image/jpeg"))
    buffer = io.BytesIO()
    Image.new("RGBA", (600, 400), (0, 100, 255, 100)).save(buffer, format="PNG")
    fixtures.append((buffer.getvalue(), "transparent.png", "image/png"))
    buffer = io.BytesIO()
    Image.new("RGB", (480, 320), "green").save(buffer, format="WEBP")
    fixtures.append((buffer.getvalue(), "sample.webp", "image/webp"))
    buffer = io.BytesIO()
    Image.new("RGB", (480, 320), "red").save(
        buffer, format="GIF", save_all=True,
        append_images=[Image.new("RGB", (480, 320), "blue")], duration=100, loop=0,
    )
    fixtures.append((buffer.getvalue(), "animated.gif", "image/gif"))

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        results = list(executor.map(lambda item: upload_and_wait(*item, check_immutable=True), fixtures))
    assert len({item["job_id"] for item in results}) == len(fixtures)
    results.append(upload_and_wait(b"invalid image content", "broken.jpg", "image/jpeg", "failed"))
    report = {
        "tested_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "api_base_url": API,
        "checks": ["cors_preflight", "health", "oversize_rejected", "mime_rejected", "invalid_job_rejected",
                   "concurrent_same_name_uploads", "transparent_png", "webp", "animated_gif",
                   "reused_upload_url_rejected", "three_jpeg_widths", "corrupt_image_failed"],
        "results": results,
    }
    output = Path(__file__).with_name("smoke-results.json")
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
