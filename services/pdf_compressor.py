"""PDF 真实压缩引擎（R18-B）。

实现路径：
- pikepdf（基于 qpdf，MPL-2.0）重排对象流、重压缩 Flate 流；
- Pillow（HPND/PIL 许可证）逐张解码内嵌图像，按压缩等级降分辨率 + 重编码 JPEG，
  替换原图像流。

合规边界：
- 不使用 Ghostscript / MuPDF（AGPL，商用/闭源集成受限）；
- 不做"原样复制冒充压缩"：压后体积若不小于原文件，如实返回
  ``compressed=False`` + reason，不写输出文件；
- 单张图像重编码后若反而变大，则保留该图原始流，避免单图膨胀拖垮整体。

等级（level）：
- ``low``    低质量高压缩：JPEG 40，长边 ≤1280
- ``medium`` 默认：        JPEG 60，长边 ≤1600
- ``high``   高质量轻压缩：JPEG 75，长边 ≤2048
"""
from __future__ import annotations

import io
import logging
import os
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger(__name__)

ENGINE = "pikepdf+pillow"

LEVEL_PROFILES = {
    "low": {"jpeg_quality": 40, "max_dim": 1280},
    "medium": {"jpeg_quality": 60, "max_dim": 1600},
    "high": {"jpeg_quality": 75, "max_dim": 2048},
}

DEFAULT_LEVEL = "medium"


@dataclass
class CompressResult:
    ok: bool
    compressed: bool
    input_bytes: int
    output_bytes: int
    saved_pct: float
    output: Optional[str]
    engine: str = ENGINE
    reason: Optional[str] = None
    images_processed: int = 0
    images_replaced: int = 0


def _profile(level: str) -> dict:
    return LEVEL_PROFILES.get(level or DEFAULT_LEVEL, LEVEL_PROFILES[DEFAULT_LEVEL])


def _flatten_to_rgb(pil_image):
    """透明/索引色图铺白底转 RGB；非 RGB 统一转 RGB。"""
    from PIL import Image

    if pil_image.mode in ("RGBA", "LA", "P"):
        rgba = pil_image.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[-1])
        return bg
    if pil_image.mode != "RGB":
        return pil_image.convert("RGB")
    return pil_image


def _reencode_image(pil_image, quality: int, max_dim: int):
    """降采样 + JPEG 重编码。返回 (jpeg_bytes, width, height)。"""
    from PIL import Image

    w, h = pil_image.size
    scale = min(1.0, max_dim / float(max(w, h)))
    if scale < 1.0:
        pil_image = pil_image.resize(
            (max(1, round(w * scale)), max(1, round(h * scale))), Image.LANCZOS
        )
    pil_image = _flatten_to_rgb(pil_image)
    buf = io.BytesIO()
    pil_image.save(buf, format="JPEG", quality=quality, optimize=True)
    return buf.getvalue(), pil_image.width, pil_image.height


def _decode_image(pdf_image) -> Optional["Image.Image"]:
    """把内嵌图像解码为 Pillow Image；无法解码时返回 None（跳过该图）。"""
    from PIL import Image

    filter_value = pdf_image.get("/Filter")
    filters = [str(filter_value)] if filter_value else []
    try:
        raw = pdf_image.read_raw_bytes()
    except Exception:
        raw = b""
    if any(f in ("/DCTDecode", "/JPXDecode") for f in filters) and raw:
        try:
            pil = Image.open(io.BytesIO(raw))
            pil.load()
            return pil
        except Exception:
            return None
    try:
        return pdf_image.as_pil_image()
    except Exception:
        return None


