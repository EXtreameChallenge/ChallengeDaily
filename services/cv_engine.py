"""
P331-P340: 计算机视觉(CV)基础系统
- P331: 图像元数据管理
- P332: 颜色直方图分析
- P333: 边缘检测(简化)
- P334: 颜色聚类
- P335: 图像尺寸调整算法
- P336: OCR文本提取(离线 RapidOCR/ONNX，依赖缺失或无图时如实降级)
- P337: 图像分类(基于颜色)
- P338: 人脸检测(离线 OpenCV Haar 级联，无真实人脸素材时只做负例)
- P339: 二维码识别(OpenCV QRCodeDetector)；一维条码按 contrib 可用性如实登记
- P340: 图像哈希(感知哈希)

状态约定（status 字段）：
- ``not_implemented``：调用方未提供任何待识别图像（兼容旧契约，旧回归快照依赖此值）；
- ``error``：可选依赖缺失 / 模型初始化失败 / 识别过程异常，带明确 error 说明，不产出假结果；
- ``ok``：识别完成且检出目标；
- ``no_result``：识别完成但未检出（空白图 / 无人脸 / 无码）。
"""
from __future__ import annotations

import hashlib
import logging
import math
import threading
from collections import Counter, deque
from typing import Any, Callable, Optional

logger = logging.getLogger(__name__)

# ─── 可选依赖守卫（懒加载，缺失不阻断模块导入） ──────────────────
try:  # numpy：图像数组载体
    import numpy as _np
    _HAS_NUMPY = True
except ImportError:  # pragma: no cover - 取决于部署环境
    _np = None
    _HAS_NUMPY = False

try:  # opencv-headless：人脸级联 / 二维码 / 条码解码
    import cv2 as _cv2
    _HAS_CV2 = True
except ImportError:  # pragma: no cover - 取决于部署环境
    _cv2 = None
    _HAS_CV2 = False


# ─── 内存图像注册表：按 image_id 登记待识别图像 ──────────────────
_image_registry: dict[str, Any] = {}
_registry_lock = threading.Lock()


def register_image(image_id: str, image: Any) -> None:
    """把待识别图像（ndarray / PIL Image / bytes）按 image_id 登记进内存注册表。

    无法归一化时静默忽略，不抛出异常；重复登记覆盖旧值。
    """
    if not image_id:
        return
    arr = _normalize_image(image)
    if arr is not None:
        with _registry_lock:
            _image_registry[image_id] = arr


def _normalize_image(image: Any) -> Optional[Any]:
    """把多种输入统一成 RGB ndarray；无法识别时返回 None。

    支持：numpy ndarray、PIL Image、PNG/JPEG 等图片字节（bytes/bytearray）。
    """
    if image is None:
        return None
    if _HAS_NUMPY and isinstance(image, _np.ndarray):
        arr = image
    elif isinstance(image, (bytes, bytearray)):
        if not (_HAS_CV2 and _HAS_NUMPY):
            return None
        arr = _cv2.imdecode(
            _np.frombuffer(bytes(image), _np.uint8), _cv2.IMREAD_COLOR
        )
        if arr is None:
            return None
        return _cv2.cvtColor(arr, _cv2.COLOR_BGR2RGB)
    elif image.__class__.__module__.startswith("PIL.") and hasattr(image, "convert"):
        if not _HAS_NUMPY:
            return None
        return _np.array(image.convert("RGB"))
    else:
        return None

    if arr.ndim == 2:
        return _cv2.cvtColor(arr, _cv2.COLOR_GRAY2RGB) if _HAS_CV2 else arr
    if arr.ndim == 3 and arr.shape[2] == 4:
        return _cv2.cvtColor(arr, _cv2.COLOR_BGRA2RGB) if _HAS_CV2 else arr[:, :, :3]
    return arr


def _resolve_image(image_id: str, image: Any) -> Optional[Any]:
    """优先取显式传入的 image；否则按 image_id 查注册表；都没有则返回 None。"""
    arr = _normalize_image(image)
    if arr is not None:
        return arr
    if image_id:
        with _registry_lock:
            return _image_registry.get(image_id)
    return None


