"""Delivery sizes and explicit native/high-resolution routing."""
NATIVE=('480P','768P')
HD={'1080P':1080,'2K':1440,'4K':2160}
ENABLED_HD=('1080P','2K')
RESOLUTIONS=[*NATIVE,*ENABLED_HD]
def dimensions(ratio,resolution):
    a,b=map(int,ratio.split(':'));short=HD[resolution]
    return (round(short*a/min(a,b)/2)*2,round(short*b/min(a,b)/2)*2)
def computed_size(ratio,resolution):
    w,h=dimensions(ratio,resolution)
    return ((w+31)//32*32,(h+31)//32*32)