def compress_pdf(input_path: str, output_path: str, level: str = DEFAULT_LEVEL) -> CompressResult:
    """压缩 PDF。

    :param input_path: 源 PDF 绝对路径（调用方负责存在性校验）
    :param output_path: 目标 PDF 绝对路径（调用方负责落在 DATA_DIR 内、.pdf 后缀）
    :param level: low / medium / high
    """
    input_bytes = os.path.getsize(input_path)
    profile = _profile(level)

    try:
        import pikepdf
        from PIL import Image  # noqa: F401  显式确认 Pillow 可用
    except ImportError as e:
        return CompressResult(
            ok=False, compressed=False, input_bytes=input_bytes, output_bytes=0,
            saved_pct=0.0, output=None, reason=f"压缩依赖未安装: {e}",
        )

    replaced = 0
    processed = 0
    try:
        pdf = pikepdf.Pdf.open(input_path)
    except Exception as e:
        logger.warning("PDF 打开失败: %s", e)
        return CompressResult(
            ok=False, compressed=False, input_bytes=input_bytes, output_bytes=0,
            saved_pct=0.0, output=None, reason=f"无法打开 PDF: {e}",
        )

    try:
        for page in pdf.pages:
            try:
                images = page.images
            except Exception:
                continue
            for _name, pdf_image in images.items():
                processed += 1
                try:
                    pil = _decode_image(pdf_image)
                    if pil is None:
                        continue
                    raw = pdf_image.read_raw_bytes()
                    jpeg_bytes, new_w, new_h = _reencode_image(
                        pil, profile["jpeg_quality"], profile["max_dim"]
                    )
                    # 单图重编码后膨胀则保留原图，避免拖垮整体压缩率
                    if len(jpeg_bytes) >= len(raw):
                        continue
                    pdf_image.write(
                        jpeg_bytes,
                        filter=pikepdf.Name.DCTDecode,
                        decode_parms=pikepdf.Dictionary(),
                    )
                    pdf_image["/Width"] = new_w
                    pdf_image["/Height"] = new_h
                    pdf_image["/ColorSpace"] = pikepdf.Name.DeviceRGB
                    pdf_image["/BitsPerComponent"] = 8
                    pdf_image["/DecodeParms"] = pikepdf.Dictionary()
                    replaced += 1
                except Exception as e:
                    logger.debug("内嵌图像处理跳过: %s", e)
                    continue

        # 先写到临时文件，对比体积后再决定是否落到目标路径
        tmp_path = output_path + ".tmp"
        os.makedirs(os.path.dirname(os.path.abspath(tmp_path)), exist_ok=True)
        pdf.save(
            tmp_path,
            compress_streams=True,
            recompress_flate=True,
            object_stream_mode=pikepdf.ObjectStreamMode.generate,
            linearize=False,
        )
    except Exception as e:
        logger.exception("PDF 压缩执行失败")
        try:
            pdf.close()
        except Exception:
            pass
        return CompressResult(
            ok=False, compressed=False, input_bytes=input_bytes, output_bytes=0,
            saved_pct=0.0, output=None, reason=f"压缩失败: {e}",
        )

    produced_bytes = os.path.getsize(tmp_path)
    saved_pct = 0.0
    if produced_bytes < input_bytes:
        saved_pct = round((input_bytes - produced_bytes) / float(input_bytes) * 100.0, 2)
        os.replace(tmp_path, output_path)
        try:
            pdf.close()
        except Exception:
            pass
        return CompressResult(
            ok=True, compressed=True, input_bytes=input_bytes, output_bytes=produced_bytes,
            saved_pct=saved_pct, output=output_path,
            images_processed=processed, images_replaced=replaced,
        )

    # 压后未减小：如实标记 compressed=False，不落目标文件，清理临时文件
    try:
        os.remove(tmp_path)
    except Exception:
        pass
    try:
        pdf.close()
    except Exception:
        pass
    return CompressResult(
        ok=True, compressed=False, input_bytes=input_bytes, output_bytes=produced_bytes,
        saved_pct=0.0, output=None,
        reason="压缩后体积未减小，已保留原文件未覆盖",
        images_processed=processed, images_replaced=replaced,
    )
