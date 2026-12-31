"""Use the exact PNG from the Windows icon for both desktop pages."""
from pathlib import Path
import struct

from PySide6.QtGui import QImage


def web_mark(ico):
    reserved,kind,count=struct.unpack_from('<HHH',ico)
    if reserved or kind!=1 or not count:
        raise ValueError('Invalid desktop/icon.ico')
    for index in range(count):
        w,h,_,_,_,_,length,offset=struct.unpack_from('<BBBBHHII',ico,6+16*index)
        if w or h:  # ICO encodes a 256 px dimension as zero.
            continue
        png=ico[offset:offset+length]
        image=QImage.fromData(png,'PNG')
        if len(png)==length and image.width()==image.height()==256 and image.hasAlphaChannel():
            return png
    raise ValueError('desktop/icon.ico requires a transparent 256 px PNG frame')


if __name__=='__main__':
    here=Path(__file__).resolve().parent
    (here/'ui/mark.png').write_bytes(web_mark((here/'icon.ico').read_bytes()))