# ─── P331: 图像元数据管理 ──────────────────────────
class ImageMetadata:
    """图像元数据管理"""

    def __init__(self):
        self._metadata: dict[str, dict] = {}
        self._lock = threading.Lock()

    def set(self, image_id: str, width: int, height: int,
            format: str = "PNG", **extra) -> None:
        with self._lock:
            self._metadata[image_id] = {
                "width": width,
                "height": height,
                "format": format,
                "aspect_ratio": round(width / height, 3) if height > 0 else 0,
                "pixels": width * height,
                **extra,
            }

    def get(self, image_id: str) -> dict | None:
        with self._lock:
            return self._metadata.get(image_id)

    def list_all(self) -> list[dict]:
        with self._lock:
            return [{"image_id": k, **v} for k, v in self._metadata.items()]

    def delete(self, image_id: str) -> bool:
        with self._lock:
            return self._metadata.pop(image_id, None) is not None


_image_meta = ImageMetadata()


# ─── P332: 颜色直方图分析 ──────────────────────────
class ColorHistogram:
    """颜色直方图分析"""

    @staticmethod
    def analyze(pixels: list[tuple[int, int, int]], bins: int = 8) -> dict:
        if not pixels:
            return {"r": [], "g": [], "b": [], "bins": bins}
        r_hist = [0] * bins
        g_hist = [0] * bins
        b_hist = [0] * bins
        for r, g, b in pixels:
            r_hist[min(r * bins // 256, bins - 1)] += 1
            g_hist[min(g * bins // 256, bins - 1)] += 1
            b_hist[min(b * bins // 256, bins - 1)] += 1
        total = len(pixels)
        return {
            "r": [h / total for h in r_hist],
            "g": [h / total for h in g_hist],
            "b": [h / total for h in b_hist],
            "bins": bins,
            "dominant_colors": ColorHistogram._dominant(pixels, 3),
        }

    @staticmethod
    def _dominant(pixels: list[tuple[int, int, int]], k: int = 3) -> list[dict]:
        # 简化:量化到16级
        quantized = [(r // 16 * 16, g // 16 * 16, b // 16 * 16) for r, g, b in pixels]
        counter = Counter(quantized)
        return [{"rgb": c, "count": cnt} for c, cnt in counter.most_common(k)]


# ─── P333: 边缘检测 ──────────────────────────
class EdgeDetector:
    """简化边缘检测(Sobel)"""

    SOBEL_X = [[-1, 0, 1], [-2, 0, 2], [-1, 0, 1]]
    SOBEL_Y = [[-1, -2, -1], [0, 0, 0], [1, 2, 1]]

    @classmethod
    def detect(cls, gray_image: list[list[float]]) -> dict:
        rows = len(gray_image)
        if rows < 3:
            return {"edges": [], "threshold": 0.5}
        cols = len(gray_image[0])
        edges = [[0.0] * cols for _ in range(rows)]
        for i in range(1, rows - 1):
            for j in range(1, cols - 1):
                gx = sum(cls.SOBEL_X[ki][kj] * gray_image[i + ki - 1][j + kj - 1]
                         for ki in range(3) for kj in range(3))
                gy = sum(cls.SOBEL_Y[ki][kj] * gray_image[i + ki - 1][j + kj - 1]
                         for ki in range(3) for kj in range(3))
                edges[i][j] = math.sqrt(gx * gx + gy * gy)
        # 归一化
        max_val = max(max(row) for row in edges) or 1
        edges = [[v / max_val for v in row] for row in edges]
        return {"edges": edges, "threshold": 0.5}


# ─── P334: 颜色聚类 ──────────────────────────
class ColorClusterer:
    """颜色聚类(K-Means)"""

    @staticmethod
    def cluster(pixels: list[tuple[int, int, int]], k: int = 5) -> dict:
        if not pixels or k <= 0:
            return {"clusters": [], "centroids": []}
        # 简化K-Means
        import random
        random.seed(42)
        centroids = random.sample(pixels, min(k, len(pixels)))
        for _ in range(10):
            assignments = []
            for p in pixels:
                dists = [math.sqrt(sum((p[i] - c[i]) ** 2 for i in range(3)))
                         for c in centroids]
                assignments.append(dists.index(min(dists)))
            # 更新中心
            new_centroids = []
            for c_idx in range(len(centroids)):
                cluster_pixels = [pixels[i] for i in range(len(pixels)) if assignments[i] == c_idx]
                if cluster_pixels:
                    new_centroids.append(tuple(
                        sum(p[d] for p in cluster_pixels) // len(cluster_pixels)
                        for d in range(3)
                    ))
                else:
                    new_centroids.append(centroids[c_idx])
            if new_centroids == centroids:
                break
            centroids = new_centroids
        cluster_counts = Counter(assignments)
        return {
            "centroids": [{"rgb": c, "count": cluster_counts[i]}
                          for i, c in enumerate(centroids)],
            "k": k,
        }


# ─── P335: 图像尺寸调整 ──────────────────────────
class ImageResizer:
    """图像尺寸调整算法(最近邻/双线性)"""

    @staticmethod
    def nearest_neighbor(image: list[list[tuple[int, int, int]]],
                         new_w: int, new_h: int) -> list[list[tuple[int, int, int]]]:
        if not image or new_w <= 0 or new_h <= 0:
            return []
        old_h = len(image)
        old_w = len(image[0])
        result = [[(0, 0, 0)] * new_w for _ in range(new_h)]
        x_ratio = old_w / new_w
        y_ratio = old_h / new_h
        for i in range(new_h):
            for j in range(new_w):
                src_x = min(int(j * x_ratio), old_w - 1)
                src_y = min(int(i * y_ratio), old_h - 1)
                result[i][j] = image[src_y][src_x]
        return result

    @staticmethod
    def calculate_size(orig_w: int, orig_h: int,
                       target_w: int | None = None,
                       target_h: int | None = None,
                       scale: float | None = None) -> dict:
        if scale:
            return {"width": int(orig_w * scale), "height": int(orig_h * scale),
                    "method": "scale"}
        if target_w and target_h:
            return {"width": target_w, "height": target_h, "method": "fixed"}
        if target_w:
            ratio = target_w / orig_w
            return {"width": target_w, "height": int(orig_h * ratio), "method": "width"}
        if target_h:
            ratio = target_h / orig_h
            return {"width": int(orig_w * ratio), "height": target_h, "method": "height"}
        return {"width": orig_w, "height": orig_h, "method": "original"}


# ─── P336: OCR文本提取 ──────────────────────────
class OCRExtractor:
    """OCR 文本提取：离线 RapidOCR(ONNX Runtime CPU)，模型随 wheel 内置。

    依赖缺失、模型初始化失败或识别异常时返回 ``status="error"``；
    未提供图像时返回 ``status="not_implemented"``，均不产出模拟识别结果。
    """

    # 支持的文档类型枚举（仅类型列表，字段关键词用于命中后回填）
    TEMPLATES = {
        "invoice": ["发票号码", "日期", "金额", "购买方", "销售方"],
        "receipt": ["商户名称", "交易时间", "金额", "支付方式"],
        "id_card": ["姓名", "性别", "民族", "出生日期", "住址", "身份证号"],
        "document": ["标题", "正文", "页码", "作者"],
    }

    _engine: Any = None
    _engine_error: Optional[str] = None
    _engine_lock = threading.Lock()

    @classmethod
    def _get_engine(cls) -> tuple[Any, Optional[str]]:
        """懒加载 RapidOCR 引擎；成功返回 (engine, None)，失败返回 (None, error)。"""
        if cls._engine is not None:
            return cls._engine, None
        if cls._engine_error is not None:
            return None, cls._engine_error
        with cls._engine_lock:
            if cls._engine is None and cls._engine_error is None:
                try:
                    from rapidocr_onnxruntime import RapidOCR
                    cls._engine = RapidOCR()
                except Exception as exc:  # ImportError / 模型加载失败等
                    cls._engine_error = (
                        f"RapidOCR 初始化失败: {type(exc).__name__}: {exc}"
                    )
                    logger.warning(cls._engine_error)
        if cls._engine is None:
            return None, cls._engine_error
        return cls._engine, None

    @classmethod
    def extract(cls, image_id: str, doc_type: str = "document",
                image: Any = None) -> dict:
        base = {"image_id": image_id, "doc_type": doc_type}
        arr = _resolve_image(image_id, image)
        if arr is None:
            return {
                **base,
                "text": "",
                "lines": [],
                "fields": {},
                "confidence": 0.0,
                "language": "zh-CN",
                "status": "not_implemented",
                "implemented": False,
                "note": "未提供待识别图像，未接入 OCR 引擎，不返回模拟识别结果",
            }

        engine, err = cls._get_engine()
        if engine is None:
            return {
                **base,
                "text": "",
                "lines": [],
                "fields": {},
                "confidence": 0.0,
                "language": "zh-CN",
                "status": "error",
                "implemented": False,
                "error": err or "OCR 引擎不可用",
            }

        try:
            result, _elapse = engine(arr)
        except Exception as exc:
            return {
                **base,
                "text": "",
                "lines": [],
                "fields": {},
                "confidence": 0.0,
                "language": "zh-CN",
                "status": "error",
                "implemented": False,
                "error": f"OCR 识别异常: {type(exc).__name__}: {exc}",
            }

        lines: list[dict] = []
        texts: list[str] = []
        scores: list[float] = []
        if result:
            for item in result:
                box, text, score = item[0], item[1], item[2]
                texts.append(str(text))
                scores.append(float(score))
                lines.append({"text": str(text), "score": round(float(score), 4),
                              "box": box})
        full_text = " ".join(texts)

        # 字段回填：仅当模板关键词真实出现在识别文本中才命中，不臆造字段
        fields: dict[str, bool] = {}
        for keyword in cls.TEMPLATES.get(doc_type, []):
            if keyword in full_text:
                fields[keyword] = True

        confidence = round(sum(scores) / len(scores), 4) if scores else 0.0
        return {
            **base,
            "text": full_text,
            "lines": lines,
            "fields": fields,
            "confidence": confidence,
            "language": "zh-CN",
            "status": "ok" if texts else "no_result",
            "implemented": True,
            "engine": "rapidocr-onnxruntime",
        }

    @classmethod
    def list_doc_types(cls) -> list[str]:
        return list(cls.TEMPLATES.keys())


# ─── P337: 图像分类 ──────────────────────────
class ImageClassifier:
    """图像分类(基于颜色特征)"""

    CATEGORIES = {
        "outdoor": {"green": 0.3, "blue": 0.2, "brown": 0.1},
        "indoor": {"gray": 0.3, "brown": 0.2, "white": 0.2},
        "document": {"white": 0.6, "black": 0.3},
        "portrait": {"skin_tone": 0.4, "background": 0.3},
    }

    @classmethod
    def classify(cls, pixels: list[tuple[int, int, int]]) -> dict:
        if not pixels:
            return {"category": "unknown", "scores": {}}
        # 统计颜色比例
        color_ratios = Counter()
        for r, g, b in pixels:
            if g > r and g > b:
                color_ratios["green"] += 1
            elif b > r and b > g:
                color_ratios["blue"] += 1
            elif r > 200 and g > 200 and b > 200:
                color_ratios["white"] += 1
            elif r < 60 and g < 60 and b < 60:
                color_ratios["black"] += 1
            elif r > 150 and 100 < g < 200 and b < 150:
                color_ratios["skin_tone"] += 1
            elif abs(r - g) < 30 and abs(g - b) < 30:
                color_ratios["gray"] += 1
            elif r > g and r > b:
                color_ratios["brown"] += 1
        total = len(pixels)
        ratios = {k: v / total for k, v in color_ratios.items()}
        # 计算每类得分
        scores = {}
        for cat, weights in cls.CATEGORIES.items():
            score = sum(ratios.get(color, 0) * weight for color, weight in weights)
            scores[cat] = round(score, 3)
        best_cat = max(scores, key=scores.get) if scores else "unknown"
        return {"category": best_cat, "scores": scores, "color_ratios": ratios}


# ─── P338: 人脸检测 ──────────────────────────
class FaceDetector:
    """人脸检测：离线 OpenCV Haar 级联（frontalface_alt2，模型随 opencv 包内置）。

    证据边界：当前仓库/测试环境无真实人脸照片素材，离线正例未在真机上验证；
    测试覆盖空白图负例（无人脸返回空）+ 检测器返回值映射的 mock 正例。
    """

    _cascade: Any = None
    _cascade_error: Optional[str] = None
    _lock = threading.Lock()

    @classmethod
    def _get_cascade(cls) -> tuple[Any, Optional[str]]:
        if cls._cascade is not None:
            return cls._cascade, None
        if cls._cascade_error is not None:
            return None, cls._cascade_error
        if not _HAS_CV2:
            return None, "opencv-python-headless 未安装（pip install opencv-python-headless）"
        with cls._lock:
            if cls._cascade is None and cls._cascade_error is None:
                try:
                    path = _cv2.data.haarcascades + "haarcascade_frontalface_alt2.xml"
                    cascade = _cv2.CascadeClassifier(path)
                    if cascade.empty():
                        raise RuntimeError(f"Haar 级联模型加载为空: {path}")
                    cls._cascade = cascade
                except Exception as exc:
                    cls._cascade_error = (
                        f"人脸级联模型初始化失败: {type(exc).__name__}: {exc}"
                    )
                    logger.warning(cls._cascade_error)
        if cls._cascade is None:
            return None, cls._cascade_error
        return cls._cascade, None

    @classmethod
    def detect(cls, image_width: int = 0, image_height: int = 0,
               image: Any = None, image_id: Optional[str] = None) -> dict:
        arr = _resolve_image(image_id, image)
        if arr is None:
            return {
                "faces": [],
                "count": 0,
                "image_size": {"width": image_width, "height": image_height},
                "status": "not_implemented",
                "implemented": False,
                "note": "未提供待检测图像，未接入人脸检测模型，不返回模拟检测结果",
            }

        cascade, err = cls._get_cascade()
        size = {"width": int(arr.shape[1]), "height": int(arr.shape[0])}
        if cascade is None:
            return {
                "faces": [],
                "count": 0,
                "image_size": size,
                "status": "error",
                "implemented": False,
                "error": err or "人脸检测器不可用",
            }

        try:
            gray = _cv2.cvtColor(arr, _cv2.COLOR_RGB2GRAY)
            boxes = cascade.detectMultiScale(
                gray, scaleFactor=1.1, minNeighbors=5, minSize=(48, 48)
            )
        except Exception as exc:
            return {
                "faces": [],
                "count": 0,
                "image_size": size,
                "status": "error",
                "implemented": False,
                "error": f"人脸检测异常: {type(exc).__name__}: {exc}",
            }

        faces = [
            {"x": int(x), "y": int(y), "w": int(w), "h": int(h)}
            for (x, y, w, h) in boxes
        ]
        return {
            "faces": faces,
            "count": len(faces),
            "image_size": size,
            "status": "ok" if faces else "no_result",
            "implemented": True,
            "engine": "opencv-haar",
        }


# ─── P339: 条形码/二维码识别 ──────────────────────────
class BarcodeScanner:
    """条形码/二维码识别。

    二维码：主模块 ``cv2.QRCodeDetector``，零额外依赖，离线识别。
    一维条码：优先尝试 contrib ``cv2.barcode.BarcodeDetector``；
    当前 OpenCV 构建不含该模块或解码异常时，如实把条码能力登记为
    ``not_implemented``，绝不编造条码内容。
    """

    @staticmethod
    def scan(image_id: str, image: Any = None) -> dict:
        base = {"image_id": image_id}
        arr = _resolve_image(image_id, image)
        if arr is None:
            return {
                **base,
                "type": None,
                "data": None,
                "confidence": 0.0,
                "status": "not_implemented",
                "implemented": False,
                "note": "未提供待扫描图像，未接入条码/二维码解码器，不返回模拟扫描结果",
            }

        if not _HAS_CV2:
            return {
                **base,
                "type": None,
                "data": None,
                "confidence": 0.0,
                "status": "error",
                "implemented": False,
                "error": "opencv-python-headless 未安装（pip install opencv-python-headless）",
            }

        # 1) 二维码（主模块 QRCodeDetector）
        try:
            qr_detector = _cv2.QRCodeDetector()
            qr_data, _qr_points, _qr_straight = qr_detector.detectAndDecode(arr)
            qr_data = qr_data if qr_data else None
        except Exception as exc:
            qr_data = None
            logger.warning("二维码解码异常: %s: %s", type(exc).__name__, exc)

        if qr_data:
            return {
                **base,
                "type": "qrcode",
                "data": qr_data,
                "confidence": 1.0,
                "status": "ok",
                "implemented": True,
                "engine": "opencv-qrcode",
            }

        # 2) 一维条码（contrib BarcodeDetector；不可用则如实登记）
        barcode_note: Optional[str] = None
        if hasattr(_cv2, "barcode") and hasattr(_cv2.barcode, "BarcodeDetector"):
            try:
                detector = _cv2.barcode.BarcodeDetector()
                res = detector.detectAndDecode(arr)
                decoded = res[1] if len(res) > 1 else None
                barcode_data = None
                if decoded:
                    for entry in decoded:
                        if entry:
                            barcode_data = str(entry)
                            break
                if barcode_data:
                    return {
                        **base,
                        "type": "barcode",
                        "data": barcode_data,
                        "confidence": 1.0,
                        "status": "ok",
                        "implemented": True,
                        "engine": "opencv-barcode",
                    }
            except Exception as exc:
                barcode_note = f"条码解码器异常: {type(exc).__name__}: {exc}"
        else:
            barcode_note = "当前 OpenCV 构建不含 contrib BarcodeDetector，一维条码识别未实现"

        return {
            **base,
            "type": None,
            "data": None,
            "confidence": 0.0,
            "status": "no_result",
            "implemented": True,
            "barcode_status": "not_implemented" if barcode_note else "no_result",
            "note": barcode_note or "未检出二维码/条码",
        }


# ─── P340: 图像哈希 ──────────────────────────
class ImageHasher:
    """图像感知哈希(pHash)"""

    @staticmethod
    def average_hash(image: list[list[int]], hash_size: int = 8) -> str:
        if not image:
            return ""
        # 缩放到hash_size x hash_size
        resized = []
        h_step = len(image) / hash_size
        w_step = len(image[0]) / hash_size if image[0] else 1
        for i in range(hash_size):
            row = []
            for j in range(hash_size):
                y = int(i * h_step)
                x = int(j * w_step)
                if y < len(image) and x < len(image[0]):
                    row.append(image[y][x])
                else:
                    row.append(0)
            resized.append(row)
        # 计算均值
        flat = [v for row in resized for v in row]
        avg = sum(flat) / len(flat) if flat else 0
        # 生成二进制串
        bits = "1" if flat[0] >= avg else "0"
        for v in flat[1:]:
            bits += "1" if v >= avg else "0"
        # 转十六进制
        hex_hash = ""
        for i in range(0, len(bits), 4):
            hex_hash += hex(int(bits[i:i+4], 2))[2:]
        return hex_hash

    @staticmethod
    def hamming_distance(hash1: str, hash2: str) -> int:
        if len(hash1) != len(hash2):
            return max(len(hash1), len(hash2))
        return sum(c1 != c2 for c1, c2 in zip(hash1, hash2))

    @staticmethod
    def similarity(hash1: str, hash2: str) -> float:
        if not hash1 or not hash2:
            return 0.0
        dist = ImageHasher.hamming_distance(hash1, hash2)
        max_len = max(len(hash1), len(hash2))
        return 1 - dist / max_len if max_len > 0 else 1.0
