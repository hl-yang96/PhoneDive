"""Local pixel preconditions shared by native Android and desktop transports.

No OCR, tree or model call. Unrelated pixels never veto an unchanged target.
Relocation needs a textured, unique match, including its surrounding context.
"""
from dataclasses import asdict, dataclass
import time
import numpy as np
from PIL import Image


@dataclass
class Match:
    state: str
    reason: str
    point: tuple | None = None
    box: tuple | None = None
    score: float = 0
    runner_up: float = 0
    changed: float = 0
    elapsed_ms: float = 0

    def dict(self):
        return asdict(self)


def _box(size, point, radius):
    x, y = point
    w, h = size
    return max(0, x-radius), max(0, y-radius), min(w, x+radius+1), min(h, y+radius+1)


def _fast_fft_len(n):
    """Smallest 2^a * 3^b * 5^c >= n for compact rfft2 shapes on mobile CPUs."""
    if n <= 8:
        return max(1, n)
    best = 1 << (n - 1).bit_length()
    v5 = 1
    while v5 < best:
        v3 = v5
        while v3 < best:
            v2 = v3
            while v2 < n:
                v2 <<= 1
            if v2 < best:
                best = v2
            v3 *= 3
        v5 *= 5
    return best


def _blur_rgb(arr):
    """Separable 5-tap float32 blur matching PIL GaussianBlur(0.55) exactly."""
    h, w, _ = arr.shape
    w0, w1, w2 = np.float32(0.7354), np.float32(0.1217), np.float32(0.0106)
    if h >= 5:
        padded = np.pad(arr, ((2, 2), (0, 0), (0, 0)), mode="edge")
        arr = (
            padded[:-4] * w2
            + padded[1:-3] * w1
            + padded[2:-2] * w0
            + padded[3:-1] * w1
            + padded[4:] * w2
        )
    if w >= 5:
        padded = np.pad(arr, ((0, 0), (2, 2), (0, 0)), mode="edge")
        arr = (
            padded[:, :-4] * w2
            + padded[:, 1:-3] * w1
            + padded[:, 2:-2] * w0
            + padded[:, 3:-1] * w1
            + padded[:, 4:] * w2
        )
    return arr


def _pixels(im, box):
    crop = im.crop(box)
    if crop.mode != "RGB":
        crop = crop.convert("RGB")
    return _blur_rgb(np.asarray(crop, dtype=np.float32))


def _channel_max_diff(a, b):
    d = np.abs(a - b)
    return np.maximum(np.maximum(d[:, :, 0], d[:, :, 1]), d[:, :, 2])


def _error(a, b):
    diff = _channel_max_diff(a, b)
    return float((diff > 28).mean()), float(np.minimum(diff, 80).mean())


def _ncc(search, template):
    """Valid normalized cross correlation, bounded float32 FFT and integral sums."""
    h, w = template.shape
    sh, sw = search.shape
    shape = (_fast_fft_len(sh + h - 1), _fast_fft_len(sw + w - 1))
    s = search.astype(np.float32, copy=False)
    t = (template - template.mean()).astype(np.float32, copy=False)
    cross = np.fft.irfft2(
        np.fft.rfft2(s, shape) * np.fft.rfft2(t[::-1, ::-1], shape), shape
    )[:sh - h + 1 + h - 1, :sw - w + 1 + w - 1]
    cross = cross[h - 1 : sh, w - 1 : sw]

    def integral(a):
        acc = np.pad(a, ((1, 0), (1, 0))).cumsum(0, dtype=np.float64).cumsum(1, dtype=np.float64)
        return acc[h:, w:] - acc[:-h, w:] - acc[h:, :-w] + acc[:-h, :-w]

    count = float(h * w)
    sums = integral(s)
    var = np.maximum(0.0, integral(s * s) - sums * sums / count)
    denom = np.sqrt(var * float((t * t).sum()))
    out = np.full(cross.shape, -1.0, dtype=np.float32)
    mask = denom > 0.01
    out[mask] = (cross[mask] / denom[mask]).astype(np.float32, copy=False)
    return out


