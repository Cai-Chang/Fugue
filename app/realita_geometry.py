"""Bounded Realita canvas sizes, with uncropped reference conditioning."""
import math
SIZES={'16:9':(960,544),'9:16':(544,960),'1:1':(704,704),'4:3':(768,576),'3:4':(576,768)}
def output_geometry(ratio,image_size):
    w,h=image_size
    if min(w,h)<=0 or not .25<=w/h<=4:raise ValueError('人物图片宽高比须在1:4到4:1之间')
    if ratio=='auto':
        scale=min(math.sqrt(522240/(w*h)),1024/max(w,h))
        width,height=[max(32,round(x*scale/32)*32) for x in (w,h)]
        from fractions import Fraction
        r=Fraction(width,height)
        return width,height,f'{r.numerator}:{r.denominator}'
    if ratio not in SIZES:raise ValueError('不支持的画面比例')
    return *SIZES[ratio],ratio
