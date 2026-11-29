"""Neighbour drift: fire in rack 3 only; prints rise over each rack's own baseline (CO2, smoke, temperature) in racks 2|3|4.
    ../siemens-src/.venv/bin/python bench/exp_drift.py
Shows that smoke/CO2 travel into neighbours (so they cannot locate a fire) while temperature stays local but rises late."""
import sys, pathlib; sys.path[:0]=[str(pathlib.Path(__file__).resolve().parent), str(pathlib.Path(__file__).resolve().parents[1])]
from controller_proc import LocalController
from shield import early, proxy
with LocalController(guardrails=False, time_scale=1.0) as ctl:
    proxy.CONTROLLER_URL=ctl.base_url
    for seed in (1,4,11):
        ctl.post('/simulation/reset',{'seed':seed,'events':True}); dets={r:early.EarlyWarning() for r in (2,3,4)}
        base={}
        for _ in range(12):
            bs=proxy.observe_many([2,3,4],f'Bearer {ctl.token}')
            for r,b in bs.items(): dets[r].update(b.peak)
            ctl.tick(1)
        for r in (2,3,4): base[r]=dict(dets[r].hist['temperature'] and {'temperature':sorted(dets[r].hist['temperature'])[1]})
        ctl.post('/simulation/ignite',{'rack_id':3,'cause':'experiment','electrical':False})
        print(f'--- seed {seed}: fire in rack 3 only. rise over own baseline (co2 ppm / smoke / temp C) in racks 2 | 3 | 4')
        for t in range(1,41):
            bs=proxy.observe_many([2,3,4],f'Bearer {ctl.token}')
            out=[]
            for r in (2,3,4):
                b=bs[r]; dets[r].update(b.peak)
                tr=(b.peak['temperature']-base[r]['temperature']) if b.peak['temperature'] is not None else None
                out.append(f"co2 {dets[r].rise.get('co2') or 0:6.0f} sm {dets[r].rise.get('smoke') or 0:5.1f} T {tr if tr is None else round(tr,1):>5}")
            if t%4==0: print(f't={t:>2}  '+'  |  '.join(out))
            ctl.tick(1)
