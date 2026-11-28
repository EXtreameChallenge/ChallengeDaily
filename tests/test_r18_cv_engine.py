"""R18: CV 引擎离线真实识别回归（OCR / 人脸 / 二维码-条码）。

独立可跑（Linux 云主机，绕过 conftest 中被 ctypes.windll 阻断的全量链路）：

    pytest tests/test_r18_cv_engine.py --noconftest -p no:cacheprovider

证据边界：
- 二维码：qrcode 库生成真实二维码 PNG，cv2.QRCodeDetector 真实解码，内容往返一致；
- OCR：Pillow + 系统字体渲染中英文文本图，RapidOCR(ONNX) 真实识别，断言子串命中；
  环境缺 CJK 字体时中文用例 skip 并注明；
- 人脸：环境无真实人脸照片素材，离线正例未在真机验证；本文件覆盖空白图负例
  （无人脸返回空）+ 检测器返回值映射的 mock 正例，不对真人脸识别效果做宣称；
- 一维条码：无可靠真实条码正样本，仅断言空白/无码时不编造条码内容。
"""
import io
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
for _p in (str(ROOT), str(ROOT / "services")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import cv_engine  # noqa: E402

# ─── 字体候选（缺失即 skip，不伪造渲染结果） ───
CJK_FONT_CANDIDATES = [
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/truetype/arphic/uming.ttc",
    "/usr/share/fonts/truetype/arphic/ukai.ttc",
    "C:/Windows/Fonts/msyh.ttc",
    "C:/Windows/Fonts/simsun.ttc",
    "C:/Windows/Fonts/simhei.ttf",
]
LATIN_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "C:/Windows/Fonts/DejaVuSans.ttf",
    "C:/Windows/Fonts/arial.ttf",
]


def _find_font(candidates):
    return next((p for p in candidates if os.path.exists(p)), None)


def _render_text(lines, font_path, size, cjk_index=2):
    """渲染白底黑字文本图，返回 RGB ndarray。"""
    img = Image.new("RGB", (900, 110 * len(lines) + 40), "white")
    draw = ImageDraw.Draw(img)
    try:
        if font_path.endswith(".ttc"):
            try:
                font = ImageFont.truetype(font_path, size, index=cjk_index)
            except Exception:
                font = ImageFont.truetype(font_path, size, index=0)
        else:
            font = ImageFont.truetype(font_path, size)
    except Exception:
        font = ImageFont.load_default()
    y = 20
    for text in lines:
        draw.text((20, y), text, fill="black", font=font)
        y += 100
    return np.array(img)


def _make_qrcode_bytes(payload: str) -> bytes:
    import qrcode
    qr = qrcode.make(payload)
    buf = io.BytesIO()
    qr.save(buf, format="PNG")
    return buf.getvalue()


# ─── P339: 二维码真实往返 ──────────────────────────────────────
def test_01_qrcode_roundtrip_by_bytes():
    payload = "ChallengeDaily-R18-QR-2026"
    raw = _make_qrcode_bytes(payload)
    result = cv_engine.BarcodeScanner.scan("qr-byte", image=raw)
    assert result["status"] == "ok"
    assert result["implemented"] is True
    assert result["type"] == "qrcode"
    assert result["data"] == payload
    assert result["confidence"] == 1.0


def test_02_qrcode_roundtrip_via_registry():
    payload = "registry-qrcode-42"
    raw = _make_qrcode_bytes(payload)
    cv_engine.register_image("qr-reg", raw)
    result = cv_engine.BarcodeScanner.scan("qr-reg")
    assert result["status"] == "ok"
    assert result["data"] == payload
    assert result["type"] == "qrcode"


def test_03_qrcode_blank_image_honest_no_result():
    blank = np.full((300, 300, 3), 255, np.uint8)
    result = cv_engine.BarcodeScanner.scan("blank", image=blank)
    assert result["data"] is None
    assert result["type"] is None
    assert result["confidence"] == 0.0
    assert result["status"] == "no_result"
    assert result["implemented"] is True


# ─── P336: OCR 真实识别 ───────────────────────────────────────
def test_04_ocr_english_text_recognized():
    font_path = _find_font(LATIN_FONT_CANDIDATES)
    arr = _render_text(["ChallengeDaily 2026 OCR test"], font_path or "", 36)
    result = cv_engine.OCRExtractor.extract("ocr-en", image=arr)
    assert result["status"] == "ok"
    assert result["implemented"] is True
    assert "ChallengeDaily" in result["text"]
    assert "2026" in result["text"]
    assert result["confidence"] > 0.0


def test_05_ocr_chinese_text_recognized():
    font_path = _find_font(CJK_FONT_CANDIDATES)
    if font_path is None:
        pytest.skip("环境无 CJK 字体，跳过中文 OCR 断言（不伪造识别结果）")
    arr = _render_text(["发票号码 金额 中文识别测试"], font_path, 32)
    result = cv_engine.OCRExtractor.extract(
        "ocr-zh", doc_type="invoice", image=arr
    )
    assert result["status"] == "ok"
    assert result["implemented"] is True
    assert "发票号码" in result["text"]
    assert "金额" in result["text"]
    # 字段回填只命中真实出现的关键词
    assert result["fields"].get("发票号码") is True
    assert result["fields"].get("金额") is True


def test_06_ocr_no_input_legacy_not_implemented():
    # 兼容旧契约：未提供图像时保持 not_implemented 空结果（旧回归快照依赖此行为）
    result = cv_engine.OCRExtractor.extract("image-1")
    assert result["fields"] == {}
    assert result["confidence"] == 0.0
    assert result["status"] == "not_implemented"
    assert result["implemented"] is False


# ─── P338: 人脸检测 ───────────────────────────────────────────
def test_07_face_blank_image_negative():
    blank = np.full((300, 300, 3), 255, np.uint8)
    result = cv_engine.FaceDetector.detect(image=blank)
    assert result["faces"] == []
    assert result["count"] == 0
    assert result["status"] == "no_result"
    assert result["implemented"] is True


def test_08_face_no_input_legacy_not_implemented():
    result = cv_engine.FaceDetector.detect(640, 480)
    assert result["faces"] == []
    assert result["count"] == 0
    assert result["status"] == "not_implemented"
    assert result["implemented"] is False


def test_09_face_mock_positive_box_mapping():
    # 证据边界：无真实人脸素材，这里 mock 级联检测器返回值，仅校验结果映射/序列化
    blank = np.full((300, 300, 3), 255, np.uint8)

    class _FakeCascade:
        def detectMultiScale(self, gray, **kwargs):
            return [(10, 20, 100, 110)]

    cv_engine.FaceDetector._cascade = _FakeCascade()
    cv_engine.FaceDetector._cascade_error = None
    try:
        result = cv_engine.FaceDetector.detect(image=blank)
    finally:
        cv_engine.FaceDetector._cascade = None
        cv_engine.FaceDetector._cascade_error = None
    assert result["count"] == 1
    assert result["faces"][0] == {"x": 10, "y": 20, "w": 100, "h": 110}
    assert result["status"] == "ok"
    assert result["implemented"] is True


# ─── 降级路径：依赖缺失如实报错，不崩溃、不假结果 ───────────────
def test_10_missing_opencv_degradation_error(monkeypatch):
    blank = np.full((64, 64, 3), 255, np.uint8)
    monkeypatch.setattr(cv_engine, "_HAS_CV2", False)
    result = cv_engine.BarcodeScanner.scan("no-cv2", image=blank)
    assert result["status"] == "error"
    assert result["implemented"] is False
    assert result["data"] is None
    assert result["type"] is None
    assert "error" in result