def match_target(before, after, point, *, masks=()):
    """Return same/relocated/refresh; coordinates are source-frame pixels.

    Only this bounded crop is converted to arrays. A flat patch may pass at
    its original position but can never relocate to another blank region.
    """
    started = time.perf_counter()
    def done(state, reason, **fields):
        return Match(state, reason, elapsed_ms=round((time.perf_counter()-started)*1000, 3), **fields)
    if before.size != after.size:
        return done("refresh", "resolution")
    w, h = before.size
    if point is None or not all(np.isfinite(point)) or not (0 <= point[0] < w and 0 <= point[1] < h):
        return done("refresh", "coordinate")
    point = tuple(map(int, point))
    radius = max(18, min(36, round(min(w,h)*.045)))
    box = _box(before.size, point, radius)
    # Never match the assistant's own orb as an app control. The transport
    # moves it out of the way; ask for a clean observation if it hid this crop.
    valid = np.ones((box[3]-box[1],box[2]-box[0]),dtype=bool)
    for l,t,r,b in masks:
        if l <= point[0] < r and t <= point[1] < b:
            return done("refresh", "own_overlay_at_target", box=box)
        left,top,right,bottom=max(l,box[0]),max(t,box[1]),min(r,box[2]),min(b,box[3])
        if left<right and top<bottom:
            valid[top-box[1]:bottom-box[1],left-box[0]:right-box[0]]=False
    a, b = _pixels(before,box), _pixels(after,box)
    if valid.mean()<.5:
        return done("refresh", "target_mostly_occluded", box=box)
    diff=_channel_max_diff(a,b)[valid]
    changed,error=float((diff>28).mean()),float(np.minimum(diff,80).mean())
    if changed <= .035 and error <= 5:
        return done("same", "target_unchanged", point=point, box=box, score=1-error/80, changed=changed)
    # Search 18% of the short dimension, at most 112px in each direction.
    # Half-resolution FFT gives candidate locations; full pixels verify them.
    margin = min(112, max(24, round(min(w,h)*.18)))
    l,t,r,bottom = box
    roi = (max(0,l-margin),max(0,t-margin),min(w,r+margin),min(h,bottom+margin))
    patch = before.crop(box).convert("L")
    if float(np.asarray(patch,dtype=np.float32).std()) < 9:
        return done("refresh", "flat_target_changed", box=box, changed=changed)
    # Use a consistent sampling grid, including when the crop hits an edge.
    search_im = after.crop(roi).convert("L")
    scale = 2
    template = np.asarray(patch.resize((max(2,patch.width//scale),max(2,patch.height//scale)),Image.Resampling.BOX),dtype=np.float32)
    search = np.asarray(search_im.resize((max(2,search_im.width//scale),max(2,search_im.height//scale)),Image.Resampling.BOX),dtype=np.float32)
    scores = _ncc(search,template)
    iy,ix = np.unravel_index(np.argmax(scores), scores.shape)
    best = float(scores[iy,ix])
    others=scores.copy()
    gap=max(6,min(template.shape)//2)
    others[max(0,iy-gap):iy+gap+1,max(0,ix-gap):ix+gap+1]=-1
    runner=float(others.max())
    if best < .86:
        return done("refresh", "weak_or_ambiguous_match", box=box, score=best, runner_up=runner, changed=changed)
    def refine(ix,iy):
        approx=(roi[0]+round(ix*search_im.width/search.shape[1]),roi[1]+round(iy*search_im.height/search.shape[0]))
        candidate=None
        refine_box=(max(0,approx[0]-3),max(0,approx[1]-3),min(w,approx[0]+patch.width+3),min(h,approx[1]+patch.height+3))
        refined=_pixels(after,refine_box)
        # Fast 3x3 subsampled lower-bound filter cuts 7x7 refine time ~5-8x.
        a_sub = a[::3, ::3]
        ph, pw = patch.height, patch.width
        rx0, ry0 = refine_box[0], refine_box[1]
        best_sub = float("inf")
        ranked = []
        for dy in range(-3,4):
            y = approx[1]+dy
            if y<0 or y+ph>h:
                continue
            oy = y-ry0
            for dx in range(-3,4):
                x = approx[0]+dx
                if x<0 or x+pw>w:
                    continue
                ox = x-rx0
                sub = float(np.abs(a_sub - refined[oy:oy+ph:3, ox:ox+pw:3]).mean())
                if sub < best_sub:
                    best_sub = sub
                ranked.append((sub, x, y, ox, oy))
        ranked.sort()
        # Evaluate only the closest subsampled candidates in full resolution.
        for sub, x, y, ox, oy in ranked[:6]:
            if candidate is not None and sub > best_sub * 1.5 + 4.0:
                break
            fraction,err=_error(a,refined[oy:oy+ph,ox:ox+pw])
            if candidate is None or err<candidate[0]:
                candidate=(err,fraction,x,y)
        return candidate
    err,fraction,x,y=refine(ix,iy)
    shifted=(point[0]+x-l,point[1]+y-t)
    if runner>.80:
        ry,rx=np.unravel_index(np.argmax(others),others.shape)
        err2,fraction2,x2,y2=refine(rx,ry)
        if fraction2<=.06 and err2<=max(3,err+1.5):
            return done("refresh", "ambiguous_pixel_matches", box=box,score=best,runner_up=runner,changed=fraction)
    # A similar glyph in a different row is insufficient. The larger context
    # must also translate, preventing repeated date/list controls relocating.
    context=_box(before.size,point,radius+max(10,radius//2))
    dx,dy=shifted[0]-point[0],shifted[1]-point[1]
    moved=tuple(v+(dx if i%2==0 else dy) for i,v in enumerate(context))
    contextual=1.0
    if moved[0]>=0 and moved[1]>=0 and moved[2]<=w and moved[3]<=h:
        contextual,_ = _error(_pixels(before,context),_pixels(after,moved))
    if fraction>.06 or err>7 or contextual>.10:
        return done("refresh", "match_context_changed", box=box, score=best, runner_up=runner, changed=fraction)
    return done("relocated", "unique_local_translation", point=shifted, box=box, score=best, runner_up=runner, changed=fraction)


def target_moving(previous, current, point):
    """Recent local motion, independent of unrelated feeds and status bars."""
    if previous.size != current.size:
        return True
    radius=max(18,min(36,round(min(current.size)*.045)))
    box=_box(current.size,point,radius)
    fraction,err=_error(_pixels(previous,box),_pixels(current,box))
    return fraction>.09 and err>7
