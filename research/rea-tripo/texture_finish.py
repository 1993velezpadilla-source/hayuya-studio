"""Bounded UV chart completion; extrapolated texels are not observed evidence."""
import numpy as np
from scipy.ndimage import distance_transform_edt
from PIL import Image


def finish(image, charts, max_fill=8, gutter=4):
    rgba = np.asarray(image.convert('RGBA'))
    charts = np.asarray(charts)
    if charts.shape != rgba.shape[:2] or charts.dtype.kind not in 'iu' or np.any(charts < 0):
        raise ValueError('expected nonnegative integer chart labels')
    if any(type(v) is not int or not 0 <= v <= 64 for v in (max_fill, gutter)):
        raise ValueError('invalid radius')
    observed = (rgba[:,:,3] > 0) & (charts > 0)
    if np.any((rgba[:,:,3] > 0) & (charts == 0)):
        raise ValueError('observed texel outside UV charts')
    out = rgba.copy()
    state = np.zeros(charts.shape, np.uint8)
    state[observed] = 1
    # Distance maps are local to each chart, including disconnected islands.
    from scipy.ndimage import label, find_objects
    for chart in np.unique(charts):
        if chart == 0: continue
        components, _ = label(charts == chart)
        for number, sl in enumerate(find_objects(components), 1):
            island = components[sl] == number
            sources = observed[sl] & island
            if not sources.any(): continue
            dist, idx = distance_transform_edt(~sources, return_indices=True)
            fill = island & ~sources & (dist <= max_fill)
            out[sl][fill] = rgba[sl][idx[0][fill], idx[1][fill]]
            state[sl][fill] = 2
    # Gutters may only copy from completed or observed texels. Never overwrite
    # chart interiors, and do not bridge to a nearer unfinished chart.
    if gutter and np.any(state):
        dist, idx = distance_transform_edt(charts == 0, return_indices=True)
        nearest_state = state[tuple(idx)]
        pad = (charts == 0) & (dist <= gutter) & (nearest_state > 0)
        out[pad] = out[idx[0][pad], idx[1][pad]]
        state[pad] = 3
    count = int(np.count_nonzero(charts))
    report = dict(chart_texels=count, observed=int(np.sum(state==1)), extrapolated=int(np.sum(state==2)),
                  gutter=int(np.sum(state==3)), unresolved=int(np.sum((charts>0)&(state==0))), visualApproved=False)
    return Image.fromarray(out), state, report


def self_test():
    chart=np.zeros((32,32),np.int32); chart[4:12,4:12]=1; chart[4:12,15:23]=2; chart[20:25,4:9]=1
    src=np.zeros((32,32,4),np.uint8); src[4:12,4:8]=[255,0,0,255]; src[4:12,15:19]=[0,0,255,255]
    im,state,r=finish(Image.fromarray(src),chart,4,2); a=np.asarray(im)
    assert r['observed']==64
    assert r['extrapolated']==64
    assert r['unresolved']==25
    assert r['gutter']>0
    assert np.array_equal(a[state==1],src[state==1])
    assert np.all(a[4:12,4:12,0]==255)
    assert np.all(a[4:12,15:23,2]==255)
    assert not np.any(a[20:25,4:9,3])
    assert not np.any((state==3)&(chart>0))
    assert not r['visualApproved']
    assert finish(Image.fromarray(src),chart,0,0)[2]['extrapolated']==0
    assert finish(Image.fromarray(src),chart,0,0)[2]['gutter']==0
    print('PASS: 12 chart completion assertions')


if __name__ == '__main__': self_test()
