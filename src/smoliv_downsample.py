import numpy as np

# Downsampler used to generate smOLiV clips. Applies 2x downsampling with an
# antialiased bicubic filter. Matches the downsampling in PyTorch 2.9.1 with
# interpolate(..., scale_factor=0.5, mode="bicubic", align_corners=False, antialias=True)

def filter_taps(width: int):
    indices = 2 * np.arange(width // 2)[:, None] + np.arange(-3, 5)
    weights = np.array([-3, -9, 29, 111, 111, 29, -9, -3], dtype=np.float32)
    valid = (indices >= 0) & (indices < width)
    weights = weights * valid
    weights /= weights.sum(axis=1, keepdims=True)
    return tuple(zip(indices.clip(0, width - 1).T, weights.T, (valid.cumsum(axis=1) > 5).T))


def half_axis(plane: np.ndarray) -> np.ndarray:
    result = np.zeros((plane.shape[0], plane.shape[1] // 2), dtype=np.float32)
    for indices, weights, fused in filter_taps(plane.shape[1]):
        samples = plane[:, indices]
        separate = result + samples * weights
        if fused.any():
            combined = result + samples.astype(np.float64) * weights
            result = np.where(fused, combined.astype(np.float32), separate)
        else:
            result = separate
    return result


def resize_frame(payload: bytes) -> bytes:
    pixels = np.frombuffer(payload, dtype=np.uint8)
    planes = np.split(pixels, [960 * 540, 960 * 540 + 480 * 270])
    output = []
    for plane, width, top, bottom in zip(planes, (960, 480, 480), (8, 4, 4), (6, 3, 3)):
        horizontal = half_axis(plane.reshape(-1, width))
        resized = half_axis(horizontal.T).T
        output.append(resized.round().clip(0, 255).astype(np.uint8)[top:-bottom].tobytes())
    return b"".join(output)
