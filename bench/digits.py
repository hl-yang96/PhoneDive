"""Local nearest-prototype classifier on the six numeric columns, no DOM access."""

import numpy as np
from PIL import Image


def groups(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False].astype(int)))
    return list(zip(edges[::2], edges[1::2]))


def norm(a):
    ys, xs = np.nonzero(a)
    a = a[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    return (
        np.array(Image.fromarray(a.astype("uint8") * 255).resize((14, 22)), dtype=float)
        / 255
    )


def calibrate(im):
    global bank
    bank = []
    for threshold in (125, 145, 165, 185):
        a = np.asarray(im.convert("L")) < threshold
        for y, n in [(427, 0), (553, 4), (678, 8)]:
            row = a[y - 21 : y + 21, :327]
            glyphs = [
                norm(row[:, x:z]) for x, z in groups(row.sum(0) > 0) if z - x >= 3
            ]
            if len(glyphs) != 10:
                raise ValueError("check calibration screen")
            bank.extend(glyphs[-n:] + glyphs[:-n])
    bank = np.stack(bank)


def parse(im):
    a = np.asarray(im.convert("L")) < 154
    lines = []
    for t, b in groups(a[366:1145].sum(1) > 22):
        if not 17 <= b - t <= 26:
            continue
        row = a[max(366, 366 + t - 2) : 366 + b + 2]
        nums = []
        for u, v in zip([0, 138, 241, 334, 414, 499], [138, 241, 334, 414, 499, 576]):
            cell = row[:, u:v]
            s = ""
            spans = groups(cell.sum(0) > 0)
            if u == 138 and spans and len(spans) != 3:
                mid = (spans[0][0] + spans[-1][1]) / 2
                count = 4 if u == 0 else 3
                edges = [round(mid + (j - count / 2) * 17.9) for j in range(count + 1)]
                spans = list(zip(edges, edges[1:]))
            for x, y in spans:
                if y - x < 3 or not cell[:, x:y].any():
                    continue
                digit = norm(cell[:, x:y])
                err = np.abs(bank - digit).mean((1, 2))
                s += str(err.argmin() % 10)
            if not s:
                break
            nums.append(int(s))
        if len(nums) == 6 and 1000 <= nums[0] < 3000:
            lines.append(tuple(nums))
    return lines
