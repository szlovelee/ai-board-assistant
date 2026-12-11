"""업로드 이미지의 형식·크기 검증과 디스크 저장. HTTP를 모르며, 거절은 ImageRejected 하위 예외로 알린다."""
import re
import uuid
from pathlib import Path

MAX_IMAGE_BYTES = 5 * 1024 * 1024
_NAME = re.compile(r"[0-9a-f]{32}\.(png|jpg|gif|webp)")


class ImageRejected(ValueError):
    pass


class EmptyImage(ImageRejected):
    pass


class ImageTooLarge(ImageRejected):
    pass


class UnsupportedImage(ImageRejected):
    pass


def image_ext(head):
    """파일 앞부분(시그니처)으로 형식을 정한다. 파일명·Content-Type은 믿지 않는다."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


class ImageStore:
    def __init__(self, folder):
        self.folder = Path(folder)

    def save(self, stream):
        """stream에서 최대 한도+1바이트를 읽어 검증하고 무작위 이름으로 저장한 뒤 그 이름을 돌려준다."""
        data = stream.read(MAX_IMAGE_BYTES + 1)
        if not data:
            raise EmptyImage("빈 파일은 올릴 수 없습니다.")
        if len(data) > MAX_IMAGE_BYTES:
            raise ImageTooLarge("이미지는 5MB 이하여야 합니다.")
        ext = image_ext(data[:12])
        if ext is None:
            raise UnsupportedImage("PNG, JPEG, GIF, WebP 이미지만 올릴 수 있습니다.")

        self.folder.mkdir(parents=True, exist_ok=True)
        # 원본 파일명은 저장에 쓰지 않는다: 경로 조작과 이름 충돌을 막고, "x"로 기존 파일을 덮어쓰지 않는다.
        for _ in range(3):
            target = self.folder / f"{uuid.uuid4().hex}.{ext}"
            try:
                f = open(target, "xb")
            except FileExistsError:
                continue  # 다른 파일이 쓰는 이름: 건드리지 않고 새 이름으로 다시 시도
            break
        else:
            raise RuntimeError("이미지 저장 이름을 만들지 못했습니다.")
        try:
            with f:
                f.write(data)
        except BaseException:
            target.unlink(missing_ok=True)  # 이번 요청이 만든 파일만 지운다
            raise
        return target.name

    @staticmethod
    def is_valid_name(name):
        return bool(_NAME.fullmatch(name))
