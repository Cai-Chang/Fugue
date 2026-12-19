"""Rebalance empty margins on white studio shots without rescaling the product."""
from pathlib import Path


def center_white_product(path):
    from PIL import Image, ImageChops, ImageFilter
    path=Path(path)
    with Image.open(path) as source:
        image=source.convert('RGB')
    w,h=image.size
    # Work out how far the product can move before touching non-white detail.
    gray=image.convert('L')
    edges=gray.filter(ImageFilter.MedianFilter(3))
    box=edges.point(lambda x:255 if x<232 else 0).getbbox()
    if not box:
        return False
    x,y,r,b=box
    if min(x/w,y/h,(w-r)/w,(h-b)/h)<.025 or max((r-x)/w,(b-y)/h)<.30:
        return False
    dx,dy=(w-x-r)//2,(h-y-b)//2
    if max(abs(dx)/w,abs(dy)/h)<.025:
        return False
    # Never remove even a faint edge or shadow to correct a composition.
    channels=image.split()
    mask=ImageChops.darker(ImageChops.darker(channels[0],channels[1]),channels[2])
    outer=mask.filter(ImageFilter.MedianFilter(3)).point(lambda x:255 if x<246 else 0).getbbox()
    if not outer:
        return False
    left,top,right,bottom=outer
    if min(left+dx,top+dy,w-right-dx,h-bottom-dy)<3:
        return False
    canvas=Image.new('RGB',image.size,'white')
    canvas.paste(image,(dx,dy))
    pending=path.with_suffix('.center.png')
    canvas.save(pending)
    pending.replace(path)
    return True
